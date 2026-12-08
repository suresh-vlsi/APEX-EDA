# v3.0.0 Release Validation Record

## Verified on the user's WSL environment before release consolidation
- Backend regression suite: 45 passed (dev3.1/dev3.2 baseline).
- Frontend TypeScript/Vite production build: passed on dev3.2 after fixing the TypeScript errors.
- OpenROAD Docker physical run #54 completed for the counter project.
- Final GDS (143 KB), DEF (54 KB), and ODB (2.0 MB) were present.
- `6_finish.rpt`: worst setup slack +8.66 ns, worst hold slack +0.48 ns, setup violations 0, hold violations 0, minimum period 1.34 ns, estimated power about 60.0 µW.
- `5_route_drc.rpt` was 0 bytes. This is not foundry-rule DRC signoff.

## Verified during v3.0.0 source consolidation in the build environment
- Backend regression suite: 47 passed.
- Python source compilation: run as part of final validation.
- Frontend production build: not verified in this environment because dependency installation did not complete; run `npm ci && npm run build` on the target WSL machine.

## Not verified / not included
- Independent SKY130 foundry-rule DRC and LVS.
- Tauri installer builds (Windows NSIS, Linux DEB/AppImage).
- Native Windows OpenROAD execution.
- PDKs other than SKY130HD.
