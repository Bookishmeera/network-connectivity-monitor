# Network Connectivity Monitor

A Python tool that automates connectivity checks across multiple Cisco routers, replacing a manual NOC workflow where engineers connected to each device individually to verify connectivity by pinging predefined destinations.

## The Problem

In a Network Operations Center, verifying that routers can reach key destinations is a routine but repetitive task — log into a router, run a handful of pings, read the output, move to the next device. Done by hand across dozens of routers, it's slow, inconsistent, and easy to get wrong when you're tired or under pressure.

## What It Does

- Connects to a jump server via SSH, then hops to each target router (SSH or Telnet) to run connectivity tests
- Reads device and command definitions from a plain-text file, so adding or removing devices doesn't touch the code
- Runs ping tests against predefined IPs/hostnames and parses the router's output for the success rate
- Colour-codes results for fast visual scanning: **green** = 100% success, **yellow** = partial packet loss, **red** = failed
- Retries a device up to 3 times before flagging it, to avoid false positives from momentary network blips
- Prints a summary of any devices that failed after all retries

## Example Output

```
[ssh 192.0.2.1] -> ping 8.8.8.8
Success rate is 100 percent (5/5), round-trip min/avg/max = 8/10/14 ms   <- green

[ssh 192.0.2.2] -> ping 9.9.9.9
Success rate is 60 percent (3/5), round-trip min/avg/max = 9/12/20 ms   <- yellow

[ssh 192.0.2.3] Retrying ping 1.1.1.1 (attempt 2/3)
Success rate is 0 percent (0/5)                                         <- red
```

## Tech Stack

- **Python 3**
- **[Paramiko](https://www.paramiko.org/)** — SSH connections to the jump server and shell interaction with routers
- **[Colorama](https://pypi.org/project/colorama/)** — cross-platform colour-coded terminal output

## Setup

```bash
git clone https://github.com/<your-username>/network-connectivity-monitor.git
cd network-connectivity-monitor
pip install -r requirements.txt

cp config.example.py config.py     # then edit config.py with your jump server address
cp commands.example.txt commands.txt   # then edit with your own routers/pings
```

## Usage

```bash
python network_monitor.py
python network_monitor.py --commands-file my_commands.txt
```

You'll be prompted for jump server credentials, then router credentials (validated once against the first device before the full run starts). Progress and results print to the terminal as each device is tested.

### Commands file format

```
ssh 192.0.2.1
ping 8.8.8.8
ping 1.1.1.1
exit

ssh 192.0.2.2
ping 8.8.8.8
exit
```

Each block starts with `ssh <ip>` or `telnet <ip>`, followed by one or more commands, and ends with `exit`.

## Challenges & What I Learned

The trickiest parts weren't the pings themselves — they were the plumbing around them: handling authentication across two hops (jump server, then router), managing shell sessions and read timing over SSH, parsing inconsistent router output, and making sure one unreachable device didn't kill the whole run. Getting the retry logic right — retrying enough to avoid false positives from momentary blips, without masking genuine failures — took a fair amount of trial and error.

Building this deepened my understanding of TCP/IP networking, SSH, and real-world troubleshooting, and reinforced something that matters a lot in security and operations work: automating the repetitive checks frees people up to spend their attention on investigating things that actually need a human.

## Possible Improvements

- Structured output (CSV/JSON) for logging and historical trend analysis
- Scheduled runs (cron) with alerting (email/Slack) on failures
- Config-driven device inventory instead of a flat commands file
- Unit tests around the output-parsing logic

## Disclaimer

This project was built independently to explore network automation concepts inspired by NOC operations. It does not contain, reference, or represent the infrastructure, credentials, or configuration of any employer.

## License

[MIT](LICENSE)
