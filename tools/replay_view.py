# SPDX-License-Identifier: MIT
"""Build an offline viewer from one or more complete paired replay reports."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote


def require(test, why):
    if not test:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dataset(directory, parent):
    """Verify the paired artifacts again before labeling anything as equal."""
    root = directory.resolve(strict=True)
    url = quote(root.relative_to(parent).as_posix(), safe="/")
    report = json.loads((root / "result.json").read_text(encoding="utf-8"))
    require(report["passed"] and report["matched_retail"], f"Unverified result in {root}")
    game = report["game"]
    require(game in ("chaos-island", "small-soldiers"), "Unknown target")
    frames = report["frames_sha256"]
    require(frames and all(re.fullmatch(r"[\w-]{1,39}", s, re.ASCII) for s in frames),
            "Invalid capture name")
    runs = report["runs"]
    pairs = len(runs) // 2
    require(pairs and set(runs) == {f"{mode}-{i}" for mode in ("retail", "play")
                                  for i in range(1, pairs+1)}, "Incomplete pair")
    first = runs["retail-1"]
    for run, evidence in runs.items():
        path = root / run
        require(evidence == first and digest(path / "timeline.jsonl") == first["timeline_sha256"]
                and digest(path / "plan.txt") == report["plan_sha256"], f"Changed replay in {path}")
        for name, expected in frames.items():
            require(digest(path / (name + ".bmp")) == expected, f"Changed {run} capture {name}")
    trace = (root / "retail-1" / "timeline.jsonl").read_text(encoding="ascii")
    rows = [json.loads(l) for l in trace.splitlines()]
    require(len(rows) == first["totals"]["records"] and
            [(r["tag"], r["bmp_sha256"]) for r in rows if r["tag"]] == list(frames.items()),
            "Timeline and frames disagree")
    focus = report["events"]["unit"]
    points = []
    for r in rows:
        units = r.get("units", [])
        hero = next((u for u in units if u["id"] == focus), None)
        points.append({"t": r["ms"], "tag": r["tag"], "rng": r["rng"],
                       "mission": r.get("mission"), "hero": hero, "poll": r["poll"],
                       "units": [[u["id"], *u["tile"], u["on_grid"]] for u in units]})
    return {"url": url, "game": game, "seed": report["seed"], "pairs": pairs,
            "surfaceCount": report["distinct_surfaces"], "samples": first["totals"]["samples"],
            "frames": frames, "hash": first["timeline_sha256"], "rows": points,
            "focus": focus, "milestones": report["events"]}


def write_view(destination, directories):
    dst = destination.resolve()
    require(dst.suffix.lower() == ".html" and
            not any((p / ".git").exists() for p in dst.parents),
            "Save this private HTML outside source control")
    data = [dataset(p, dst.parent) for p in directories]
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    with dst.open("x", encoding="utf-8") as f:
        f.write(template.replace("/*REPLAYS*/[]", encoded))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replays", nargs="+", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path,
                        help="New HTML file in a common parent of all replay folders")
    args = parser.parse_args()
    write_view(args.output, args.replays)
