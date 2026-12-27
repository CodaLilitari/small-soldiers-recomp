# SPDX-License-Identifier: MIT
"""Compare repeated first-mission runs under the same virtual clock."""
import argparse
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from replay_view import write_view
from mission import (CI, PROFILE, SCRIPT, STEPS, check_log, check_order, checksum,
                     pixels, require, validated_inputs)

EXTENSION = SCRIPT.with_name("scenario.txt")
HERO, INITIAL, ROUTE = ((62, [4, 6], [[5, 6], [6, 6], [7, 7], [8, 7]]) if CI else
                        (44, [12, 22], [[11, 21], [10, 21], [9, 20]]))
QUANTUM = 66 if CI else 5
TOTALS = ("ms", "polls", "ui", "sim", "audio", "samples", "records", "seed")


def scenario(retry_camp=False):
    """Extend the same plan used for live handoff and the wall-clock comparison."""
    start = SCRIPT.read_text(encoding="ascii").strip().splitlines()
    require(start[-1] == "end" and start.count("end") == 1, "Invalid mission terminator")
    tail = EXTENSION.read_text(encoding="ascii").strip().splitlines()
    require(tail[-1] == "end" and tail.count("end") == 1, "Invalid scenario terminator")
    if retry_camp:
        require(CI, "Camp retry is specific to Chaos Island")
        site = tail.index("shot camp_site") + 1
        require(tail[site].startswith("click "), "No placement click")
        tail[site+1:site+1] = ["wait 800", "shot retry", tail[site]]
    lines = start[:-1] + tail
    shots = [line.split()[1] for line in lines if line.startswith("shot ")]
    require(shots[:len(STEPS)] == STEPS and len(shots) == len(set(shots))
            and all(re.fullmatch(r"[a-zA-Z0-9_-]{1,39}", s) for s in shots),
            "Unexpected checkpoint names")
    return ("\n".join(lines) + "\n").encode("ascii"), shots


def same(a, b, path):
    """Report the first mismatching field, even with equal screenshots."""
    if type(a) is type(b) and a == b:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        require(a.keys() == b.keys(), f"{path}: different fields {sorted(a.keys() ^ b.keys())}")
        for k in a:
            same(a[k], b[k], path + "." + k)
        return
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{path}[{i}]")
        require(len(a) == len(b), f"{path}: expected {len(a)} entries, got {len(b)}")
        return
    raise ValueError(f"{path}: expected {str(a)[:96]}, got {str(b)[:96]}")


def same_run(reference, current, name):
    for i, (a, b) in enumerate(zip(reference, current), 1):
        if a != b:
            same(a, b, f"{name} record {i} at {a['ms']} ms")
    require(len(reference) == len(current),
            f"{name}: expected {len(reference)} records, got {len(current)}")


def actor(row, unit_id=HERO):
    return next((u for u in row["units"] if u["id"] == unit_id), None)


def transitions(rows, field):
    return [(next(g)["ms"], value) for value, g in groupby(rows, key=field)]


def movement(rows, shots):
    for tag, tile, selected in [("scene", INITIAL, 0), ("selected", INITIAL, 1),
                                ("moved", ROUTE[-1], 1)]:
        u = actor(shots[tag])
        require(u and u["tile"] == tile and u["selected"] == selected and u["on_grid"]
                and u["hp"] > 0 and u["offset"] == [0, 0] and not u["path"]
                and shots[tag]["selection_count"] == selected, f"Wrong unit state at {tag}")
    track = [r for r in rows if shots["selected"]["ms"] <= r["ms"] <= shots["moved"]["ms"]]
    require(all(actor(r) and actor(r)["on_grid"] and actor(r)["selected"] for r in track),
            "Lost control of the ordered unit")
    visited = transitions(track, lambda r: actor(r)["tile"])
    same([INITIAL] + ROUTE, [value for _, value in visited], "visited tiles")
    planned = transitions(track, lambda r: actor(r)["path"])
    same([[]] + [ROUTE[i:] for i in range(len(ROUTE)+1)],
         [value for _, value in planned], "remaining path")
    require(any(actor(r)["offset"] != [0, 0] for r in track), "No sub-tile movement")
    require(actor(shots["moved"])["goal"] == ROUTE[-1], "Incorrect destination")
    return {"unit": HERO, "visited": visited, "planned": planned}


def construction(rows, shots):
    if "retry" in shots:
        # Seed 17 puts a passing unit in the southwest corner of the 3x3 site.
        # The first order must leave the supplies untouched until the site clears.
        before, after = shots["camp_site"], shots["retry"]
        def blocked(r):
            return [u for u in r["units"] if u["on_grid"] and
                    9 <= u["tile"][0] <= 11 and 4 <= u["tile"][1] <= 6]
        require(blocked(before) and not blocked(after)
                and before["mission"]["supplies"] == after["mission"]["supplies"] == 23
                and not any(u["type"] == 19 for u in after["units"]),
                "Expected occupied site, no debit, then clear placement")

    phases = transitions(rows, lambda r: [r["mission"][k] for k in ("supplies", "base_camp", "tents")])
    same([[23, 0, 0], [3, 0, 0], [3, 1, 0], [0, 1, 0], [0, 1, 1]],
         [value for _, value in phases], "supplies, camp, tents")
    for kind, maximum, begin, finish in ((19, 200, 1, 2), (22, 30, 3, 4)):
        builds = [(r["ms"], u) for r in rows for u in r["units"] if u["type"] == kind]
        require(builds and len({u["id"] for _, u in builds}) == 1
                and any(phases[begin][0] <= t < phases[finish][0] and 0 < u["hp"] < maximum
                        for t, u in builds)
                and any(t == phases[finish][0] and u["hp"] == u["max_hp"] == maximum
                        for t, u in builds), f"Unverified construction for type {kind}")
    return {"supplies_camp_tents": phases}


def combat(rows):
    health = transitions(rows, lambda r: actor(r)["hp"] if actor(r) else None)
    team = transitions(rows, lambda r: r["mission"]["team"])
    same([3, 2], [value for _, value in team], "team count")
    require(health[0][1] == 20 and len(health) >= 4 and
            all(v is not None and 0 < v <= 20 for _, v in health[:-2]) and
            health[-2][1] is not None and health[-2][1] <= 0 and health[-1][1] is None and
            health[-2][0] < health[-1][0] == team[-1][0], "Expected damage, lethal HP and removal")
    require(any(actor(r) and actor(r)["tile"] == [5, 17] and 0 < actor(r)["hp"] < 20
                for r in rows), "Did not reach combat in the doorway")
    return {"hp": health, "team": team}


def verify(rows, totals, checkpoints, seed, frames):
    same(checkpoints, [r["tag"] for r in rows if r["tag"]], "checkpoints")
    shots = {r["tag"]: r for r in rows if r["tag"]}
    start = shots["scene"]["poll"]
    same(frames, {tag: r["bmp_sha256"] for tag, r in shots.items()}, "capture hashes")
    require(totals["seed"] == seed and rows[0]["rng"] == 946684800 + seed
            and len({r["rng"] for r in rows}) > 1, "Seed or RNG is incorrect")
    require(totals["records"] == len(rows) and totals["polls"] == rows[-1]["poll"]
            and totals["ms"] == rows[-1]["ms"] and totals["audio"] > 0
            and totals["samples"] == totals["polls"] - start + len(checkpoints),
            "Incomplete sampling")
    if not CI:
        require(totals["ui"] > totals["sim"] > 0, "Missing timer events")
    prev = 0
    active = []
    for r in rows:
        require(prev <= r["poll"] and r["ms"] == (r["poll"]-1)*QUANTUM, "Inconsistent timing")
        prev = r["poll"]
        require(re.fullmatch(r"[a-f0-9]{64}", r["bmp_sha256"]), "Invalid BMP fingerprint")
        if r["poll"] < start:
            require("units" not in r and r["tag"], "Unexpected pre-mission record")
            continue
        require(r["map"] == [28, 28] and len({u["id"] for u in r["units"]}) == len(r["units"])
                and r["selection_count"] == sum(u["selected"] for u in r["units"]),
                f"Inconsistent map or selection at {r['ms']} ms")
        active.append(r)
    return {**movement(active, shots), **(construction(active, shots) if CI else combat(active))}


def frame_hashes(folder, shots, reference=None):
    frames = {}
    for name in shots:
        path = folder / (name + ".bmp")
        digest = checksum(path)
        if reference is not None:
            directory, hashes = reference
            if hashes[name] != digest:
                a, b = pixels(directory / path.name), pixels(path)
                count = sum(x != y for x, y in zip(a, b))
                raise ValueError(f"{folder.name} {name}: BMP mismatch, {count} different RGB pixels")
        frames[name] = digest
    return frames


def parse_summary(lines, mode, output):
    keys = " ".join(k + r"=(\d+)" for k in TOTALS)
    result = lines and re.fullmatch(r"\[replay\] " + keys, lines[-1])
    require(result, f"Missing replay summary in {output}")
    check_log(lines, mode, output, lines[-1])
    return dict(zip(TOTALS, map(int, result.groups())))


def run(work, host, output, mode, seed, plan):
    output.mkdir()
    script = output / "plan.txt"
    script.write_bytes(plan)
    log_path = output / "run.log"
    with log_path.open("wb") as log:
        process = subprocess.run([host, "--" + mode, "--replay", script, "--seed", str(seed)],
                                 cwd=work, timeout=140, stdout=log, stderr=subprocess.STDOUT)
    require(process.returncode == 0, f"{mode} exited {process.returncode}, see {log_path}")
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    summary = parse_summary(lines, mode, output)
    require(script.read_bytes() == plan, "Input plan changed")
    trace = output / "timeline.jsonl"
    rows = [json.loads(line) for line in trace.read_text(encoding="ascii").splitlines()]
    require(rows, "Empty timeline")
    return rows, summary, checksum(trace)


def compare(work, host, data, output, seed, rounds, retry_camp=False):
    plan, shots = scenario(retry_camp)
    hashes = {"host_sha256": checksum(host), "plan_sha256": hashlib.sha256(plan).hexdigest(),
              "retail_sha256": PROFILE["sha256"], "data_sha256": data}
    report = {"game": PROFILE["id"], "seed": seed, "quantum_ms": QUANTUM,
              **hashes, "runs": {}, "matched_retail": None, "passed": False}
    try:
        reference = None
        for i in range(1, rounds+1):
            for mode in ("retail", "play"):
                name = f"{mode}-{i}"
                path = output / name
                rows, totals, digest = run(work, host, path, mode, seed, plan)
                require(checksum(host) == hashes["host_sha256"], "Host changed during comparison")
                report["runs"][name] = {"totals": totals, "timeline_sha256": digest}
                if reference is None:
                    reference = rows, totals, digest
                    frames = frame_hashes(path, shots)
                    first = path, frames
                    report["frames_sha256"] = frames
                else:
                    report["matched_retail"] = False
                    same_run(reference[0], rows, name)
                    same(reference[1], totals, name + ".timers")
                    require(reference[2] == digest, f"{name} timeline byte mismatch")
                    frame_hashes(path, shots, first)
                    report["matched_retail"] = None
                report["runs"][name]["exact_frames"] = len(shots)
                print(f"{name:10} {len(rows)} records, {len(shots)} frames, {totals['ms']} ms", flush=True)
        # All timelines and BMPs are byte-identical. Check that the shared
        # outcome also satisfies independent gameplay and visual assertions.
        report["matched_retail"] = True
        for name in shots:
            image = pixels(first[0] / (name + ".bmp"))
            require(len(set(image)) > 16, f"Empty frame at {name}")
            if name in ("scene", "selected", "moved"):
                check_order(image, name)
        report["events"] = verify(reference[0], reference[1], shots, seed, frames)
        report["distinct_surfaces"] = len({r["bmp_sha256"] for r in reference[0]})
        report["passed"] = True
    except (OSError, ValueError, KeyError, struct.error, subprocess.SubprocessError) as e:
        report["failure"] = str(e)
        raise
    finally:
        (output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--seed", type=int, default=0, help="UTC offset in seconds (0 to 86400)")
    parser.add_argument("--rounds", type=int, default=2, choices=range(1, 5), help="pairs to run")
    if CI:
        parser.add_argument("--retry-camp", action="store_true",
                            help="exercise a blocked placement and a second click (use --seed 17)")
    args = parser.parse_args()
    require(0 <= args.seed <= 86400, "Seed must be between 0 and 86400")
    work, host, data = validated_inputs(args.work)
    output = Path(tempfile.mkdtemp(prefix="replay-", dir=work))
    print("Private replays in", output, flush=True)
    report = compare(work, host, data, output, args.seed, args.rounds, CI and args.retry_camp)
    write_view(output / "index.html", [output])
    print(f"PASS {report['game']}, seed {args.seed}, {args.rounds} pair(s), "
          "identical timelines and BMPs, gameplay checks passed")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, struct.error, subprocess.SubprocessError) as e:
        sys.exit("FAIL: " + str(e))
