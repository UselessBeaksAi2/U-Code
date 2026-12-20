# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import html
import html.parser
import os
import re
import urllib.parse

from . import preview

IGNORED_DIRS = preview.IGNORED_DIRS
PAGE_EXTENSIONS = (".html", ".htm")
CSS_EXTENSIONS = (".css",)
JS_EXTENSIONS = (".js", ".mjs")
REMOTE_PREFIXES = ("http://", "https://", "//")
SKIP_PREFIXES = ("mailto:", "tel:", "javascript:", "data:", "blob:", "about:", "sms:", "ftp:")
LOAD_RELS = {
    "stylesheet", "preload", "prefetch", "icon", "shortcut", "apple-touch-icon",
    "mask-icon", "manifest", "modulepreload",
}
MEDIA_TAGS = ("script", "img", "source", "iframe", "audio", "video", "embed", "track", "input")
MAX_PAGES = 60
MAX_FILE_SIZE = 800 * 1024
MAX_REPORT_ISSUES = 40
ID_CALL_RE = re.compile(r"getElementById\s*\(\s*['\"]([^'\"]+)['\"]\s*\)")
QUERY_RE = re.compile(r"querySelector(?:All)?\s*\(\s*(['\"])(.*?)\1", re.S)
ID_SELECTOR_RE = re.compile(r"(?:^|[\s>+~,(])(?:[a-zA-Z][\w-]*)?#([A-Za-z][\w-]*)")
DATA_SELECTOR_RE = re.compile(r"\[(data-[A-Za-z0-9-]+)")
ATTR_CALL_RE = re.compile(r"getAttribute\s*\(\s*['\"](data-[^'\"]+)['\"]\s*\)")
DATASET_RE = re.compile(r"\bdataset\.([A-Za-z]\w*)")
DATASET_INDEX_RE = re.compile(r"\bdataset\[\s*['\"]([A-Za-z]\w*)['\"]\s*\]")
CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\(\s*)?['\"]?([^'\")\s;]+)", re.I)


class _Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = {}
        self.duplicates = []
        self.refs = []
        self.images = []
        self.anchors = []
        self.scripts = []
        self.styles = []
        self.data_attrs = set()
        self.viewport = False
        self._capture = None

    def handle_starttag(self, tag, attrs):
        found = {}
        for key, value in attrs:
            found[key.lower()] = value
        line = self.getpos()[0]
        ident = (found.get("id") or "").strip()
        if ident:
            if ident in self.ids:
                self.duplicates.append((ident, line))
            else:
                self.ids[ident] = line
        for key in found:
            if key.startswith("data-"):
                self.data_attrs.add(key)
        if tag == "meta" and (found.get("name") or "").lower() == "viewport":
            self.viewport = True
        if tag == "link":
            href = found.get("href")
            if href:
                self.refs.append((tag, "href", href, line, (found.get("rel") or "").lower()))
        if tag in MEDIA_TAGS:
            src = found.get("src")
            if src:
                self.refs.append((tag, "src", src, line, ""))
        if tag == "img":
            self.images.append((found.get("src") or "", "alt" in found, line))
            srcset = found.get("srcset") or ""
            if srcset and "data:" not in srcset.lower():
                for part in srcset.split(","):
                    piece = part.strip().split(" ")[0]
                    if piece:
                        self.refs.append((tag, "srcset", piece, line, ""))
        if tag in ("a", "area"):
            href = found.get("href")
            if href is not None:
                self.anchors.append((href, line))
                self.refs.append((tag, "href", href, line, ""))
        style = found.get("style")
        if style:
            self.styles.append((style, line))
        if tag == "style":
            self._capture = ("style", line, [])
        elif tag == "script" and "src" not in found:
            self._capture = ("script", line, [])

    def handle_endtag(self, tag):
        if self._capture and self._capture[0] == tag:
            self._flush()

    def handle_data(self, data):
        if self._capture:
            self._capture[2].append(data)

    def _flush(self):
        if not self._capture:
            return
        kind, line, parts = self._capture
        self._capture = None
        text = "".join(parts)
        if kind == "script":
            self.scripts.append((text, line))
        else:
            self.styles.append((text, line))

    def close(self):
        super().close()
        self._flush()


def _walk(root, extensions):
    found = []
    root = os.path.abspath(root)
    try:
        for folder, dirs, names in os.walk(root):
            dirs[:] = sorted(name for name in dirs if name not in IGNORED_DIRS and not name.startswith("."))
            rel = os.path.relpath(folder, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth >= 2:
                dirs[:] = []
            for name in sorted(names):
                if name.lower().endswith(extensions):
                    found.append(os.path.join(folder, name))
    except OSError:
        pass
    return found


def _rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _label(root):
    try:
        rel = os.path.relpath(root, os.getcwd())
    except ValueError:
        return root
    return "." if rel == "." else rel.replace(os.sep, "/")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read(MAX_FILE_SIZE)
    except OSError:
        return None


def _is_load(tag, rel_attr):
    if tag in ("a", "area"):
        return False
    if tag == "link":
        rels = set((rel_attr or "").split())
        return not rels or bool(rels & LOAD_RELS)
    return True


def _resolve(web_root, folder, ref):
    path = ref.replace("\\", "/")
    if path.startswith("/"):
        return os.path.normpath(os.path.join(web_root, path.lstrip("/")))
    return os.path.normpath(os.path.join(folder, path))


def _exists(target):
    return os.path.isfile(target) or os.path.isdir(target)


def _short(ref):
    ref = " ".join(str(ref).split())
    return ref if len(ref) <= 80 else ref[:77] + "..."


def _line(code, base, pos):
    return base + code.count("\n", 0, pos)


def _scan_js(display, base, code, all_ids, all_data_attrs, issues):
    seen_ids = set()
    seen_attrs = set()

    def missing_id(ident, pos):
        if ident and ident not in all_ids and ident not in seen_ids:
            seen_ids.add(ident)
            issues.append(display + ":" + str(_line(code, base, pos)) + ': script uses id "' + ident + '" but no page has that id')

    def missing_attr(attr, pos):
        attr = attr.lower()
        if attr and attr not in all_data_attrs and attr not in seen_attrs:
            seen_attrs.add(attr)
            issues.append(display + ":" + str(_line(code, base, pos)) + ": script uses [" + attr + "] but no element on any page has " + attr)

    for match in ID_CALL_RE.finditer(code):
        missing_id(match.group(1), match.start())
    for match in QUERY_RE.finditer(code):
        selector = match.group(2)
        for found in ID_SELECTOR_RE.finditer(selector):
            missing_id(found.group(1), match.start(2) + found.start())
        for found in DATA_SELECTOR_RE.finditer(selector):
            missing_attr(found.group(1), match.start(2) + found.start())
    for match in ATTR_CALL_RE.finditer(code):
        missing_attr(match.group(1), match.start())
    for pattern in (DATASET_RE, DATASET_INDEX_RE):
        for match in pattern.finditer(code):
            name = re.sub(r"([A-Z])", lambda item: "-" + item.group(1).lower(), match.group(1))
            missing_attr("data-" + name, match.start())


def _scan_css(display, base, code, root, web_root, folder, issues, seen_css):
    for pattern in (CSS_URL_RE, CSS_IMPORT_RE):
        for match in pattern.finditer(code):
            ref = html.unescape(match.group(2) if pattern is CSS_URL_RE else match.group(1)).strip()
            if not ref or ref.startswith("#") or ref.lower().startswith("data:"):
                continue
            line = _line(code, base, match.start())
            if ref.lower().startswith(REMOTE_PREFIXES):
                issues.append(display + ":" + str(line) + ': CSS loads "' + _short(ref) + '" from a remote URL')
                continue
            if ref.lower().startswith(SKIP_PREFIXES):
                continue
            clean = urllib.parse.unquote(ref.split("#", 1)[0].split("?", 1)[0])
            if not clean:
                continue
            target = _resolve(web_root, folder, clean)
            if not _exists(target):
                issues.append(display + ":" + str(line) + ': CSS url "' + _short(ref) + '" points to a missing file')
            elif target.lower().endswith(CSS_EXTENSIONS):
                _add_css(target, root, web_root, issues, seen_css)


def _add_css(target, root, web_root, issues, seen_css):
    key = os.path.normcase(os.path.abspath(target))
    if key in seen_css:
        return
    seen_css.add(key)
    code = _read(target)
    if code is not None:
        _scan_css(_rel(target, root), 1, code, root, web_root, os.path.dirname(target), issues, seen_css)


def check(root):
    root = os.path.abspath(root)
    issues = []
    try:
        info = preview.find_site(root)
    except preview.PreviewError:
        info = None
    if info is None:
        return {"pages": 0, "issues": issues, "web_root": root}
    web_root = info["folder"]
    pages = _walk(web_root, PAGE_EXTENSIONS)[:MAX_PAGES]
    if not pages:
        return {"pages": 0, "issues": issues, "web_root": web_root}
    all_ids = set()
    all_data_attrs = set()
    js_sources = []
    css_files = []
    seen_js = set()
    seen_css = set()
    for page in pages:
        display = _rel(page, root)
        text = _read(page)
        if text is None:
            issues.append(display + ": could not read the file")
            continue
        parser = _Parser()
        try:
            parser.feed(text)
            parser.close()
        except Exception:
            pass
        all_ids.update(parser.ids)
        all_data_attrs.update(parser.data_attrs)
        if not parser.viewport:
            issues.append(display + ':1: no <meta name="viewport"> tag, so the page will not scale on phones')
        for ident, line in parser.duplicates:
            issues.append(display + ":" + str(line) + ': duplicate id "' + ident + '"')
        folder = os.path.dirname(page)
        for tag, attr, value, line, rel_attr in parser.refs:
            ref = html.unescape(value or "").strip()
            if not ref or ref.lower().startswith(SKIP_PREFIXES):
                continue
            low = ref.lower()
            if low.startswith(REMOTE_PREFIXES):
                if _is_load(tag, rel_attr):
                    issues.append(display + ":" + str(line) + ": <" + tag + "> " + attr + ' loads "' + _short(ref) + '" from a remote URL')
                continue
            if ref.startswith("#"):
                continue
            clean = urllib.parse.unquote(ref.split("#", 1)[0].split("?", 1)[0])
            if not clean:
                continue
            target = _resolve(web_root, folder, clean)
            if not _exists(target):
                issues.append(display + ":" + str(line) + ": <" + tag + "> " + attr + ' "' + _short(ref) + '" points to a missing file')
                continue
            if target.lower().endswith(JS_EXTENSIONS):
                key = os.path.normcase(os.path.abspath(target))
                if key not in seen_js:
                    seen_js.add(key)
                    code = _read(target)
                    if code is not None:
                        js_sources.append((_rel(target, root), 1, code))
            elif target.lower().endswith(CSS_EXTENSIONS):
                css_files.append(target)
        for src, has_alt, line in parser.images:
            if not has_alt:
                issues.append(display + ":" + str(line) + ": <img> has no alt attribute" + (' ("' + _short(src) + '")' if src else ""))
        for href, line in parser.anchors:
            ref = html.unescape(href or "").strip()
            if ref.startswith("#") and len(ref) > 1:
                ident = urllib.parse.unquote(ref[1:])
                if ident.lower() != "top" and ident not in parser.ids:
                    issues.append(display + ":" + str(line) + ': link "' + _short(ref) + '" has no matching id on this page')
        for code, line in parser.scripts:
            js_sources.append((display, line, code))
        for code, line in parser.styles:
            _scan_css(display, line, code, root, web_root, folder, issues, seen_css)
    for target in css_files:
        _add_css(target, root, web_root, issues, seen_css)
    for display, base, code in js_sources:
        _scan_js(display, base, code, all_ids, all_data_attrs, issues)
    return {"pages": len(pages), "issues": issues, "web_root": web_root}


def report(root):
    result = check(root)
    if not result["pages"]:
        return "No HTML pages found in " + _label(os.path.abspath(root)) + "."
    issues = result["issues"]
    if not issues:
        return "Site check passed: " + str(result["pages"]) + " page(s) checked, no problems found."
    lines = ["Site check found " + str(len(issues)) + " problem(s) in " + str(result["pages"]) + " page(s):"]
    for item in issues[:MAX_REPORT_ISSUES]:
        lines.append("- " + item)
    if len(issues) > MAX_REPORT_ISSUES:
        lines.append("- ... and " + str(len(issues) - MAX_REPORT_ISSUES) + " more")
    return "\n".join(lines)
