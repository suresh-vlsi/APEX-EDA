import json, re, hashlib, shutil, subprocess, os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from . import db, tools, execenv
from .adapters import ADAPTERS
from .runner import run_stage
from . import physical

app=FastAPI(title="APEX EDA",version="3.0.1")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:1420","http://127.0.0.1:1420","http://localhost:1421","http://127.0.0.1:1421","http://localhost:1422","http://127.0.0.1:1422","http://localhost:1423","http://127.0.0.1:1423","tauri://localhost","http://tauri.localhost"],allow_methods=["GET","POST","PUT","DELETE"],allow_headers=["Content-Type"])
EXT={".v",".sv",".vh",".svh",".sdc",".json",".md",".txt"}

class NewProject(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    path:str=Field(min_length=1)
class RunReq(BaseModel):
    stage:str
    top:str
    sources:list[str]=Field(default_factory=list)
class FileBody(BaseModel): content:str
class FileCreate(BaseModel):
    path:str=Field(min_length=1,max_length=240)
    content:str=""
class FileRename(BaseModel):
    source:str=Field(min_length=1,max_length=240)
    destination:str=Field(min_length=1,max_length=240)
class DirectoryCreate(BaseModel):
    path:str=Field(min_length=1,max_length=240)
class FlowReq(BaseModel): top:str; stages:list[str]|None=None
class PhysicalReq(BaseModel):
    top:str
    rtl_sources:list[str]=Field(default_factory=list)
    sdc:str="constraints/counter.sdc"
    image:str="openroad/orfs:latest"
class PreflightReq(BaseModel):
    top:str
    stages:list[str]=Field(default_factory=lambda:["lint","simulate","synthesize","verify_netlist","sta","pnr","drc"])

def project(pid):
    with db.conn() as c: row=c.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
    if not row: raise HTTPException(404,"project not found")
    return row

def _relative_parts(rel:str):
    normalized=rel.replace("\\\\","/")
    raw=Path(normalized)
    if raw.is_absolute() or not normalized or any(part in ("", ".", "..") for part in normalized.split("/")):
        raise HTTPException(400,"invalid path")
    return raw

def safe(root:Path,rel:str)->Path:
    root=root.resolve(); raw=_relative_parts(rel); p=(root/raw).resolve()
    if root not in p.parents or p.suffix.lower() not in EXT or "runs" in p.relative_to(root).parts:
        raise HTTPException(400,"invalid path")
    return p

def safe_directory(root:Path,rel:str)->Path:
    root=root.resolve(); raw=_relative_parts(rel); p=(root/raw).resolve()
    if root not in p.parents or "runs" in p.relative_to(root).parts:
        raise HTTPException(400,"invalid directory path")
    return p

@app.get("/health")
def health(): return {"ok":True,"version":"3.0.1"}
@app.get("/tools")
def get_tools(): return tools.detect()

@app.post("/projects")
def create(p:NewProject):
    if not re.fullmatch(r"[\w.-]+",p.name,re.UNICODE): raise HTTPException(400,"name: letters, digits, _ . - only")
    parent=Path(p.path).expanduser().resolve()
    if not parent.is_dir(): raise HTTPException(400,"parent directory must already exist")
    root=parent/p.name
    if root.exists(): raise HTTPException(409,"project directory already exists; use Open existing")
    try:
        root.mkdir(parents=False)
        for d in ("rtl","tb","constraints","runs"): (root/d).mkdir()
        (root/"project.json").write_text(json.dumps({"name":p.name,"apex":"3.0.1","flow":["lint","simulate","synthesize"]},indent=2),encoding="utf-8")
        with db.conn() as c: cur=c.execute("INSERT INTO projects(name,path) VALUES(?,?)",(p.name,str(root)))
        return {"id":cur.lastrowid,"name":p.name,"path":str(root)}
    except FileExistsError: raise HTTPException(409,"project directory already exists")
    except Exception as e:
        if root.exists() and not (root/"project.json").exists():
            import shutil; shutil.rmtree(root,ignore_errors=True)
        if "UNIQUE constraint failed" in str(e): raise HTTPException(409,"project name or path already registered")
        raise

@app.post("/projects/open")
def open_existing(p:NewProject):
    root=Path(p.path).expanduser().resolve()
    if not root.is_dir() or not (root/"project.json").is_file(): raise HTTPException(400,"no project.json in that folder")
    try: cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(400,"project.json is invalid")
    name=str(cfg.get("name") or p.name)
    if not re.fullmatch(r"[\w.-]+",name,re.UNICODE): raise HTTPException(400,"invalid project name in project.json")
    with db.conn() as c:
        existing=c.execute("SELECT id FROM projects WHERE path=?",(str(root),)).fetchone()
        if existing: return {"ok":True,"id":existing["id"],"name":name,"path":str(root)}
        try: cur=c.execute("INSERT INTO projects(name,path) VALUES(?,?)",(name,str(root)))
        except Exception as e: raise HTTPException(409,"project name or path already registered") from e
    return {"ok":True,"id":cur.lastrowid,"name":name,"path":str(root)}

@app.get("/projects")
def list_projects():
    with db.conn() as c: return [dict(r) for r in c.execute("SELECT * FROM projects ORDER BY name")]

@app.get("/projects/{pid}/files")
def files(pid:int):
    root=Path(project(pid)["path"]).resolve()
    return sorted(str(f.relative_to(root)).replace("\\","/") for f in root.rglob("*") if f.is_file() and f.suffix.lower() in EXT and "runs" not in f.relative_to(root).parts)

@app.get("/projects/{pid}/directories")
def directories(pid:int):
    """Return project-relative directories, including empty nested folders."""
    root=Path(project(pid)["path"]).resolve()
    found=[]
    for directory in root.rglob("*"):
        if not directory.is_dir():
            continue
        relative=directory.relative_to(root)
        if "runs" in relative.parts:
            continue
        # Ignore symlinked directories and anything resolving outside the project.
        resolved=directory.resolve()
        if root not in resolved.parents:
            continue
        found.append(relative.as_posix())
    return sorted(found, key=lambda value:(value.count("/"), value.casefold()))

@app.get("/projects/{pid}/file")
def read_file(pid:int,rel:str):
    p=safe(Path(project(pid)["path"]),rel)
    if not p.is_file(): raise HTTPException(404,"file not found")
    try: return {"content":p.read_text(encoding="utf-8")}
    except UnicodeDecodeError: raise HTTPException(400,"file is not UTF-8 text")

@app.put("/projects/{pid}/file")
def write_file(pid:int,rel:str,body:FileBody):
    p=safe(Path(project(pid)["path"]),rel); p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+".tmp"); tmp.write_text(body.content,encoding="utf-8"); tmp.replace(p)
    return {"ok":True}

@app.post("/projects/{pid}/files")
def create_file(pid:int,body:FileCreate):
    root=Path(project(pid)["path"])
    target=safe(root,body.path)
    if not target.parent.is_dir(): raise HTTPException(400,"parent directory does not exist")
    if target.exists(): raise HTTPException(409,"file already exists")
    target.write_text(body.content,encoding="utf-8")
    return {"ok":True,"path":str(target.relative_to(root)).replace("\\\\","/")}

@app.post("/projects/{pid}/directories")
def create_directory(pid:int,body:DirectoryCreate):
    root=Path(project(pid)["path"])
    target=safe_directory(root,body.path)
    if target.exists(): raise HTTPException(409,"directory already exists")
    target.mkdir(parents=True,exist_ok=False)
    return {"ok":True,"path":str(target.relative_to(root)).replace("\\\\","/")}

@app.post("/projects/{pid}/file/rename")
def rename_file(pid:int,body:FileRename):
    root=Path(project(pid)["path"])
    source=safe(root,body.source); destination=safe(root,body.destination)
    if body.source.replace("\\\\","/") == "project.json" or body.destination.replace("\\\\","/") == "project.json":
        raise HTTPException(400,"project.json cannot be renamed")
    if not source.is_file(): raise HTTPException(404,"source file not found")
    if not destination.parent.is_dir(): raise HTTPException(400,"destination directory does not exist")
    if destination.exists(): raise HTTPException(409,"destination already exists")
    source.rename(destination)
    return {"ok":True,"path":str(destination.relative_to(root)).replace("\\\\","/")}

@app.delete("/projects/{pid}/file")
def delete_file(pid:int,rel:str):
    root=Path(project(pid)["path"])
    target=safe(root,rel)
    if rel.replace("\\\\","/")=="project.json": raise HTTPException(400,"project.json cannot be deleted")
    if not target.is_file(): raise HTTPException(404,"file not found")
    target.unlink()
    return {"ok":True}

def _run(pid:int,r:RunReq):
    if r.stage not in ADAPTERS or not re.fullmatch(r"[A-Za-z_]\w*",r.top): raise HTTPException(400,"invalid stage or top module name")
    root=Path(project(pid)["path"]).resolve(); src=[safe(root,s) for s in r.sources]
    try: cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(400,"project.json is missing or invalid")
    try: out,status,dur,started,met=run_stage(root,r.stage,src,r.top,cfg)
    except ValueError as e: raise HTTPException(400,str(e)) from e
    with db.conn() as c:
        cur=c.execute("INSERT INTO runs(project_id,stage,status,started,duration,run_dir) VALUES(?,?,?,?,?,?)",(pid,r.stage,status,started,dur,str(out)))
    return {"id":cur.lastrowid,"status":status,"metrics":met,"log":(out/"run.log").read_text(encoding="utf-8")}

@app.post("/projects/{pid}/run")
def run(pid:int,r:RunReq): return _run(pid,r)
@app.get("/projects/{pid}/runs")
def runs(pid:int):
    project(pid)
    with db.conn() as c: return [dict(r) for r in c.execute("SELECT * FROM runs WHERE project_id=? ORDER BY id DESC",(pid,))]
@app.get("/runs/{rid}/log")
def log(rid:int):
    with db.conn() as c: row=c.execute("SELECT run_dir FROM runs WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"run not found")
    p=Path(row["run_dir"])/"run.log"
    if not p.is_file(): raise HTTPException(404,"run log missing")
    return {"log":p.read_text(encoding="utf-8")}


def _run_row(rid:int):
    with db.conn() as c:
        row=c.execute("SELECT * FROM runs WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"run not found")
    return row

def _run_manifest_path(rid:int):
    row=_run_row(rid)
    run_dir=Path(row["run_dir"]).resolve()
    manifest_path=run_dir/"manifest.json"
    if not manifest_path.is_file(): raise HTTPException(404,"manifest missing")
    try: data=json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(500,"run manifest is invalid")
    return row,run_dir,data

@app.get("/runs/{rid}/details")
def run_details(rid:int):
    row,run_dir,data=_run_manifest_path(rid)
    artifacts=[]
    for item in data.get("artifacts",[]):
        candidate=(run_dir/item).resolve()
        if run_dir in candidate.parents and candidate.is_file():
            artifacts.append({"name":item,"size":candidate.stat().st_size,"kind":candidate.suffix.lower().lstrip(".")})
    return {"run":dict(row),"manifest":data,"artifacts":artifacts}

@app.get("/runs/{rid}/artifacts/{name}")
def get_run_artifact(rid:int,name:str):
    row,run_dir,data=_run_manifest_path(rid)
    if name not in data.get("artifacts",[]) or Path(name).name != name:
        raise HTTPException(404,"artifact not found")
    target=(run_dir/name).resolve()
    if run_dir not in target.parents or not target.is_file(): raise HTTPException(404,"artifact not found")
    return FileResponse(target,filename=name)

@app.post("/runs/{rid}/waveform/open")
def open_waveform(rid:int):
    row,run_dir,data=_run_manifest_path(rid)
    candidates=[(run_dir/name).resolve() for name in data.get("artifacts",[]) if str(name).lower().endswith(".vcd")]
    candidates=[p for p in candidates if run_dir in p.parents and p.is_file()]
    if not candidates: raise HTTPException(404,"no VCD waveform found; add $dumpfile and $dumpvars to the testbench, then simulate again")
    viewer=shutil.which("gtkwave")
    if not viewer: raise HTTPException(503,"GTKWave is not available in the backend execution environment")
    try:
        subprocess.Popen([viewer,str(candidates[0])],cwd=str(run_dir),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    except OSError as exc: raise HTTPException(500,f"could not launch GTKWave: {exc}") from exc
    return {"ok":True,"viewer":"gtkwave","waveform":str(candidates[0])}

@app.get("/settings")
def get_settings(): return execenv.load()
@app.put("/settings")
def put_settings(s:dict):
    try: return execenv.save({**execenv.load(),**s})
    except ValueError as e: raise HTTPException(400,str(e)) from e
@app.get("/pdks")
def get_pdks(): return execenv.pdks()

@app.post("/projects/{pid}/preflight")
def project_preflight(pid:int, request:PreflightReq):
    """Check project inputs and installed executables without launching EDA tools."""
    if not re.fullmatch(r"[A-Za-z_]\w*", request.top):
        raise HTTPException(400,"invalid top module name")
    unknown=sorted(set(request.stages)-set(ADAPTERS))
    if unknown:
        raise HTTPException(400,f"unsupported stages: {', '.join(unknown)}")
    row=project(pid); root=Path(row["path"]).resolve()
    try: cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(400,"project.json is missing or invalid")
    all_files=files(pid)
    rtl=[name for name in all_files if name.startswith("rtl/") and name.endswith((".v",".sv"))]
    tb=[name for name in all_files if name.startswith("tb/") and name.endswith((".v",".sv"))]
    detected={item["name"]:item for item in tools.detect()}
    stage_results=[]; issues=[]
    for stage in request.stages:
        required=tools.STAGE_REQUIREMENTS.get(stage,())
        missing=[name for name in required if not detected.get(name,{}).get("found")]
        config_keys={"sta":["liberty","sdc"],"pnr":["librelane_config"],"drc":["drc_script","gds"]}.get(stage,[])
        missing_config=[]
        for key in config_keys:
            value=cfg.get(key)
            candidate=(root/value).resolve() if value and not Path(value).is_absolute() else (Path(value).resolve() if value else None)
            if candidate is None or not candidate.is_file(): missing_config.append(key)
        if stage in ("lint","simulate","synthesize") and not rtl: issues.append({"stage":stage,"type":"sources","message":"No RTL source files found under rtl/"})
        if stage in ("simulate","verify_netlist") and not tb: issues.append({"stage":stage,"type":"testbench","message":"No testbench source files found under tb/"})
        if missing: issues.append({"stage":stage,"type":"tools","message":"Missing executables: "+", ".join(missing)})
        if missing_config: issues.append({"stage":stage,"type":"configuration","message":"Missing or invalid project settings: "+", ".join(missing_config)})
        stage_results.append({"stage":stage,"ready":not (missing or missing_config or (stage in ("lint","simulate","synthesize") and not rtl) or (stage in ("simulate","verify_netlist") and not tb)),"required_tools":list(required),"missing_tools":missing,"missing_config":missing_config})
    return {"version":"3.0.1","project_id":pid,"project_path":str(root),"top":request.top,"rtl_sources":rtl,"testbench_sources":tb,"stages":stage_results,"issues":issues,"ready":not issues,"note":"Preflight checks executable presence and project configuration; it does not prove tool compatibility or successful execution."}

@app.post("/projects/{pid}/flow")
def flow(pid:int,f:FlowReq):
    root=Path(project(pid)["path"]); cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    stages=f.stages or cfg.get("flow") or ["lint","simulate","synthesize","sta","pnr","drc"]
    if not stages or any(s not in ADAPTERS for s in stages): raise HTTPException(400,"flow contains an unsupported stage")
    allf=files(pid); results=[]
    for st in stages:
        srcs=[x for x in allf if x.endswith((".v",".sv")) and (st=="simulate" or x.startswith("rtl/"))]
        try: result=_run(pid,RunReq(stage=st,top=f.top,sources=srcs))
        except HTTPException as e:
            results.append({"stage":st,"status":"failed","error":e.detail}); break
        results.append({"stage":st,"status":result["status"],"id":result["id"],"metrics":result["metrics"]})
        if result["status"]!="success": break
    return results
@app.post("/projects/{pid}/full-flow")
def full_flow(pid:int, f:FlowReq):
    """Run lint, RTL simulation, synthesis, and post-synthesis netlist simulation."""
    root=Path(project(pid)["path"])
    try: cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(400,"project.json is missing or invalid")
    all_files=files(pid)
    rtl=[x for x in all_files if x.startswith("rtl/") and x.endswith((".v",".sv"))]
    tb=[x for x in all_files if x.startswith("tb/") and x.endswith((".v",".sv"))]
    if not rtl: raise HTTPException(400,"no RTL source files found under rtl/")
    if not tb: raise HTTPException(400,"no testbench source files found under tb/")
    plan=[("lint",rtl,f.top),("simulate",rtl+tb,cfg.get("tb_top") or f.top),("synthesize",rtl,f.top),("verify_netlist",tb,f.top)]
    results=[]
    for stage, sources, top in plan:
        try: result=_run(pid,RunReq(stage=stage,top=top,sources=sources))
        except HTTPException as exc:
            results.append({"stage":stage,"status":"failed","error":exc.detail}); break
        results.append({"stage":stage,"status":result["status"],"id":result["id"],"metrics":result["metrics"],"log":result["log"]})
        if result["status"]!="success": break
    return {"status":"success" if len(results)==len(plan) and all(x["status"]=="success" for x in results) else "failed","stages":results}


@app.post("/projects/{pid}/physical-design")
def start_physical_design(pid:int, request:PhysicalReq):
    """Launch SKY130HD OpenROAD-flow-scripts in Docker without blocking the API."""
    row=project(pid); root=Path(row["path"]).resolve()
    try: cfg=json.loads((root/"project.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): raise HTTPException(400,"project.json is missing or invalid")
    rtl=request.rtl_sources or [x for x in files(pid) if x.startswith("rtl/") and x.lower().endswith((".v",".sv"))]
    try:
        result=physical.launch(pid,root,request.top,rtl,cfg,request.sdc,request.image)
        return result
    except (ValueError,RuntimeError) as exc: raise HTTPException(400,str(exc)) from exc

@app.get("/runs/{rid}/physical-status")
def physical_status(rid:int):
    row,run_dir,data=_run_manifest_path(rid)
    if row["stage"]!="pnr": raise HTTPException(400,"run is not a physical-design run")
    log_path=run_dir/"run.log"
    log=log_path.read_text(encoding="utf-8",errors="replace") if log_path.exists() else ""
    return {"run":dict(row),"status":row["status"],"current_stage":data.get("current_stage","starting"),
            "stages":data.get("stages",[]),"metrics":data.get("metrics",{}),"artifacts":data.get("artifacts",[]),
            "log":log[-30000:],"manifest":data}

@app.get("/runs/{rid}/manifest")
def manifest(rid:int):
    with db.conn() as c: row=c.execute("SELECT run_dir FROM runs WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"run not found")
    p=Path(row["run_dir"])/"manifest.json"
    if not p.is_file(): raise HTTPException(404,"manifest missing")
    return json.loads(p.read_text(encoding="utf-8"))

@app.get("/runs/{rid}/manifest/download")
def download_manifest(rid:int):
    _, run_dir, _ = _run_manifest_path(rid)
    path = run_dir / "manifest.json"
    return FileResponse(path, filename="manifest.json", media_type="application/json")
@app.post("/runs/{rid}/reproduce")
def reproduce(rid:int):
    with db.conn() as c: row=c.execute("SELECT project_id FROM runs WHERE id=?",(rid,)).fetchone()
    if not row: raise HTTPException(404,"run not found")
    m=manifest(rid); root=Path(project(row["project_id"])["path"])
    drift=[r for r,h in m["sources"].items() if not (root/r).is_file() or hashlib.sha256((root/r).read_bytes()).hexdigest()!=h]
    result=_run(row["project_id"],RunReq(stage=m["stage"],top=m["top"],sources=list(m["sources"])))
    return {**result,"source_drift":drift,"original_tools":m["tools"],"reproduction_note":"Current settings and current project configuration are used; this is not a bit-for-bit environment restore."}
@app.get("/compare/{a}/{b}")
def compare(a:int,b:int):
    ma,mb=manifest(a)["metrics"],manifest(b)["metrics"]
    return {k:{"a":ma.get(k),"b":mb.get(k)} for k in sorted(set(ma)|set(mb))}
@app.get("/projects/{pid}/export")
def export(pid:int):
    import shutil,tempfile
    root=Path(project(pid)["path"])
    z=shutil.make_archive(str(Path(tempfile.mkdtemp())/root.name),"zip",root)
    return FileResponse(z,filename=root.name+".zip")


