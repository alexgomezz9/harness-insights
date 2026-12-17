"""Build and smoke-test a portable download on the host OS."""

import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from server import ASSETS


ROOT = Path(__file__).resolve().parents[1]
NAME = "Harness Insights"


def build(output):
    mac = sys.platform == "darwin"
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64"}[machine]
    target = ("macos" if mac else "windows") + "-" + arch
    with TemporaryDirectory(prefix="harness-build-") as directory:
        work = Path(directory)
        args = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir",
            "--name", NAME, "--specpath", str(work), "--workpath", str(work / "work"),
            "--distpath", str(work / "dist"), "--add-data", f"{ROOT / 'vendor'}:vendor",
        ]
        if not mac:
            args.extend(["--icon", str(ROOT / "insights.ico")])
        for asset in ASSETS:
            if not asset.startswith("vendor/"):
                args.extend(["--add-data", f"{ROOT / asset}:."])
        subprocess.run([*args, str(ROOT / "server.py")], cwd=ROOT, check=True)

        bundle = work / "dist" / NAME
        if mac:
            runtime = work / "runtime"
            bundle.rename(runtime)
            bundle.mkdir()
            runtime.rename(bundle / "app")
            start = bundle / "Start Harness Insights.command"
            start.write_text(
                '#!/bin/sh\nset -e\ncd "$(dirname "$0")"\nexec "./app/Harness Insights" "$@"\n',
                encoding="utf-8",
            )
            start.chmod(0o755)
            executable = start
        else:
            executable = bundle / (NAME + ".exe")
        for doc in ("README.md", "RESEARCH.md"):
            shutil.copyfile(ROOT / doc, bundle / doc)
        print(f"Checking packaged launcher: {target}", flush=True)
        subprocess.run([sys.executable, "-B", "checks/smoke.py", str(executable)],
                       cwd=ROOT, check=True, timeout=25)

        print(f"Creating release archive: {target}", flush=True)
        output.mkdir(parents=True, exist_ok=True)
        name = f"HarnessInsights-{target}"
        if mac:
            # Keep executable modes and the Python framework's symbolic links.
            with tarfile.open(output / f"{name}.tar.gz", "w:gz") as archive:
                archive.add(bundle, arcname=NAME)
        else:
            shutil.make_archive(str(output / name), "zip", bundle.parent, bundle.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("release"))
    args = parser.parse_args()
    if sys.platform not in ("win32", "darwin"):
        parser.error("Build on Windows or macOS.")
    build(args.output.resolve())
