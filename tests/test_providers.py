# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import io
import json
import unittest
import urllib.error
from unittest import mock

from src.core import providers


def body_for(payload):
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


class ProvidersTest(unittest.TestCase):
    def test_provider_list(self):
        self.assertEqual(len(providers.PROVIDERS), 11)
        for provider in providers.PROVIDERS:
            self.assertTrue(provider["url"].startswith("https://"))
            self.assertTrue(provider["model"])
            if provider["id"] == "freellmapi":
                self.assertEqual(provider["base_url"], "http://localhost:3001/v1")
            else:
                self.assertTrue(provider["base_url"].startswith("https://"))

    def test_free_marks(self):
        free = [provider["id"] for provider in providers.PROVIDERS if provider.get("free")]
        self.assertEqual(free, ["nvidia", "qwen", "groq", "gemini", "freellmapi"])
        self.assertEqual(providers.label(providers.get("groq")), "Groq [Free]")
        self.assertEqual(providers.label(providers.get("deepseek")), "DeepSeek")
        self.assertEqual(providers.label(providers.get("local")), "Local (llama.cpp)")
        self.assertEqual(providers.find("FreeLLMAPI")["id"], "freellmapi")
        self.assertEqual(providers.find("11")["id"], "freellmapi")

    def test_freellmapi_endpoints(self):
        provider = providers.get("freellmapi")
        self.assertEqual(provider["model"], "auto")
        self.assertEqual(provider["key_url"], "http://localhost:3001")
        self.assertEqual(providers.models_url(provider), "http://localhost:3001/v1/models?execution_status=ready")
        self.assertEqual(providers.chat_url(provider), "http://localhost:3001/v1/chat/completions")
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertEqual(providers.check_key(provider, "freellmapi-k"), "ok")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer freellmapi-k")
        self.assertEqual(request.full_url, "http://localhost:3001/v1/models?execution_status=ready")

    def test_find_by_number_and_id(self):
        self.assertEqual(providers.find("1")["id"], "nvidia")
        self.assertEqual(providers.find("Gemini")["id"], "gemini")
        self.assertIsNone(providers.find("99"))
        self.assertIsNone(providers.find("nope"))

    def test_local_provider(self):
        local = providers.get("local")
        self.assertEqual(local["auth"], "none")
        merged = providers.with_entry(local, {"base_url": "http://127.0.0.1:9001/v1/"})
        self.assertEqual(merged["base_url"], "http://127.0.0.1:9001/v1")
        self.assertEqual(local["base_url"], "http://127.0.0.1:8080/v1")
        self.assertEqual(providers.with_entry(local, {}), local)
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertEqual(providers.check_key(local, ""), "ok")
        request = urlopen.call_args[0][0]
        self.assertIsNone(request.get_header("Authorization"))
        self.assertEqual(request.full_url, "http://127.0.0.1:8080/v1/models")

    def test_anthropic_check(self):
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertEqual(providers.check_key(providers.get("anthropic"), "k"), "ok")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("X-api-key"), "k")
        self.assertEqual(request.get_header("Anthropic-version"), "2023-06-01")
        self.assertEqual(request.full_url, "https://api.anthropic.com/v1/models")

    def test_bearer_checks(self):
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            providers.check_key(providers.get("deepseek"), "sk-test")
            providers.check_key(providers.get("gemini"), "g-key")
        first = urlopen.call_args_list[0][0][0]
        self.assertEqual(first.get_header("Authorization"), "Bearer sk-test")
        self.assertEqual(first.full_url, "https://api.deepseek.com/models")
        second = urlopen.call_args_list[1][0][0]
        self.assertEqual(second.get_header("Authorization"), "Bearer g-key")
        self.assertEqual(second.full_url, "https://generativelanguage.googleapis.com/v1beta/openai/models")

    def test_rejected(self):
        for code in (400, 401, 403):
            err = urllib.error.HTTPError("https://x", code, "No", {}, None)
            with mock.patch.object(providers.urllib.request, "urlopen", side_effect=err):
                self.assertEqual(providers.check_key(providers.get("groq"), "k"), "rejected")

    def test_server_error(self):
        err = urllib.error.HTTPError("https://x", 500, "Err", {}, None)
        with mock.patch.object(providers.urllib.request, "urlopen", side_effect=err):
            self.assertEqual(providers.check_key(providers.get("mistral"), "k"), "error")

    def test_network_error(self):
        down = urllib.error.URLError("down")
        with mock.patch.object(providers.urllib.request, "urlopen", side_effect=down):
            self.assertEqual(providers.check_key(providers.get("xai"), "k"), "error")

    def test_list_models(self):
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for({"data": [{"id": "a"}, {"id": "b"}, {}]})
            models = providers.list_models(providers.get("deepseek"), "k")
        self.assertEqual(models, ["a", "b"])
        self.assertEqual(urlopen.call_args[0][0].full_url, "https://api.deepseek.com/models")

    def test_list_models_error(self):
        err = urllib.error.HTTPError("https://x", 401, "No", {}, None)
        with mock.patch.object(providers.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(providers.ProviderError):
                providers.list_models(providers.get("deepseek"), "bad")

    def test_complete_openai_style(self):
        payload = {"choices": [{"message": {"content": "[U] hi"}}]}
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for(payload)
            out = providers.complete(
                providers.get("deepseek"), "k", "deepseek-flash", "sys", [{"role": "user", "content": "yo"}]
            )
        self.assertEqual(out, "[U] hi")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent["model"], "deepseek-flash")
        self.assertEqual(sent["messages"][0], {"role": "system", "content": "sys"})

    def test_complete_anthropic_style(self):
        payload = {"content": [{"type": "text", "text": "[U] hello"}]}
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for(payload)
            out = providers.complete(
                providers.get("anthropic"), "k", "claude-opus-5-5", "sys", [{"role": "user", "content": "yo"}]
            )
        self.assertEqual(out, "[U] hello")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.anthropic.com/v1/messages")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent["system"], "sys")
        self.assertGreater(sent["max_tokens"], 0)
        self.assertEqual(sent["messages"], [{"role": "user", "content": "yo"}])

    def test_complete_http_error_detail(self):
        body = io.BytesIO(b'{"status":403,"title":"Forbidden","detail":"Authorization failed"}')
        err = urllib.error.HTTPError("https://x", 403, "Forbidden", {}, body)
        with mock.patch.object(providers.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(providers.ProviderError) as ctx:
                providers.complete(providers.get("nvidia"), "k", "m", "sys", [])
        self.assertEqual(str(ctx.exception), "HTTP 403 Forbidden: Authorization failed")

    def test_stream_openai_style_and_nvidia_speed_options(self):
        chunks = [
            b'data: {"choices":[{"delta":{"content":"[U] "}}]}\n',
            b'data: {"choices":[{"delta":{"content":"hi"}}]}\n',
            b"data: [DONE]\n",
        ]
        seen = []
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = iter(chunks)
            out = providers.complete(
                providers.get("nvidia"), "k", "nvidia/nemotron-3.5-super-vl-120b-a12b", "sys",
                [{"role": "user", "content": "yo"}], on_text=seen.append,
            )
        self.assertEqual(out, "[U] hi")
        self.assertEqual(seen, ["[U] ", "hi"])
        sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        self.assertTrue(sent["stream"])
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(sent["model"], "nvidia/nemotron-3.5-super-vl-120b-a12b")

    def test_stream_anthropic_style(self):
        chunks = [
            b"event: content_block_delta\n",
            b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"[U] hey"}}\n',
            b'data: {"type":"message_stop"}\n',
        ]
        seen = []
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = iter(chunks)
            out = providers.complete(
                providers.get("anthropic"), "k", "m", "sys", [{"role": "user", "content": "yo"}], on_text=seen.append
            )
        self.assertEqual(out, "[U] hey")
        self.assertEqual(seen, ["[U] hey"])
        sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        self.assertTrue(sent["stream"])
        self.assertEqual(sent["system"], "sys")

    def test_stream_empty_response(self):
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = iter([b"data: [DONE]\n"])
            with self.assertRaises(providers.ProviderError):
                providers.complete(providers.get("deepseek"), "k", "m", "sys", [], on_text=lambda piece: None)

    def test_openai_image_parts(self):
        messages = [{"role": "user", "content": [
            {"type": "text", "text": "look"},
            {"type": "image", "media_type": "image/png", "data": "AAAA"},
        ]}]
        payload = {"choices": [{"message": {"content": "[U] seen"}}]}
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for(payload)
            out = providers.complete(providers.get("deepseek"), "k", "m", "sys", messages)
        self.assertEqual(out, "[U] seen")
        sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        self.assertEqual(sent["messages"][1]["content"], [
            {"type": "text", "text": "look"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ])

    def test_anthropic_image_parts(self):
        messages = [{"role": "user", "content": [
            {"type": "text", "text": "look"},
            {"type": "image", "media_type": "image/png", "data": "AAAA"},
        ]}]
        payload = {"content": [{"type": "text", "text": "[U] seen"}]}
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for(payload)
            out = providers.complete(providers.get("anthropic"), "k", "m", "sys", messages)
        self.assertEqual(out, "[U] seen")
        sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        self.assertEqual(sent["messages"][0]["content"], [
            {"type": "text", "text": "look"},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
        ])

    def test_complete_bad_response(self):
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = body_for({"nope": True})
            with self.assertRaises(providers.ProviderError):
                providers.complete(providers.get("deepseek"), "k", "m", "sys", [])


if __name__ == "__main__":
    unittest.main()
