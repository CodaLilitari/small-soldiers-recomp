# Contributing

Use your own copy of the supported revision. Keep the game, generated C,
catalogs, traces, binaries and local build trees outside the checkout. See
[PCRecomp's publishing guide](https://github.com/sp00nznet/pcrecomp/blob/main/docs/PUBLISHING.md).

A useful change identifies the test case, the observed difference and
the result after a fresh lift. Keep game-specific addresses in profile.json.
Explain how new entry points were verified. Apply corrections to the driver
or host so they survive a new translation. Include the comparison counts and
remaining limitations. Share only public-safe, aggregate evidence.

Run `python tools/test_inputs.py`, a clean build and the conformance checks
in [testing.md](docs/testing.md). Check the entire local history with
`python <toolkit>/tools/audit_repo.py .` before sharing a branch.
