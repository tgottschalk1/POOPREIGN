"""Start MSBuild with normalized Windows environment variable names."""
import os
from pathlib import Path
import subprocess

environment = {key.upper(): value for key, value in os.environ.items()}
raise SystemExit(subprocess.call(
    ["cmd.exe", "/d", "/c", "tools\\build.bat"],
    cwd=Path(__file__).resolve().parent.parent, env=environment))
