# Comparing a build

The fast checks and the mission replay test separate aspects of the translated code. A passing
startup test says nothing about the accuracy of a whole mission. All paths
below are local. Run the commands in PowerShell with the project virtual
environment active. Set `$work` to the external directory given to Setup.cmd.

## Launcher checks

Run `python -I -B tools/test_launcher.py` for the installer checks with synthetic files. With your own copy you can use the same launcher from PowerShell.

```powershell
.\Play.cmd --home "D:\PCRecomp" --prepare "D:\Discs\SmallSoldiers.iso"
.\Play.cmd --home "D:\PCRecomp" --verify
.\Play.cmd --home "D:\PCRecomp" --play --first-mission
.\Play.cmd --home "D:\PCRecomp" --play --first-mission --retail
```

`--verify` hashes the disc archives in addition to verifying the lift, executable and local player. Ordinary launches check the archive sizes and both executables. To register a trusted existing build and run its tests, use `--adopt "$work"` instead of `--prepare`. A second instance cannot set up or play the same installation while it is running. Use a short ASCII path outside Git for builds.

## Run the suite again

```powershell
python tools/test_inputs.py
python tools/conformance.py "$work"
```

The first command tests the guards without a game. The second checks the
retail SHA-256, exact lift summary, dispatch order, probe results and two
fresh startup traces. It creates a unique `check-*` directory under
`$work`. The report is `result.json`. Keep these files local.

## What the host tests

1. **Dispatch**. Each generated table entry must be unique, sorted, non-null
   and reachable through PCRecomp's lookup. The PE entry and WinMain must exist.
2. **Differential execution**. For three functions, the Python reference
   runs the original x86 from the verified PE under Unicorn, with fresh
   synthetic data and a 100-instruction limit per case. The Windows host
   calls the translated C through the dispatch table. The check compares
   EAX, three selected object fields and the change in ESP on return.
   These focused tests do not compare all registers, all memory or timing.
3. **Startup**. The native32 host maps the private PE for data, resolves
   imports, then enters the translated C runtime startup. A function-entry
   callback stops at WinMain before its body runs. Each video import is a
   fail-fast trap. Any invocation fails the run. No Smacker DLL is needed
   for this check. No renderer, sound output or movie playback is tested.

The trace contains the thread ID and guest virtual address for each
function entry. The suite checks the first and last addresses, callback
coverage, total imports, clean diagnostics and recorded entry count. The
trace digest uses little-endian 32-bit addresses in order, omitting thread
IDs. Compare it between equivalent environments. Process environment and
command-line differences can change CRT execution counts. The report
records whether the two paths matched.

## Inspect a specific result

Run the host from the work directory. Choose new trace filenames each time.

```powershell
Push-Location $work
try {
    .\build\baseline.exe --probe --trace probe-local.trace
    .\build\baseline.exe --startup --trace startup-local.trace
} finally {
    Pop-Location
}
```

`--probe` prints rows in the order
`[probe, case, eax, field_08, field_48, marker, stack_delta]`.
The two mutators use 16 inputs each. The lookup visits a four-by-four
matrix of synthetic 12-byte records. The field offsets and routine addresses
come from `profile.json`. Names describe observed operations and do not
assert a particular game object class.

`--startup` prints a JSON record at the boundary. A return code alone
cannot prove that startup passed. Use the full suite to catch unresolved
indirect calls or a missing marker.

## Mission replay

After staging data as described in the [README](../README.md), run `python tools/mission.py "$work"`. The script hashes the retail EXE and archives, runs the original x86 followed by the translated C and records the build and script hashes. It uses separate processes because the games check for an existing instance. Close other instances first.

The test follows Play → Beginner → Gorgonites → Home Invasion → Townhouse of Trouble → dismiss tips. Each path must load a map with no marker at the two test points, select Archer and move the marker to its expected destination. The marker is the green strip below the character at (400, 272), then (304, 208). Positions are the top left of each region in game pixels. The test detects these visible outcomes without reading internal unit state.

The report compares all 640 × 480 pixels of corresponding frames and rejects a difference over 10% at any step. That threshold screens for obvious divergences. Real time, animation, enemies, the pointer and fog of war can vary. A close pixel match alone cannot pass a missed order. Compare the local images if a test fails. Fixed waits in `tools/mission.txt` assume a responsive machine.

The host supplies 16-bit RGB565 software DirectDraw, nonpersistent registry responses, clocked silent sound buffers and a one-frame movie stand-in. Some tip panels are blank. Both modes share these adapters, so this test cannot detect defects common to the adapters or establish original Windows driver fidelity. It covers one move, with no claims about saving, combat, full missions or real audio and video.

### Local input and capture hooks

The plan supports `wait ms`, `move x y`, `click x y`, `right x y`, `key vk` (decimal Windows virtual key), `shot name`, `handoff` and `end`. Coordinates are client pixels. Scripted messages target the game's own window. There is no global mouse or keyboard driver.

* `--mission FILE` opens a window, skips snapshots and returns control to the player at `handoff`.
* `--script FILE` uses a private desktop, ignores `handoff` and exits at `end`. Copy the plan to a fresh folder **outside Git** before invoking this mode directly. It writes each primary-surface BMP beside the plan and refuses to replace an existing screenshot. The Python runner handles these paths for you. A two-minute watchdog bounds scripted input.
* `--replay FILE [--seed N]` uses the same scripted events on the game thread with a virtual clock. It also refuses to overwrite a timeline. Use an empty output directory per run. `shot scene` starts the version-specific first-map probes. A different map or build can fail the layout checks.

## Deterministic comparison

Run the following with the matching game closed. Stage the data once as described in the README. The default is two original x86 runs and two translated C runs, each in its own process.

```powershell
python tools/test_replay.py
python tools/replay.py "$work"
python tools/replay.py "$work" --seed 1
python tools/replay.py "$work" --seed 17
```

The fixture tests require no game files. The runner combines `mission.txt` through the first move with `scenario.txt`. It verifies the EXE, archives, host, input plan and execution paths. To run a single pair during development add `--rounds 1`. Other seeds may change the outcome of a fixed series of clicks.

Archer (#44) starts on tile (12, 22). The route goes through (11, 21) and (10, 21) to (9, 20). A second order sends him to the doorway at (5, 17). This test deliberately observes incoming damage, lethal HP and removal from the unit list as the team count falls from three to two. The final hit can drive HP below zero. The interactive launcher hands control to the player before either order.

Observed per run in two matching pairs at each setting. Samples include earlier menu checkpoints. Distinct images count different BMP hashes among the samples.

| Seed | Samples | Records | Distinct images | Saved frames |
| --- | ---: | ---: | ---: | ---: |
| 0 | 5,051 | 1,017 | 427 | 11 |
| 1 | 5,051 | 958 | 338 | 11 |
| 17 | 5,051 | 1,015 | 390 | 11 |

### Clock and observations

* Only `--replay` substitutes time and timers. The first menu seed is the Unix timestamp of January 1, 2000 UTC plus `N` seconds (0–86400). The game's own startup initializes its random generator. The replay clock also drives the silent sound cursors.
* The clock advances at an empty, unfiltered, removing message poll. The Small Soldiers test uses 5 ms steps to drive its 25 ms UI and 55 ms game timers. Delays round up to a whole poll. Due timers are coalesced. This is a reproducible host schedule. Polls do not correspond one-for-one to simulation updates or monitor refreshes.
* Each named checkpoint records the seed state and SHA-256 of the primary-surface BMP, including the palette or RGB masks. From `scene` onward the host samples every such poll on the game thread. The timeline preserves all changes to observed state or surface bytes, plus every named checkpoint. Identical intermediate polls are omitted. The probe only reads this instance's guest objects.
* The first-map profile uses `WORLD_SLOT` and the preceding screen slot, checks three expected vtables and a 28 × 28 map, then walks a bounded object list. A shared virtual method identifies the units to record. Other object classes, such as projectiles, are outside the comparison. Native pointers never appear in the timeline.
* A unit record includes the runtime ID and type, tile, sub-tile offset, selected flag, current and maximum HP, movement goal and remaining waypoint list. `on_grid` means that the tile's occupant pointer equals the unit pointer. A building or a unit busy constructing one can be present in the list without occupying its reported tile. The mission object supplies additional counters. The raw status byte has no inferred victory meaning.

### Evidence and failure modes

Under the new `replay-*` directory, open `index.html` for a successful comparison. The two pictures come from the first pair. The slider also steps through changes between screenshots. The preceding capture stays labeled with its own timestamp. The viewer is local and needs its adjacent capture directories.

Each run has a plan, a log, named BMPs and `timeline.jsonl`. The runner requires byte-identical timelines, timer totals and named BMPs across every run. It reports the first differing record or frame. It independently checks the visible markers, unit selection, sub-tile movement, planned path, tile sequence and scenario events. In `result.json`, `matched_retail` reports equality and `passed` also requires gameplay checks. An incomplete comparison can leave the equality field unset or null. A failed check exits nonzero. Test captures and generated code belong outside Git.

The adapters are shared between the original and translated paths. These tests cannot rule out a bug common to both, establish original hardware timing, or verify an entire mission. Repeat `tools/mission.py` to exercise wall-clock behavior separately.

## Rebuild just the host

```powershell
$game = (Get-Content profile.json -Raw | ConvertFrom-Json).id
$pin = (Get-Content baseline.json -Raw | ConvertFrom-Json).pcrecomp
.\build.cmd "$work\pcrecomp-$pin" "$work\gen" "$work\build" $game
python tools/conformance.py "$work"
```

Changes to the executable profile, discovery or lift require a fresh work
directory. Review changes to `baseline.json` against the private
`lift.json` before accepting a new baseline.
