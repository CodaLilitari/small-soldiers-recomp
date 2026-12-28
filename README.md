# Small Soldiers: Squad Commander

Static recompilation of the **1998 Windows real-time strategy game** from DreamWorks Interactive. This project uses [sp00nznet’s PCRecomp](https://github.com/sp00nznet/pcrecomp/tree/a21419f672449b719a658c2edcc6c2bac198eaab) to translate the original 32-bit x86 executable to C and build a Windows x86 comparison host with MSVC.

**Play with [ChaosBumps Engine](https://github.com/CodaLilitari/chaosbumps-engine/tree/combined/four-games).** Our four-game test branch runs *Squad Commander* from your 1998 Windows CD. Follow the [Small Soldiers build guide](https://github.com/CodaLilitari/chaosbumps-engine/blob/combined/four-games/doc/smallsoldiers.md) to build the host and import the game. The upstream 1.0.1 release predates this support. On Windows you can also prepare [HD movies](https://github.com/CodaLilitari/chaosbumps-engine/blob/combined/four-games/doc/restoring-movies.md) and restored [sound effects](https://github.com/CodaLilitari/chaosbumps-engine/blob/combined/four-games/doc/restoring-sound.md) locally.

**First mission playable in a window.** The translated build reaches Townhouse of Trouble (Gorgonites, Beginner). Our test selects Archer, orders a move and checks the destination against the original x86 running in the same host. Audio is silent and movies are skipped. Later missions and campaign completion remain untested.

![Archer confronting a Commando in a toy-filled bedroom](docs/first-mission.png)

*Townhouse of Trouble on Beginner, with Archer closing in on a Commando. Captured from the translated C build at 640 × 480.*

This target is *Squad Commander* for PC. The PlayStation action game and *Globotech Design Lab* are separate titles. The companion project is [Chaos Island: The Lost World – Jurassic Park](https://github.com/CodaLilitari/chaos-island-recomp).

## Bring your own copy

Use the original Windows CD, an ISO, a ZIP with one ISO, an extracted disc directory or the game executable. The lift requires only the game EXE. Playing also requires the matching disc data. No installation or legacy setup program is required.

| Supported image | Value |
| --- | --- |
| Disc path | `setup\ssoldier.exe` |
| Size | 482,304 bytes |
| SHA-256 | `d6f0a18cbeb3f73269a28882923e6df4c766c66e24f3e1c1c93e24faa60d0614` |
| PE entry → WinMain | `0x00449970` → `0x00420EA0` |

The checksum locks this baseline to one retail revision. Keep your game and all build output **outside Git**. No game code, data, original binaries, or generated C is included.

## One-time setup on Windows

![Small Soldiers setup window with disc selection, execution mode and first mission controls](docs/launcher.png)

1. Install **64-bit Python 3.13** and Visual Studio's **Desktop development with C++** tools, including the x86/x64 compiler, Windows SDK, CMake and Ninja. The launcher uses .NET Framework 4.8.
2. Double-click **Play.cmd**. Drop your CD folder, ISO or ZIP containing one ISO onto the window. Choose **Set up & play**. The first run checks the disc, translates the game, builds a local player and tests it. It may download pinned Python packages and the pinned PCRecomp toolkit. The game files stay on your computer.
3. Choose **Translated C** or **Original x86**. Both modes share the same host and input handling. Check **Start in the first mission** to let the game navigate the menus to Townhouse of Trouble on Beginner as the Gorgonites. Wait until the map opens before taking control. Use the window's close button to return to the launcher.

The next time you open **Play.cmd**, choose **Play**. The launcher remembers your mode and mission option. To reuse a player you built yourself, select **Use an existing build** and choose its work folder or `build\baseline.exe`. Verification runs that executable, so only choose a build you trust.

Settings and new builds live under `%LOCALAPPDATA%\PCRecomp\small-soldiers`. **Change installation** keeps the previous files. The new selection takes effect only after setup succeeds. To use a shorter work path or a different drive, open the launcher with `.\Play.cmd --home "D:\PCRecomp"` each time. **Details** shows the local path and log.

## Command-line build and test

Use Windows x64, Python 3.13 (64-bit), and Visual Studio with the x86/x64 C++ tools, Windows SDK, CMake and Ninja. Running `Setup.cmd` with arguments keeps the command-line workflow. The test build used MSVC 19.51. From the checkout in PowerShell, choose a fresh external work directory and substitute your own disc path.

```powershell
$venv = "$env:LOCALAPPDATA\small-soldiers-tools"
$work = "$env:LOCALAPPDATA\small-soldiers-run01"
python -m venv "$venv"
$env:Path = "$venv\Scripts;$env:Path"
python -m pip install -r requirements.txt
.\Setup.cmd "D:\Discs\SSoldiers.iso" --work "$work"
```

Setup verifies the EXE, fetches the [pinned toolkit ZIP](https://codeload.github.com/sp00nznet/pcrecomp/zip/a21419f672449b719a658c2edcc6c2bac198eaab), verifies its SHA-256, and runs the catalog, lift, build and tests. This command-line step fetches only the toolkit. To use the same archive offline, append `--toolkit-zip "D:\Tools\pcrecomp.zip"`. Add `--lift-only` to stop after generating C. A new lift requires a new work directory.

## Play and compare

Stage the game archives once from the same disc. The tool checks the executable and each data file against the supported revision. If you built from a standalone EXE, supply the matching disc here.

```powershell
python tools/stage_disc.py "D:\Discs\SSoldiers.iso" --work "$work"
python tools/mission.py "$work"
```

The second command runs both paths on private desktops. It writes snapshots, logs and a comparison report under a fresh `mission-*` directory in the work folder. Keep these files private. See [test details and limits](docs/testing.md#mission-replay).

For a repeatable comparison, run the following command with the same work folder.

```powershell
python tools/replay.py "$work"
```

This checks Archer's movement, damage and removal from the squad. It runs each execution path twice with a shared virtual clock and compares the full recorded timelines and all sampled image hashes. Open `index.html` in the new private `replay-*` folder to inspect frames and unit states. The [deterministic test guide](docs/testing.md#deterministic-comparison) covers other seeds, the observation limits and failure reports.

To take control on the first map, run this from the checkout. Leave the window alone while the script navigates the menus. Start playing once the console prints `live input enabled`.

```powershell
$plan = (Resolve-Path .\tools\mission.txt).Path
Push-Location "$work"
try { .\build\baseline.exe --play --mission "$plan" } finally { Pop-Location }
```

Use `--retail` in place of `--play` to execute the original x86 under the same adapters. Omit `--mission "$plan"` for manual navigation from startup. Close the game before changing modes. Use only a trusted local build and your matching copy of the game.

## Measured baseline

| Measurement | Result |
| --- | ---: |
| Catalog entries | 3,721 |
| Estimated coverage of the code address range | 94.11% |
| Translated function bodies | 2,589 |
| Dispatch aliases | 1,133 |
| Total dispatch entries | 3,722 |
| Lift errors / unsupported instructions reported | 0 / 0 |
| Imports resolved by Windows or host | 205 / 205 |
| Original x86 vs translated C | 48 / 48 cases |
| Clean startup traces to WinMain | 2 / 2 |
| Deterministic pairs across three test settings | 6 / 6 |

Coverage estimates the union of discovered address intervals. It does not measure gameplay completion. The lift discovered one more target than the catalog contained. Two startup callbacks at `0x00414F70` and `0x00423C30` were absent from the initial dispatch. The driver now seeds both and the tests require both to execute. The 16 video imports terminate the test if called. That trap applies only to the startup check. The play modes use a separate movie stand-in.

### Cross-game checks

| Routine observed | Address | Field tested |
| --- | --- | --- |
| Set the low bit from the argument | `0x004087C0` | Object + 0x08 |
| Set bit 2 and mark the object | `0x0040AD40` | Object + 0x48, marker + 0x70 |
| Read bit 1 of a cell flag | `0x0041A660` | Rows + 0x34, byte 4 in a 12-byte record |

Each build compares its own original machine code in Unicorn with its own translated C on identical synthetic inputs. The companion project tests the same operations at different addresses and field offsets. Shared behavior here does not establish equivalence of the two engines.

See [testing and trace format](docs/testing.md), [static metrics](baseline.json), [retail profile](profile.json) and [contribution guidelines](CONTRIBUTING.md).

## Credits and license

An independent preservation project using [PCRecomp](https://github.com/sp00nznet/pcrecomp) and the project conventions of [Overboard!](https://github.com/sp00nznet/overboard-recomp). Developed with OpenAI Codex. [MIT](LICENSE) covers this repository’s tooling. Original game materials and locally generated translations are outside that grant. See [NOTICE](NOTICE).
