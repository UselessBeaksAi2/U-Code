# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import re
import time
import urllib.error
import urllib.request

from ..app import config

VERSION = "2025-06-18"
TIMEOUT = 30
CALL_TIMEOUT = 60
CHECK_TIMEOUT = 15
CACHE_TTL = 60
LIMIT = 20000

_cache = {"key": None, "time": 0.0, "text": ""}


class McpError(Exception):
    pass


def clear_cache():
    _cache["key"] = None
    _cache["time"] = 0.0
    _cache["text"] = ""


def clip(text):
    if len(text) > LIMIT:
        return text[:LIMIT] + "\n... (output truncated)"
    return text


def _clean(text, limit=0):
    text = re.sub(r"\s+", " ", str(text)).replace("<", "").replace(">", "").strip()
    if limit and len(text) > limit:
        text = text[:limit - 3] + "..."
    return text


def _headers(entry, session_id=None, protocol=VERSION):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "U-Code",
    }
    saved = entry.get("headers")
    if isinstance(saved, dict):
        for key, value in saved.items():
            if isinstance(key, str) and key.strip() and isinstance(value, str):
                headers[key.strip()] = value
    if session_id:
        headers["Mcp-Session-Id"] = session_id
        headers["MCP-Protocol-Version"] = protocol
    return headers


def _request(url, payload, headers, timeout):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            text = res.read().decode("utf-8", "replace")
            return res.status, dict(res.headers), text
    except urllib.error.HTTPError as err:
        if err.code in (401, 403):
            raise McpError("sign-in or token needed (HTTP " + str(err.code) + ")")
        body = ""
        try:
            body = err.read().decode("utf-8", "replace").strip()[:300]
        except Exception:
            pass
        raise McpError("HTTP " + str(err.code) + (" " + body if body else ""))
    except (urllib.error.URLError, OSError, ValueError) as err:
        raise McpError("network error: " + str(err))


def _delete(url, headers, timeout):
    req = urllib.request.Request(url, headers=headers, method="DELETE")
    with urllib.request.urlopen(req, timeout=timeout) as res:
        res.read()


def _content_type(headers):
    for key, value in headers.items():
        if str(key).lower() == "content-type":
            return str(value).lower()
    return ""


def _add_sse(messages, payload):
    try:
        data = json.loads(payload)
    except ValueError:
        return
    if isinstance(data, list):
        messages.extend(item for item in data if isinstance(item, dict))
    elif isinstance(data, dict):
        messages.append(data)


def _extract(text, content_type, want_id):
    messages = []
    if "text/event-stream" in content_type:
        event = []
        for raw in text.splitlines():
            line = raw.rstrip("\r")
            if not line:
                if event:
                    _add_sse(messages, "\n".join(event))
                    event = []
                continue
            if line.startswith("data:"):
                value = line[5:]
                if value.startswith(" "):
                    value = value[1:]
                event.append(value)
        if event:
            _add_sse(messages, "\n".join(event))
    elif text.strip():
        try:
            data = json.loads(text)
        except ValueError:
            raise McpError("server sent a bad response")
        if isinstance(data, list):
            messages.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            messages.append(data)
    for msg in messages:
        if msg.get("id") == want_id and ("result" in msg or "error" in msg):
            return msg
    raise McpError("no response from server")


def _format_result(result):
    parts = []
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind == "text" and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif kind == "resource" and isinstance(item.get("resource"), dict):
                resource = item["resource"]
                parts.append(str(resource.get("text") or resource.get("uri") or "[resource]"))
            else:
                parts.append("[" + str(kind or "content") + "]")
    if not parts and "structuredContent" in result:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
    text = "\n".join(parts).strip()
    if result.get("isError"):
        text = "Error: " + (text or "tool failed")
    return text or "(empty result)"


class Session:
    def __init__(self, entry, timeout=None):
        self.url = str(entry.get("url") or "")
        if not self.url.startswith(("http://", "https://")):
            raise McpError("connector has no valid URL")
        self.entry = entry
        self.timeout = timeout or TIMEOUT
        self.session_id = None
        self.protocol = VERSION
        self.next_id = 0

    def _send(self, payload, want_reply):
        _, resp_headers, text = _request(self.url, payload, _headers(self.entry, self.session_id, self.protocol), self.timeout)
        for key, value in resp_headers.items():
            if str(key).lower() == "mcp-session-id" and value:
                self.session_id = str(value)
        if not want_reply:
            return None
        return _extract(text, _content_type(resp_headers), payload.get("id"))

    def _rpc(self, method, params=None):
        self.next_id += 1
        payload = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            payload["params"] = params
        msg = self._send(payload, True)
        if "error" in msg:
            err = msg.get("error")
            message = err.get("message") if isinstance(err, dict) else err
            raise McpError(str(message or "unknown error"))
        result = msg.get("result")
        return result if isinstance(result, dict) else {}

    def initialize(self):
        result = self._rpc("initialize", {
            "protocolVersion": VERSION,
            "capabilities": {},
            "clientInfo": {"name": "U-Code", "version": "1.0"},
        })
        version = result.get("protocolVersion")
        if isinstance(version, str) and version:
            self.protocol = version
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"}, False)
        return result

    def list_tools(self):
        tools = []
        cursor = None
        for _ in range(10):
            params = {"cursor": cursor} if cursor else {}
            result = self._rpc("tools/list", params)
            for item in result.get("tools") or []:
                if isinstance(item, dict) and item.get("name"):
                    tools.append(item)
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name, arguments):
        result = self._rpc("tools/call", {"name": name, "arguments": arguments if isinstance(arguments, dict) else {}})
        return _format_result(result)

    def close(self):
        if not self.session_id:
            return
        session_id = self.session_id
        self.session_id = None
        try:
            _delete(self.url, _headers(self.entry, session_id, self.protocol), 5)
        except Exception:
            pass


def list_tools(entry, timeout=None):
    session = Session(entry, timeout)
    session.initialize()
    try:
        return session.list_tools()
    finally:
        session.close()


def call(entry, tool, arguments):
    session = Session(entry, CALL_TIMEOUT)
    session.initialize()
    try:
        return clip(session.call_tool(tool, arguments))
    finally:
        session.close()


def check(entry):
    tools = list_tools(entry, CHECK_TIMEOUT)
    count = len(tools)
    text = "Connected. " + str(count) + " tool" + ("" if count == 1 else "s")
    names = [_clean(item.get("name"), 60) for item in tools[:8]]
    if names:
        text += ": " + ", ".join(names)
        if count > 8:
            text += ", ..."
    return text


def _arg_summary(schema):
    if not isinstance(schema, dict):
        return ""
    props = schema.get("properties")
    if not isinstance(props, dict) or not props:
        return ""
    required = set(schema.get("required") or [])
    bits = []
    for name, spec in list(props.items())[:12]:
        kind = spec.get("type") if isinstance(spec, dict) else None
        if isinstance(kind, list):
            kind = "|".join(_clean(item) for item in kind)
        text = _clean(name, 40) + (":" + _clean(kind, 30) if kind else "")
        if name in required:
            text += "*"
        bits.append(text)
    return "{" + ", ".join(bits) + "} (* = required)"


def catalog():
    items = config.load().get("connectors")
    if not isinstance(items, dict) or not items:
        return ""
    try:
        key = json.dumps(items, sort_keys=True)
    except (TypeError, ValueError):
        key = repr(items)
    if _cache["key"] == key and time.monotonic() - _cache["time"] < CACHE_TTL:
        return _cache["text"]
    lines = []
    failed = False
    for entry_id, entry in items.items():
        if not isinstance(entry, dict) or not entry.get("url"):
            continue
        label = _clean(entry.get("name") or entry_id)
        try:
            tools = list_tools(entry, CHECK_TIMEOUT)
        except McpError as err:
            failed = True
            lines.append('- connector "' + label + '": unavailable (' + _clean(err, 160) + ")")
            continue
        if not tools:
            lines.append('- connector "' + label + '": no tools')
            continue
        lines.append('- connector "' + label + '":')
        for tool in tools[:25]:
            args = _arg_summary(tool.get("inputSchema"))
            desc = _clean(tool.get("description") or "", 120)
            line = '  - tool "' + _clean(tool["name"], 80) + '"'
            if args:
                line += " args " + args
            if desc:
                line += ": " + desc
            lines.append(line)
        if len(tools) > 25:
            lines.append("  - ... and " + str(len(tools) - 25) + " more tools")
    text = "\n".join(lines)
    if not failed:
        _cache["key"] = key
        _cache["time"] = time.monotonic()
        _cache["text"] = text
    return text
