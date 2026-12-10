#!/usr/bin/env python3
"""Analyse a test-walk recording saved by the Pocket Radar app (Calibrate > Record a test walk).

    python3 tools/analyse_walk.py radar-walk-all-20261210-1700.json [more.json ...]

Plain Python 3, no packages needed. For each recording it prints:
  - every "hold" step: true spot vs what the radar reported (distance, angle, jitter, how often it saw you)
  - suggested calibration (swap left/right, turn, distance scale) fitted over all holds
  - ghost spots seen while the room was empty
  - how well a person standing still is kept, and whether "no Doppler" filler targets appear
  - drop-outs and jumps during the free walk
Angles: 0 = straight out from the radar, negative = phone's left, positive = phone's right.
"""
import json
import math
import statistics as st
import sys

FILLER = (248, 256)   # Rd-03D reports these speeds (cm/s) for targets with no Doppler; the app drops them


def signed(lo, hi):
    raw = lo | (hi << 8)
    mag = raw & 0x7FFF
    return mag if raw & 0x8000 else -mag


def decode(hexstr):
    b = bytes.fromhex(hexstr)
    out = []
    for t in range(3):
        o = 4 + t * 8
        if not any(b[o:o + 8]):
            continue
        sp = signed(b[o + 4], b[o + 5])
        out.append({
            "x": signed(b[o], b[o + 1]) / 1000, "y": signed(b[o + 2], b[o + 3]) / 1000,
            "speed": sp / 100, "filler": abs(sp) in FILLER,
        })
    for t in out:
        t["r"] = math.hypot(t["x"], t["y"])
        t["a"] = math.degrees(math.atan2(t["x"], t["y"]))
    return out


def med(v):
    return st.median(v) if v else float("nan")


def sd(v):
    return st.pstdev(v) if len(v) > 1 else 0.0


def analyse(path):
    d = json.load(open(path))
    print("=" * 72)
    print(f"{path}\n  walk: {d.get('pattern')}  radar: {d.get('sensor')}  adapters: {d.get('adapters')}  frames: {len(d['frames'])}")
    sensor = d.get("sensor", "f")
    by_step = {}
    for t, s, step, phase, hexstr in d["frames"]:
        if s != sensor:
            continue
        by_step.setdefault((step, phase), []).append((t, decode(hexstr)))
    dur = d["frames"][-1][0] - d["frames"][0][0] if d["frames"] else 0
    n_f = sum(1 for f in d["frames"] if f[1] == sensor)
    print(f"  frame rate: {n_f / dur:.1f} per second" if dur else "")

    fits = []      # (true r, true a radar frame, measured r, measured a)
    print("\nStanding spots (hold steps):")
    print(f"  {'step':<36} {'seen':>5} {'dist':>7} {'err':>6} {'jit':>5} {'angle':>6} {'jit':>4} {'filler':>6}")
    for i, step in enumerate(d["steps"]):
        tr = step["truth"]
        frames = by_step.get((i, "hold"), [])
        if not frames:
            continue
        if "r" in tr and not tr.get("sway") and not tr.get("still"):
            # pick, in each frame, the target whose distance is closest to the true distance
            # (distance does not depend on left/right swap or turn, so this works before calibration)
            ta = -tr["a"] if sensor == "r" else tr["a"]
            hits = []
            filler = 0
            for _, tg in frames:
                cand = [t for t in tg if abs(t["r"] - tr["r"]) < 0.8]
                if cand:
                    best = min(cand, key=lambda t: abs(t["r"] - tr["r"]))
                    hits.append(best)
                    filler += best["filler"]
            rs = [h["r"] for h in hits]
            as_ = [h["a"] for h in hits]
            seen = len(hits) / len(frames)
            label = step["say"][:36]
            if hits:
                print(f"  {label:<36} {seen:5.0%} {med(rs):6.2f}m {med(rs) - tr['r']:+5.2f} {sd(rs):5.2f} {med(as_):+5.0f}° {sd(as_):3.0f}° {filler:>6}")
                fits.append((tr["r"], ta, med(rs), med(as_), tr))
            else:
                print(f"  {label:<36}  not seen")
        elif tr.get("empty"):
            report_empty(frames)
        elif tr.get("still") or tr.get("sway"):
            report_still(step, frames, tr)
        elif tr.get("free"):
            report_free(frames)

    if fits:
        suggest(fits)


def report_empty(frames):
    cells = {}
    for _, tg in frames:
        for t in tg:
            k = (round(t["x"] / 0.25), round(t["y"] / 0.25))
            c = cells.setdefault(k, [])
            c.append(t)
    ghosts = [(len(v) / len(frames), med([t["x"] for t in v]), med([t["y"] for t in v]), sum(t["filler"] for t in v))
              for v in cells.values() if len(v) / len(frames) > 0.05]
    busy = sum(1 for _, tg in frames if tg) / len(frames)
    print(f"\n  Empty room: something reported in {busy:.0%} of frames.")
    for share, x, y, fill in sorted(ghosts, reverse=True):
        print(f"    ghost at x {x:+.2f} m, y {y:.2f} m ({math.hypot(x, y):.2f} m away): {share:.0%} of frames, {fill} filler")
    if not ghosts:
        print("    no steady ghost spots.")
    print()


def report_still(step, frames, tr):
    near = []
    filler = 0
    for _, tg in frames:
        cand = [t for t in tg if abs(t["r"] - tr["r"]) < 0.8]
        if cand:
            near.append(cand[0])
            filler += any(c["filler"] for c in cand)
    what = "Standing still" if tr.get("still") else "Swaying"
    print(f"\n  {what} at {tr['r']} m: seen in {len(near) / len(frames):.0%} of frames by the radar, "
          f"{filler} of them only as 'no Doppler' filler (the app hides those).")
    if near:
        print(f"    distance {med([t['r'] for t in near]):.2f} m, jitter {sd([t['r'] for t in near]):.2f} m, "
              f"angle {med([t['a'] for t in near]):+.0f}° jitter {sd([t['a'] for t in near]):.0f}°")
    if tr.get("still") and frames and filler / len(frames) > 0.3:
        print("    -> A still person mostly comes through as filler. Keeping filler targets near a recent track would stop people vanishing when they stop.")
    print()


def report_free(frames):
    gaps, jumps, counts = [], 0, [0, 0, 0, 0]
    last_seen = frames[0][0]
    prev = None
    for t, tg in frames:
        real = [x for x in tg if not x["filler"]]
        counts[len(real)] += 1
        if real:
            if t - last_seen > 0.3:
                gaps.append(t - last_seen)
            last_seen = t
            if prev:
                jump = min(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for a in real for b in prev)
                if jump > 0.6:
                    jumps += 1
            prev = real
    n = len(frames)
    print(f"\n  Free walk: targets per frame 0/1/2/3 = {' / '.join(f'{c / n:.0%}' for c in counts)}")
    print(f"    drop-outs over 0.3 s: {len(gaps)}" + (f", longest {max(gaps):.1f} s" if gaps else ""))
    print(f"    sudden jumps over 0.6 m between frames: {jumps}\n")


def suggest(fits):
    # distance: true = scale * measured (least squares through the origin)
    num = sum(t * m for t, _, m, _, _ in fits)
    den = sum(m * m for _, _, m, _, _ in fits)
    scale = num / den if den else 1
    resid_r = [t - scale * m for t, _, m, _, _ in fits]
    # angle: true = sign * measured + turn, sign = -1 means left and right are swapped
    best = None
    for sign in (1, -1):
        turn = med([t - sign * m for _, t, _, m, _ in fits])
        err = [t - (sign * m + turn) for _, t, _, m, _ in fits]
        rms = math.sqrt(sum(e * e for e in err) / len(err))
        if best is None or rms < best[2]:
            best = (sign, turn, rms, err)
    sign, turn, rms, err = best
    angles = {round(t) for _, t, _, _, _ in fits}
    print("\nSuggested calibration (Calibrate > Mounting):")
    print(f"  Distance scale  x{scale:.2f}   (leftover distance error after scaling: max {max(map(abs, resid_r)):.2f} m)")
    if len(angles) > 1:
        print(f"  Swap left/right {'ON' if sign < 0 else 'off'}")
    else:
        print("  Swap left/right: can't tell, all spots were straight out. Record the angle arc too.")
    print(f"  Turn readings   {turn:+.0f}°   (leftover angle error: {rms:.0f}° rms)")
    if len(angles) > 2 and rms > 6:
        print("  Angle errors don't fit a simple turn: the radar's angle is non-linear. Per-angle correction would help.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    for p in sys.argv[1:]:
        analyse(p)
