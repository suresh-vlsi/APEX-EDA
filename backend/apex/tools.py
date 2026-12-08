"""EDA tool discovery with version probes and stage capability metadata."""
import shutil
import subprocess

# Executable -> version arguments. Empty tuple means presence-only probe.
TOOLS = {
    "iverilog": ("-V",), "vvp": ("-V",), "verilator": ("--version",),
    "yosys": ("-V",), "sta": ("-version",), "openroad": ("-version",),
    "librelane": ("--version",), "gtkwave": ("--version",),
    "klayout": ("-v",), "magic": ("--version",), "netgen": (), "docker": ("--version",),
}

STAGE_REQUIREMENTS = {
    "lint": ("verilator",),
    "simulate": ("iverilog", "vvp"),
    "synthesize": ("yosys",),
    "verify_netlist": ("iverilog", "vvp"),
    "sta": ("sta",),
    "pnr": ("librelane", "openroad"),
    "drc": ("klayout",),
}

def version(name):
    if name not in TOOLS:
        return None
    args = TOOLS[name]
    try:
        r = subprocess.run([name, *args], capture_output=True, text=True, timeout=10)
        value = (r.stdout or r.stderr).strip()
        return value.splitlines()[0] if value else None
    except Exception:
        return None

def detect():
    out = []
    for name, args in TOOLS.items():
        path = shutil.which(name)
        out.append({"name": name, "found": bool(path), "path": path,
                    "version": version(name) if path and args else None})
    return out

def stage_status(stages):
    detected = {item["name"]: item for item in detect()}
    result = {}
    for stage in stages:
        required = STAGE_REQUIREMENTS.get(stage, ())
        missing = [name for name in required if not detected.get(name, {}).get("found")]
        result[stage] = {"required_tools": list(required), "missing_tools": missing,
                         "ready": not missing}
    return result
