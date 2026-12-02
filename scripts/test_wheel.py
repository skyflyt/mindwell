"""Install the built wheel in a clean native environment and run the smoke test."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    wheel, = (root / "dist").glob("*.whl")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "venv", tmp], check=True)
        python = Path(tmp) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run([python, "-m", "pip", "install", "--no-deps", wheel], check=True)
        subprocess.run([python, root / "scripts/release_smoke.py"], cwd=tmp, check=True)


if __name__ == "__main__":
    main()
