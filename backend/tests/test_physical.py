import json
from pathlib import Path
import pytest
from apex.physical import _write_config, _artifacts, _metrics

def test_write_openroad_config_uses_only_project_rtl(tmp_path):
    root=tmp_path/'counter'; (root/'rtl').mkdir(parents=True); (root/'constraints').mkdir()
    (root/'rtl/counter.v').write_text('module counter; endmodule')
    (root/'constraints/counter.sdc').write_text('create_clock -period 10 [get_ports clk]')
    run=root/'runs'/'run-1'; run.mkdir(parents=True)
    nick=_write_config(root,run,'counter',['rtl/counter.v'],{},'constraints/counter.sdc')
    cfg=(run/'config.mk').read_text()
    assert nick=='counter'
    assert 'DESIGN_NAME = counter' in cfg
    assert 'VERILOG_FILES = /work/project/rtl/counter.v' in cfg
    assert 'SDC_FILE = /work/project/constraints/counter.sdc' in cfg

def test_write_config_rejects_rtl_path_escape(tmp_path):
    root=tmp_path/'counter'; root.mkdir(); outside=tmp_path/'outside.v'; outside.write_text('module x; endmodule')
    run=root/'run'; run.mkdir()
    with pytest.raises(ValueError): _write_config(root,run,'x',['../outside.v'],{},'constraints/a.sdc')

def test_metrics_reads_final_timing_summary(tmp_path):
    report=tmp_path/'orfs-work/reports/sky130hd/counter/base'; report.mkdir(parents=True)
    (report/'6_finish.rpt').write_text('worst slack max 8.66\ncore_clk period_min = 1.34 fmax = 748.40\n')
    m=_metrics(tmp_path,'counter')
    assert m['worst_slack_ns']==8.66
    assert m['min_period_ns']==1.34


def test_manifest_writer_produces_complete_json_atomically(tmp_path):
    from apex.physical import _save_manifest
    path = tmp_path / "manifest.json"
    payload = {"status": "running", "stages": [{"id": "synth", "status": "running"}]}
    _save_manifest(path, payload)
    assert json.loads(path.read_text()) == payload
    assert not path.with_name("manifest.json.tmp").exists()


def test_stage_progression_never_moves_backwards():
    from apex.physical import _advance_stage, STAGES
    manifest = {"stages": [{"id": key, "label": label, "status": "pending"} for key, label in STAGES]}
    _advance_stage(manifest, "place")
    _advance_stage(manifest, "floorplan")
    assert manifest["current_stage"] == "place"
    states = {item["id"]: item["status"] for item in manifest["stages"]}
    assert states["synth"] == "completed"
    assert states["floorplan"] == "completed"
    assert states["place"] == "running"
    assert states["cts"] == "pending"


def test_stage_parser_identifies_floorplan_pdn_failure():
    from apex.physical import _stage_from_line
    assert _stage_from_line("2_4_floorplan_pdn.tcl") == "floorplan"
    assert _stage_from_line("[ERROR PDN-0185] Insufficient width") == "floorplan"
    assert _stage_from_line("3_3_place_gp.tcl") == "place"
    assert _stage_from_line("5_2_route.log") == "route"
    assert _stage_from_line("6_1_merge.gds") == "gds"


def test_physical_artifacts_include_reports_and_layout(tmp_path):
    from apex.physical import _artifacts
    run = tmp_path / "run"
    nick = "counter"
    base = run / "orfs-work/results/sky130hd/counter/base"
    reports = run / "orfs-work/reports/sky130hd/counter/base"
    base.mkdir(parents=True)
    reports.mkdir(parents=True)
    (run / "config.mk").write_text("export CORE_UTILIZATION = 20")
    for name in ("6_final.gds", "6_final.def", "6_final.odb"):
        (base / name).write_text(name)
    for name in ("6_finish.rpt", "5_route_drc.rpt", "5_global_route.rpt", "4_cts_final.rpt", "synth_stat.txt"):
        (reports / name).write_text(name)
    found = _artifacts(run, nick)
    assert "6_final.gds" in found
    assert "6_finish.rpt" in found
    assert "5_route_drc.rpt" in found
    assert "config.mk" in found
    assert (run / "6_final.odb").read_text() == "6_final.odb"
