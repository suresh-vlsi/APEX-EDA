# APEX EDA v3.0.0-dev.3 — Docker OpenROAD integration

## Included
- `backend/apex/physical.py`: asynchronous Docker-backed OpenROAD-flow-scripts adapter for SKY130HD.
- `POST /projects/{pid}/physical-design`: starts a physical run and immediately returns its APEX run ID.
- `GET /runs/{rid}/physical-status`: polls status, stage, recent log output, metrics and artifacts.
- Existing `/runs/{rid}/artifacts/{name}`, `/runs/{rid}/details`, `/runs/{rid}/log` remain the artifact and run-history interfaces.
- React `PhysicalDesign` panel with polling, stage indicators, log tail, metrics and GDS/DEF/ODB download links.
- Existing SQLite `projects` and `runs` tables are reused; no migration or database replacement is performed. Physical runs are recorded as `stage='pnr'`, initially `status='running'`.

## Requirements
- Docker CLI available to the FastAPI process.
- Docker daemon running and `openroad/orfs:latest` image already pulled.
- Linux/WSL backend environment. Windows-native backend execution is not validated by this adapter.
- Project RTL under `rtl/` and SDC file under project root (default `constraints/counter.sdc`).

## API example
```bash
curl -X POST http://127.0.0.1:8766/projects/PROJECT_ID/physical-design \
  -H 'Content-Type: application/json' \
  -d '{"top":"counter","rtl_sources":["rtl/counter.v"],"sdc":"constraints/counter.sdc","image":"openroad/orfs:latest"}'

curl http://127.0.0.1:8766/runs/RUN_ID/physical-status
```

## Safety and scope
- The project root is mounted read-only into the container; only the unique run directory is separately mounted writable.
- OpenROAD outputs are isolated under `project/runs/<run-id>/orfs-work/`.
- Final GDS/DEF/ODB are copied into the run directory and registered in its manifest.
- Existing project files, historical run directories and database records are not deleted or rewritten.
- Router DRC output is not a substitute for independent foundry DRC/LVS signoff.

## Local validation
Backend tests: `PYTHONPATH=. pytest -q` — 43 passed in the authoring environment.
Frontend production build was not validated in the authoring environment because npm dependencies could not be installed there. Run `npm ci` and `npm run build` locally before using the panel.

## Apply carefully
Back up the existing `backend` and `frontend/src` directories before overlaying this package. Keep `~/.apex-eda/apex-v111-dev.db` untouched. Do not run database reset or project cleanup commands.


## dev3.1 reliability patch
- Manifest updates use a temporary file and atomic replacement, preventing concurrent dashboard polling from reading truncated JSON.
- Stage progression is monotonic despite out-of-order messages from parallel ORFS processes.
- Terminal stage statuses are computed consistently from the final stage.
- Added regression tests for atomic manifest writes and monotonic stage progression.
