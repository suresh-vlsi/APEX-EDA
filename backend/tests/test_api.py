import json, tempfile, uuid, pytest
from pathlib import Path
from fastapi.testclient import TestClient
from apex.main import app
from apex import db, execenv
c=TestClient(app)

def mk():
    parent=tempfile.mkdtemp()
    return c.post("/projects",json={"name":"t"+uuid.uuid4().hex[:8],"path":parent}).json()

def test_health(): assert c.get("/health").json()["version"]=="3.0.1"
def test_tools(): assert any(t["name"]=="yosys" for t in c.get("/tools").json())
def test_traversal_rejected():
    p=mk(); assert c.get(f"/projects/{p['id']}/file",params={"rel":"../../etc/passwd"}).status_code==400
def test_bad_top_rejected():
    p=mk(); assert c.post(f"/projects/{p['id']}/run",json={"stage":"synthesize","top":"x; rm","sources":[]}).status_code==400
def test_sta_needs_config():
    p=mk(); (Path(p["path"])/"rtl"/"x.v").write_text("module x; endmodule")
    r=c.post(f"/projects/{p['id']}/run",json={"stage":"sta","top":"x","sources":["rtl/x.v"]})
    assert r.status_code==400 and "liberty" in r.text
def test_export():
    p=mk(); assert c.get(f"/projects/{p['id']}/export").status_code==200
def test_create_existing_folder_conflict():
    parent=tempfile.mkdtemp(); Path(parent,"same").mkdir()
    assert c.post("/projects",json={"name":"same","path":parent}).status_code==409
def test_open_existing_is_idempotent():
    p=mk(); root=Path(p["path"])
    payload={"name":p["name"],"path":str(root)}
    a=c.post("/projects/open",json=payload); b=c.post("/projects/open",json=payload)
    assert a.status_code==200 and b.status_code==200 and a.json()["id"]==b.json()["id"]
def test_settings_reject_bad_mode(): assert c.put("/settings",json={"mode":"shell"}).status_code==400
def test_unique_run_directories_and_manifest(monkeypatch):
    from apex import runner
    p=mk(); root=Path(p["path"]); src=root/"rtl"/"counter.v"
    src.write_text("module counter; endmodule")
    monkeypatch.setattr(runner,"tools",type("T",(),{"version":staticmethod(lambda n:"test")})())
    monkeypatch.setattr(runner.execenv,"load",lambda:{"mode":"native"})
    monkeypatch.setattr(runner.execenv,"wrap",lambda cmd,cwd,root: ["python","-c","print('Number of cells: 3')"])
    monkeypatch.setattr(runner,"ADAPTERS",{"synthesize":lambda src,top,out,cfg:([["fake"]],["yosys"])})
    a=runner.run_stage(root,"synthesize",[src],"counter",{"name":"x"})
    b=runner.run_stage(root,"synthesize",[src],"counter",{"name":"x"})
    assert a[0]!=b[0]
    m=json.loads((a[0]/"manifest.json").read_text())
    assert m["schema_version"]==2 and m["sources"]["rtl/counter.v"] and m["execution"]["mode"]=="native"
def test_wsl_path_translation():
    assert execenv.to_wsl(r"C:\Users\test\design") == "/mnt/c/Users/test/design"
def test_source_outside_project_rejected():
    p=mk(); outside=Path(tempfile.mkstemp(suffix=".v")[1])
    r=c.post(f"/projects/{p['id']}/run",json={"stage":"simulate","top":"x","sources":[str(outside)]})
    assert r.status_code==400

def test_project_file_discovery_and_atomic_edit():
    p = mk()
    root = Path(p["path"])
    (root / "rtl" / "counter.v").write_text("module counter; endmodule\n")
    (root / "tb" / "counter_tb.sv").write_text("module counter_tb; endmodule\n")
    listed = c.get(f"/projects/{p['id']}/files")
    assert listed.status_code == 200
    assert "rtl/counter.v" in listed.json()
    assert "tb/counter_tb.sv" in listed.json()
    saved = c.put(f"/projects/{p['id']}/file", params={"rel": "rtl/counter.v"}, json={"content": "module counter; wire ready; endmodule\n"})
    assert saved.status_code == 200
    assert "wire ready" in (root / "rtl" / "counter.v").read_text()


def test_run_details_and_artifact_download():
    import time
    p = mk(); root = Path(p["path"]); run_dir = root / "runs" / "manual-test-run"
    run_dir.mkdir()
    (run_dir / "run.log").write_text("test log\n")
    (run_dir / "counter.vcd").write_text("$enddefinitions $end\n")
    manifest = {"schema_version": 2, "run_id": "manual-test-run", "stage": "simulate", "status": "success", "duration": 0.1, "metrics": {"pass": True}, "artifacts": ["run.log", "counter.vcd"]}
    (run_dir / "manifest.json").write_text(json.dumps(manifest))
    with db.conn() as con:
        cur = con.execute("INSERT INTO runs(project_id,stage,status,started,duration,run_dir) VALUES(?,?,?,?,?,?)", (p["id"], "simulate", "success", time.time(), 0.1, str(run_dir)))
        rid = cur.lastrowid
    details = c.get(f"/runs/{rid}/details")
    assert details.status_code == 200
    assert any(a["name"] == "counter.vcd" for a in details.json()["artifacts"])
    download = c.get(f"/runs/{rid}/artifacts/counter.vcd")
    assert download.status_code == 200 and "$enddefinitions" in download.text
    assert "attachment" in download.headers.get("content-disposition", "")
    manifest_download = c.get(f"/runs/{rid}/manifest/download")
    assert manifest_download.status_code == 200
    assert "attachment" in manifest_download.headers.get("content-disposition", "")
    assert manifest_download.json()["run_id"] == "manual-test-run"
    assert c.get(f"/runs/{rid}/artifacts/../manifest.json").status_code in (404, 422)

def test_waveform_open_reports_missing_vcd():
    import time
    p = mk(); root = Path(p["path"]); run_dir = root / "runs" / "no-vcd-run"
    run_dir.mkdir(); (run_dir / "run.log").write_text("no waveform")
    (run_dir / "manifest.json").write_text(json.dumps({"artifacts": ["run.log"]}))
    with db.conn() as con:
        cur = con.execute("INSERT INTO runs(project_id,stage,status,started,duration,run_dir) VALUES(?,?,?,?,?,?)", (p["id"], "simulate", "success", time.time(), 0.1, str(run_dir)))
        rid = cur.lastrowid
    response = c.post(f"/runs/{rid}/waveform/open")
    assert response.status_code == 404 and "no VCD waveform" in response.text


def test_project_explorer_file_and_folder_operations():
    p = mk()
    root = Path(p["path"])
    made_dir = c.post(f"/projects/{p['id']}/directories", json={"path": "ip/uart"})
    assert made_dir.status_code == 200
    made_file = c.post(f"/projects/{p['id']}/files", json={"path": "ip/uart/uart_tx.sv", "content": "module uart_tx; endmodule\\n"})
    assert made_file.status_code == 200
    assert (root / "ip/uart/uart_tx.sv").is_file()
    listed = c.get(f"/projects/{p['id']}/files").json()
    assert "ip/uart/uart_tx.sv" in listed
    renamed = c.post(f"/projects/{p['id']}/file/rename", json={"source": "ip/uart/uart_tx.sv", "destination": "ip/uart/uart_tx_core.sv"})
    assert renamed.status_code == 200
    assert not (root / "ip/uart/uart_tx.sv").exists()
    assert (root / "ip/uart/uart_tx_core.sv").is_file()
    deleted = c.delete(f"/projects/{p['id']}/file", params={"rel": "ip/uart/uart_tx_core.sv"})
    assert deleted.status_code == 200
    assert not (root / "ip/uart/uart_tx_core.sv").exists()


def test_project_explorer_rejects_unsafe_and_protected_paths():
    p = mk()
    assert c.post(f"/projects/{p['id']}/files", json={"path": "../outside.v", "content": ""}).status_code == 400
    assert c.post(f"/projects/{p['id']}/files", json={"path": "runs/evil.v", "content": ""}).status_code == 400
    assert c.delete(f"/projects/{p['id']}/file", params={"rel": "project.json"}).status_code == 400
    assert c.post(f"/projects/{p['id']}/file/rename", json={"source": "project.json", "destination": "rtl/project-copy.json"}).status_code == 400


def test_project_explorer_lists_empty_and_nested_directories():
    p = mk(); root = Path(p["path"])
    (root / "ip" / "uart").mkdir(parents=True)
    (root / "ip" / "empty_block").mkdir()
    response = c.get(f"/projects/{p['id']}/directories")
    assert response.status_code == 200
    assert set(response.json()) == {"rtl", "tb", "constraints", "ip", "ip/uart", "ip/empty_block"}
    assert "runs" not in response.json()


def test_project_explorer_directory_listing_excludes_symlink_escape():
    p = mk(); root = Path(p["path"])
    outside = Path(tempfile.mkdtemp())
    try:
        (root / "external_link").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege is unavailable")
        raise
    response = c.get(f"/projects/{p['id']}/directories")
    assert response.status_code == 200
    assert "external_link" not in response.json()


def test_full_flow_runs_post_synthesis_netlist_verification(monkeypatch):
    import apex.main as main
    p=mk(); root=Path(p["path"])
    (root/"rtl"/"counter.v").write_text("module counter; endmodule\n")
    (root/"tb"/"counter_tb.v").write_text("module counter_tb; endmodule\n")
    calls=[]
    def fake_run(pid, req):
        calls.append((req.stage, req.top, req.sources))
        return {"id":len(calls),"status":"success","metrics":{"pass":True},"log":"PASS"}
    monkeypatch.setattr(main,"_run",fake_run)
    response=c.post(f"/projects/{p['id']}/full-flow",json={"top":"counter"})
    assert response.status_code==200
    payload=response.json()
    assert payload["status"]=="success"
    assert [x["stage"] for x in payload["stages"]]==["lint","simulate","synthesize","verify_netlist"]
    assert calls[-1][0]=="verify_netlist" and calls[-1][2]==["tb/counter_tb.v"]


def test_verify_netlist_adapter_builds_iverilog_and_vvp_commands(tmp_path):
    from apex.adapters import verify_netlist
    root=tmp_path
    synth=root/"runs"/"001-synthesize"; synth.mkdir(parents=True)
    netlist=synth/"netlist.v"; netlist.write_text("module counter; endmodule")
    (synth/"manifest.json").write_text(json.dumps({"status":"success"}))
    tb=root/"tb"/"counter_tb.sv"; tb.parent.mkdir(); tb.write_text("module counter_tb; endmodule")
    out=root/"runs"/"002-verify_netlist"; out.mkdir()
    commands, tools=verify_netlist([tb],"counter",out,{"tb_top":"counter_tb"})
    assert tools==["iverilog","vvp"]
    assert commands[0][0]=="iverilog" and str(netlist) in commands[0]
    assert commands[1][0]=="vvp"


def test_verification_metrics_require_explicit_pass_marker():
    from apex.runner import metrics
    assert metrics("verify_netlist", "q=10\\nPASS\\n") == {"pass": True}
    assert metrics("verify_netlist", "q=10\\n") == {"pass": False}
    assert metrics("verify_netlist", "FAIL\\n") == {"pass": False}
    assert metrics("simulate", "PASS\\n") == {"pass": True}


def test_runner_marks_verify_netlist_failed_without_pass_marker(monkeypatch, tmp_path):
    from apex import runner
    root = tmp_path
    tb = root / "tb" / "counter_tb.v"
    tb.parent.mkdir(); tb.write_text("module counter_tb; endmodule\\n")
    monkeypatch.setattr(runner, "tools", type("T", (), {"version": staticmethod(lambda n: "test")})())
    monkeypatch.setattr(runner.execenv, "load", lambda: {"mode": "native"})
    monkeypatch.setattr(runner.execenv, "wrap", lambda cmd, cwd, root: cmd)
    monkeypatch.setattr(runner, "ADAPTERS", {"verify_netlist": lambda src, top, out, cfg: ([["fake-vvp"]], ["vvp"])})
    class Proc:
        stdout = "q=10\\n"
        stderr = ""
        returncode = 0
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: Proc())
    out, status, _, _, met = runner.run_stage(root, "verify_netlist", [tb], "counter", {})
    manifest = json.loads((out / "manifest.json").read_text())
    assert status == "failed"
    assert met["pass"] is False
    assert manifest["status"] == "failed"
    assert "no unambiguous PASS marker" in (out / "run.log").read_text()



def test_sta_adapter_requires_liberty_sdc_and_successful_synthesis(tmp_path):
    from apex.adapters import sta
    root=tmp_path
    synth=root/"runs"/"001-synthesize"; synth.mkdir(parents=True)
    (synth/"netlist.v").write_text("module counter; endmodule")
    (synth/"manifest.json").write_text(json.dumps({"status":"success"}))
    lib=root/"cells.lib"; lib.write_text("library(test) {}")
    sdc=root/"constraints"/"counter.sdc"; sdc.parent.mkdir(); sdc.write_text("create_clock -period 10 [get_ports clk]")
    out=root/"runs"/"002-sta"; out.mkdir()
    commands, needed=sta([],"counter",out,{"liberty":"cells.lib","sdc":"constraints/counter.sdc"})
    assert needed==["sta"]
    assert commands[0][:3]==["sta","-no_init","-exit"]
    script=(out/"sta.tcl").read_text()
    assert "read_liberty" in script and "read_sdc" in script
    assert "report_checks -path_delay max" in script
    assert "report_checks -path_delay min" in script
    assert "report_wns" in script and "report_tns" in script


def test_sta_rejects_missing_sdc(tmp_path):
    from apex.adapters import sta
    root=tmp_path
    lib=root/"cells.lib"; lib.write_text("library(test) {}")
    with pytest.raises(ValueError, match="sdc"):
        sta([],"counter",root/"runs"/"001-sta",{"liberty":"cells.lib"})


def test_synthesis_uses_liberty_mapping_when_configured(tmp_path):
    from apex.adapters import synthesize
    rtl=tmp_path/"counter.v"; rtl.write_text("module counter; endmodule")
    lib=tmp_path/"cells.lib"; lib.write_text("library(test) {}")
    out=tmp_path/"runs"/"001-synthesize"; out.mkdir(parents=True)
    commands, needed=synthesize([rtl],"counter",out,{"liberty":"cells.lib"})
    script=(out/"synth.ys").read_text()
    assert "synth -top counter -noabc" in script
    assert "dfflibmap -liberty" in script
    assert "abc -liberty" in script
    assert needed==["yosys"]


def test_sta_metrics_extract_setup_hold_and_negative_slack():
    from apex.runner import metrics
    text="""===== SETUP (MAX) =====
  8.7307 slack (MET)
===== HOLD (MIN) =====
  0.4972 slack (MET)
===== WNS / TNS =====
wns 0.00
tns 0.00
"""
    result=metrics("sta",text)
    assert result["setup_slack_ns"]==8.7307
    assert result["hold_slack_ns"]==0.4972
    assert result["wns"]==0.0 and result["tns"]==0.0
    assert result["report_complete"] is True
    assert result["tcl_errors"]==0


def test_sta_metrics_detects_tcl_error_and_incomplete_report():
    from apex.runner import metrics
    result=metrics("sta","Error: unsupported command\n")
    assert result["tcl_errors"]==1
    assert result["report_complete"] is False


def test_sta_adapter_omits_unsupported_commands(tmp_path):
    from apex.adapters import sta
    root=tmp_path
    synth=root/"runs"/"001-synthesize"; synth.mkdir(parents=True)
    (synth/"netlist.v").write_text("module counter; endmodule")
    (synth/"manifest.json").write_text(json.dumps({"status":"success"}))
    lib=root/"cells.lib"; lib.write_text("library(test) {}")
    sdc=root/"counter.sdc"; sdc.write_text("create_clock -period 10 [get_ports clk]")
    out=root/"runs"/"002-sta"; out.mkdir()
    sta([],"counter",out,{"liberty":"cells.lib","sdc":"counter.sdc"})
    script=(out/"sta.tcl").read_text()
    assert "report_checks -path_delay max" in script
    assert "report_checks -path_delay min" in script
    assert "report_wns" in script and "report_tns" in script
    assert "report_worst_slack" not in script
    assert "redirect" not in script


def test_runner_marks_sta_failed_on_tcl_error_even_with_zero_exit(monkeypatch,tmp_path):
    from apex import runner
    root=tmp_path/"project"; root.mkdir()
    source=root/"rtl.v"; source.write_text("module counter; endmodule")
    monkeypatch.setattr(runner,"tools",type("T",(),{"version":staticmethod(lambda n:"test")})())
    monkeypatch.setattr(runner.execenv,"load",lambda:{"mode":"native"})
    monkeypatch.setattr(runner.execenv,"wrap",lambda cmd,cwd,root:cmd)
    monkeypatch.setattr(runner,"ADAPTERS",{"sta":lambda src,top,out,cfg:([ ["fake-sta"] ],["sta"])})
    class Proc:
        returncode=0
        stdout="Error: unsupported command\n"
        stderr=""
    monkeypatch.setattr(runner.subprocess,"run",lambda *a,**k:Proc())
    out,status,_,_,met=runner.run_stage(root,"sta",[source],"counter",{})
    assert status=="failed"
    assert met["tcl_errors"]==1
    assert (out/"sta_report.txt").read_text()=="Error: unsupported command\n"
    assert json.loads((out/"manifest.json").read_text())["status"]=="failed"


def test_preflight_reports_missing_tools_and_config(monkeypatch):
    p=mk(); root=Path(p["path"])
    (root/"rtl"/"counter.v").write_text("module counter; endmodule\n")
    (root/"tb"/"counter_tb.v").write_text("module counter_tb; endmodule\n")
    monkeypatch.setattr("apex.main.tools.detect",lambda:[
        {"name":"verilator","found":True,"path":"/usr/bin/verilator","version":"test"},
        {"name":"iverilog","found":True,"path":"/usr/bin/iverilog","version":"test"},
        {"name":"vvp","found":True,"path":"/usr/bin/vvp","version":"test"},
        {"name":"yosys","found":True,"path":"/usr/bin/yosys","version":"test"},
        {"name":"sta","found":False,"path":None,"version":None},
        {"name":"librelane","found":False,"path":None,"version":None},
        {"name":"openroad","found":False,"path":None,"version":None},
        {"name":"klayout","found":False,"path":None,"version":None},
    ])
    response=c.post(f"/projects/{p['id']}/preflight",json={"top":"counter","stages":["lint","simulate","synthesize","verify_netlist","sta","pnr","drc"]})
    assert response.status_code==200
    payload=response.json()
    assert payload["ready"] is False
    by_stage={item["stage"]:item for item in payload["stages"]}
    assert by_stage["lint"]["ready"] is True
    assert by_stage["simulate"]["ready"] is True
    assert by_stage["synthesize"]["ready"] is True
    assert "sta" in by_stage["sta"]["missing_tools"]
    assert "librelane" in by_stage["pnr"]["missing_tools"]
    assert "librelane_config" in by_stage["pnr"]["missing_config"]
    assert "drc_script" in by_stage["drc"]["missing_config"]

def test_preflight_rejects_unknown_stage():
    p=mk()
    response=c.post(f"/projects/{p['id']}/preflight",json={"top":"counter","stages":["magic_flow"]})
    assert response.status_code==400

def test_preflight_rejects_invalid_top():
    p=mk()
    response=c.post(f"/projects/{p['id']}/preflight",json={"top":"bad top","stages":["lint"]})
    assert response.status_code==400


def test_new_project_metadata_uses_current_release_version():
    p=mk()
    cfg=json.loads((Path(p["path"])/"project.json").read_text())
    assert cfg["apex"]=="3.0.1"


def test_sta_metrics_classifies_liberty_warning_as_pass_with_warnings():
    from apex.runner import metrics
    text = """Warning: sky130.lib, line 31 default_operating_condition tt_025C_1v80 not found.
===== SETUP (MAX) =====
  8.7307 slack (MET)
===== HOLD (MIN) =====
  0.4972 slack (MET)
===== WNS / TNS =====
wns 0.00
tns 0.00
"""
    result=metrics("sta",text)
    assert result["report_complete"] is True
    assert result["warning_count"] == 1
    assert result["operating_condition_warnings"] == 1
    assert result["sta_classification"] == "pass_with_warnings"
    assert result["timing_violation"] is False


def test_sta_metrics_classifies_negative_slack_as_timing_violation():
    from apex.runner import metrics
    text = """===== SETUP (MAX) =====
  -0.125 slack (VIOLATED)
===== HOLD (MIN) =====
  0.250 slack (MET)
===== WNS / TNS =====
wns -0.125
tns -0.125
"""
    result=metrics("sta",text)
    assert result["report_complete"] is True
    assert result["timing_violation"] is True
    assert result["sta_classification"] == "timing_violation"


def test_sta_metrics_classifies_clean_report_as_pass():
    from apex.runner import metrics
    text = """===== SETUP (MAX) =====
  1.250 slack (MET)
===== HOLD (MIN) =====
  0.125 slack (MET)
===== WNS / TNS =====
wns 0.00
tns 0.00
"""
    assert metrics("sta",text)["sta_classification"] == "pass"


def test_sta_metrics_classifies_tcl_error_as_fail():
    from apex.runner import metrics
    text = """Error: unsupported command
===== SETUP (MAX) =====
  1.250 slack (MET)
===== HOLD (MIN) =====
  0.125 slack (MET)
===== WNS / TNS =====
wns 0.00
tns 0.00
"""
    assert metrics("sta",text)["sta_classification"] == "fail"


def test_verify_netlist_adds_sky130_functional_models(tmp_path):
    from apex.adapters import verify_netlist

    root = tmp_path
    synth = root / "runs" / "001-synthesize"
    synth.mkdir(parents=True)

    netlist = synth / "netlist.v"
    netlist.write_text(
        "module counter; sky130_fd_sc_hd__dfxtp_1 ff(); endmodule"
    )
    (synth / "manifest.json").write_text(json.dumps({"status": "success"}))

    model_dir = root / "pdk" / "verilog"
    model_dir.mkdir(parents=True)
    primitives = model_dir / "primitives.v"
    functional = model_dir / "sky130_fd_sc_hd.v"
    primitives.write_text("// primitive models")
    functional.write_text("// functional models")

    tb = root / "tb" / "counter_tb.v"
    tb.parent.mkdir()
    tb.write_text("module counter_tb; endmodule")

    out = root / "runs" / "002-verify_netlist"
    out.mkdir()

    commands, needed = verify_netlist(
        [tb], "counter", out,
        {
            "tb_top": "counter_tb",
            "simulation_models": [
                "pdk/verilog/primitives.v",
                "pdk/verilog/sky130_fd_sc_hd.v",
            ],
        },
    )

    compile_cmd = commands[0]
    assert needed == ["iverilog", "vvp"]
    assert "-DFUNCTIONAL" in compile_cmd
    assert str(primitives) in compile_cmd
    assert str(functional) in compile_cmd
    assert str(netlist) in compile_cmd
    assert commands[1][0] == "vvp"


def test_verify_netlist_rejects_sky130_without_models(tmp_path):
    from apex.adapters import verify_netlist

    root = tmp_path
    synth = root / "runs" / "001-synthesize"
    synth.mkdir(parents=True)

    netlist = synth / "netlist.v"
    netlist.write_text(
        "module counter; sky130_fd_sc_hd__dfxtp_1 ff(); endmodule"
    )
    (synth / "manifest.json").write_text(json.dumps({"status": "success"}))

    tb = root / "tb" / "counter_tb.v"
    tb.parent.mkdir()
    tb.write_text("module counter_tb; endmodule")

    out = root / "runs" / "002-verify_netlist"
    out.mkdir()

    with pytest.raises(ValueError, match="simulation_models"):
        verify_netlist([tb], "counter", out, {"tb_top": "counter_tb"})


