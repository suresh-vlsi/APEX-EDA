import os
from pathlib import Path

import uvicorn

# Use a dedicated Windows application-data directory.
local_app_data = Path(
    os.environ.get(
        "LOCALAPPDATA",
        str(Path.home() / "AppData" / "Local")
    )
)

os.environ.setdefault(
    "APEX_DATA_DIR",
    str(local_app_data / "APEX EDA")
)

HOST = "127.0.0.1"
PORT = 8766

from apex.main import app

if __name__ == "__main__":
    uvicorn.run(
        app,
        host=HOST,
        port=PORT,
        log_level="info"
    )
