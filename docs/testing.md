# Comparing a build

This checkpoint has two separate tests of the translated code. A passing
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
