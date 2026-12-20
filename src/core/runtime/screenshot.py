# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import atexit
import base64
import html
import os
import shutil
import subprocess
import sys
import tempfile

SIZES = ((320, 568), (768, 1024), (1280, 800))
TIMEOUT = 20
LOCAL_PREFIXES = ("http://127.0.0.1:", "http://localhost:")
MAX_SHOT_BYTES = 4 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_state = {"dir": None, "gallery": None}


def _candidate_paths():
    paths = []
    names = ("google-chrome", "chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge", "brave-browser")
    if os.name == "nt":
        roots = [
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ]
        for root in roots:
            if not root:
                continue
            paths += [
                os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(root, "Chromium", "Application", "chrome.exe"),
                os.path.join(root, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            ]
    elif sys.platform == "darwin":
        for folder in ("Google Chrome.app/Contents/MacOS/Google Chrome",
                       "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                       "Chromium.app/Contents/MacOS/Chromium",
                       "Brave Browser.app/Contents/MacOS/Brave Browser"):
            paths.append(os.path.join("/Applications", folder))
    for name in names:
        found = shutil.which(name)
        if found:
            paths.append(found)
    return paths


def find_browser():
    seen = set()
    for path in _candidate_paths():
        if not path:
            continue
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        if os.path.isfile(path):
            return path
    return None


def _fresh_dir():
    cleanup()
    folder = tempfile.mkdtemp(prefix="ucode-shots-")
    _state["dir"] = folder
    return folder


def cleanup():
    folder = _state.get("dir")
    _state["dir"] = None
    _state["gallery"] = None
    if folder:
        shutil.rmtree(folder, ignore_errors=True)


def last_gallery():
    target = _state.get("gallery")
    return target if target and os.path.isfile(target) else None


def _valid(path):
    try:
        if os.path.getsize(path) < len(PNG_MAGIC):
            return False
        with open(path, "rb") as file:
            return file.read(len(PNG_MAGIC)) == PNG_MAGIC
    except OSError:
        return False


def _shoot(browser, address, width, height, path, profile, timeout):
    flags = [
        "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
        "--disable-extensions", "--disable-background-networking", "--force-device-scale-factor=1",
        "--user-data-dir=" + profile, "--window-size=" + str(width) + "," + str(height),
        "--virtual-time-budget=2500", "--screenshot=" + path,
    ]
    try:
        for mode in ("--headless=new", "--headless"):
            try:
                os.remove(path)
            except OSError:
                pass
            try:
                subprocess.run(
                    [browser, mode] + flags + [address],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                return "timeout"
            except OSError:
                return "fail"
            if _valid(path):
                return "ok"
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return "fail"


def capture(address, sizes=SIZES, timeout=TIMEOUT):
    if not isinstance(address, str) or not address.startswith(LOCAL_PREFIXES):
        return {"shots": [], "error": "Screenshots only work with a local preview address on 127.0.0.1."}
    browser = find_browser()
    if not browser:
        return {"shots": [], "error": "No Chrome or Edge browser found."}
    folder = _fresh_dir()
    shots = []
    for width, height in sizes:
        path = os.path.join(folder, "shot-" + str(width) + ".png")
        profile = os.path.join(folder, "profile-" + str(width))
        status = _shoot(browser, address, width, height, path, profile, timeout)
        if status == "ok":
            shots.append({"width": width, "height": height, "path": path})
        elif status == "timeout":
            break
    if not shots:
        return {"shots": [], "error": "The browser did not save a screenshot."}
    return {"shots": shots, "error": ""}


def read_data(path):
    try:
        if os.path.getsize(path) > MAX_SHOT_BYTES:
            return ""
        with open(path, "rb") as file:
            return base64.b64encode(file.read()).decode("ascii")
    except OSError:
        return ""


def gallery(shots):
    if not shots:
        return ""
    folder = os.path.dirname(shots[0]["path"])
    target = os.path.join(folder, "gallery.html")
    items = []
    for shot in shots:
        name = os.path.basename(shot["path"])
        label = str(shot["width"]) + " x " + str(shot["height"]) + " pixels"
        items.append(
            "<figure><figcaption>" + html.escape(label) + "</figcaption>"
            '<img src="' + html.escape(name) + '" alt="Page at ' + html.escape(label) + '"></figure>'
        )
    page = (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<title>U-Code screenshots</title>\n"
        "<style>body{margin:0;padding:24px;background:#111;color:#eee;font-family:system-ui,sans-serif}"
        "h1{font-size:18px;font-weight:600;margin:0 0 16px}"
        "figure{margin:0 0 24px}figcaption{font-size:13px;color:#aaa;margin:0 0 6px}"
        "img{display:block;max-width:100%;height:auto;border:1px solid #333;background:#fff}</style>\n"
        "</head><body>\n<h1>U-Code page screenshots</h1>\n" + "\n".join(items) + "\n</body></html>\n"
    )
    try:
        with open(target, "w", encoding="utf-8") as file:
            file.write(page)
    except OSError:
        return ""
    _state["gallery"] = target
    return target


atexit.register(cleanup)
