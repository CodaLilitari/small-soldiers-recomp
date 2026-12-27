# SPDX-License-Identifier: MIT
"""Build the Windows front end and keep one verified local installation per game."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
GAME = PROFILE["id"]
PLAYER = Path("build/baseline.exe")
EXE = Path("input") / PROFILE["exe"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
import stage_disc  # noqa: E402  (read the same checksums as the command-line importer)


def require(value, why):
    if not value:
        raise ValueError(why)


def status(message):
    print("LAUNCHER " + message, flush=True)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    require(path.stat().st_size < 262144, f"Unexpected file size for {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def external(path):
    raw = Path(os.path.abspath(path.expanduser()))
    p = raw.resolve()
    require(p == raw, "Choose a local folder without links or junctions.")
    require(not p.is_relative_to(ROOT) and
            not any((parent / ".git").exists() for parent in (p, *p.parents)),
            "Keep your work folder outside Git checkouts and the source folder.")
    return p


def player_path(path):
    """The x86 player uses GetCurrentDirectoryA and a fixed path buffer."""
    require(len(str(path)) <= 180,
            "The game folder is too long. Choose a shorter path with --home.")
    require(str(path).isascii() and not any(c in str(path) for c in '%!"^'),
            "Use a plain ASCII work path with --home for the 32-bit tools.")


def local_file(work, rel):
    p = work / rel
    require(p.is_file() and p.resolve() == p and not p.is_symlink(),
            f"Missing or linked file {rel}. Select a complete build or redo setup.")
    return p


def save_state(home, record):
    """Only replace the settings after all checks have succeeded."""
    dest = home / "install.json"
    require(not dest.is_symlink(), "Cannot replace a linked settings file.")
    with tempfile.NamedTemporaryFile(dir=home, mode="w", encoding="utf-8",
                                     delete=False, suffix=".tmp") as f:
        tmp = Path(f.name)
        json.dump(record, f, indent=2)
        f.write("\n")
    try:
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def session(home):
    """Prevent simultaneous setup or gameplay from sharing logs and save data."""
    import msvcrt
    lock = home / "session.lock"
    require(not lock.is_symlink(), "Unexpected session link.")
    with lock.open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("Close the other setup or game window first.") from error
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def inspect_build(work, saved=None, full=True):
    """Verify a trusted build. A digest records identity, not who built the player."""
    work = external(work)
    player_path(work)
    baseline = read_json(ROOT / "baseline.json")
    require(baseline["game"] == GAME and
            read_json(local_file(work, "lift.json")) == baseline,
            "This build belongs to another game or toolkit revision.")
    if saved is not None:
        require(isinstance(saved, dict) and saved.get("version") == 1 and saved.get("game") == GAME,
                "The saved profile does not match. Choose your build again.")
    exe = local_file(work, EXE)
    require(exe.stat().st_size == PROFILE["size"] and checksum(exe) == PROFILE["sha256"],
            "The original executable does not match this disc revision.")
    player = local_file(work, PLAYER)
    require(0 < player.stat().st_size <= 256 * 1024**2, "Unexpected size for baseline.exe")
    binary = checksum(player)
    if saved is not None:
        require(binary == saved.get("player_sha256"),
                "The player changed. Select your trusted build again to verify it.")
    for name, size in stage_disc.FILES[GAME].items():
        resource = local_file(work, Path("data") / name)
        require(resource.stat().st_size == size, f"Wrong size for {name}. Check the disc.")
        if full:
            require(checksum(resource) == stage_disc.EXPECTED[name],
                    f"Unsupported or damaged file {name}. Check the disc.")
    return dict(version=1, game=GAME, work=str(work), player_sha256=binary)


def installed(home, full=False):
    data = read_json(local_file(home, "install.json"))
    require(isinstance(data, dict) and isinstance(data.get("work"), str),
            "The saved installation is unreadable.")
    work = Path(data["work"])
    require(work.is_absolute(), "Expected an absolute work path.")
    inspect_build(work, data, full)
    return data


def invoke(command, home, timeout):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
               PYTHONUNBUFFERED="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    subprocess.run(command, check=True, creationflags=NO_WINDOW, env=env,
                   cwd=home, timeout=timeout, stdin=subprocess.DEVNULL)


def dependencies(home):
    req = ROOT / "requirements.txt"
    pins = [line.split("==") for line in req.read_text(encoding="ascii").splitlines()
            if line and not line.startswith("#")]
    try:
        if all(metadata.version(name) == version for name, version in pins):
            return Path(sys.executable)
    except metadata.PackageNotFoundError:
        pass
    env = external(home / ("tools-" + checksum(req)[:12]))
    py = env / "Scripts/python.exe"
    if not py.is_file():
        status("Creating a private Python environment")
        invoke([sys.executable, "-I", "-m", "venv", env], home, 150)
    require(py.resolve() == py, "Unexpected Python environment link.")
    status("Checking the pinned Python packages")
    invoke([py, "-I", "-m", "pip", "install", "--no-input", "--no-cache-dir",
            "--only-binary=:all:", "-r", req], home, 360)
    return py


def prepare(args, home):
    source = args.prepare.expanduser().resolve(strict=True)
    require(source.is_dir() or source.suffix.lower() in (".iso", ".zip"),
            "Use an ISO, a ZIP with one ISO or the complete disc folder.")
    player_path(home / "install-00000000" / "game")
    status("Checking the build tools")
    py = dependencies(home)
    workspace = Path(tempfile.mkdtemp(prefix="install-", dir=home))
    work = workspace / "game"
    player_path(work)
    toolkit = ["--toolkit-zip", args.toolkit_zip.resolve(strict=True)] if args.toolkit_zip else []
    # run_lift.py requires a new path. A failed replacement leaves the last good build selected.
    status("Verifying the disc and translating the game")
    invoke([py, "-B", "-u", ROOT / "run_lift.py", source, "--work", work, *toolkit],
           workspace, 1650)
    status("Copying and checking the game files")
    invoke([py, "-B", "-u", ROOT / "tools/stage_disc.py", source, "--work", work],
           workspace, 900)
    return work


def configure(args, home):
    if args.prepare is not None:
        work = prepare(args, home)
    elif args.adopt is not None:
        work = args.adopt
        if work.is_file() and work.name.lower() == PLAYER.name:
            work = work.parent.parent
    else:
        return installed(home, full=args.verify)
    status("Checking the local player and disc checksums")
    state = inspect_build(work)
    if args.adopt is not None:
        # Adoption is explicit. Never run an arbitrary dropped program before the user acts.
        status("Testing the selected build against the original")
        py = dependencies(home)
        invoke([py, "-B", ROOT / "tools/conformance.py", state["work"]], home, 150)
        inspect_build(work, state, full=False)
    save_state(home, state)
    status("Setup complete")
    return state


def play(state, args, home):
    work = Path(state["work"])
    command = [work / PLAYER, "--retail" if args.retail else "--play"]
    if args.first_mission:
        command += ["--mission", ROOT / "tools/mission.txt"]
    process = subprocess.Popen(command, cwd=work, creationflags=NO_WINDOW,
                               stdin=subprocess.DEVNULL)
    state.update(retail=args.retail, first_mission=args.first_mission)
    try:
        save_state(home, state)
        status("Playing")
    finally:
        result = process.wait()
    require(result == 0, f"The player exited with code {result}. See Details.")
    status("Game closed")


def build_ui(home):
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    require(csc.is_file(), "Install .NET Framework 4.8, then open Play.cmd again.")
    files = [ROOT / "launcher" / name for name in ("Launch.cs", "Illustration.cs", "app.manifest")]
    digest = hashlib.sha256(GAME.encode("ascii"))
    for path in files:
        digest.update(path.read_bytes())
    ui = home / ("Launcher-" + digest.hexdigest()[:16] + ".exe")
    require(ui.resolve() == ui and not ui.is_symlink(), "Unexpected launcher file link.")
    if not ui.is_file():
        with tempfile.TemporaryDirectory(dir=home) as d:
            out = Path(d) / ui.name
            invoke([csc, "/nologo", "/optimize+", "/platform:x64", "/target:winexe",
                    "/codepage:65001", "/win32manifest:" + str(files[2]),
                    "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/out:" + str(out),
                    *files[:2]], home, 60)
            try:
                out.rename(ui)
            except FileExistsError:
                require(ui.is_file(), "Another launcher is still being built.")
    return ui


def gui(args, home):
    cmd = [build_ui(home), sys.executable, Path(__file__).resolve(), home]
    if args.toolkit_zip:
        cmd.extend(["--toolkit-zip", args.toolkit_zip.resolve(strict=True)])
    if args.preview:
        target = external(args.preview)
        require(target.suffix.lower() == ".png" and not target.exists(),
                "Choose a new PNG path outside Git.")
        cmd.extend(["--preview", target])
    if args.setup:
        cmd.append("--setup")
    if (home / "install.json").exists():
        try:
            saved = installed(home)
            cmd.append("--installed")
            if saved.get("retail"):
                cmd.append("--retail")
            if saved.get("first_mission"):
                cmd.append("--first-mission")
        except (ValueError, KeyError, OSError, TypeError) as error:
            print("Saved build:", error)
            cmd.append("--repair")
    return subprocess.call(cmd, cwd=home)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, help="external parent for settings and builds")
    parser.add_argument("--toolkit-zip", type=Path, help="offline PCRecomp archive")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--setup", action="store_true", help="show the setup screen")
    mode.add_argument("--preview", type=Path, help="draw just this window to a new PNG")
    mode.add_argument("--adopt", type=Path, help="use your own trusted local work folder")
    mode.add_argument("--prepare", type=Path, help="set up from your disc without a window")
    mode.add_argument("--verify", action="store_true", help="verify installed files in full")
    parser.add_argument("--play", action="store_true", help="run after any setup, without a window")
    parser.add_argument("--first-mission", action="store_true", help="automate the opening menus")
    parser.add_argument("--retail", action="store_true", help="run original x86 instead of C")
    args = parser.parse_args()
    require(os.name == "nt" and sys.version_info[:2] == (3, 13) and sys.maxsize > 2**32,
            "Please install 64-bit Python 3.13 for Windows.")
    require(not (args.play and (args.preview or args.setup or args.verify)),
            "Choose windowed setup, verification, or play.")
    parent = args.home or Path(os.environ["LOCALAPPDATA"]) / "PCRecomp"
    home = external(parent / GAME)
    home.mkdir(parents=True, exist_ok=True)
    if not (args.play or args.verify or args.prepare or args.adopt):
        return gui(args, home)
    with session(home):
        state = configure(args, home)
        if args.verify:
            status("All installed files match")
        if args.play:
            play(state, args, home)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            exc = f"{Path(exc.cmd[0]).name} exited with code {exc.returncode}. See Details."
        print("LAUNCHER ERROR", str(exc), flush=True)
        sys.exit(1)
