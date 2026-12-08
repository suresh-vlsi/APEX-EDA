# Changelog

## 3.0.0-dev.1 — Interactive dashboard increment
- Added a live engineering dashboard as the default landing view.
- Added project search and selection, toolchain health, run analytics, stage/status filters, and project preflight.
- Added Dashboard / Design Workspace navigation; retained Monaco editor, project explorer, run manager, artifacts and waveform workflow.
- Dashboard reads live project, tool and run data from the existing backend APIs; no mock KPI data is introduced.
- Backend test suite: 34 passed in the isolated development test environment.
- Frontend production build not verified because npm registry access was unavailable in the build environment.

## 3.0.0-dev.1 — 2026-12-08

### Added
- Product specification defining the complete digital RTL-to-GDSII objective and measurable release gates.
- Integrated release plan and staged workstreams.
- Tool discovery for LibreLane and OpenROAD.
- Project preflight API to check RTL/testbench inputs, required executables and stage configuration before execution.
- Clear preflight disclaimer: availability checks do not establish compatibility or successful execution.

### Preserved
- Existing project database schema and default DB path.
- Existing project/run directory model, manifests, source hashing and artifact handling.
- Existing v2.1.1 STA reliability changes.

### Not yet complete
- Full OpenROAD/LibreLane physical implementation validation.
- PDK-backed DRC/LVS validation.
- Frontend production build and Tauri packaging verification.
- Windows 11/Linux installer and upgrade tests.

This is a development integration baseline, not the final v3.0.0 production release.
