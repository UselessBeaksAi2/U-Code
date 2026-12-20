# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from src.core.app import config
from src.core.commands import connector_commands
from src.core.runtime import mcp


def sample(count):
    items = []
    for index in range(count):
        item = {
            "id": "conn-" + str(index),
            "name": "Connector " + str(index),
            "category": "tools",
            "description": "Does thing " + str(index),
            "url": "https://example.com/mcp/" + str(index),
            "transport": "streamable-http",
        }
        if index == 2:
            item["transport"] = "sse"
        if index == 3:
            item["auth"] = {
                "type": "header",
                "header": "X-API-Key",
                "value_template": "${API_KEY}",
                "env": "API_KEY",
                "required": True,
                "description": "API key needed",
            }
        if index == 4:
            item["auth"] = {
                "type": "header",
                "header": "Authorization",
                "value_template": "Bearer ${AUTHORIZATION}",
                "env": "AUTHORIZATION",
                "required": False,
                "description": "Optional bearer token",
            }
        items.append(item)
    return {"count": count, "connectors": items}


def json_bytes(db):
    return json.dumps(db).encode("utf-8")


class ConnectorCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_connectors(self, args, answers=(), db=None, fail=False, check_side_effect=None):
        answer_iter = iter(answers)
        printed = []

        def fake_print(*parts, **kwargs):
            printed.append(" ".join(str(part) for part in parts))

        def fake_input(prompt=""):
            if prompt:
                printed.append(prompt)
            try:
                return next(answer_iter)
            except StopIteration:
                raise EOFError

        def fake_secret(prompt=""):
            if prompt:
                printed.append(prompt)
            try:
                return next(answer_iter)
            except StopIteration:
                raise EOFError

        def fake_urlopen(url, timeout=None):
            if fail:
                raise OSError("offline")
            return io.BytesIO(json_bytes(db or sample(25)))

        check_kwargs = {"return_value": "Connected. 1 tool: ping"}
        if check_side_effect is not None:
            check_kwargs = {"side_effect": check_side_effect}
        with mock.patch.object(connector_commands.urllib.request, "urlopen", side_effect=fake_urlopen), \
             mock.patch.object(connector_commands.mcp, "check", **check_kwargs), \
             mock.patch.object(connector_commands.getpass, "getpass", side_effect=fake_secret), \
             mock.patch("builtins.input", side_effect=fake_input), \
             mock.patch("builtins.print", side_effect=fake_print):
            connector_commands.run(args)
        text = "\n".join(printed)
        return re.sub(r"\x1b\[[0-9;]*m", "", text)

    def test_pages_and_add_from_page_two(self):
        text = self.run_connectors("", answers=["n", "2", "q"])
        self.assertIn("Connectors page 1/3 (25 total)", text)
        self.assertIn("Connectors page 2/3 (25 total)", text)
        self.assertIn("Connector 10", text)
        self.assertIn("Connected. 1 tool: ping", text)
        saved = config.load()["connectors"]
        self.assertIn("conn-11", saved)
        self.assertEqual(saved["conn-11"]["url"], "https://example.com/mcp/11")

    def test_add_custom(self):
        text = self.run_connectors("", answers=["custom", "My MCP", "https://my.example/mcp", "", "added", "q"])
        self.assertIn("Added My MCP", text)
        self.assertIn("https://my.example/mcp", text)
        saved = config.load()["connectors"]
        self.assertEqual(saved["my-mcp"]["name"], "My MCP")
        self.assertEqual(saved["my-mcp"]["category"], "custom")
        self.assertNotIn("headers", saved["my-mcp"])

    def test_add_custom_with_bearer(self):
        self.run_connectors("", answers=["custom", "Key MCP", "https://k.example/mcp", "Bearer secret", "q"])
        saved = config.load()["connectors"]["key-mcp"]
        self.assertEqual(saved["headers"], {"Authorization": "Bearer secret"})

    def test_custom_bad_url(self):
        text = self.run_connectors("", answers=["custom", "Bad", "ftp://nope", "q"])
        self.assertIn("URL must start with http", text)
        self.assertNotIn("connectors", config.load())

    def test_custom_command_direct(self):
        text = self.run_connectors("custom", answers=["Direct", "https://d.example/mcp", ""])
        self.assertIn("Added Direct", text)
        self.assertNotIn("Connectors page", text)
        self.assertIn("direct", config.load()["connectors"])

    def test_added_lists_saved(self):
        config.save({"connectors": {"x": {"id": "x", "name": "X MCP", "url": "https://x.example/mcp"}}})
        text = self.run_connectors("added")
        self.assertIn("X MCP", text)
        self.assertIn("https://x.example/mcp", text)

    def test_fetch_failure(self):
        text = self.run_connectors("", fail=True)
        self.assertIn("Could not load connectors", text)
        self.assertIn("/connectors custom", text)

    def test_bad_page_number(self):
        text = self.run_connectors("", answers=["99", "q"])
        self.assertIn("Pick a number from 1 to 10", text)
        self.assertNotIn("connectors", config.load())

    def test_search_filters_and_adds(self):
        text = self.run_connectors("", answers=["s connector 21", "1", "q"])
        self.assertIn('Search "connector 21": page 1/1 (1 match)', text)
        self.assertIn("Connector 21", text)
        self.assertNotIn("Connector 20", text)
        self.assertIn("conn-21", config.load()["connectors"])

    def test_search_command_arg(self):
        text = self.run_connectors("search thing 0", answers=["q"])
        self.assertIn('Search "thing 0"', text)
        self.assertIn("Connector 0", text)

    def test_search_no_match_and_all(self):
        text = self.run_connectors("", answers=["s zzzzz", "all", "q"])
        self.assertIn("No connectors match.", text)
        self.assertIn("Connectors page 1/3 (25 total)", text)

    def test_header_required_prompt(self):
        text = self.run_connectors("", answers=["4", "sk-123", "q"])
        self.assertIn("X-API-Key [required]", text)
        saved = config.load()["connectors"]["conn-3"]
        self.assertEqual(saved["headers"], {"X-API-Key": "sk-123"})

    def test_header_optional_bearer_no_double(self):
        self.run_connectors("", answers=["5", "Bearer tok", "q"])
        saved = config.load()["connectors"]["conn-4"]
        self.assertEqual(saved["headers"], {"Authorization": "Bearer tok"})
        self.run_connectors("", answers=["5", "tok2", "q"])
        saved = config.load()["connectors"]["conn-4"]
        self.assertEqual(saved["headers"], {"Authorization": "Bearer tok2"})

    def test_required_header_blank_cancels(self):
        text = self.run_connectors("", answers=["4", "", "q"])
        self.assertIn("Canceled: this connector needs a header value.", text)
        self.assertNotIn("connectors", config.load())

    def test_legacy_sse_rejected(self):
        text = self.run_connectors("", answers=["3", "q"])
        self.assertIn("legacy SSE transport", text)
        self.assertNotIn("connectors", config.load())

    def test_remove_by_number(self):
        text = self.run_connectors("", answers=["1", "remove 1", "q"])
        self.assertIn("Removed Connector 0", text)
        self.assertEqual(config.load()["connectors"], {})

    def test_remove_command(self):
        config.save({"connectors": {"x": {"id": "x", "name": "X MCP", "url": "https://x.example/mcp"}}})
        text = self.run_connectors("remove X MCP")
        self.assertIn("Removed X MCP", text)
        self.assertNotIn("Connectors page", text)
        self.assertEqual(config.load()["connectors"], {})

    def test_remove_not_added(self):
        text = self.run_connectors("", answers=["remove 1", "q"])
        self.assertIn("is not added", text)

    def test_readd_prompts_authorization(self):
        saved = {"connectors": {"conn-0": {"id": "conn-0", "name": "Connector 0", "url": "https://example.com/mcp/0"}}}
        config.save(saved)
        text = self.run_connectors("", answers=["1", "Bearer new", "q"])
        self.assertIn("Authorization header value [optional]", text)
        self.assertEqual(config.load()["connectors"]["conn-0"]["headers"], {"Authorization": "Bearer new"})

    def test_probe_failure_still_saves(self):
        text = self.run_connectors(
            "",
            answers=["1", "q"],
            check_side_effect=mcp.McpError("sign-in or token needed (HTTP 401)"),
        )
        self.assertIn("Saved, but could not connect: sign-in or token needed (HTTP 401)", text)
        self.assertIn("conn-0", config.load()["connectors"])


if __name__ == "__main__":
    unittest.main()
