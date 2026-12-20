# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")
ICON = os.path.join(ROOT, "favicon.ico")
DATA_DIRS = ("UCode", "skills", "system", "abliterations")
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache"}
MAIN = "from ucode import main\n\nif __name__ == \"__main__\":\n    raise SystemExit(main() or 0)\n"


def _add_entry(bundle, arcname, data):
    info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    bundle.writestr(info, data)


def _has_files(folder):
    for _current, _dirs, names in os.walk(folder):
        if any(not name.startswith(".") for name in names):
            return True
    return False


def _collect():
    files = [(os.path.join(ROOT, "ucode.py"), "ucode.py")]
    if os.path.isfile(ICON):
        files.append((ICON, "favicon.ico"))
    for base in ("src",) + DATA_DIRS:
        start = os.path.join(ROOT, base)
        for folder, dirs, names in os.walk(start):
            dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS)
            for name in sorted(names):
                if base == "src" and not name.endswith(".py"):
                    continue
                full = os.path.join(folder, name)
                files.append((full, os.path.relpath(full, ROOT).replace(os.sep, "/")))
    return files


def build_unix(target=None):
    target = target or os.path.join(DIST, "U-Code")
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, "wb") as out:
        out.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
            _add_entry(bundle, "__main__.py", MAIN.encode("utf-8"))
            for full, arcname in _collect():
                with open(full, "rb") as file:
                    _add_entry(bundle, arcname, file.read())
    try:
        os.chmod(target, 0o755)
    except OSError:
        pass
    return target


def windows_args(work):
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
        "--name", "U-Code", "--distpath", DIST, "--workpath", work, "--specpath", work,
    ]
    if os.path.isfile(ICON):
        args += ["--icon", ICON]
    for name in DATA_DIRS:
        folder = os.path.join(ROOT, name)
        if name == "abliterations" and not _has_files(folder):
            continue
        args += ["--add-data", folder + os.pathsep + name]
    args.append(os.path.join(ROOT, "ucode.py"))
    return args


def build_windows():
    if os.name != "nt":
        raise SystemExit("Build the Windows executable on Windows.")
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        raise SystemExit("PyInstaller is not installed. Run: python -m pip install pyinstaller")
    os.makedirs(DIST, exist_ok=True)
    work = tempfile.mkdtemp(prefix="ucode-build-")
    try:
        done = subprocess.run(windows_args(work), cwd=ROOT)
        if done.returncode != 0:
            raise SystemExit("PyInstaller failed with exit code " + str(done.returncode))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return os.path.join(DIST, "U-Code.exe")


def main(argv=None):
    targets = {arg.lower() for arg in (sys.argv[1:] if argv is None else argv)}
    if not targets:
        targets = {"unix"} | ({"windows"} if os.name == "nt" else set())
    if "all" in targets:
        targets = {"unix", "windows"}
    if targets - {"unix", "windows"}:
        print("Usage: python build.py [unix] [windows]")
        return 2
    if "unix" in targets:
        print("Built " + os.path.relpath(build_unix(), ROOT) + " (macOS and Linux)")
    if "windows" in targets:
        print("Built " + os.path.relpath(build_windows(), ROOT) + " (Windows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
