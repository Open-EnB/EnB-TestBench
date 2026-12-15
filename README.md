# EnB-TestBench

Shared behavioural verification, end-to-end scenario, baseline comparison, and capture replay test harness for [Open-EnB/EnB](https://github.com/Open-EnB/EnB) and [Open-EnB/EnB-Next](https://github.com/Open-EnB/EnB-Next).

Extracted with full git history from `Open-EnB/EnB` `master` at commit `a4d2fcd60c272c283790358edc34ccff3d351efb` (PR #641).

## Layout

- `tools/harness/`: scenario runner (`e2e.py`, `e2e/*.scn`), baseline store verification (`baseline.py`, `battery.py`), machine config resolution (`machine.py`, `machine.example.json`), D3D8 screenshot/draw-log proxy (`d3d8shot.c`, `d3d8shot_ui.c`), audio log proxy (`mss32log.c`, `audiolog.py`), UDP/AuxData replay tools (`udpreplay.py`, `auxreplay.py`, `convert.py`), UI/camera/SSIM/payload checks, and `tools/harness/README.md`.
- `tools/re/roots.py`: shared local path overrides (`ENB_DEV_ROOT`, `ENB_EA_ROOT`, `ENB_SDK_ROOT`, `ENB_EA_REFERENCE`, `ENB_LIVE_ERA_DATA`, `ENB_RETAIL_INSTALL`).
- `tools/test_*.py` and `tools/harness/test_*.py`: offline unit tests (standard library only; no client, server, Docker, or game assets required).
- `docs/test-plan.md` and `docs/vidtest.md`: behavioural verification plan and video-test harness documentation.

## Offline Verification

Run all 193 standalone unit tests without a game client or server:

```powershell
python -m unittest discover -s tools -p "test_*.py"
python -m unittest discover -s tools/harness -p "test_*.py"
```

## Machine Configuration

Copy `tools/harness/machine.example.json` to a local (untracked) `tools/harness/machine.json`, or set `ENB_MACHINE` / `ENB_BASELINE_DIR` / `ENB_NET7_BIN` in the environment. Never commit `machine.json`, captures, recordings, game assets, or compiled binaries.

## Licence

Retains the upstream `LICENSE` (GPL-3.0-only) and commit attribution from `Open-EnB/EnB`.
