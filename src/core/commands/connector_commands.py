# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import getpass
import json
import re
import urllib.request

from ...ui import theme
from ..app import config
from ..runtime import mcp

CONNECTORS_URL = "https://cdn.useless.best/connectors.json"
PAGE_SIZE = 10
USAGE = "Type a number to add, s <words> to search, n/p for pages, custom for your own, remove <n> to remove an added one, added to list yours, all to clear the search, q to quit."


def fetch():
    req = urllib.request.Request(CONNECTORS_URL, headers={"User-Agent": "U-Code", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as res:
        data = json.load(res)
    raw = data.get("connectors") if isinstance(data, dict) else data
    items = []
    for item in raw or []:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        items.append({
            "id": str(item.get("id") or item.get("name") or item["url"]),
            "name": str(item.get("name") or item.get("id") or item["url"]),
            "url": str(item["url"]),
            "category": str(item.get("category") or ""),
            "description": str(item.get("description") or ""),
            "transport": str(item.get("transport") or "streamable-http"),
            "auth": item.get("auth") if isinstance(item.get("auth"), dict) else None,
        })
    return items


def added(data):
    items = data.get("connectors")
    return items if isinstance(items, dict) else {}


def _filter(items, query):
    words = [word for word in query.lower().split() if word]
    if not words:
        return items
    found = []
    for item in items:
        text = " ".join((item["name"], item["description"], item["category"], item["url"])).lower()
        if all(word in text for word in words):
            found.append(item)
    return found


def _ask(label):
    try:
        return input(theme.WHITE + label + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _ask_secret(label):
    try:
        return getpass.getpass(theme.WHITE + label + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _show_added(data):
    items = added(data)
    print(theme.MUTED + "Added connectors:" + theme.RESET)
    if not items:
        print(theme.DIM + "  none" + theme.RESET)
    for key, item in items.items():
        if not isinstance(item, dict):
            continue
        print(theme.WHITE + "  " + str(item.get("name") or key) + theme.RESET + theme.MUTED + "  " + str(item.get("url") or "") + theme.RESET)
    print()


def _show_page(items, page, data, query=""):
    pages = max((len(items) + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    if query:
        matches = str(len(items)) + (" match" if len(items) == 1 else " matches")
        head = 'Search "' + query + '": page ' + str(page + 1) + "/" + str(pages) + " (" + matches + ")"
    else:
        head = "Connectors page " + str(page + 1) + "/" + str(pages) + " (" + str(len(items)) + " total)"
    print(theme.MUTED + head + theme.RESET)
    chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    if not chunk:
        print(theme.DIM + "  No connectors match." + theme.RESET)
    urls = set()
    for value in added(data).values():
        if isinstance(value, dict) and value.get("url"):
            urls.add(str(value.get("url")))
    for index, item in enumerate(chunk, start=1):
        mark = theme.DIM + " (added)" + theme.RESET if item["url"] in urls else ""
        extra = theme.DIM + " [" + item["category"] + "]" + theme.RESET if item["category"] else ""
        print(theme.MUTED + "  " + str(index).rjust(2) + ". " + theme.WHITE + item["name"] + theme.RESET + extra + mark)
        if item["description"]:
            text = item["description"]
            if len(text) > 100:
                text = text[:97] + "..."
            print(theme.DIM + "      " + text + theme.RESET)
    print(theme.DIM + USAGE + theme.RESET)
    print()


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "connector"


def _store(data):
    try:
        config.save(data)
    except OSError as err:
        print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
        return False
    mcp.clear_cache()
    return True


def _save(data, key, entry):
    items = added(data)
    items[key] = entry
    data["connectors"] = items
    return _store(data)


def _remove_key(data, key):
    items = added(data)
    label = str(items[key].get("name") or key) if isinstance(items[key], dict) else key
    del items[key]
    data["connectors"] = items
    if not _store(data):
        return False
    print(theme.MUTED + "Removed " + theme.WHITE + label + theme.RESET)
    print()
    return True


def _remove_connector(data, text):
    wanted = text.strip().lower()
    if not wanted:
        print(theme.MUTED + "Usage: /connectors remove <name or id>" + theme.RESET)
        print()
        return False
    for key, item in added(data).items():
        if not isinstance(item, dict):
            continue
        names = {str(key).lower(), str(item.get("id") or "").lower(), str(item.get("name") or "").lower()}
        if wanted in names:
            return _remove_key(data, key)
    print(theme.MUTED + 'No added connector matches "' + text.strip() + '".' + theme.RESET)
    print()
    return False


def _resolve_header(template, value):
    prefix = template.split("${")[0].strip() if "${" in template else ""
    if not prefix or value.lower().startswith(prefix.lower() + " "):
        return value
    return re.sub(r"\$\{[^}]+\}", value, template)


def _ask_headers(item, existing=None):
    auth = item.get("auth")
    if isinstance(auth, dict) and auth.get("type") == "header" and auth.get("header"):
        header = str(auth["header"])
        required = bool(auth.get("required"))
        desc = str(auth.get("description") or "").strip()
        label = header + (" [required]" if required else " [optional]")
        if desc:
            label += " - " + desc
        value = _ask_secret(label + ": ")
        if value is None:
            return False, {}
        if not value:
            current = existing.get("headers") if isinstance(existing, dict) and isinstance(existing.get("headers"), dict) else {}
            if required and not current:
                print(theme.MUTED + "Canceled: this connector needs a header value." + theme.RESET)
                print()
                return False, {}
            return True, current
        return True, {header: _resolve_header(str(auth.get("value_template") or ""), value)}
    if existing is not None:
        current = existing.get("headers") if isinstance(existing.get("headers"), dict) else {}
        value = _ask_secret("Authorization header value [optional]: ")
        if value is None:
            return False, {}
        if not value:
            return True, current
        return True, {"Authorization": value}
    return True, {}


def _report_added(entry):
    print(theme.MUTED + "Added " + theme.WHITE + entry["name"] + theme.MUTED + " (" + entry["url"] + ")" + theme.RESET)
    try:
        result = mcp.check(entry)
        print(theme.WHITE + "  " + result + theme.RESET)
    except mcp.McpError as err:
        print(theme.DIM + "  Saved, but could not connect: " + str(err) + theme.RESET)
        print(theme.DIM + "  If the server needs a token or sign-in, pick the same connector again to give a header value, or use /connectors custom." + theme.RESET)
    print()


def _add_item(item, data):
    if str(item.get("transport") or "").lower() == "sse":
        print(theme.MUTED + "This connector uses the legacy SSE transport, which U-Code does not support." + theme.RESET)
        print()
        return False
    existing = added(data).get(item["id"])
    if not isinstance(existing, dict):
        existing = None
    ok, headers = _ask_headers(item, existing)
    if not ok:
        return False
    entry = {
        "id": item["id"],
        "name": item["name"],
        "url": item["url"],
        "category": item.get("category") or "",
        "transport": item.get("transport") or "streamable-http",
    }
    if headers:
        entry["headers"] = headers
    if not _save(data, entry["id"], entry):
        return False
    _report_added(entry)
    return True


def _add_custom(data):
    name = _ask("Connector name: ")
    if name is None:
        return
    if not name:
        print(theme.MUTED + "Canceled: no name." + theme.RESET)
        print()
        return
    url = _ask("Connector URL: ")
    if url is None:
        return
    if not (url.startswith("http://") or url.startswith("https://")):
        print(theme.MUTED + "URL must start with http:// or https://" + theme.RESET)
        print()
        return
    value = _ask_secret("Authorization header value [optional]: ")
    if value is None:
        return
    entry = {"id": _slug(name), "name": name, "url": url, "category": "custom", "transport": "streamable-http"}
    if value:
        entry["headers"] = {"Authorization": value}
    if _save(data, entry["id"], entry):
        _report_added(entry)


def run(args):
    data = config.load()
    arg = args.strip()
    lower = arg.lower()
    if lower == "added":
        _show_added(data)
        return
    if lower == "custom":
        _add_custom(data)
        return
    if lower.startswith("remove "):
        _remove_connector(data, arg.split(None, 1)[1])
        return
    query = ""
    if lower.startswith("search ") or lower.startswith("find "):
        query = arg.split(None, 1)[1].strip()
    try:
        items = fetch()
    except Exception as err:
        print(theme.MUTED + "Could not load connectors: " + str(err) + theme.RESET)
        print(theme.DIM + "Use /connectors custom to add one by hand." + theme.RESET)
        print()
        return
    if not items:
        print(theme.MUTED + "No connectors in the database." + theme.RESET)
        print()
        return
    page = 0
    while True:
        shown = _filter(items, query)
        pages = max((len(shown) + PAGE_SIZE - 1) // PAGE_SIZE, 1)
        if page >= pages:
            page = pages - 1
        _show_page(shown, page, data, query)
        answer = _ask("Connectors > ")
        if answer is None:
            return
        choice = answer.lower()
        if choice in ("q", "quit", "exit", ""):
            return
        if choice in ("n", "next"):
            page = min(page + 1, pages - 1)
        elif choice in ("p", "prev", "back"):
            page = max(page - 1, 0)
        elif choice == "custom":
            _add_custom(data)
        elif choice == "added":
            _show_added(data)
        elif choice == "all":
            if query:
                query = ""
                page = 0
        elif choice.startswith(("s ", "search ", "find ")):
            query = answer.split(None, 1)[1].strip()
            page = 0
        elif choice.startswith("remove "):
            number_text = choice.split(None, 1)[1].strip()
            chunk = shown[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
            if not number_text.isdigit() or not chunk or int(number_text) < 1 or int(number_text) > len(chunk):
                print(theme.MUTED + "Usage: remove <number on this page>" + theme.RESET)
                print()
                continue
            target = chunk[int(number_text) - 1]
            key = None
            for name, value in added(data).items():
                if isinstance(value, dict) and (value.get("url") == target["url"] or name == target["id"]):
                    key = name
                    break
            if key is None:
                print(theme.MUTED + target["name"] + " is not added." + theme.RESET)
                print()
                continue
            _remove_key(data, key)
        elif choice.isdigit():
            chunk = shown[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
            number = int(choice)
            if not chunk or number < 1 or number > len(chunk):
                print(theme.MUTED + "Pick a number from 1 to " + str(len(chunk)) + "." + theme.RESET)
                print()
                continue
            _add_item(chunk[number - 1], data)
        else:
            print(theme.MUTED + "Unknown choice." + theme.RESET)
            print()
