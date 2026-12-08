"""EDA adapters. Commands are argv arrays; generated tool scripts quote paths."""
from pathlib import Path

def _p(root: Path, rel):
    if not rel: return None
    p=Path(rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()

def _need(root, cfg, key, stage):
    p=_p(root, cfg.get(key))
    if not p: raise ValueError(f"'{key}' missing in project.json (required for {stage})")
    if not p.exists(): raise ValueError(f"'{key}' does not exist: {p}")
    return p

def _yosys_quote(p):
    return '"' + str(p).replace('\\', '\\\\').replace('"', '\\"') + '"'

def _tcl_quote(p):
    return '{' + str(p).replace('}', '\\}') + '}'

def lint(src, top, out, cfg):
    if not src: raise ValueError("no source files selected for lint")
    return [["verilator", "--lint-only", "-Wall", "-Wno-fatal", "--top-module", top, *map(str, src)]], ["verilator"]

def simulate(src, top, out, cfg):
    if not src: raise ValueError("no source files selected for simulation")
    vvp=out/"sim.vvp"; t=cfg.get("tb_top") or top
    return [["iverilog", "-g2012", "-s", t, "-o", str(vvp), *map(str, src)], ["vvp", str(vvp)]], ["iverilog", "vvp"]

def synthesize(src, top, out, cfg):
    if not src: raise ValueError("no source files selected for synthesis")
    netlist=out/"netlist.v"
    reads="\n".join(f"read_verilog -sv {_yosys_quote(s)}" for s in src)
    script=out/"synth.ys"
    liberty=_p(out.parent.parent,cfg.get("liberty"))
    if liberty:
        if not liberty.is_file(): raise ValueError(f"'liberty' does not exist: {liberty}")
        flow=f"synth -top {top} -noabc\ndfflibmap -liberty {_yosys_quote(liberty)}\nabc -liberty {_yosys_quote(liberty)}\nclean\n"
    else:
        flow=f"synth -top {top}\n"
    script.write_text(f"{reads}\nhierarchy -check -top {top}\n{flow}stat\nwrite_verilog -noattr {_yosys_quote(netlist)}\n", encoding="utf-8")
    return [["yosys", "-l", str(out/"yosys.log"), "-s", str(script)]], ["yosys"]

def verify_netlist(src, top, out, cfg):
    """Compile the latest synthesized netlist with the project's testbench.

    Supports generic netlists and technology-mapped netlists with configured
    functional simulation models.
    """
    import json

    root = out.parent.parent.resolve()
    candidates = []

    for candidate in (root / "runs").glob("*-synthesize/netlist.v"):
        manifest = candidate.parent / "manifest.json"
        if not candidate.is_file() or not manifest.is_file():
            continue
        try:
            if json.loads(manifest.read_text(encoding="utf-8")).get("status") == "success":
                candidates.append(candidate)
        except (OSError, ValueError):
            continue

    if not candidates:
        raise ValueError(
            "run a successful synthesis first (no successful netlist.v found)"
        )

    netlist = max(candidates, key=lambda p: p.stat().st_mtime)

    testbenches = [
        Path(p).resolve()
        for p in src
        if "tb" in Path(p).parts
        and Path(p).suffix.lower() in (".v", ".sv")
    ]

    if not testbenches:
        raise ValueError("no testbench source found under tb/")

    if any(root not in p.parents or not p.is_file() for p in testbenches):
        raise ValueError("testbench source is outside project or missing")

    netlist_text = netlist.read_text(encoding="utf-8", errors="replace")
    is_sky130 = "sky130_fd_sc_hd__" in netlist_text

    configured_models = cfg.get("simulation_models", [])
    if isinstance(configured_models, str):
        configured_models = [configured_models]

    models = []
    if is_sky130 and not configured_models:
        raise ValueError(
            "SKY130-mapped netlist detected, but simulation_models "
            "is not configured in project.json"
        )

    if configured_models:
        for model in configured_models:
            model_path = _p(root, model)
            if not model_path or not model_path.is_file():
                raise ValueError(
                    f"simulation model does not exist: {model}"
                )
            models.append(model_path)

    defines = list(cfg.get("simulation_defines", []))
    if isinstance(cfg.get("simulation_defines"), str):
        defines = [cfg["simulation_defines"]]

    if is_sky130 and "FUNCTIONAL" not in defines:
        defines.append("FUNCTIONAL")

    test_top = cfg.get("tb_top") or top
    output = out / "netlist_test.vvp"

    compile_cmd = ["iverilog", "-g2012"]

    for define in defines:
        compile_cmd.append(f"-D{define}")

    include_dirs = []
    for model in models:
        parent = model.parent
        if parent not in include_dirs:
            include_dirs.append(parent)

    for directory in include_dirs:
        compile_cmd.extend(["-I", str(directory)])

    compile_cmd.extend([
        "-s", test_top,
        "-o", str(output),
        *map(str, models),
        str(netlist),
        *map(str, testbenches),
    ])

    return [compile_cmd, ["vvp", str(output)]], ["iverilog", "vvp"]

def sta(src, top, out, cfg):
    """Run OpenSTA against the latest successful technology-mapped netlist."""
    import json
    root=out.parent.parent.resolve()
    lib=_need(root,cfg,"liberty","sta")
    sdc=_need(root,cfg,"sdc","sta")
    candidates=[]
    for candidate in (root/"runs").glob("*-synthesize/netlist.v"):
        manifest=candidate.parent/"manifest.json"
        if not candidate.is_file() or not manifest.is_file():
            continue
        try:
            record=json.loads(manifest.read_text(encoding="utf-8"))
            if record.get("status")=="success":
                candidates.append(candidate)
        except (OSError,ValueError):
            continue
    if not candidates:
        raise ValueError("run a successful synthesis first (no successful netlist with manifest found)")
    netlist=max(candidates,key=lambda p:p.stat().st_mtime)
    script=out/"sta.tcl"
    # OpenSTA 2.0.17 supports report_checks/report_wns/report_tns. Do not use
    # OpenROAD-only redirect or unsupported report_worst_slack switches.
    commands=[
        f"read_liberty {_tcl_quote(lib)}",
        f"read_verilog {_tcl_quote(netlist)}",
        f"link_design {top}",
        f"read_sdc {_tcl_quote(sdc)}",
        "check_setup -verbose",
        'puts "\n===== SETUP (MAX) ====="',
        "report_checks -path_delay max -format full_clock_expanded -fields {slew cap input nets fanout} -digits 4",
        'puts "\n===== HOLD (MIN) ====="',
        "report_checks -path_delay min -format full_clock_expanded -fields {slew cap input nets fanout} -digits 4",
        'puts "\n===== WNS / TNS ====="',
        "report_wns",
        "report_tns",
    ]
    script.write_text("\n".join(commands)+"\n",encoding="utf-8")
    return [["sta","-no_init","-exit",str(script)]], ["sta"]

def pnr(src, top, out, cfg):
    conf=_need(out.parent.parent,cfg,"librelane_config","pnr")
    return [["librelane", str(conf), "--run-tag", out.name]], ["librelane", "openroad"]

def drc(src, top, out, cfg):
    root=out.parent.parent
    script=_need(root,cfg,"drc_script","drc"); gds=_need(root,cfg,"gds","drc")
    return [["klayout", "-b", "-r", str(script), "-rd", f"input={gds}", "-rd", f"report={out/'drc.lyrdb'}"]], ["klayout"]

ADAPTERS={f.__name__:f for f in (lint,simulate,synthesize,verify_netlist,sta,pnr,drc)}
