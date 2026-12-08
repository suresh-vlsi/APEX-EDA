# APEX EDA v3.0.0 — Product Specification and Release Contract

**Product:** APEX EDA — Advanced Platform for Electronic Design Automation
**Target release:** 3.0.0
**Current engineering package:** 3.0.0-dev.1
**Status:** Integration baseline; not yet a final production release
**Platforms:** Windows 11 and Linux (native Linux first; Windows through supported native/WSL execution modes)
**Distribution targets:** Portable ZIP and signed installer packages

## 1. Product objective

Deliver one integrated desktop environment for digital IC implementation, from RTL source management through verification, logic synthesis, timing analysis, physical implementation, physical verification, and GDSII export. APEX EDA orchestrates installed open-source EDA tools; it does not replace their engines or claim foundry signoff equivalence.

## 2. Product principles

1. Preserve project source, run history, database records, and user PDK installations across upgrades.
2. Never silently overwrite a project, database, PDK, Liberty file, SDC, or generated run.
3. Detect tool availability and configuration before starting a flow.
4. Every run is isolated, logged, attributable to source hashes and tool versions, and downloadable.
5. A stage fails closed on tool errors, incomplete reports, failed assertions, or missing required artifacts.
6. The UI must distinguish unavailable, configured, executed, and validated capabilities.
7. Physical-design claims require a real supported PDK and a successful execution, not merely command generation.

## 3. Functional scope

### 3.1 Project and source management
- Create/open projects; nested RTL, testbench, constraints, scripts, IP and documentation folders.
- Monaco-based Verilog/SystemVerilog editor with multi-tab editing.
- Safe create, rename and delete operations; protect project metadata and run artifacts.
- Project configuration validation and source-set selection.

### 3.2 Verification
- Verilator lint.
- Icarus Verilog compile and simulation.
- Explicit testbench PASS/FAIL contract; nonzero exit, FAIL/FATAL output, or absent PASS marker is failure.
- VCD artifact retention and GTKWave integration.
- Regression execution, per-test status, and reproducible logs (planned).

### 3.3 Synthesis
- Yosys RTL synthesis and generic statistics.
- Liberty-based technology mapping using dfflibmap and ABC.
- Netlist export and post-synthesis simulation against the project testbench.
- Cell counts and area only when the synthesis report provides valid metrics.

### 3.4 Static timing analysis
- OpenSTA execution using a technology-mapped netlist, Liberty and SDC.
- Setup and hold path reports, WNS/TNS, slack extraction, setup checks and report completeness validation.
- Report operating-condition and constraint warnings without silently suppressing them.
- Initial scope is pre-layout STA; extracted parasitics and signoff corners are not implied.

### 3.5 Physical implementation (target scope; integration still required)
- OpenROAD/LibreLane-based floorplan, pin placement, PDN, placement, CTS, routing and GDSII export.
- PDK configuration, LEF/Liberty/technology files, layer maps and run configuration validation.
- Retain DEF, GDS, SPEF, timing, utilization and congestion reports when generated.

### 3.6 Physical verification (target scope; integration still required)
- DRC and LVS using compatible PDK rule decks and tool configurations.
- KLayout visual inspection and report export.
- Magic/Netgen integration where the selected PDK flow requires them.
- No generic DRC/LVS pass is claimed without a real rule deck and a successful run.

### 3.7 Run management and reproducibility
- Unique run directories; manifests with source hashes, tool versions, commands, environment, exit codes, metrics and artifact list.
- Artifact downloads, manifest viewer, run comparison and re-run support.
- Re-run records must disclose when current environment/configuration differs from the original run.

## 4. Architecture

- **Desktop shell:** Tauri 2.
- **Frontend:** React, TypeScript, Vite, Monaco.
- **Backend:** Python 3 + FastAPI.
- **Persistence:** SQLite with existing database path retained; migrations must be additive and backed up.
- **Execution:** native/WSL/Docker execution adapter; argv-based subprocess invocation, bounded timeouts and isolated run folders.
- **EDA engines:** Icarus, Verilator, Yosys, OpenSTA, OpenROAD/LibreLane, KLayout, Magic and Netgen.

The backend remains the orchestration authority. The frontend must not implement tool execution independently.

## 5. Current engineering baseline vs target

| Capability | Baseline evidence | v3.0.0 release requirement |
|---|---|---|
| Project Explorer / Monaco | Existing v1.3.x GUI verified by user | Regression-tested in desktop package |
| Run Manager / artifacts | Existing GUI verified | Preserve and test across migration |
| RTL lint / simulation | Counter flow verified | Positive and negative regression suite |
| Yosys synthesis | SKY130 mapping observed | Validate multiple designs and cell library |
| Netlist simulation | Counter netlist PASS and negative test verified | Regression suite and artifact integrity |
| OpenSTA | One counter setup/hold run observed; v2.1.1 correction prepared | No Tcl errors, valid reports, multiple constraints/corners |
| Physical implementation | Adapter/configuration scaffolding only | Real OpenROAD/LibreLane run to GDSII on supported PDK |
| DRC/LVS | Adapter scaffolding only | Real PDK-backed DRC and LVS runs |
| Windows/Linux packaging | Tauri packaging not yet verified | Install, launch, update and uninstall tests on both OS families |

## 6. New v3.0.0-dev.1 implementation

- Version identity is 3.0.0-dev.1 in backend health, package metadata and sample project metadata.
- Expanded executable discovery includes LibreLane and OpenROAD.
- Added `POST /projects/{id}/preflight` to check source presence, required executables and project configuration before running selected stages.
- Preflight is explicitly advisory: it does not prove version compatibility or guarantee a successful flow.
- Existing database schema and storage path are unchanged in this development increment.

## 7. Data migration and preservation policy

- Default existing DB path remains `~/.apex-eda/apex-v111-dev.db` unless explicitly overridden by `APEX_DB`.
- Existing project path remains external to the application installation; the project is opened in place.
- No automatic schema rewrite or destructive migration is introduced in dev.0.
- Before any future migration, create a timestamped SQLite backup, validate it, run migration on a copy, and verify project/run counts before switching.
- Never bundle or replace user PDK directories.

## 8. Release gates for final v3.0.0

### Gate A — Core desktop
- Frontend TypeScript build passes.
- Tauri portable and installer builds launch on Windows 11 and Linux.
- Existing projects, file operations, editor tabs, history and downloads pass regression.

### Gate B — RTL to mapped netlist
- Counter, UART and FIFO test designs pass lint, simulation, synthesis and netlist simulation.
- Deliberately failing testbenches fail the flow and stop downstream stages.

### Gate C — STA
- Valid setup and hold reports, no Tcl errors, correct constraints and Liberty operating condition.
- Include positive slack and negative slack test cases; verify WNS/TNS interpretation.

### Gate D — Physical implementation
- At least one supported PDK design completes floorplan, placement, CTS, routing and GDS export.
- All run inputs, versions, outputs and failures are captured in manifests.

### Gate E — Physical verification
- DRC and LVS run with the PDK's actual decks and produce machine-readable reports.
- Known-clean and intentionally modified designs demonstrate expected pass/fail behavior.

### Gate F — Release quality
- Automated backend and frontend tests pass.
- Install/upgrade/uninstall and clean-machine dependency checks pass.
- User data preservation test proves DB/project/run history are unchanged by installation and upgrade.
- Documentation, license notices, checksums and release notes are complete.

## 9. Explicit non-goals / limitations

- No proprietary foundry signoff replacement.
- No bundled proprietary PDKs, Liberty libraries, LEFs or rule decks.
- No guarantee of bit-for-bit reproducibility across different tool versions or environments unless the environment is pinned and captured.
- Power analysis is not a signoff claim until activity annotation, libraries and a validated power engine are integrated.
- Analog/custom IC design and transistor-level signoff are not part of the initial digital RTL-to-GDSII release.

## 10. Release naming

- `3.0.0-dev.N`: development integration builds.
- `3.0.0-rc.N`: release candidates after feature freeze and complete regression.
- `3.0.0`: final release only after Gates A–F pass and evidence is archived.
