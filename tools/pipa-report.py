#!/usr/bin/env python3
"""Summarize Pad 6 boot captures without emitting addresses or network names."""
from pathlib import Path
import re
import sys
from statistics import median


def wifi_report(log):
    """Separate automatic joins from later manual joins. Never print endpoints."""
    attempts = re.findall(r"the station says: a join is over, (-?\d+)", log)
    print("Wi-Fi joins finished={} errors={} Safari launches={}".format(
        len(attempts), [int(x) for x in attempts if int(x)], log.count("exec MobileSafari\n")))
    # A truncated ring may start in the middle of an association.
    blocks = re.split(r"(?=^SWEET WIFI: lx: THE (?:OPEN )?NETWORK IS JOINED:)", log, flags=re.M)
    for index, block in enumerate(blocks):
        traced = len(re.findall(r"^net: (?:in|out) +\d+ bytes:", block, re.M))
        if not index and not traced:
            continue
        kind = ("open" if block.startswith("SWEET WIFI: lx: THE OPEN") else "WPA2") if index else "unknown"
        print(f"Wi-Fi session {index} {kind} traced={traced} "
              f"IPv4={'en0 add address ' in block} default={'route add 0.0.0.0 gw ' in block}")
        packets = re.findall(
            r"^net: (in|out) +\d+ bytes: IPv4 (UDP|TCP) ([\d.]+):(\d+) -> ([\d.]+):(\d+)(.*)$",
            block, re.M)
        if not packets:
            continue
        dns_servers = set()
        returning = set()
        for direction in ("out", "in"):
            events = []
            for way, proto, src, sport, dst, dport, flags in packets:
                if direction != way:
                    continue
                remote, port = (dst, dport) if way == "out" else (src, sport)
                if proto == "UDP" and port == "53":
                    (dns_servers if way == "out" else returning).add(remote)
                events.append((proto, port, flags))
            print("IPv4 {} UDP/53={} TCP/80+443 SYN={} RST={} UDP/443={}".format(
                direction, sum(proto == "UDP" and port == "53" for proto, port, _ in events),
                *(sum(proto == "TCP" and port in ("80", "443") and flag in flags
                      for proto, port, flags in events) for flag in ("SYN", "RST")),
                sum(proto == "UDP" and port == "443" for proto, port, _ in events)))
        if dns_servers:
            print(f"DNS endpoints with return traffic={len(dns_servers & returning)}/{len(dns_servers)}")


def touch_report(log):
    # Summarize only. Raw digitizer positions may reveal what was typed.
    settings = re.findall(r"SWEET HID: Air edge (\d+) panel px, HID (\d+) x (\d+)", log)
    if settings:
        print("Touch edge panel_px={} hid_x={} hid_y={}".format(*settings[-1]))
    taps = re.findall(r"SWEET HID: touch \d+ down at (\d+),(\d+)( edge)?", log)
    if not taps:
        return
    triplets = edge_triplets = affected = 0
    points = []
    for x, y, flag in taps:
        x, y = int(x), int(y)
        points.append((x, y, bool(flag)))
        if flag and 18 <= x < 1062 and 25 <= y < 2375:
            affected += 1
        if len(points) >= 3:
            # Compare in physical pixels over an approximately 4mm radius.
            if all(((px-x)*5/3)**2 + ((py-y)*6/5)**2 <= 48**2
                   for px, py, _ in points[-3:]):
                triplets += 1
                edge_triplets += all(marked for _, _, marked in points[-3:])
                points.clear()
    print(f"Touch downs={len(taps)} edge={sum(bool(v) for _, _, v in taps)} "
          f"edge outside 30px={affected} nearby triples={triplets} all-edge triples={edge_triplets}")


def report(path):
    log = path.read_text(errors="replace")
    print(f"== {path.parent.name}/{path.name} ==")
    for process in ("backboardd", "SpringBoard"):
        starts = len(re.findall(rf"^exec {process}$", log, re.M))
        print(f"{process} launches={starts} crashes={log.count('CRASH ' + process + '[')}")
    metal = re.findall(r"PIPA CA: t=(\d+) .*? c(\d+)/(\d+) d(\d+) .*? D(\d+)", log)
    if metal:
        print("Metal last sample t={}s commits={} failed={} completed={} draws={}".format(*metal[-1]))
    print(f"DeviceLost log mentions={log.count('DeviceLost')}")
    windows = [(int(a), int(b), float(ms)) for a, b, ms in re.findall(
        r"SWEET FB: 10\.0 s: iOS gave (\d+) frames .*?, (\d+) reached the panel .*?the copy ([\d.]+) ms", log)
        if int(a) > 100]
    if windows:
        shown = sum(b for _, b, _ in windows)
        ms = sum(b * t for _, b, t in windows) / shown if shown else None
        print(f"Display (>100 submitted/10s) windows={len(windows)} shown={shown}/{sum(a for a,_,_ in windows)} "
              f"fps={shown / (10 * len(windows)):.2f} copy_ms={round(ms, 2) if ms is not None else 'unknown'}")
    sync = re.findall(r"Air GPU (\d+)/(\d+) timeout (\d+) sync (\d+) late (\d+)", log)
    if sync:
        print("Scale GPU={}/{} timeout={} sync={} late={}".format(*sync[-1]))
    times = re.findall(r"Air staged \d+ snapshot (\d+) scale (\d+) panel (\d+) us", log)
    if times:
        print("Median sampled ms snapshot={:.2f} scale={:.2f} panel={:.2f}".format(
            *(median(map(int, column))/1000 for column in zip(*times))))
    fliptimes = re.findall(r"Air flip \d+ civac (\d+) snap (\d+) scale (\d+) us races (\d+) v2waits (\d+)", log)
    if fliptimes:
        print("Air flip median ms civac={:.2f} snap={:.2f} scale={:.2f} races={} v2waits={}".format(
            median(int(x[0]) for x in fliptimes)/1000,
            median(int(x[1]) for x in fliptimes)/1000,
            median(int(x[2]) for x in fliptimes)/1000,
            fliptimes[-1][3], fliptimes[-1][4]))
    flips = re.findall(r"SWEET FB: (\d+) page flips", log)
    if flips:
        print(f"Hardware page flips total={sum(map(int, flips))} windows={len(flips)}")
    for line in re.findall(r"^SWEET FLIP: .*$", log, re.M):
        print(line)
    sw = re.findall(r"^SWEET FB: SwapWait #\d+ .*$", log, re.M)
    if sw:
        print(f"SwapWait samples={len(sw)} first={sw[0]}")
    phase = re.findall(r"Air phase hits (\d+) miss (\d+)", log)
    if phase:
        print("Late-refresh scheduled copies={} missed={} (counter crossings expected)".format(*phase[-1]))
    crossed = re.findall(r"Air crossed (\d+) of (\d+)", log)
    if crossed:
        print("Copy crossed refresh counter={}/{} (timing proxy only)".format(*crossed[-1]))
    print("Dark timer entries={} resumed_ms={}".format(log.count("Air dark timer x4"),
          re.findall(r"Air awake after (\d+) ms", log)[-5:]))
    net = re.findall(r"net (-?\d+) mA valid 1 state (\d+) USB (\d) charging (\d)", log)
    if net:
        print("Last valid current={} mA state={} USB={} charging={}".format(*net[-1]))
        print("USB with net discharge samples={}".format(sum(usb == '1' and int(ma)<0 for ma, _, usb, _ in net)))
    temperatures = [int(t) for t in re.findall(r"Gen4 temperature (\d+) C valid 1", log)]
    if "Gen4 temperature" in log:
        print(f"Gen4 valid temperature samples={len(temperatures)}/{log.count('Gen4 temperature')}")
    if temperatures:
        print(f"Gen4 temperature range={min(temperatures)}..{max(temperatures)} C")
    if net:
        currents = [int(ma) for ma, _, usb, _ in net if usb == "1"]
        if currents:
            print(f"USB net current median={median(currents)} mA range={min(currents)}..{max(currents)}")
    # Split on attach/detach to avoid mixing the initial and final USB sessions.
    intervals = []
    for ma, valid, state, usb, charging in re.findall(
            r"net (-?\d+) mA valid (\d) state (\d+) USB (\d) charging (\d)", log):
        if not intervals or intervals[-1][0] != usb:
            intervals.append((usb, []))
        if valid == "1":
            intervals[-1][1].append(int(ma))
    for idx, (usb, samples) in enumerate(intervals, 1):
        if samples:
            print(f"Power interval {idx} USB={usb} valid={len(samples)} median_mA={median(samples)} "
                  f"positive={sum(ma > 0 for ma in samples)} negative={sum(ma < 0 for ma in samples)}")
    for proc in ("bluetoothd", "mediaserverd", "MobileSafari", "com.apple.WebKit", "btp"):
        fails = len(re.findall(r"^CRASH " + re.escape(proc) + r"[\w.]*\[\d+\]", log, re.M))
        if fails:
            print(f"Process {proc} crashes={fails}")
    battery = re.findall(r"PM8150B, (\d+)% \d+mV external=(\d) charging=(\d)", log)
    if battery:
        print(f"Battery {battery[0][0]}% -> {battery[-1][0]}% samples={len(battery)} "
              f"external={battery[-1][1]} charging_flag={battery[-1][2]}")
    print("Wi-Fi link-up reports={} beacon warnings={} loss reports={}".format(
        log.count("the station says: the link, 1"), log.count("the driver reports beacons lost"),
        log.count("the driver reports the connection lost")))
    frames = re.findall(r"net: en0 so far (\d+) frames sent \(\d+ bytes\), (\d+) received", log)
    if frames:
        print("Wi-Fi en0 last tx={} rx={} IPv4 assigned={} default route added={}".format(
            *frames[-1], 'en0 add address ' in log, 'route add 0.0.0.0 gw ' in log))
    wifi_report(log)
    touch_report(log)
    print("Bluetooth H4 connects={} scan commands={}".format(
        log.count("SWEET BT: H4: connected"), len(re.findall(r"SWEET BT: iOS: HCI 0x(?:200b|200c|2041|2042) ", log))))
    print("Wi-Fi sustained link down={}".format(log.count("sustained connection loss, reporting link down")))
    av = re.findall(r"AVDTP media packets (\d+)", log)
    print("BT audio AVDTP requests={} channels accepted={} starts={} peak media counter={}".format(
        log.count("AVDTP request outbound"), log.count("AVDTP response 0\n"),
        log.count("AVDTP command 7\n"), max(map(int, av)) if av else "unobserved"))
    for status in re.findall(r"PIPA AUDIO: ([a-z0-9 -]+)", log):
        print("BT playback test", status)
    for run in re.split(r"^exec btp$", log, flags=re.M)[1:]:
        trace, done, _ = run.partition("PIPA AUDIO: finished 0")
        if (done and "PIPA AUDIO: prepared 1 started 1" in trace
                and "PIPA AUDIO: playing 1 stereo 1" in trace
                and "SWEET BT: AVDTP media packets " in trace):
            print("A2DP stereo playback and media traffic observed during offline test")
    acl = re.findall(r"SWEET BT: (?:ACL packets|disconnect reason \d+) tx (\d+) rx (\d+)", log)
    print("Classic success={} LE success={} disconnects={} last ACL sample={}".format(
        log.count("SWEET BT: classic status 0 "), log.count("SWEET BT: LE status 0"),
        log.count("SWEET BT: disconnect reason"), acl[-1] if acl else "unknown"))
    print("PCM sink at stream start registered={} absent={}".format(
        log.count("PCM sink registered"), log.count("PCM sink absent")))
    sound = re.findall(r"apollo-audio: [\d.]+ s written .*?, ([\d.]+) s of it sound", log)
    print(f"Audio sink reports={len(sound)} non-silent seconds reported={sum(map(float, sound)):.2f} "
          "(speaker output unverified)")


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("usage: pipa-report.py sweetlog.txt [...]")
    for arg in sys.argv[1:]:
        report(Path(arg))
