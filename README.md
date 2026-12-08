# APEX EDA v3.0.0

APEX EDA is an engineering workstation for RTL design, simulation, synthesis, static timing analysis, and Docker-backed SKY130HD physical implementation using OpenROAD-flow-scripts.

## Release scope

- Project and source-file management with Monaco editor
- Verilator lint and Icarus Verilog simulation
- Yosys synthesis and post-synthesis netlist simulation
- OpenSTA timing analysis
- Docker-backed OpenROAD-flow-scripts physical implementation for SKY130HD
- Physical run progress, live log polling, metrics, and downloadable GDS/DEF/ODB plus key reports
- SQLite-backed project and run history

## Requirements

- Linux or Ubuntu under WSL2
- Python 3.10+
- Node.js 20+ and npm
- Docker Engine or Docker Desktop with WSL integration enabled
- `openroad/orfs:latest` image (the adapter pulls/runs this image through Docker)
- Native EDA tools for the RTL flows: Icarus Verilog, Verilator, Yosys, OpenSTA, GTKWave, KLayout, Magic, and Netgen as applicable

The physical-design adapter currently targets SKY130HD and Docker-backed Linux/WSL execution. Other PDKs and native Windows OpenROAD execution are not included in this release.

## Install and run from source

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APEX_DB="$HOME/.apex-eda/apex.db"
uvicorn apex.main:app --host 127.0.0.1 --port 8766
```

### Frontend (second terminal)

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 1420
```

Open http://127.0.0.1:1420.

`frontend/.env.local` configures `VITE_APEX_API=http://127.0.0.1:8766`. The application fallback uses the same port.

## Existing installation and database preservation

To retain an existing APEX installation, back up the backend/frontend source and SQLite database first. Start the backend with the existing database path, for example:

```bash
export APEX_DB="$HOME/.apex-eda/apex-v111-dev.db"
```

APEX uses SQLite WAL mode. Stop the backend before copying the database file manually, or use SQLite's backup API. Do not delete or recreate project folders or the database during an upgrade. This release does not require a schema migration.

## Physical design flow

1. Open an existing project containing RTL under `rtl/` and an SDC file.
2. Select the design top and RTL sources in the workspace.
3. Open **Physical Design** and set the SDC path relative to the project root.
4. Start **Run OpenROAD**.
5. Monitor the stage status and log. On completion, download the final GDS, DEF, ODB, finish report, routing report, global-route report, CTS report, synthesis statistics, and generated `config.mk`.

The adapter currently uses `CORE_UTILIZATION = 20` for small SKY130HD designs to avoid the narrow-core PDN strap failure observed in the counter reference project. This is a default, not a universal floorplan recommendation.

## Validation baseline

The counter reference project completed a local OpenROAD-flow-scripts run on 2026-12-08 (Run #54), producing:
- `6_final.gds`
- `6_final.def`
- `6_final.odb`

Its `6_finish.rpt` reported:
- Worst setup slack: +8.66 ns
- Worst hold slack: +0.48 ns
- Setup violations: 0
- Hold violations: 0
- Minimum clock period: 1.34 ns
- Estimated total power: approximately 60.0 µW

These are results for that specific counter design and its constraints, not general product guarantees. The `5_route_drc.rpt` in that run was empty (0 bytes). An empty router report is not proof of foundry signoff DRC. Independent foundry-rule DRC and LVS were not completed for this release. Do not describe the design as tapeout-ready or foundry-signoff clean.

## Tests

Backend tests:

```bash
cd backend
source .venv/bin/activate
PYTHONPATH=. pytest -q
```

Frontend production build:

```bash
cd frontend
npm ci
npm run build
```

## Known limitations

- Physical implementation supports SKY130HD through Docker/WSL only.
- The Docker image tag is `openroad/orfs:latest`; reproducible deployments should pin a validated image digest.
- Independent foundry signoff DRC/LVS and antenna signoff are not part of the release flow.
- Tauri Windows/Linux installer packaging has not been validated for this release. This package is a portable source distribution.
- The dashboard's physical metrics are parsed from ORFS reports and depend on report availability and format.
