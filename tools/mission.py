# SPDX-License-Identifier: MIT
"""Replay one set of mouse orders in original x86 and translated C."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from stage_disc import EXPECTED, FILES, PROFILE, ROOT, checksum

CI = PROFILE["id"] == "chaos-island"
SCRIPT = ROOT / "tools" / "mission.txt"
STEPS = [line.split()[1] for line in SCRIPT.read_text(encoding="ascii").splitlines()
         if line.startswith("shot ")]
# On Chaos Island a raptor attack may change the health bar before selection.
# Use the white box there. In Squad Commander track the green strip below Archer.
START, GOAL = ((144, 208), (272, 240)) if CI else ((400, 272), (304, 208))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pixels(path):
    """Read the host's top-down BMP as exact RGB values, including palette changes."""
    buf = path.read_bytes()
    off, header, w, h, planes, depth, comp = struct.unpack_from("<IIiiHHI", buf, 10)
    require(buf[:2] == b"BM" and (header, w, h, planes) == (40, 640, -480, 1),
            f"Unexpected capture geometry in {path}")
    require((depth, comp, off) == ((8, 0, 1078) if CI else (16, 3, 66)) and
            len(buf) == off + 640*480*(depth//8), f"Invalid pixel layout in {path}")
    if CI:
        palette = [c & 0xffffff for c in struct.unpack_from("<256I", buf, 54)]
        return [palette[i] for i in buf[off:]]
    require(struct.unpack_from("<III", buf, 54) == (0xf800, 0x7e0, 31), "Expected 565")
    return [(p & 0xf800) << 8 | (p & 0x7e0) << 5 | (p & 31) << 3
            for p, in struct.iter_unpack("<H", buf[off:])]


def marker(frame, position):
    x, y = position
    if CI:
        # The sprite may cover the middle of a selection edge.
        edges = [frame[640*(y+j)+x+i] for j in (0, 31) for i in (*range(8), *range(24, 32))]
        return sum(c == 0xffffff for c in edges) >= 26
    strip = [frame[640*(y+j)+x+i] for j in range(5) for i in range(32)]
    return sum(((p >> 8) & 255) >= max(110, (p >> 16) + 52, (p & 255) + 84)
               for p in strip) >= 130


def check_order(image, step):
    found = [position for position in (START, GOAL) if marker(image, position)]
    expected = {"scene": [], "selected": [START], "moved": [GOAL]}[step]
    require(found == expected, f"{step}: markers {found}, expected {expected}")
    return found


def compare(retail, translated):
    result = {}
    for step in STEPS:
        a, b = [pixels(p / (step + ".bmp")) for p in (retail, translated)]
        diff = sum(x != y for x, y in zip(a, b))
        row = result[step] = {"changed_pixels": diff, "equal_percent": round(100*(1-diff/len(a)), 3)}
        require(len(set(a)) > 16 and len(set(b)) > 16, f"Empty frame at {step}")
        require(diff <= 0.10*len(a), f"Over 10% of pixels differ at {step}")
        if step in ("scene", "selected", "moved"):
            for mode, image in (("retail", a), ("play", b)):
                try:
                    row[mode + "_marker"] = check_order(image, step)
                except ValueError as e:
                    raise ValueError(f"{mode} {e}") from e
    return result


def replay(work, host, output, mode):
    output.mkdir()
    script = output / "mission.txt"
    shutil.copyfile(SCRIPT, script)
    with (output / "run.log").open("wb") as log:
        process = subprocess.run([host, "--" + mode, "--script", script], cwd=work, timeout=140,
                                 stdout=log, stderr=subprocess.STDOUT)
    lines = (output / "run.log").read_text(encoding="utf-8", errors="replace").splitlines()
    require(process.returncode == 0, f"{mode} exited {process.returncode}, see {output}")
    check_log(lines, mode, output)


def check_log(lines, mode, output, last="[test] end"):
    require(lines and lines[-1] == last and any(
        line.startswith("[bind]") and line.endswith(", 0 unresolved") for line in lines),
        f"Incomplete {mode} run, see {output}")
    tag = "original x86" if mode == "retail" else "translated C"
    require(f"[start] {PROFILE['id']} {tag}" in lines and
            ("[lift] entered WinMain" in lines) == (mode == "play"), f"Wrong execution path in {mode}")
    for line in lines[:-1]:
        require(line.startswith(("[bind]", "[start]", "[window]", "[sound]", "[draw]", "[video]",
                                 "[lift]", "[test]")) and "unsupported" not in line and "failed" not in line,
                f"Unexpected {mode} diagnostic: {line}")


def validated_inputs(directory):
    work = directory.resolve(strict=True)
    require(not work.is_relative_to(ROOT) and
            not any((p / ".git").exists() for p in (work, *work.parents)), "Use an external build")
    require(len(str(work)) <= 180, "Use a shorter work path")
    host = work / "build" / "baseline.exe"
    require(checksum(work / "input" / PROFILE["exe"]) == PROFILE["sha256"], "Retail hash mismatch")
    data = {name: checksum(work / "data" / name) for name in FILES[PROFILE["id"]]}
    require(all(data[name] == EXPECTED[name] for name in data), "Data mismatch, check stage_disc.py")
    return work, host, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work, host, data = validated_inputs(args.work)
    output = Path(tempfile.mkdtemp(prefix="mission-", dir=work))
    print("Private captures and logs in", output, flush=True)
    report = {"game": PROFILE["id"], "retail_sha256": PROFILE["sha256"], "data_sha256": data,
              "script_sha256": checksum(SCRIPT), "host_sha256": checksum(host)}
    for mode in ("retail", "play"):
        replay(work, host, output / mode, mode)
        require(report["host_sha256"] == checksum(host) and
                report["script_sha256"] == checksum(output / mode / "mission.txt"), "Inputs changed")
    report["comparison"] = compare(output / "retail", output / "play")
    for mode in ("retail", "play"):
        report[mode] = {p.name: checksum(p) for p in (output / mode).glob("*.bmp")}
    (output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for name, metrics in report["comparison"].items():
        print(f"{name:12} {metrics['equal_percent']:7.3f}% identical pixels")
    print(f"PASS {PROFILE['id']} selected {START} -> moved {GOAL} in original x86 and translated C")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.SubprocessError) as e:
        sys.exit("FAIL: " + str(e))
