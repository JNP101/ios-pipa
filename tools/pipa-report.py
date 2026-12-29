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


def air_report(log):
    """Per-boot counters. Swap and flip windows can straddle the same frame."""
    windows = [(int(a), int(b), float(ms), float(peak))
               for a, b, ms, peak in re.findall(
                   r"SWEET FB: 10\.0 s: iOS gave (\d+) frames [^\n]*?, (\d+) reached the panel "
                   r"[^\n]*?the copy ([\d.]+) ms on average, ([\d.]+) at most", log)
               if int(a) >= 400]
    if windows:
        given, shown, copies, worst = zip(*windows)
        total = sum(shown)
        average = sum(t*n for t, n in zip(copies, shown)) / total if total else None
        print(f"Motion (>=400 swaps/10s) windows={len(windows)} reported={total}/{sum(given)} "
              f"fps={total/(10*len(windows)):.2f} peak_window_fps={max(shown)/10:.1f} "
              f"present_ms={round(average, 2) if average is not None else 'unknown'} "
              f"max_ms={max(worst):.1f} windows_over_16.67ms={sum(t > 1000/60 for t in worst)}")
    flips = re.findall(r"SWEET FB: (\d+) page flips, (\d+) of them frames the GPU scaled "
                       r"\((\d+) frames waited for the last flip to be taken\)", log)
    if flips:
        submitted, scaled, waited = [sum(map(int, column)) for column in zip(*flips)]
        print(f"Flip requests={submitted} GPU_scaled={scaled} waited={waited} windows={len(flips)}")
    # Intervals count time between successive requests. A pause can include
    # a static UI, so keep the longest gaps separate from active motion.
    gaps = re.findall(r"SWEET FB: Air gaps ms 12/21/30/45 in (\d+)/(\d+)/(\d+)/(\d+)/(\d+) "
                      r"out (\d+)/(\d+)/(\d+)/(\d+)/(\d+) noTarget (\d+) latchTimeout (\d+) rejected (\d+)", log)
    if gaps:
        totals = [sum(map(int, column)) for column in zip(*gaps)]
        for offset, stage in [(0, 'swap'), (5, 'flip request')]:
            bins = totals[offset:offset+5]
            print(f"Air {stage} gaps (ms) <12={bins[0]} 12..<21={bins[1]} 21..<30={bins[2]} "
                  f"30..<45={bins[3]} >=45={bins[4]}")
        print("Air retries no_target={} latch_timeout={} rejected={}".format(*totals[10:]))
    # Each row is one sampled pair of fence waits, not a frame-time trace.
    samples = re.findall(r"Air gpu2d \d+ render (\d+) blit (\d+) us races \d+ v2waits \d+", log)
    if samples:
        render, blit = [list(map(int, column)) for column in zip(*samples)]
        both = sorted(a+b for a, b in zip(render, blit))
        p95 = both[(95*len(both)-1)//100]
        print(f"GPU fence samples={len(samples)} median_render_wait_ms={median(render)/1000:.2f} "
              f"median_blit_wait_ms={median(blit)/1000:.2f} p95_combined_ms={p95/1000:.2f} "
              f"over_16.67ms={sum(t*60 > 1000000 for t in both)}")
    if '2D blit' in log:
        print("GPU blit self-test passed={} timeout_reports={}".format(
            "2D blit self-test PASSED" in log,
            len(re.findall(r"SWEET GPU: 2D blit fence \d+ timed out", log))))
    # Each cluster reports its busiest core. This does not identify the
    # CPU running a particular thread, and the samples include startup.
    loads = []
    for line in re.findall(r"SWEET CPUFREQ: 10 s: silver [^\n]+", log):
        busy = re.findall(r"busiest core (\d+)%", line)
        temps = re.search(r"hottest core (\d+\.\d+) C .*?, GPU (\d+\.\d+) C", line)
        if len(busy) == 3 and temps:
            loads.append((*map(int, busy), *map(float, temps.groups()), 'hot: capped' in line))
    if loads:
        silver, gold, prime, cpu, gpu, capped = zip(*loads)
        print(f"CPU busiest core median % silver={median(silver):g} gold={median(gold):g} "
              f"prime={median(prime):g} capped_windows={sum(capped)}/{len(loads)} "
              f"max_CPU_C={max(cpu):g} max_GPU_C={max(gpu):g}")
    # These are cumulative. The last telemetry dump includes earlier samples.
    pools = re.findall(r"PIPA MTL: J texpool hit=(\d+) miss=(\d+)(?: ev=(\d+))? live=(\d+)/(\d+)MB", log)
    if pools:
        hits_s, misses_s, ev_s, live_s, mb_s = pools[-1]
        hits, misses, live, mb = int(hits_s), int(misses_s), int(live_s), int(mb_s)
        ratio = f"{100*hits/(hits+misses):.1f}%" if hits+misses else "unknown"
        ev_str = f" evictions={ev_s}" if ev_s else ""
        print(f"Texture pool hit={hits} miss={misses}{ev_str} hit_rate={ratio} live={live} size_MiB={mb}")
    for pattern, message in (
        (r"J surface cache n=(\d+) sk=(\d+) B=\d+ dup=\d+ us=(\d+) max=(\d+)",
         "Surface flushes={} skipped={} total_us={} max_us={}"),
        (r"V cache hit(\d+) miss(\d+) wr(\d+)", "Shader cache hit={} miss={} writes={}"),
        (r"T pipeline n=(\d+) total=(\d+)ms max=(\d+)ms", "Pipeline creations={} total_ms={} max_ms={}"),
        (r"G commit-to-complete n=(\d+) total=\d+ms max=(\d+)ms mean=(\d+)us",
         "Metal callbacks={} max_ms={} mean_us={}"),
    ):
        hits = re.findall(r"PIPA MTL: " + pattern, log)
        if hits:
            print(message.format(*hits[-1]))


def pacing_timing(log):
    """Pair each 10 s framebuffer report with its own gap counters.

    The probe and framebuffer use separate clocks. List markers emitted
    between reports so the reader can see coverage without aligning epochs.
    """
    # An observed environment setting does not count actual tiling choices.
    for value, applied, preset in re.findall(
            r"PIPA CA: Air GMEM min=(\d+) applied=([01]) preset=([01])", log):
        print(f"GMEM requested_min_draws={value} applied={applied} preset={preset}")
    for stamp, match in re.findall(r"PIPA CA: Air GMEM check t=(\d+) match=([01])", log):
        print(f"GMEM environment t={stamp}s match={match}")
    rows = list(re.finditer(r"SWEET FB: [\d.]+ s: iOS gave ", log))
    motion = covered = 0
    high_cpu = []
    last_probe = log.rfind("PIPA CA: === TELEMETRY t=")
    for i, row in enumerate(rows):
        if not row[0].startswith("SWEET FB: 10.0 s:"):
            continue
        end = rows[i+1].start() if i+1 < len(rows) else len(log)
        block = log[row.end():end]
        counts = re.match(r"(\d+) frames [^\n]*?, (\d+) reached the panel ", block)
        if not counts:
            continue
        given = int(counts[1])
        if given <= 1:
            # CPU and FB windows have different start times. Use just the
            # adjacent TOP report, and avoid logging any thread identifiers.
            if block.count("SWEET TOP:") == 1:
                top = re.search(r"SWEET TOP: 10 s: \d+ threads; SpringBoard/\S+ (\d+)%", block)
                if top and int(top[1]) >= 80:
                    high_cpu.append(int(top[1]))
        if given <= 100:
            continue
        before = rows[i-1].end() if i else 0
        markers = re.findall(r"PIPA CA: === TELEMETRY t=(\d+) ===", log[before:row.start()])
        if given >= 400:
            motion += 1
            covered += bool(markers)
        # Accepted display requests are counted before physical scanout.
        flips = re.search(r"SWEET FB: (\d+) page flips, ", block)
        rate = f"{int(flips[1])/10:.1f}" if flips else "?"
        gaps = re.search(r"SWEET FB: Air gaps ms 12/21/30/45 in ((?:\d+/){4}\d+) "
                         r"out ((?:\d+/){4}\d+) noTarget ", block)
        detail = ""
        if gaps:
            incoming, outgoing = (s.split('/') for s in gaps.groups())
            detail = (f" gaps_30..<45ms_in/out={incoming[3]}/{outgoing[3]}"
                      f" gaps_>=45ms_in/out={incoming[4]}/{outgoing[4]}")
        print(f"FB window={i+1} input_fps={int(counts[1])/10:.1f} request_fps={rate}"
              f"{detail} probe_markers_s={','.join(markers) or '-'}")
    if motion:
        print(f"Motion windows containing Metal markers={covered}/{motion}")
        if not covered and last_probe >= 0:
            print("No probe markers during motion. Metal totals may cover different activity.")
    if high_cpu:
        print(f"SpringBoard busy with <=1 swap/10s: adjacent_top_reports={len(high_cpu)} "
              f"leading_thread_pct_of_one_core={min(high_cpu)}..{max(high_cpu)}")


def metal_windows(log):
    """Yield complete Metal counter snapshots, timed from probe startup."""
    keys = (
        r"S c(\d+)/(\d+) d(\d+) p\d+ x\d+ R(\d+) D(\d+)",
        r"G commit-to-complete n=(\d+) total=(\d+)ms",
        r"T pipeline n=(\d+) total=(\d+)ms",
        r"J scheduled wait n=\d+ total=(\d+)ms",
        r"J texpool hit=(\d+) miss=(\d+)",
        r"V cache hit(\d+) miss(\d+)",
    )
    chunks = re.split(r"PIPA CA: === TELEMETRY t=(\d+) ===", log)
    for stamp, block in zip(chunks[1::2], chunks[2::2]):
        matches = [re.search("PIPA MTL: " + key, block) for key in keys]
        if all(matches):
            values = tuple(int(n) for m in matches for n in m.groups())
            large = re.match(r" F(\d+)\b", block[matches[0].end():])
            yield int(stamp), values + ((int(large[1]),) if large else ())


def metal_timing(log):
    previous = None
    for t, counters in metal_windows(log):
        if previous:
            start, old = previous
            delta = [a-b for a, b in zip(counters, old)]
            if t > start and min(delta) >= 0 and delta[5]:
                commits, failed, _, passes, draws, callbacks, ms, states, creation, wait, hits, misses, _, cold, *large = delta
                load = f" draws_per_pass={draws/passes:.2f}" if passes else ""
                if large:
                    load += f" large_passes={large[0]}"
                print(f"Metal t={start}..{t}s commits={commits} failed={failed} passes={passes} "
                      f"draws={draws} callbacks={callbacks} avg_callback_ms={ms/callbacks:.2f} "
                      f"new_pipelines={states} creation_ms={creation} scheduled_wait_ms={wait} "
                      f"texture_hits={hits} misses={misses} shader_misses={cold}{load}")
        previous = (t, counters)


def report(path, display_only=False, timing=False):
    log = path.read_text(errors="replace")
    if not display_only:
        print(f"== {path.parent.name}/{path.name} ==")
    for process in ("backboardd", "SpringBoard"):
        starts = len(re.findall(rf"^exec {process}$", log, re.M))
        print(f"{process} launches={starts} crashes={log.count('CRASH ' + process + '[')}")
    metal = re.findall(r"PIPA CA: t=(\d+) .*? c(\d+)/(\d+) d(\d+) .*? D(\d+)", log)
    last = next(reversed(list(metal_windows(log))), None)
    if last and (not metal or last[0] > int(metal[-1][0])):
        t, c = last
        print(f"Metal last sample t={t}s commits={c[0]} failed={c[1]} completed={c[2]} draws={c[4]}")
    elif metal:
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
    air_report(log)
    if timing:
        pacing_timing(log)
        metal_timing(log)
    if display_only:
        return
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
    args = sys.argv[1:]
    timing = args[:1] == ["--timing"]
    display_only = timing or args[:1] == ["--display"]
    if display_only:
        args = args[1:]
    if not args:
        raise SystemExit("usage: pipa-report.py [--display|--timing] sweetlog.txt [...]")
    for index, arg in enumerate(args, 1):
        if display_only:
            print(f"== Display capture {index} ==")
        report(Path(arg), display_only, timing)
