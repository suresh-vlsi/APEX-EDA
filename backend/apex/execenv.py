"""Execution providers for native Linux/Windows, WSL2 and Docker."""
import json, os, re, shutil
from pathlib import Path, PurePosixPath
SET = Path.home() / ".apex-eda" / "settings.json"
DEFAULT = {"mode": "native", "docker_image": "efabless/openlane:latest", "pdk_root": os.environ.get("PDK_ROOT", ""), "wsl_distribution": "Ubuntu"}

def load():
    try:
        data=json.loads(SET.read_text(encoding="utf-8"))
        return {**DEFAULT, **data}
    except (OSError, ValueError, TypeError):
        return dict(DEFAULT)

def save(s):
    mode=s.get("mode", "native")
    if mode not in ("native", "wsl", "docker"):
        raise ValueError("mode must be native, wsl or docker")
    data={**DEFAULT, **s, "mode":mode}
    SET.parent.mkdir(parents=True, exist_ok=True)
    tmp=SET.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(SET)
    return data

def to_wsl(p):
    value=str(p)
    m=re.match(r"^([A-Za-z]):[\\/](.*)$", value)
    if m:
        return f"/mnt/{m.group(1).lower()}/{m.group(2).replace(chr(92), '/') }"
    return value.replace("\\", "/")

def _docker_path(p):
    value=str(Path(p).resolve())
    m=re.match(r"^([A-Za-z]):\\(.*)$", value)
    if m:
        return f"/{m.group(1).lower()}/{m.group(2).replace(chr(92), '/') }"
    return value

def wrap(cmd, cwd, root):
    """Return argv only; never invoke a shell. Paths are translated per provider."""
    s=load(); cmd=[str(c) for c in cmd]
    if s["mode"] == "wsl":
        distro=s.get("wsl_distribution") or "Ubuntu"
        return ["wsl.exe", "-d", distro, "--cd", to_wsl(cwd), "--exec", *[to_wsl(c) for c in cmd]]
    if s["mode"] == "docker":
        host=_docker_path(root)
        guest="/workspace"
        translated=[]
        root_abs=str(Path(root).resolve())
        for arg in cmd:
            a=str(arg)
            if a == root_abs or a.startswith(root_abs + os.sep):
                a=guest + a[len(root_abs):].replace(os.sep, "/")
            translated.append(a)
        work=guest + str(Path(cwd).resolve())[len(root_abs):].replace(os.sep, "/")
        return ["docker", "run", "--rm", "-v", f"{host}:{guest}", "-w", work, s["docker_image"], *translated]
    return cmd

def pdks():
    raw=load().get("pdk_root") or os.environ.get("PDK_ROOT", "")
    if not raw: return []
    root=Path(raw).expanduser()
    names=["sky130A", "sky130B", "gf180mcuD", "gf180mcuC", "ihp-sg13g2"]
    return [{"name":n, "path":str(root/n)} for n in names if (root/n).is_dir()]
