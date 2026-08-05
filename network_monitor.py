"""
Network Connectivity Monitor
=============================

Automates connectivity checks across multiple Cisco routers by connecting
through a jump server via SSH, running ping tests from each router, and
reporting results with colour-coded, retry-aware output.

Originally built to replace a manual NOC workflow where engineers connected
to each router individually to verify connectivity by pinging predefined
destinations.

Usage:
    python network_monitor.py
    python network_monitor.py --commands-file my_commands.txt

Requires a `config.py` in the project root (see config.example.py) that
defines JUMP_HOST. Never commit config.py — it's excluded via .gitignore.
"""

import argparse
import getpass
import re
import time

from colorama import Fore, Style, init

try:
    from config import JUMP_HOST
except ImportError:
    raise SystemExit(
        "Missing config.py. Copy config.example.py to config.py and set "
        "JUMP_HOST to your jump server's address before running."
    )

import paramiko

init(autoreset=True)

DEFAULT_COMMANDS_FILE = "commands.txt"
MAX_LOGIN_ATTEMPTS = 3
MAX_PING_RETRIES = 3
SHELL_READ_TIMEOUT = 12  # seconds to wait for a ping block to complete


def parse_command_file(filename):
    """Parse a commands file into {"ssh|telnet <ip>": [commands...]}.

    Expected format per device block:
        ssh 10.0.0.1
        ping 8.8.8.8
        ping 1.1.1.1
        exit
    """
    with open(filename, "r") as f:
        lines = f.readlines()

    router_commands = {}
    current_key = None
    current_cmds = []

    for raw_line in lines:
        line = raw_line.strip()
        match = re.search(r"\b(ssh|telnet)\b\s+([\d.]+)", line)

        if match:
            if current_key:
                router_commands[current_key] = current_cmds
            method, ip = match.group(1), match.group(2)
            current_key = f"{method} {ip}"
            current_cmds = []
        elif line == "exit":
            if current_key:
                router_commands[current_key] = current_cmds
                current_key = None
                current_cmds = []
        elif line and current_key:
            current_cmds.append(line)

    return router_commands


def ssh_into_jump_server(username, password):
    """Open an SSH session to the jump server, or return None on failure."""
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(JUMP_HOST, username=username, password=password)
        return ssh
    except Exception:
        return None


def prompt_jump_server_login():
    """Prompt for jump server credentials, allowing a few attempts."""
    for attempt in range(MAX_LOGIN_ATTEMPTS):
        print(f"\nAttempt {attempt + 1}/{MAX_LOGIN_ATTEMPTS} - Jump Server Login")
        username = input("Jump Server Username: ")
        password = getpass.getpass("Jump Server Password: ")

        ssh = ssh_into_jump_server(username, password)
        if ssh:
            print("[OK] Connected to jump server.")
            return ssh
        print("[!] Invalid jump server credentials.")

    raise SystemExit("Failed to authenticate to jump server after 3 attempts.")


def _open_device_shell(session, method, ip, username, password):
    """Open a shell on the jump server, hop to the device, and log in."""
    shell = session.invoke_shell()
    time.sleep(1)
    shell.recv(1000)

    shell.send(f"{method} {ip}\n")
    time.sleep(1)
    output = shell.recv(5000).decode(errors="ignore")

    if "username:" in output.lower():
        shell.send(username + "\n")
        time.sleep(1)
        output = shell.recv(5000).decode(errors="ignore")

    if "password:" in output.lower():
        shell.send(password + "\n")
        time.sleep(2)
        output = shell.recv(8000).decode(errors="ignore")

    return shell, output


def test_router_login(ssh_session, method, router_ip, router_user, router_pass):
    """Verify router credentials work by attempting a login and inspecting output."""
    shell, output = _open_device_shell(ssh_session, method, router_ip, router_user, router_pass)
    shell.send("exit\n")
    time.sleep(1)
    shell.close()

    return not ("invalid" in output.lower() or "%" in output.lower())


def prompt_router_login(ssh_session, first_router_key):
    """Prompt for router credentials and validate against the first device."""
    method, ip = first_router_key.split()

    for attempt in range(MAX_LOGIN_ATTEMPTS):
        print(f"\nAttempt {attempt + 1}/{MAX_LOGIN_ATTEMPTS} - Router Login Test ({first_router_key})")
        router_user = input("Router Username: ")
        router_pass = getpass.getpass("Router Password: ")

        if test_router_login(ssh_session, method, ip, router_user, router_pass):
            print("[OK] Router credentials accepted.")
            return router_user, router_pass
        print("[!] Invalid router credentials.")

    raise SystemExit("Failed to authenticate to router after 3 attempts.")


def _colour_for_rate(rate):
    if rate == 100:
        return Fore.GREEN
    if rate == 0:
        return Fore.RED
    return Fore.YELLOW


def run_ping_block(session, router_key, method, router_ip, router_user, router_pass, commands, failed_devices):
    """Connect to a single device via the jump server and run its ping commands."""
    print(f"\n[{router_key}] Connecting via {method.upper()}...")
    shell, _ = _open_device_shell(session, method, router_ip, router_user, router_pass)

    for cmd in commands:
        target_ip = cmd.split()[-1]
        success = False

        for attempt in range(MAX_PING_RETRIES):
            if attempt > 0:
                print(f"[{router_key}] Retrying {cmd} (attempt {attempt + 1}/{MAX_PING_RETRIES})")

            print(f"\n[{router_key}] -> {cmd}")
            shell.send(cmd + "\n")

            output = ""
            start_time = time.time()
            while True:
                if shell.recv_ready():
                    output += shell.recv(4096).decode(errors="ignore")
                    if "Success rate" in output:
                        break
                if time.time() - start_time > SHELL_READ_TIMEOUT:
                    break
                time.sleep(0.5)

            match = re.search(r"Sending .*?ms", output, re.DOTALL)
            output_block = match.group(0).strip() if match else output.strip()

            rate_match = re.search(r"Success rate is (\d+)", output_block)
            if rate_match:
                rate = int(rate_match.group(1))
                success = rate == 100
                print(_colour_for_rate(rate) + output_block + Style.RESET_ALL)
            else:
                print(output_block)

            if success:
                break

        if not success:
            failed_devices.append((router_key, target_ip))

    shell.send("exit\n")
    time.sleep(1)
    shell.close()


def main():
    parser = argparse.ArgumentParser(description="Automated multi-router connectivity monitor.")
    parser.add_argument(
        "--commands-file",
        default=DEFAULT_COMMANDS_FILE,
        help=f"Path to the commands file (default: {DEFAULT_COMMANDS_FILE})",
    )
    args = parser.parse_args()

    routers = parse_command_file(args.commands_file)
    if not routers:
        raise SystemExit(f"No router commands found in {args.commands_file}. Exiting.")

    failed_devices = []

    ssh = prompt_jump_server_login()

    first_router_key = next(iter(routers))
    router_user, router_pass = prompt_router_login(ssh, first_router_key)

    for router_key, cmds in routers.items():
        method, ip = router_key.split()
        try:
            run_ping_block(
                session=ssh,
                router_key=router_key,
                method=method,
                router_ip=ip,
                router_user=router_user,
                router_pass=router_pass,
                commands=cmds,
                failed_devices=failed_devices,
            )
        except Exception as e:
            print(f"[!] Error with {router_key}: {e}")

    ssh.close()

    print("\n[OK] Finished all pings.")
    if failed_devices:
        print("\nThe following IPs failed after 3 attempts:")
        for router, ip in failed_devices:
            print(f" - [{router}] {ip}")
    else:
        print("\nAll devices responded successfully.")


if __name__ == "__main__":
    main()
