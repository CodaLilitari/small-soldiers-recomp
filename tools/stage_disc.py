# SPDX-License-Identifier: MIT
"""Stage only the retail data archives required by the comparison host."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
FILES = {
    "chaos-island": {"disk1.cfs": 307105825, "disk2.cfs": 10753428},
    "small-soldiers": {"CANIMS.cfs": 5818587, "CD.cfs": 536769995,
                       "HD.cfs": 10533822, "LEVELS.cfs": 95288945, "INDEX.MDI": 27907},
}


# Digest lock the resource set as well as the program revision.
EXPECTED = {
    "disk1.cfs": "f2ac046b4edf32a2b3af01b080219e27428b91f295ee13da299e02dd04dfca3a",
    "disk2.cfs": "01d072ab663499cef85cab8004f76e208cac5a21ea96ffe41adca09e8d18ce07",
    "CANIMS.cfs": "55b9dc94872033c09890bd3ae905673fa9d4185538d1cb3dd236ae31a3883cc9",
    "CD.cfs": "55912c1890803b788254ce0e5b318facce69b59e173d96ff6ad693f6d455d475",
    "HD.cfs": "b3148c02b136621f37e9768706673b0b6c270759ce452c6aa325c5793f878415",
    "LEVELS.cfs": "2984ffb32ea5453da502f4f8144abe53be7b33acb1645182ab0c33ca0893a6c8",
    "INDEX.MDI": "62806c59488f1b8b1dd8a0e97f136712c4881f17cd3e968c0f7135ec22a5bf91",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
        return h.hexdigest()


@contextmanager
def image_stream(source, work):
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive, tempfile.TemporaryFile(dir=work) as tmp:
            images = [f for f in archive.infolist() if f.filename.lower().endswith(".iso")]
            check(len(images) == 1 and images[0].file_size < 900 * 1024**2,
                  "Expected a ZIP containing exactly one CD image")
            with archive.open(images[0]) as f:
                shutil.copyfileobj(f, tmp, 1048576)
            tmp.seek(0)
            yield tmp
    else:
        check(source.suffix.lower() == ".iso", "Use your ISO, zipped ISO or extracted disc folder")
        with source.open("rb") as f:
            yield f


@contextmanager
def disc(source, work):
    # Both Windows discs have a standard ISO-9660 file tree.
    if source.is_dir():
        def read(name):
            p = source
            for part in name.split("/"):
                matches = [f for f in p.iterdir() if f.name.casefold() == part.casefold()]
                check(len(matches) == 1, f"Missing or ambiguous disc path: {name}")
                p = matches[0]
            check(p.resolve(strict=True).is_relative_to(source), f"Disc path outside folder: {name}")
            return p.open("rb")
        yield read
    else:
        with image_stream(source, work) as stream:
            import pycdlib
            iso = pycdlib.PyCdlib()
            iso.open_fp(stream)
            try:
                yield lambda name: iso.open_file_from_iso(iso_path="/" + name.upper() + ";1")
            finally:
                iso.close()


def stage(source, work):
    source, work = source.resolve(strict=True), work.resolve(strict=True)
    check(not work.is_relative_to(ROOT) and
          not any((p / ".git").exists() for p in (work, *work.parents)),
          "Use your external PCRecomp build directory")
    exe = work / "input" / PROFILE["exe"]
    check(exe.stat().st_size == PROFILE["size"] and checksum(exe) == PROFILE["sha256"],
          "Build executable does not match this profile")
    out = work / "data"
    check(not (out / ".git").exists() and not out.is_symlink() and out.resolve() == out and
          (not out.exists() or out.is_dir()), "Expected a plain local data directory")
    report = {}
    with disc(source, work) as read, tempfile.TemporaryDirectory(dir=work) as stage_dir:
        tmp = Path(stage_dir)
        with read("setup/" + PROFILE["exe"]) as f:
            check(hashlib.sha256(f.read(PROFILE["size"] + 1)).hexdigest() == PROFILE["sha256"],
                  "Disc does not match this build")
        for name, size in FILES[PROFILE["id"]].items():
            dest = out / name
            check(not dest.is_symlink() and dest.resolve() == dest, f"Unexpected file link: {name}")
            h = hashlib.sha256()
            with read("data/" + name) as f, (tmp / name).open("xb") as target:
                remaining = size
                while remaining:
                    block = f.read(min(1048576, remaining))
                    check(block, f"Incomplete disc file: {name}")
                    target.write(block)
                    h.update(block)
                    remaining -= len(block)
                check(not f.read(1), f"Unexpected file length: {name}")
            check(h.hexdigest() == EXPECTED[name], f"Unsupported data revision: {name}")
            if dest.exists():
                check(dest.is_file() and dest.stat().st_size == size and checksum(dest) == h.hexdigest(),
                      f"Existing {name} differs from the disc. No files replaced.")
            report[name] = {"size": size, "sha256": h.hexdigest()}
        out.mkdir(exist_ok=True)
        for name in report:
            if not (out / name).exists():
                (tmp / name).rename(out / name)
            check(checksum(out / name) == report[name]["sha256"], f"Verification failed: {name}")
    return {"game": PROFILE["id"], "exe_sha256": PROFILE["sha256"], "data": report}


if __name__ == "__main__":
    import pycdlib
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args.source, args.work), indent=2))
    except (ValueError, OSError, zipfile.BadZipFile, pycdlib.pycdlibexception.PyCdlibException) as e:
        parser.exit(1, f"Disc staging failed: {e}\n")
