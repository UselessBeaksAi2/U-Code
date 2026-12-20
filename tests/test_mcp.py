# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import email.message
import io
import json
import unittest
import urllib.error
from unittest import mock

from src.core.runtime import mcp


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.sse = False
        self.error_result = False
        self.rpc_error = False
        self.protocol = mcp.VERSION
        self.tools = [{
            "name": "search",
            "description": "Find   stuff",
            "inputSchema": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                "required": ["query"],
            },
        }]

    def __call__(self, url, payload, headers, timeout):
        self.calls.append({"url": url, "payload": payload, "headers": dict(headers), "timeout": timeout})
        method = payload.get("method")
        if method == "notifications/initialized":
            return 202, {"Content-Type": "application/json", "Mcp-Session-Id": "sess-1"}, ""
        if method == "initialize":
            body = {"jsonrpc": "2.0", "id": payload["id"], "result": {"protocolVersion": self.protocol, "capabilities": {}, "serverInfo": {"name": "fake"}}}
            return 200, {"Content-Type": "application/json", "Mcp-Session-Id": "sess-1"}, json.dumps(body)
        if method == "tools/list":
            body = {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": self.tools}}
            return 200, {"Content-Type": "application/json"}, json.dumps(body)
        if method == "tools/call":
            if self.rpc_error:
                return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": payload["id"], "error": {"code": -32602, "message": "Tool not found"}})
            if self.error_result:
                result = {"content": [{"type": "text", "text": "bad input"}], "isError": True}
            else:
                result = {"content": [{"type": "text", "text": "hello " + json.dumps(payload["params"]["arguments"])}]}
            msg = {"jsonrpc": "2.0", "id": payload["id"], "result": result}
            if self.sse:
                text = (
                    'event: message\n'
                    'data: {"jsonrpc":"2.0","method":"notifications/message","params":{"level":"info"}}\n\n'
                    "data: " + json.dumps(msg) + "\n\n"
                )
                return 200, {"Content-Type": "text/event-stream; charset=utf-8"}, text
            return 200, {"Content-Type": "application/json"}, json.dumps(msg)
        return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": payload.get("id"), "error": {"code": -32601, "message": "no method"}})


class McpTest(unittest.TestCase):
    def setUp(self):
        self.deleted = []
        patcher = mock.patch.object(mcp, "_delete", side_effect=lambda url, headers, timeout: self.deleted.append((url, dict(headers), timeout)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def entry(self):
        return {"name": "Demo", "url": "https://demo.example/mcp", "headers": {"Authorization": "Bearer k"}}

    def test_handshake_headers_and_tools(self):
        transport = FakeTransport()
        with mock.patch.object(mcp, "_request", side_effect=transport):
            tools = mcp.list_tools(self.entry())
        self.assertEqual([tool["name"] for tool in tools], ["search"])
        methods = [call["payload"]["method"] for call in transport.calls]
        self.assertEqual(methods, ["initialize", "notifications/initialized", "tools/list"])
        first, note, listing = transport.calls
        self.assertEqual(first["url"], "https://demo.example/mcp")
        self.assertEqual(first["headers"]["Authorization"], "Bearer k")
        self.assertNotIn("Mcp-Session-Id", first["headers"])
        self.assertEqual(note["headers"]["Mcp-Session-Id"], "sess-1")
        self.assertEqual(note["headers"]["MCP-Protocol-Version"], mcp.VERSION)
        self.assertEqual(listing["headers"]["Mcp-Session-Id"], "sess-1")
        self.assertIn("text/event-stream", first["headers"]["Accept"])

    def test_protocol_uses_server_version(self):
        transport = FakeTransport()
        transport.protocol = "2025-03-26"
        with mock.patch.object(mcp, "_request", side_effect=transport):
            mcp.list_tools(self.entry())
        self.assertEqual(transport.calls[1]["headers"]["MCP-Protocol-Version"], "2025-03-26")
        self.assertEqual(transport.calls[2]["headers"]["MCP-Protocol-Version"], "2025-03-26")
        self.assertEqual(self.deleted[0][1]["MCP-Protocol-Version"], "2025-03-26")

    def test_close_sends_delete_once(self):
        transport = FakeTransport()
        session = mcp.Session(self.entry())
        with mock.patch.object(mcp, "_request", side_effect=transport):
            session.initialize()
        session.close()
        session.close()
        self.assertEqual(len(self.deleted), 1)
        url, headers, timeout = self.deleted[0]
        self.assertEqual(url, "https://demo.example/mcp")
        self.assertEqual(headers["Mcp-Session-Id"], "sess-1")
        self.assertEqual(headers["Authorization"], "Bearer k")

    def test_sse_call(self):
        transport = FakeTransport()
        transport.sse = True
        with mock.patch.object(mcp, "_request", side_effect=transport):
            out = mcp.call(self.entry(), "search", {"query": "x"})
        self.assertEqual(out, 'hello {"query": "x"}')

    def test_error_result(self):
        transport = FakeTransport()
        transport.error_result = True
        with mock.patch.object(mcp, "_request", side_effect=transport):
            out = mcp.call(self.entry(), "search", {})
        self.assertEqual(out, "Error: bad input")

    def test_rpc_error(self):
        transport = FakeTransport()
        transport.rpc_error = True
        with mock.patch.object(mcp, "_request", side_effect=transport):
            with self.assertRaises(mcp.McpError) as ctx:
                mcp.call(self.entry(), "missing", {})
        self.assertIn("Tool not found", str(ctx.exception))

    def test_http_auth_error(self):
        err = urllib.error.HTTPError("https://x", 401, "Unauthorized", email.message.Message(), io.BytesIO(b"no"))
        with mock.patch.object(mcp.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(mcp.McpError) as ctx:
                mcp.check({"url": "https://x"})
        self.assertIn("sign-in or token needed (HTTP 401)", str(ctx.exception))

    def test_bad_url(self):
        with self.assertRaises(mcp.McpError):
            mcp.Session({"url": "ftp://x"})

    def test_check_summary(self):
        transport = FakeTransport()
        with mock.patch.object(mcp, "_request", side_effect=transport):
            text = mcp.check(self.entry())
        self.assertEqual(text, "Connected. 1 tool: search")
        self.assertEqual(transport.calls[0]["timeout"], mcp.CHECK_TIMEOUT)

    def test_catalog_lists_tools(self):
        transport = FakeTransport()
        mcp.clear_cache()
        self.addCleanup(mcp.clear_cache)
        with mock.patch.object(mcp.config, "load", return_value={"connectors": {"demo": self.entry()}}), \
             mock.patch.object(mcp, "list_tools", return_value=transport.tools):
            text = mcp.catalog()
        self.assertIn('connector "Demo"', text)
        self.assertIn('tool "search" args {query:string*, limit:integer} (* = required): Find stuff', text)

    def test_catalog_unavailable_not_cached(self):
        mcp.clear_cache()
        self.addCleanup(mcp.clear_cache)
        with mock.patch.object(mcp.config, "load", return_value={"connectors": {"demo": self.entry()}}), \
             mock.patch.object(mcp, "list_tools", side_effect=mcp.McpError("sign-in or token needed (HTTP 401)")) as listing:
            text = mcp.catalog()
            mcp.catalog()
        self.assertIn('connector "Demo": unavailable (sign-in or token needed (HTTP 401))', text)
        self.assertEqual(listing.call_count, 2)

    def test_catalog_empty_and_cached(self):
        mcp.clear_cache()
        self.addCleanup(mcp.clear_cache)
        with mock.patch.object(mcp.config, "load", return_value={}):
            self.assertEqual(mcp.catalog(), "")
        data = {"connectors": {"demo": self.entry()}}
        with mock.patch.object(mcp.config, "load", return_value=data), \
             mock.patch.object(mcp, "list_tools", return_value=FakeTransport().tools) as listing:
            mcp.catalog()
            mcp.catalog()
        self.assertEqual(listing.call_count, 1)
        mcp.clear_cache()
        with mock.patch.object(mcp.config, "load", return_value=data), \
             mock.patch.object(mcp, "list_tools", return_value=FakeTransport().tools) as listing:
            mcp.catalog()
        self.assertEqual(listing.call_count, 1)


if __name__ == "__main__":
    unittest.main()
