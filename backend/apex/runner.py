"""Run manager with unique run IDs, manifests and bounded process execution."""
import hashlib, json, re, subprocess, time, uuid, os, platform
from pathlib import Path
from . import tools, execenv
from .adapters import ADAPTERS

DEFAULT_TIMEOUT=int(os.environ.get("APEX_RUN_TIMEOUT", "3600"))

def metrics(stage, text):
    m={}
    x=re.search(r"Number of cells:\s+(\d+)",text) or re.search(r"^\s+(\d+)\s+cells\s*$",text,re.M)
    if x: m["cells"]=int(x.group(1))
    x=re.search(r"Chip area for module.*?:\s*([\d.]+)",text)
    if x: m["area"]=float(x.group(1))
    if stage == "sta":
        slack_matches=re.findall(r"([+-]?\d+(?:\.\d+)?)\s+slack\s+\((MET|VIOLATED)\)",text,re.I)
        slacks=[float(value) for value,_ in slack_matches]
        if slacks:
            m["setup_slack_ns"]=slacks[0]
            if len(slacks)>1: m["hold_slack_ns"]=slacks[1]
        for key in ("wns","tns"):
            match=re.search(rf"^{key}\s+(-?[\d.]+)",text,re.M|re.I)
            if match: m[key]=float(match.group(1))
        m["tcl_errors"]=len(re.findall(r"(?mi)^Error:",text))
        warning_lines=re.findall(r"(?mi)^Warning:.*$",text)
        m["warning_count"]=len(warning_lines)
        m["operating_condition_warnings"]=sum(1 for line in warning_lines if re.search(r"operating.condition",line,re.I))
        m["report_complete"]=("===== SETUP (MAX) =====" in text and "===== HOLD (MIN) =====" in text and "===== WNS / TNS =====" in text and len(slacks)>=2)
        m["timing_violation"]=any(value<0 for value in slacks) or any(state.upper()=="VIOLATED" for _,state in slack_matches)
        if m["tcl_errors"] or not m["report_complete"]: m["sta_classification"]="fail"
        elif m["timing_violation"]: m["sta_classification"]="timing_violation"
        elif m["warning_count"]: m["sta_classification"]="pass_with_warnings"
        else: m["sta_classification"]="pass"
        m["warning_messages"]=warning_lines
    if stage in ("simulate", "verify_netlist"):
        m["pass"] = "PASS" in text and "FAIL" not in text and "FATAL:" not in text
    return m

def _hash(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def run_stage(root: Path, stage: str, src: list, top: str, cfg: dict):
    root=root.resolve(); (root/"runs").mkdir(parents=True,exist_ok=True)
    started=time.time(); run_id=f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:10]}-{stage}"
    out=root/"runs"/run_id; out.mkdir(parents=False,exist_ok=False)
    try:
        src=[Path(s).resolve() for s in src]
        for s in src:
            if root not in s.parents or not s.is_file(): raise ValueError(f"source file is outside project or missing: {s}")
        cmds,needed=ADAPTERS[stage](src,top,out,cfg)
        env=execenv.load()
        manifest={
            "schema_version":2,"run_id":run_id,"stage":stage,"top":top,
            "started":started,"platform":platform.platform(),"python":platform.python_version(),
            "execution":{k:env.get(k) for k in ("mode","docker_image","wsl_distribution")},
            "project_config":cfg,
            "sources":{str(s.relative_to(root)).replace("\\", "/"): _hash(s) for s in src},
            "tools":{t:tools.version(t) for t in needed},
            "commands":cmds,"timeout_seconds":DEFAULT_TIMEOUT,
        }
    except Exception:
        # Preserve a diagnostic record even if adapter configuration is invalid.
        (out/"run.log").write_text("Adapter setup failed. See API error.\n",encoding="utf-8")
        raise
    logs=[]; status="success"; t0=time.time(); return_codes=[]
    for command in cmds:
        wrapped=execenv.wrap(command,out,root)
        try:
            proc=subprocess.run(wrapped,cwd=out,capture_output=True,text=True,timeout=DEFAULT_TIMEOUT,encoding="utf-8",errors="replace")
            output_text=proc.stdout+proc.stderr
            logs.append(f"$ {' '.join(wrapped)}\n{output_text}\n[exit {proc.returncode}]\n")
            return_codes.append(proc.returncode)
            if stage == "sta":
                (out/"sta_report.txt").write_text(output_text,encoding="utf-8")
            if proc.returncode:
                status="failed"; break
        except FileNotFoundError:
            logs.append(f"$ {wrapped[0]}\n[executable not found; check tool installation and execution mode]\n")
            status="failed"; return_codes.append(None); break
        except subprocess.TimeoutExpired:
            logs.append(f"$ {wrapped[0]}\n[timeout after {DEFAULT_TIMEOUT} seconds]\n")
            status="timeout"; return_codes.append(None); break
        except OSError as exc:
            logs.append(f"$ {wrapped[0]}\n[execution error: {exc}]\n")
            status="failed"; return_codes.append(None); break
    log_text="".join(logs)
    run_metrics=metrics(stage,log_text)
    if status == "success" and stage == "sta":
        classification=run_metrics.get("sta_classification")
        if classification == "fail":
            status="failed"
            logs.append("[STA failed: OpenSTA reported Tcl errors or did not produce complete setup, hold, and WNS/TNS reports]\n")
            log_text="".join(logs)
        elif classification == "timing_violation":
            status="failed"
            logs.append("[STA timing violation: negative setup/hold path slack or a VIOLATED path was reported]\n")
            log_text="".join(logs)
    if status == "success" and stage in ("simulate", "verify_netlist") and not run_metrics.get("pass", False):
        status = "failed"
        logs.append("[verification failed: simulator exited successfully but no unambiguous PASS marker was found; check testbench assertions and output]\n")
        log_text="".join(logs)
    duration=time.time()-t0
    artifacts = sorted(
        str(p.relative_to(out)).replace("\\", "/")
        for p in out.rglob("*") if p.is_file() and p.name not in {"manifest.json"}
    )
    manifest.update(status=status,duration=duration,finished=time.time(),return_codes=return_codes,metrics=run_metrics,artifacts=artifacts)
    (out/"run.log").write_text(log_text,encoding="utf-8")
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,default=str),encoding="utf-8")
    return out,status,duration,started,manifest["metrics"]

