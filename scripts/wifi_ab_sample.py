#!/usr/bin/env python3
"""Compare Air6's running 5 GHz and MLO profiles during normal client traffic."""

import argparse
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import time


READ = r"""
printf '[wan]\n'
ubus call network.interface.wan status | jsonfilter -e '@.up' -e '@.uptime'
printf '[lan]\n'
cat /sys/class/net/lan1/carrier /sys/class/net/lan1/carrier_changes 2>/dev/null
for iface in air6-mld air6-5g; do
    iw dev "$iface" info 2>/dev/null | grep -q 'type AP' || continue
    printf '[ap:%s]\n' "$iface"
    iw dev "$iface" info 2>/dev/null | grep -E 'MLD with links:|channel |txpower '
    printf '[survey:%s]\n' "$iface"
    iw dev "$iface" survey dump 2>/dev/null
    printf '[stations:%s]\n' "$iface"
    iw dev "$iface" station dump 2>/dev/null || printf '[stations-unavailable:%s]\n' "$iface"
done
"""
COUNTERS = ("rx packets", "tx packets", "tx retries", "tx failed")
FIELDS = (*COUNTERS, "connected time")
CHANNEL = re.compile(r"channel (\d+) \((\d+) MHz\), width: (\d+) MHz, center1: (\d+) MHz")
IN_USE = re.compile(r"frequency:\s+(\d+) MHz\s+\[in use\]")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.I)
PEER = re.compile(rf"^Station ({MAC.pattern})[\t ]", re.M | re.I)
LINK = re.compile(r"[\t ]*Link[\t ]+(\d+):[\t ]*")
POWER = re.compile(r"txpower (-?\d+(?:\.\d+)?) dBm")


def read_fields(text, fields):
    counts = {}
    for line in text.splitlines():
        key, _, value = line.strip().partition(":")
        if key in fields and (tokens := value.split()) and tokens[0].isdecimal():
            counts[key] = int(tokens[0])
    return counts


def parse_station(text):
    station = {"fields": {}, "links": {}}
    scope = station
    link_indent = None
    for line in text.splitlines():
        if header := LINK.fullmatch(line):
            scope = station["links"].setdefault(header[1], {"fields": {}})
            link_indent = None
            continue
        key, separator, raw = line.strip().partition(":")
        if not separator:
            continue
        value = raw.strip()
        if scope is not station:
            indent = len(line[:len(line) - len(line.lstrip())].expandtabs())
            if link_indent is None:
                link_indent = indent
            elif indent < link_indent:
                scope = station
        if key in FIELDS and (tokens := value.split()) and tokens[0].isdecimal():
            scope["fields"][key] = int(tokens[0])
        elif key == "associated at [boottime]" and value:
            scope["associated_at"] = value
        elif scope is not station and key == "address" and MAC.fullmatch(value):
            scope["address"] = value.lower()
    return station


def parse_sample(text):
    chunks = re.split(r"^\[([^\]\n]+)\]\n", text, flags=re.M)
    records = dict(zip(chunks[1::2], chunks[2::2]))
    available = [section for section in records if section.startswith("ap:")]
    if len(available) != 1:
        raise ValueError("Expected exactly one managed AP in the active profile")
    interface = available[0].split(":", 1)[1]
    info = records[available[0]]
    channels = [tuple(map(int, values)) for values in CHANNEL.findall(info)]
    five = [link for link in channels if 4900 <= link[1] < 5925]
    if len(five) != 1:
        raise ValueError("The active profile does not have exactly one 5 GHz link")
    mlo = "MLD with links:" in info
    if mlo and (len(channels) != 2 or not any(link[1] < 3000 for link in channels)):
        raise ValueError("The comparison expects two MLO links on 2.4 GHz and 5 GHz")
    if not mlo and (len(channels) != 1 or interface != "air6-5g"):
        raise ValueError("The managed single-frequency AP has not started")
    power = None
    for section in re.split(r"(?=channel \d+ \()", info):
        link = CHANNEL.match(section)
        reading = POWER.search(section)
        if link and reading and int(link[2]) == five[0][1]:
            power = float(reading[1])
    radios = {}
    ap_frequencies = {str(link[1]) for link in channels}
    for block in records.get("survey:" + interface, "").split("Survey data from "):
        frequency = IN_USE.search(block)
        values = read_fields(block, ("channel active time", "channel busy time"))
        if frequency and frequency[1] in ap_frequencies and len(values) == 2:
            radios[frequency[1]] = values
    peers = None
    stations = records.get("stations:" + interface)
    if stations is not None and "stations-unavailable:" + interface not in records:
        parts = PEER.split(stations)
        if len(parts) > 1 or not stations.strip():
            peers = {mac.lower(): parse_station(stats) for mac, stats in zip(parts[1::2], parts[2::2])}
    wan = records.get("wan", "").split()
    lan = records.get("lan", "").split()
    if len(wan) < 2 or wan[0] != "true" or not wan[1].isdigit() or len(lan) != 2:
        raise ValueError("Expected a running WAN and readable lan1 carrier counters")
    return {"mode": "mlo" if mlo else "5g", "five": five[0], "power": power, "radio": radios, "peers": peers,
            "wan": int(wan[1]), "lan": lan}


def association_continuity(before, after):
    stable = False
    for identity in ("associated_at", "address"):
        if identity in before and identity in after:
            if before[identity] != after[identity]:
                return False
            stable = True
    old = before["fields"].get("connected time")
    new = after["fields"].get("connected time")
    if old is not None and new is not None:
        return new >= old
    return True if stable else None


def counter_deltas(before, after):
    old, new = before["fields"], after["fields"]
    delta = {key: new[key] - old[key] for key in COUNTERS if key in old and key in new}
    return None if any(value < 0 for value in delta.values()) else delta


def add_counters(totals, coverage, delta):
    for field, count in delta.items():
        totals[field] = (totals[field] or 0) + count
        coverage[field] += 1


def summarize(samples):
    first = samples[0]
    profile = (first["mode"], first["five"], first["power"])
    if any((s["mode"], s["five"], s["power"]) != profile for s in samples):
        raise ValueError("The AP profile or 5 GHz radio settings changed during the sample")
    busy = {}
    totals = dict.fromkeys(COUNTERS)
    coverage = dict.fromkeys(COUNTERS, 0)
    links = {}
    link_coverage = {}
    transitions = 0
    station_pairs = 0
    counter_resets = 0
    intervals_with_packet_counters = 0
    for before, after in zip(samples, samples[1:]):
        for frequency, current in after["radio"].items():
            previous = before["radio"].get(frequency)
            if not previous:
                continue
            elapsed = current["channel active time"] - previous["channel active time"]
            occupied = current["channel busy time"] - previous["channel busy time"]
            if elapsed > 0 and 0 <= occupied <= elapsed:
                series = busy.setdefault(frequency, [0, 0])
                series[0] += occupied
                series[1] += elapsed
        if before["peers"] is None or after["peers"] is None:
            continue
        station_pairs += 1
        active = before["peers"].keys() & after["peers"].keys()
        transitions += len(before["peers"].keys() ^ after["peers"].keys())
        valid_counters = False
        for peer in active:
            previous, current = before["peers"][peer], after["peers"][peer]
            continuity = association_continuity(previous, current)
            if continuity is False:
                transitions += 1
            if not continuity:
                continue
            delta = counter_deltas(previous, current)
            if delta is None:
                counter_resets += 1
                continue
            if delta:
                valid_counters = True
                add_counters(totals, coverage, delta)
            for link_id in previous["links"].keys() & current["links"].keys():
                old_link, new_link = previous["links"][link_id], current["links"][link_id]
                if association_continuity(old_link, new_link) is False:
                    continue
                delta = counter_deltas(old_link, new_link)
                if delta:
                    add_counters(links.setdefault(link_id, dict.fromkeys(COUNTERS)),
                                 link_coverage.setdefault(link_id, dict.fromkeys(COUNTERS, 0)), delta)
        intervals_with_packet_counters += valid_counters
    observed_counts = [len(s["peers"]) for s in samples if s["peers"] is not None]
    return {
        "mode": first["mode"], "five": first["five"], "five_txpower_dbm": first["power"], "samples": len(samples),
        "airtime_busy_percent": {freq: round(100 * used / elapsed, 1) for freq, (used, elapsed) in busy.items()},
        "associated_min_max": [min(observed_counts), max(observed_counts)] if observed_counts else None,
        "station_samples_available": len(observed_counts),
        "observed_peer_transitions": transitions if station_pairs else None,
        "observed_peer_counter_resets": counter_resets if station_pairs else None,
        "intervals_with_peer_counters": intervals_with_packet_counters,
        "peer_counter_deltas": totals if intervals_with_packet_counters else None,
        "peer_counter_observations": coverage,
        "peer_link_counter_deltas": dict(sorted(links.items(), key=lambda item: int(item[0]))),
        "peer_link_counter_observations": dict(sorted(link_coverage.items(), key=lambda item: int(item[0]))),
        "lan_carrier_unchanged": first["lan"][0] == "1" and all(s["lan"] == first["lan"] for s in samples),
        "wan_uptime_nondecreasing": all(a["wan"] >= b["wan"] for b, a in zip(samples, samples[1:])),
    }


def compare(left, right):
    if {left["mode"], right["mode"]} != {"5g", "mlo"}:
        raise ValueError("Compare one running 5 GHz sample and one running MLO sample")
    if left["five"] != right["five"]:
        raise ValueError("The two samples use a different 5 GHz channel or channel width")
    left_power, right_power = left.get("five_txpower_dbm"), right.get("five_txpower_dbm")
    if left_power is not None and right_power is not None and left_power != right_power:
        raise ValueError("The two samples use a different driver-reported 5 GHz power")
    same_window = (left.get("sample_interval_seconds"), left["samples"]) == (
        right.get("sample_interval_seconds"), right["samples"]
    )
    return {
        left["mode"]: left, right["mode"]: right,
        "power_match_observed": left_power == right_power and left_power is not None,
        "sample_windows_match": same_window,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("sample", help="Collect anonymous station and airtime counters over SSH")
    collect.add_argument("--router", type=ipaddress.IPv4Address, default="192.168.1.1")
    collect.add_argument("--samples", type=int, default=5)
    collect.add_argument("--interval", type=int, default=10)
    diff = commands.add_parser("compare", help="Check that two recorded profiles had the same 5 GHz settings")
    diff.add_argument("first", type=Path)
    diff.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "sample":
            if not (2 <= args.samples <= 120 and 2 <= args.interval <= 60):
                raise ValueError("Use 2–120 samples and a 2–60 second interval")
            command = ["/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
                       "-o", "StrictHostKeyChecking=yes", f"root@{args.router}", "sh", "-s"]
            samples = []
            for i in range(args.samples):
                if i:
                    time.sleep(args.interval)
                reply = subprocess.run(command, input=READ, capture_output=True, text=True, check=True, timeout=10)
                samples.append(parse_sample(reply.stdout))
            result = summarize(samples)
            result["sample_interval_seconds"] = args.interval
        else:
            result = compare(json.loads(args.first.read_text()), json.loads(args.second.read_text()))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, str(error) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
