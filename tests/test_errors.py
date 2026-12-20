# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import unittest

from src.core import providers
from src.core.app import errors


class ExplainTest(unittest.TestCase):
    def message(self, pid, err):
        return errors.explain(providers.get(pid), err)

    def test_401(self):
        text = self.message("deepseek", providers.ProviderError("HTTP 401 Unauthorized", 401, "http"))
        self.assertIn("rejected your API key", text)
        self.assertIn("/providers key", text)

    def test_402(self):
        text = self.message("deepseek", providers.ProviderError("HTTP 402 Payment Required", 402, "http"))
        self.assertIn("out of credit", text)

    def test_403_generic(self):
        text = self.message("groq", providers.ProviderError("HTTP 403 Forbidden", 403, "http"))
        self.assertIn("refused the request", text)
        self.assertNotIn("Public API Endpoints", text)

    def test_403_nvidia(self):
        text = self.message("nvidia", providers.ProviderError("HTTP 403 Forbidden", 403, "http"))
        self.assertIn("refused the request", text)
        self.assertIn("Public API Endpoints", text)

    def test_404(self):
        text = self.message("codex", providers.ProviderError("HTTP 404", 404, "http"))
        self.assertIn("/models change", text)

    def test_429(self):
        text = self.message("groq", providers.ProviderError("HTTP 429 Too Many Requests", 429, "http"))
        self.assertIn("rate limit", text)

    def test_429_freellmapi(self):
        text = self.message("freellmapi", providers.ProviderError("HTTP 429 Too Many Requests", 429, "http"))
        self.assertIn("no free capacity", text)
        self.assertIn("http://localhost:3001", text)

    def test_5xx(self):
        text = self.message("mistral", providers.ProviderError("HTTP 502 Bad Gateway", 502, "http"))
        self.assertIn("server error", text)

    def test_network(self):
        text = self.message("gemini", providers.ProviderError("timed out", None, "network"))
        self.assertIn("could not be reached", text)

    def test_network_freellmapi(self):
        text = self.message("freellmapi", providers.ProviderError("down", None, "network"))
        self.assertIn("is not running", text)
        self.assertIn("localhost:3001", text)

    def test_401_freellmapi_uses_dashboard(self):
        text = self.message("freellmapi", providers.ProviderError("HTTP 401 Unauthorized", 401, "http"))
        self.assertIn("http://localhost:3001", text)

    def test_empty(self):
        text = self.message("kimi", providers.ProviderError("Empty response from provider", None, "empty"))
        self.assertIn("empty reply", text)

    def test_format(self):
        text = self.message("qwen", providers.ProviderError("bad json", None, "format"))
        self.assertIn("could not be read", text)

    def test_unknown(self):
        text = self.message("xai", providers.ProviderError("something odd", None, "error"))
        self.assertIn("xAI error: something odd", text)


if __name__ == "__main__":
    unittest.main()
