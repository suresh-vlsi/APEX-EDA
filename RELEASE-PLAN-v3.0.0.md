# APEX EDA v3.0.0 — Integrated Release Plan

## Workstreams and exit criteria

| Workstream | Deliverables | Exit criteria |
|---|---|---|
| W1 — Core consolidation | Stable API contracts, project configuration schema, preflight, tool registry | Preflight tests and existing API regression pass |
| W2 — RTL verification | Multi-test regression, test result dashboard, VCD handling | Counter/UART/FIFO positive and negative tests pass |
| W3 — Synthesis and STA | Library/SDC validation, mapped netlist, STA parser and reports | Multiple designs and timing scenarios validated |
| W4 — Physical design | PDK profile, OpenROAD/LibreLane adapter, stage artifacts | Real end-to-end run creates GDSII |
| W5 — Physical verification | KLayout DRC and Magic/Netgen LVS adapters | PDK rule-deck pass/fail tests produce reports |
| W6 — Desktop and packaging | Tauri build, portable bundle, installer, dependency checks | Windows 11 and Linux install tests pass |
| W7 — Data integrity | Backup/restore, migration, export/import | Existing DB/project/run history preserved |
| W8 — Release engineering | CI, test matrix, docs, checksums, release notes | All gates A–F evidenced |

## Recommended implementation order

1. Freeze v2.1.1 as the known-good source baseline; do not modify the user's installed v2.1.1 directory.
2. Implement and validate W1 before adding new flow stages.
3. Complete W2 and W3 regression before integrating physical design.
4. Integrate W4 against one explicitly supported PDK first (SKY130 HD is the initial candidate because the user's setup already has it).
5. Add W5 using that same PDK's real DRC/LVS decks.
6. Complete W6 and W7 on clean Windows and Linux test environments.
7. Freeze features, run all gates, publish RC, then tag v3.0.0.

## First engineering increment: dev.0

- Adds tool discovery for OpenROAD and LibreLane.
- Adds project preflight endpoint for selected flow stages.
- Adds product specification and release gate contract.
- Does not alter the SQLite schema or user database.
- Does not claim physical design or DRC/LVS are implemented merely because adapters exist.
