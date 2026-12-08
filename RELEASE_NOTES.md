# APEX EDA v3.0.0 Release Notes

## Included
- Consolidated RTL-to-netlist and SKY130HD RTL-to-GDSII workflows.
- Docker-backed OpenROAD-flow-scripts adapter with persistent run records.
- Atomic manifest updates and monotonic physical-stage progression.
- SKY130HD small-design core utilization default set to 20%.
- Physical design downloads for GDS, DEF, ODB, final timing/power report, route DRC report, global-route report, CTS report, synthesis statistics, and generated config.
- More precise ORFS stage parsing, including floorplan/PDN errors.
- Release metadata aligned to v3.0.0 and API fallback aligned to port 8766.

## Validation evidence
- User's WSL backend regression suite: 45 passed before this release consolidation.
- User's frontend TypeScript/Vite production build: passed for dev3.2 before this release consolidation.
- User's local OpenROAD counter Run #54 completed and generated final GDS/DEF/ODB.
- Release consolidation adds tests for artifact collection and stage parsing; run the final test commands in README before deployment.

## Signoff limitations
- Run #54 `5_route_drc.rpt` was 0 bytes. This does not establish foundry-rule DRC cleanliness.
- Independent foundry DRC and LVS are not included or claimed.
- Tauri installer builds are not verified. This is a portable source release.
- SKY130HD Docker/WSL is the supported physical-design execution target.
