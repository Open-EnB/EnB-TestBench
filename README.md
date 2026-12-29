# EnB-TestBench

The behavioural test harness for Earth & Beyond clients: end-to-end scenarios, a client runner, logging proxies for
Direct3D 8 and the Miles sound system, and the baseline store's capture and comparison. It tests the reconstruction
[Open-EnB/EnB](https://github.com/Open-EnB/EnB) and the cross-platform port
[Open-EnB/EnB-Next](https://github.com/Open-EnB/EnB-Next), and is the only home of these tools: they moved out of
`Open-EnB/EnB`'s `tools/harness` (history kept: this repository was extracted from EnB at `a4d2fcd60`).

## Layout

- `tools/harness/`: the scenario runner (`e2e.py`, `e2e/*.scn`), the client runner (`clientrun.py`), the baseline
  store (`baseline.py`, `battery.py`), the per-machine config (`machine.py`, `machine.example.json`), the D3D8 shot and
  draw-log proxy (`d3d8shot.c`, `d3d8shot_ui.c`, built by `run_reference.py build`), the audio log proxy (`mss32log.c`,
  `audiolog.py`) and the checks over their logs (`audio3d.py`, `ssim.py`, `camtrack.py`, `texlife.py`, `pldcheck.py`,
  `uilookup.py`, `gadgetkeys.py`, `drawdump.py`, `dumpcmp.py`). `tools/harness/README.md` documents each.
- `tools/test_*.py`, `tools/harness/test_*.py`: offline unit tests (standard library only; no client, server or game
  data).
- `tools/testserver/`: the test server (C++20 on EnB-Next, a submodule: `git submodule update --init`), started with
  a client by `run.py` or `e2e.py --testserver SCENARIO`; the client is pointed at it by `tools/harness/detnet.c`
  in the d3d8shot proxy. `docs/test-server.md` documents both.
- `docs/test-plan.md`: the test plan (principles, the deterministic method, oracles and tools, cases, the gates);
  `docs/test-status.md` its current status; `docs/runner.md` how an agent runs a gate and reports it; `docs/client-contract.md` the harness-client contract. Bugs are
  GitHub issues (`docs/issue-migration.md`).

- `AGENTS.md`: the policy for coding agents of any provider (`CLAUDE.md` imports it); the procedures are in
  `.agents/skills`, copied to `.claude/skills` by `python tools/agents.py sync` and checked in CI.

## What it needs

Each machine supplies its own game install and data; nothing from the game is ever committed here. Python 3.10+ on
Windows runs the clients. `python tools/harness/machine.py` prints every path the harness reads and where it came from:

- `enb_root`: a checkout of `Open-EnB/EnB`, by default `EnB` beside this checkout. The harness takes the client builds
  (`build/programs/client`, `client-exact`), `docs/data` (symbols, the packet table) and `tools/vc6` (which builds the
  two proxies with VC6) from it. `--exe PATH` runs any other client build.
- `baselines`: the baseline store (`Open-EnB/baselines-det`, private: it holds the observations of runs).
- the retail install, the client data folders, the proxy (`antprox-rs`) and the local Net-7 server for live runs.

Set any of them in `~/.enb/machine.json` (copy `tools/harness/machine.example.json`; `ENB_MACHINE` names another file)
or in its environment variable (`ENB_ROOT`, `ENB_BASELINES`, `ENB_NET7_BIN`, ... listed in `machine.py`).

## Offline verification

```powershell
python -m unittest discover -s tools -p "test_*.py"
python -m unittest discover -s tools/harness -p "test_*.py"
```

## Defender and file churn

Microsoft Defender scans a file when it is opened or created, and again when a written one is closed. Run outputs are
written and read all the time, so a harness that reopens or remakes files pays for it on every core. Keep it that way
round without folder exclusions:

- **No file per frame or per poll.** What changes at frame rate goes through shared memory: the camera
  (`D3D8SHOT_CAMERAMAP`, `tools/harness/camchan.py`; `camera.txt` is written once, at the session's end) and the frame
  count and hold (`D3D8SHOT_FRAMEMAP`).
- **One handle per log.** A writer opens its log once and flushes; a reader tails it through one handle
  (`tools/harness/tail.py`), never open / read / close in a poll loop. A file opened and closed again after every
  write is scanned every time.
- `.tmp` files are the dearest to scan.

Measured (2026-12-17, 16 logical processors, run folders where Defender scans them; the default set, 6 clients at
once): `MsMpEng` fell from 237% of one core (15% of the machine) to 19% (1%), and the harness's Python `open()` calls
from 1,661,506 to 38,936 over that batch and the two pilot scenarios; the run time was the same. Not in those figures
(changed after): the client opened `input.queue` at every frame (now one handle, d3d8shot.c `Schedule_Read`) and wrote
`detclock.json.tmp` every 300 frames (now rewritten in place, detclock.c).

## Exact baseline comparison (deterministic layer)

For runs captured under the deterministic layer (`docs/test-plan.md` section 2), `baseline.py` compares shots pixel-by-pixel (between two different clients, or when a build can't be named, outside `e2e/shot_mask.txt`'s regions), draw logs field-by-field (the texture-stage matrices of the stages that transform their texture coordinates included; no matrix slack or multiset fallback), audio event logs item-by-item (streams, 3D and 2D in order), and packets both ways (`events.log`, or `packets.json` when absent; a test server run's messages with their payloads, from its `testserver.log`, the server's loopback address masked):

```powershell
python tools/harness/baseline.py verify --exact --run RUN [--set SET] [--client C] [--env E] [--store DIR]
python tools/harness/baseline.py compare-runs A B
```

Every scenario is reported as `SAME` or `DIFF` with the first differing pixel count/box, draw/field, audio item, and packet message.

Draw-log floats (matrices, fog start and end) are compared as their IEEE-754 bits (`d3d8shot-drawlog 2`, client contract O-DRW-3); a run whose logs are format 1 is compared by the 7-digit decimals (`tools/harness/README.md`, "Format 2").

- Shots are e2e's shot steps (frame-scheduled ones too) and every `shot_frame_NNNNN` that `D3D8SHOT_FRAMES` wrote (the session's: listed with its first scenario; `capture` stores them as `frame_shots` / `frame_drawlogs`). A frame only one run has is a `DIFF`.
- Under the virtual clock the audio log's ticks are virtual, so e2e's result says `"clock": "virtual"` and bounds the scenario in scheduled frames (`frame_start`, `frame_input`, `frame_end`; the client is let reach `frame_end` before the scenario ends). The audio is cut by the events' frame.
- Nothing is passed over in silence: shots, draw logs or audio events on a run's disk that the comparison did not read make the scenario `DIFF NOTHING COMPARED: ...` (`NOT COMPARED:` when only some). A `SAME` line gives the count of every kind compared.

## The baseline store (`baseline.py capture`)

`capture` runs the retail client under `--det` (refusing a stale build or an uncommitted harness), runs again a run that
failed or let real time in (barrier or worker timeouts, a lost device, late steps; each is listed in the manifest's
`reruns`), and stores a unit's runs in the store (`machine.py` `baselines`) only when every pair is exact. `--exe PATH`
captures another build the same way, in ours-mode, as `runs/<kind>-<sha8>/<env>/<unit>/<run>/` (`next-transitional`,
`next-transitional-x64`, `next-portable`, `client-exact`): the manifest names the exe's file, SHA-256, `.map` SHA-256 and the `REVISION.txt`
beside it. The runs are compared with each other, so no declared deviation applies.

```powershell
python tools/harness/baseline.py capture --set default --runs 2 --parallel 3
python tools/harness/baseline.py capture --set default --runs 3 --parallel 3 --exe PATH\enb_transitional_client.exe
python tools/harness/baseline.py verify --exact --run RUN --client next-transitional-XXXXXXXX
```

`verify` without `--client` compares with the retail baselines only; a stored build is compared with when named.

## Deterministic battery (`detrun.py`)

`tools/harness/detrun.py` runs one or more scenarios N times on retail and M times on ours under the full deterministic layer (`e2e.py --det --audio`: `D3D8SHOT_CLOCK=virtual`, `D3D8SHOT_DRAWLOG=1`, and the exe's own barrier / no-advance / rebase switches, derived by `detswitches.py` and cached by exe hash; one already set in the environment wins), one client at a time through the client lock, and prints a `SAME` / `DIFF` comparison table (retail pairs and each ours run against `retail-1`) using `baseline.py compare-runs`:

```powershell
python tools/harness/detrun.py _det_idle --retail 2 --ours 1
python tools/harness/detrun.py ts_charselect --retail 2 --ours 1 --testserver charselect_two [--out DIR] [-- E2E_ARGS...]
```

A single deterministic run is `python tools/harness/e2e.py run SCN --det` (same switches, without `--audio`).

Extra `e2e.py` flags (such as frame-scheduled input or gate switches) pass through via `--e2e-arg ARG` or after `--`.

## Licence

GPL-3.0-only (`LICENSE`), as `Open-EnB/EnB`, with its commit attribution.
