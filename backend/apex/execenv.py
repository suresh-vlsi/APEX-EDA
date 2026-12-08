"""Execution providers for native Linux/Windows, WSL2 and Docker."""
import json
import os
import re
from pathlib import Path

DATA_DIR = Path(
    os.environ.get(
        "APEX_DATA_DIR",
        Path.home() / ".apex-eda"
    )
).expanduser()

SET = DATA_DIR / "settings.json"

DEFAULT = {
    "mode": "native",
    "docker_image": "efabless/openlane:latest",
    "pdk_root": os.environ.get("PDK_ROOT", ""),
    "wsl_distribution": "Ubuntu",
}


def load():
    try:
        data = json.loads(SET.read_text(encoding="utf-8"))
        return {**DEFAULT, **data}
    except (OSError, ValueError, TypeError):
        return dict(DEFAULT)


def save(s):
    mode = s.get("mode", "native")

    if mode not in ("native", "wsl", "docker"):
        raise ValueError("mode must be native, wsl or docker")

    data = {**DEFAULT, **s, "mode": mode}

    SET.parent.mkdir(parents=True, exist_ok=True)

    tmp = SET.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8"
    )
    tmp.replace(SET)

    return data


def to_wsl(p):
    value = str(p)
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", value)

    if match:
        drive = match.group(1).lower()
        path = match.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{path}"

    return value.replace("\\", "/")


def _docker_path(p):
    value = str(Path(p).resolve())
    match = re.match(r"^([A-Za-z]):\\(.*)$", value)

    if match:
        drive = match.group(1).lower()
        path = match.group(2).replace("\\", "/")
        return f"/{drive}/{path}"

    return value


def wrap(cmd, cwd, root):
    """Return argv only; never invoke a shell."""
    settings = load()
    cmd = [str(c) for c in cmd]

    if settings["mode"] == "wsl":
        distro = settings.get("wsl_distribution") or "Ubuntu"

        return [
            "wsl.exe",
            "-d",
            distro,
            "--cd",
            to_wsl(cwd),
            "--exec",
            *[to_wsl(c) for c in cmd],
        ]

    if settings["mode"] == "docker":
        host = _docker_path(root)
        guest = "/workspace"
        translated = []

        root_abs = str(Path(root).resolve())

        for arg in cmd:
            value = str(arg)

            if value == root_abs or value.startswith(root_abs + os.sep):
                value = guest + value[len(root_abs):].replace(os.sep, "/")

            translated.append(value)

        work = (
            guest
            + str(Path(cwd).resolve())[len(root_abs):].replace(os.sep, "/")
        )

        return [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{host}:{guest}",
            "-w",
            work,
            settings["docker_image"],
            *translated,
        ]

    return cmd


def pdks():
    raw = load().get("pdk_root") or os.environ.get("PDK_ROOT", "")

    if not raw:
        return []

    root = Path(raw).expanduser()

    names = [
        "sky130A",
        "sky130B",
        "gf180mcuD",
        "gf180mcuC",
        "ihp-sg13g2",
    ]

    return [
        {"name": name, "path": str(root / name)}
        for name in names
        if (root / name).is_dir()
    ]
