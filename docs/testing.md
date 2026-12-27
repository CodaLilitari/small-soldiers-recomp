# Comparing a build

The fast checks and the mission replay test separate aspects of the translated code. A passing
startup test says nothing about the accuracy of a whole mission. All paths
below are local. Run the commands in PowerShell with the project virtual
environment active. Set `$work` to the external directory given to Setup.cmd.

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
