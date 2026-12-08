"""Docker-backed OpenROAD-flow-scripts adapter for SKY130HD."""
from __future__ import annotations
import json, os, re, shutil, subprocess, threading, time
from pathlib import Path
from . import db

IMAGE_DEFAULT = "openroad/orfs:latest"
STAGES = [
    ("synth", "Synthesis"), ("floorplan", "Floorplan"),
    ("place", "Global / detailed placement"), ("cts", "Clock-tree synthesis"),
    ("route", "Global / detailed routing"), ("finish", "Fill / finish"),
    ("gds", "GDSII merge"),
]


def _save_manifest(path: Path, manifest: dict):
    """Atomically replace the manifest so API polling never sees partial JSON."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


_STAGE_ORDER = {stage_id: index for index, (stage_id, _) in enumerate(STAGES)}

def _advance_stage(manifest: dict, stage: str):
    """Advance monotonically despite out-of-order messages from parallel ORFS jobs."""
    if stage not in _STAGE_ORDER:
        return
    current = manifest.get("current_stage")
    if current in _STAGE_ORDER and _STAGE_ORDER[stage] < _STAGE_ORDER[current]:
        return
    manifest["current_stage"] = stage
    stage_order = _STAGE_ORDER[stage]
    for item in manifest["stages"]:
        item_order = _STAGE_ORDER[item["id"]]
        if item_order < stage_order:
            item["status"] = "completed"
        elif item_order == stage_order:
            item["status"] = "running"
        else:
            item["status"] = "pending"

def _safe_project_file(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        raise ValueError(f"project input is missing or outside project: {rel}")
    return p

def _write_config(root: Path, run_dir: Path, top: str, rtl: list[str], cfg: dict, sdc_rel: str):
    for rel in rtl: _safe_project_file(root, rel)
    sdc = _safe_project_file(root, sdc_rel)
    nick = re.sub(r"[^A-Za-z0-9_]", "_", root.name.lower())[:32] or "apex_design"
    verilog = " ".join(f"/work/project/{x}" for x in rtl)
    lines = [
        f"export DESIGN_NICKNAME = {nick}", f"export DESIGN_NAME = {top}",
        "export PLATFORM = sky130hd", f"export VERILOG_FILES = {verilog}",
        f"export SDC_FILE = /work/project/{sdc_rel}",
        "export CORE_UTILIZATION = 20", "export CORE_ASPECT_RATIO = 1",
        "export CORE_MARGIN = 2", "export PLACE_PINS_ARGS = -min_distance 4 -min_distance_in_tracks",
        "export TNS_END_PERCENT = 100", "export CTS_CLUSTER_SIZE = 20",
        "export CTS_CLUSTER_DIAMETER = 50", "",
    ]
    (run_dir / "config.mk").write_text("\n".join(lines), encoding="utf-8")
    return nick

def _stage_from_log(log: str):
    lower = log.lower()
    checks = [
        ("gds", ("6_1_merge", "6_final.gds", "6_1_merged.gds")),
        ("finish", ("6_finish", "finish report", "filler placement")),
        ("route", ("complete detail routing", "detailed routing", "global route")),
        ("cts", ("clock tree synthesis", "clock tree synthesis", "clock net")),
        ("place", ("global placement", "detailed placement", "placement")),
        ("floorplan", ("floorplan",)), ("synth", ("yosys", "synthesis")),
    ]
    found = [key for key, needles in checks if any(n in lower for n in needles)]
    return found[0] if found else "starting"

def _stage_from_line(line: str):
    """Map ORFS step identifiers before broad log keywords to avoid false stage labels."""
    low = line.lower()
    if "6_1_merge" in low or "6_final.gds" in low or "6_1_merged.gds" in low:
        return "gds"
    if re.search(r"(?:^|[^a-z0-9])6_[0-9]", low) or "filler placement" in low or "finish report" in low:
        return "finish"
    if re.search(r"(?:^|[^a-z0-9])5_[0-9]", low) or "global route" in low or "detail routing" in low:
        return "route"
    if re.search(r"(?:^|[^a-z0-9])4_[0-9]", low) or "clock tree synthesis" in low or "clock net" in low:
        return "cts"
    if re.search(r"(?:^|[^a-z0-9])3_[0-9]", low) or "global placement" in low or "detailed placement" in low:
        return "place"
    if re.search(r"(?:^|[^a-z0-9])2_[0-9]", low) or "floorplan" in low or "pdn-" in low:
        return "floorplan"
    if re.search(r"(?:^|[^a-z0-9])1_[0-9]", low) or "yosys" in low or "synthesis" in low:
        return "synth"
    return None

def _artifacts(run_dir: Path, nick: str):
    """Copy the final layout and key reports into the run root for safe downloads."""
    base = run_dir / "orfs-work" / "results" / "sky130hd" / f"{nick}" / "base"
    reports = run_dir / "orfs-work" / "reports" / "sky130hd" / f"{nick}" / "base"
    candidates = {
        "6_final.gds": base / "6_final.gds",
        "6_final.def": base / "6_final.def",
        "6_final.odb": base / "6_final.odb",
        "6_finish.rpt": reports / "6_finish.rpt",
        "5_route_drc.rpt": reports / "5_route_drc.rpt",
        "5_global_route.rpt": reports / "5_global_route.rpt",
        "4_cts_final.rpt": reports / "4_cts_final.rpt",
        "synth_stat.txt": reports / "synth_stat.txt",
        "config.mk": run_dir / "config.mk",
    }
    out = []
    for name, path in candidates.items():
        if path.is_file():
            target = run_dir / name
            if path.resolve() != target.resolve():
                shutil.copy2(path, target)
            out.append(name)
    return out

def _metrics(run_dir: Path, nick: str):
    reports = run_dir / "orfs-work" / "reports" / "sky130hd" / nick / "base"
    finish = reports / "6_finish.rpt"
    text = finish.read_text(errors="replace") if finish.exists() else ""
    def num(pattern):
        m=re.search(pattern,text,re.I); return float(m.group(1)) if m else None
    area=num(r"Design area\s*[:=]?\s*([\d.]+)")
    slack=num(r"worst slack max\s+(-?[\d.]+)")
    period=num(r"period_min\s*=\s*([\d.]+)")
    power=num(r"Total\s+[\d.eE+-]+\s+[\d.eE+-]+\s+[\d.eE+-]+\s+([\d.eE+-]+)")
    drc=reports/"5_route_drc.rpt"
    return {"area_um2":area,"worst_slack_ns":slack,"min_period_ns":period,"estimated_power_w":power,
            "route_drc_report_bytes":drc.stat().st_size if drc.exists() else None,
            "route_drc_report_empty":drc.exists() and drc.stat().st_size==0}

def launch(project_id: int, project_root: Path, top: str, rtl: list[str], cfg: dict, sdc_rel: str, image: str|None=None):
    """Create a durable running record, then execute Docker in a background worker."""
    project_root=project_root.resolve()
    docker=shutil.which("docker")
    if not docker: raise RuntimeError("Docker CLI not found in backend PATH")
    if not re.fullmatch(r"[A-Za-z_]\w*",top): raise ValueError("invalid Verilog top module name")
    if not rtl: raise ValueError("select at least one RTL source under rtl/")
    run_id=f"{time.strftime('%Y%m%d-%H%M%S')}-physical-{os.urandom(4).hex()}"
    run_dir=project_root/"runs"/run_id; run_dir.mkdir(parents=True,exist_ok=False)
    nick=_write_config(project_root,run_dir,top,rtl,cfg,sdc_rel)
    log_path=run_dir/"run.log"
    manifest={"schema_version":1,"stage":"pnr","run_id":run_id,"status":"running","top":top,
              "platform":"sky130hd","docker_image":image or IMAGE_DEFAULT,"project_root":str(project_root),
              "rtl_sources":rtl,"sdc":sdc_rel,"stages":[{"id":x,"label":y,"status":"pending"} for x,y in STAGES],
              "artifacts":[],"metrics":{},"started":time.time()}
    _save_manifest(run_dir/"manifest.json", manifest)
    with db.conn() as c:
        cur=c.execute("INSERT INTO runs(project_id,stage,status,started,duration,run_dir) VALUES(?,?,?,?,?,?)",
                      (project_id,"pnr","running",manifest["started"],0.0,str(run_dir)))
        rid=cur.lastrowid
    def worker():
        status="failed"; rc=None
        host=str(project_root); guest_run=f"/work/project/runs/{run_id}"
        cmd=[docker,"run","--rm","--name",f"apex-pnr-{rid}","-v",f"{host}:/work/project:ro",
             "-v",f"{run_dir}:{guest_run}:rw",image or IMAGE_DEFAULT,"bash","-lc",
             f"cd /OpenROAD-flow-scripts/flow && make DESIGN_CONFIG={guest_run}/config.mk WORK_HOME={guest_run}/orfs-work NUM_CORES=4"]
        try:
            with log_path.open("w",encoding="utf-8") as log:
                log.write("$ " + " ".join(cmd) + "\n\n"); log.flush()
                proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,errors="replace")
                for line in proc.stdout:
                    log.write(line); log.flush()
                    # Keep a lightweight live stage marker in the manifest.
                    stage = _stage_from_line(line)
                    if stage:
                        _advance_stage(manifest, stage)
                        _save_manifest(run_dir/"manifest.json", manifest)
                rc=proc.wait(); status="success" if rc==0 else "failed"
        except Exception as exc:
            with log_path.open("a",encoding="utf-8") as log: log.write(f"\n[APEX adapter error] {exc}\n")
        log=log_path.read_text(errors="replace") if log_path.exists() else ""
        artifacts=_artifacts(run_dir,nick)
        met=_metrics(run_dir,nick)
        if status == "success" and "6_final.gds" not in artifacts:
            status = "failed"
            with log_path.open("a", encoding="utf-8") as log:
                log.write("\\n[APEX] ORFS returned success but final GDSII artifact is missing.\\n")
        current = manifest.get("current_stage")
        current_order = _STAGE_ORDER.get(current, -1)
        terminal_stages = []
        for item in manifest["stages"]:
            item_order = _STAGE_ORDER[item["id"]]
            if status == "success":
                final_stage_status = "completed"
            elif item["id"] == current:
                final_stage_status = "failed"
            elif item_order < current_order:
                final_stage_status = "completed"
            else:
                final_stage_status = "skipped"
            terminal_stages.append({**item, "status": final_stage_status})
        manifest.update(status=status, finished=time.time(), return_code=rc,
                        artifacts=artifacts, metrics=met, stages=terminal_stages)
        _save_manifest(run_dir/"manifest.json", manifest)
        with db.conn() as c: c.execute("UPDATE runs SET status=?,duration=? WHERE id=?",(status,time.time()-manifest["started"],rid))
    threading.Thread(target=worker,name=f"apex-pnr-{rid}",daemon=True).start()
    return {"id":rid,"status":"running","stage":"pnr","run_dir":str(run_dir)}
