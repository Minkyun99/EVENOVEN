# Quick Run (Windows PowerShell)

Use `run.ps1` / `run-all.ps1` to avoid long docker commands.
Run all commands from the project root directory (the folder that contains `run.ps1`).

## 1) Build image
```powershell
.\run.ps1 build
```

## 2) Update seed
```powershell
.\run.ps1 seed-update
```

## 3) Run all (recommended)
Most users only need this command:

```powershell
.\run-all.ps1 -Part 5 -MaxItems 100 -Upload
```

---

## Optional: run-all variants

Local only (no GCS upload):
```powershell
.\run-all.ps1 -Part 5 -MaxItems 100
```

Include seed update first:
```powershell
.\run-all.ps1 -SeedUpdate -Part 5 -MaxItems 100 -Upload
```

Include community sources too (`dcinside`, `clien`, `ruliweb`):
```powershell
.\run-all.ps1 -Part 5 -MaxItems 100 -Upload -IncludeCommunity
```

Force old sequential order:
```powershell
.\run-all.ps1 -Part 5 -MaxItems 100 -Sequential
```

Dry run (print docker command only):
```powershell
.\run-all.ps1 -Upload -DryRun
```

Run-all checkpoint controls:
```powershell
# ignore existing run-all checkpoint and start from first task
.\run-all.ps1 -Part 5 -MaxItems 100 -NoResume

# delete run-all checkpoint file before start
.\run-all.ps1 -Part 5 -MaxItems 100 -ResetRunCheckpoint
```

Run-all behavior:
- `run-all.ps1` executes one Docker container (`JOB=run_all`) for the whole cycle.
- Default is round-robin interleaving across sources/modes (non-sequential).
- When `naver_place` is blocked, crawler records cooldown in state and returns immediately (no long in-process sleep), so run-all keeps moving to other sources.
- Default run excludes `dcinside`, `clien`, `ruliweb` for speed/precision.
- Add `-IncludeCommunity` if you need those sources.

Resume behavior:
- `MAX_ITEMS=200` means per source/mode run, up to 200 seeds are processed.
- Each source/mode keeps its own cursor in `data/state/{source}_part{PART}.json` (`mode_cursors`).
- Run-all also keeps a global checkpoint at `data/state/run_all_part{PART}.json` and resumes from interrupted task index by default.
- Global checkpoint is removed automatically when the full cycle completes.

Default GCS upload settings in script:
- Project: `evenoven`
- Bucket: `evenoven-storage`
- Prefix: `raw_data`
- Key file: `keys/evenoven-sa.json`

Override example:
```powershell
.\run-all.ps1 -Upload -Bucket my-bucket -GcsPrefix raw_data_20260305
```

---

## Advanced (single source)

Single source crawl:
```powershell
.\run.ps1 crawl -Source naver_place -Part 5 -Mode review -MaxItems 200
```

Single source crawl + GCS upload:
```powershell
.\run.ps1 crawl -Source naver_place -Part 5 -Mode review -Upload
```

Single-source override example:
```powershell
.\run.ps1 crawl -Upload -Bucket my-bucket -GcsPrefix raw_data -KeyFile other-sa.json
```

Naver anti-block tuning example:
```powershell
.\run.ps1 crawl -Source naver_place -Part 5 -Mode review -MaxItems 200 `
  -SleepBaseMs 2200 `
  -NaverBlockCooldownSec 180 `
  -NaverBlockCooldownStepSec 120 `
  -NaverBlockRetryLimit 3 `
  -NaverSeedRetryLimit 1
```

Single-source dry run:
```powershell
.\run.ps1 crawl -Upload -DryRun
```

Optional: if you explicitly want old behavior (sleep inside naver run), set env `NAVER_BLOCK_SLEEP_IN_PROCESS=1`.
