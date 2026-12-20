# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import atexit
import functools
import http.server
import os
import threading
import urllib.parse
import webbrowser

IGNORED_DIRS = {
    ".git", ".ucode", "node_modules", "__pycache__", ".venv", "venv", "env",
    ".next", ".freebuff",
}
PREFERRED_FOLDERS = ("public", "site", "website", "www", "dist", "build", "out", "app")
HTML_EXTENSIONS = (".html", ".htm")
UI_EXTENSIONS = (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro")
WEB_EXTENSIONS = (".html", ".htm", ".css", ".js", ".mjs", ".jsx", ".tsx", ".vue", ".svelte", ".astro")
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".wasm": "application/wasm",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
}


class PreviewError(Exception):
    pass


class _Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map, **CONTENT_TYPES)

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


_state = {"server": None, "thread": None, "folder": None, "page": None, "url": None}
_lock = threading.Lock()


def find_site(root, sub=None):
    base = os.path.abspath(root)
    if sub:
        target = os.path.abspath(os.path.join(base, sub))
        try:
            inside = os.path.commonpath([base, target]) == base
        except ValueError:
            inside = False
        if not inside:
            raise PreviewError("Preview folder must be inside the project folder.")
        if not os.path.isdir(target):
            raise PreviewError('No folder named "' + str(sub) + '" in this project.')
        return _locate(target)
    return _locate(base)


def _entry(folder, names):
    for name in names:
        if name.lower() in ("index.html", "index.htm"):
            return name
    return names[0]


def _locate(base):
    folders = {}
    try:
        for folder, dirs, names in os.walk(base):
            dirs[:] = sorted(name for name in dirs if name not in IGNORED_DIRS and not name.startswith("."))
            rel = os.path.relpath(folder, base)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth >= 2:
                dirs[:] = []
            pages = sorted(name for name in names if name.lower().endswith(HTML_EXTENSIONS))
            if pages:
                folders[folder] = pages
    except OSError:
        return None
    if not folders:
        return None
    if base in folders:
        return {"folder": base, "page": _entry(base, folders[base])}
    candidates = []
    for folder, pages in folders.items():
        rel = os.path.relpath(folder, base)
        parts = [part.lower() for part in rel.split(os.sep)]
        has_index = 0 if _entry(folder, pages).lower().startswith("index.") else 1
        rank = len(PREFERRED_FOLDERS)
        for index, name in enumerate(PREFERRED_FOLDERS):
            if name in parts:
                rank = index
                break
        candidates.append((has_index, rank, rel.count(os.sep), rel, folder, pages))
    candidates.sort(key=lambda item: item[:4])
    _, _, _, _, folder, pages = candidates[0]
    return {"folder": folder, "page": _entry(folder, pages)}


def changed_web(before, after):
    before = before or {}
    after = after or {}
    for key in set(before) | set(after):
        if before.get(key) != after.get(key) and key.lower().endswith(WEB_EXTENSIONS):
            return True
    return False


def _public():
    return {"url": _state["url"], "folder": _state["folder"], "page": _state["page"]}


def url():
    server = _state["server"]
    thread = _state["thread"]
    if server is None or thread is None or not thread.is_alive():
        return None
    return _state["url"]


def start(root, sub=None):
    info = find_site(root, sub)
    if info is None:
        raise PreviewError("No HTML page found. Build a website first, or give a folder: /preview <folder>.")
    with _lock:
        server = _state["server"]
        thread = _state["thread"]
        if server is not None and thread is not None and thread.is_alive() \
                and _state["folder"] == info["folder"] and _state["page"] == info["page"]:
            return _public()
        _stop_locked()
        handler = functools.partial(_Handler, directory=info["folder"])
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        except OSError as err:
            raise PreviewError("Could not start the preview server: " + str(err))
        server.daemon_threads = True
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        page = info["page"]
        suffix = "/" if page.lower().startswith("index.") else "/" + urllib.parse.quote(page)
        _state.update(
            server=server, thread=thread, folder=info["folder"], page=page,
            url="http://127.0.0.1:" + str(port) + suffix,
        )
        return _public()


def _stop_locked():
    server = _state["server"]
    thread = _state["thread"]
    if server is None:
        return False
    _state.update(server=None, thread=None, folder=None, page=None, url=None)
    try:
        server.shutdown()
    except Exception:
        pass
    try:
        server.server_close()
    except Exception:
        pass
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2)
    return True


def stop():
    with _lock:
        return _stop_locked()


def open_browser(address):
    return webbrowser.open(address)


atexit.register(stop)
