# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import urllib.error
import urllib.request

PROVIDERS = [
    {
        "id": "nvidia",
        "name": "NVIDIA",
        "url": "https://build.nvidia.com/settings",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "auth": "bearer",
        "free": True,
        "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "url": "https://platform.deepseek.com/api_keys",
        "base_url": "https://api.deepseek.com",
        "auth": "bearer",
        "model": "deepseek-flash",
    },
    {
        "id": "qwen",
        "name": "Qwen",
        "url": "https://modelstudio.console.alibabacloud.com/",
        "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "auth": "bearer",
        "free": True,
        "model": "qwen-plus",
    },
    {
        "id": "kimi",
        "name": "Kimi",
        "url": "https://platform.kimi.ai/console/api-keys",
        "base_url": "https://api.moonshot.ai/v1",
        "auth": "bearer",
        "model": "kimi-k3.1-pro",
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "url": "https://platform.claude.com/settings/keys",
        "base_url": "https://api.anthropic.com",
        "auth": "x-api-key",
        "headers": {"anthropic-version": "2023-06-01"},
        "kind": "anthropic",
        "model": "claude-opus-5-5",
    },
    {
        "id": "codex",
        "name": "Codex (OpenAI)",
        "url": "https://platform.openai.com/api-keys",
        "base_url": "https://api.openai.com/v1",
        "auth": "bearer",
        "model": "gpt-5.6",
    },
    {
        "id": "groq",
        "name": "Groq",
        "url": "https://console.groq.com/keys",
        "base_url": "https://api.groq.com/openai/v1",
        "auth": "bearer",
        "free": True,
        "model": "openai/gpt-oss-120b",
    },
    {
        "id": "mistral",
        "name": "Mistral",
        "url": "https://console.mistral.ai/api-keys",
        "base_url": "https://api.mistral.ai/v1",
        "auth": "bearer",
        "model": "mistral-large-4",
    },
    {
        "id": "xai",
        "name": "xAI",
        "url": "https://console.x.ai/team/default/api-keys",
        "base_url": "https://api.x.ai/v1",
        "auth": "bearer",
        "model": "grok-4.7",
    },
    {
        "id": "gemini",
        "name": "Gemini",
        "url": "https://aistudio.google.com/apikey",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "auth": "bearer",
        "free": True,
        "model": "gemini-3.8-flash",
    },
    {
        "id": "freellmapi",
        "name": "FreeLLMAPI",
        "url": "https://freellmapi.co/",
        "key_url": "http://localhost:3001",
        "base_url": "http://localhost:3001/v1",
        "auth": "bearer",
        "free": True,
        "model": "auto",
    },
]


LOCAL = {
    "id": "local",
    "name": "Local (llama.cpp)",
    "url": "https://huggingface.co/models?library=gguf",
    "base_url": "http://127.0.0.1:8080/v1",
    "auth": "none",
    "kind": "local",
    "model": "local-model",
}


class ProviderError(Exception):
    def __init__(self, message, code=None, kind="error"):
        super().__init__(message)
        self.code = code
        self.kind = kind


def get(provider_id):
    if provider_id == "local":
        return LOCAL
    for provider in PROVIDERS:
        if provider["id"] == provider_id:
            return provider
    return None


def find(choice):
    choice = choice.strip().lower()
    if choice.isdigit():
        index = int(choice)
        return PROVIDERS[index - 1] if 1 <= index <= len(PROVIDERS) else None
    for provider in PROVIDERS:
        if choice in (provider["id"], provider["name"].lower()):
            return provider
    return None


def free_mark(provider):
    return " [Free]" if provider and provider.get("free") else ""


def label(provider):
    return provider["name"] + free_mark(provider)


def with_entry(provider, entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("base_url"), str) or not entry["base_url"]:
        return provider
    merged = dict(provider)
    merged["base_url"] = entry["base_url"].rstrip("/")
    return merged


def models_url(provider):
    if provider.get("kind") == "anthropic":
        return provider["base_url"] + "/v1/models"
    url = provider["base_url"] + "/models"
    if provider["id"] == "freellmapi":
        url += "?execution_status=ready"
    return url


def chat_url(provider):
    if provider.get("kind") == "anthropic":
        return provider["base_url"] + "/v1/messages"
    return provider["base_url"] + "/chat/completions"


def _headers(provider, key):
    headers = {"Accept": "application/json", "User-Agent": "U-Code"}
    auth = provider.get("auth")
    if auth == "bearer":
        headers["Authorization"] = "Bearer " + key
    elif auth and auth != "none":
        headers[auth] = key
    headers.update(provider.get("headers", {}))
    return headers


def _build_request(url, headers, body):
    data = None if body is None else json.dumps(body).encode("utf-8")
    if data is not None:
        headers = dict(headers, **{"Content-Type": "application/json"})
    return urllib.request.Request(url, data=data, headers=headers)


def _request(url, headers, body, timeout):
    with urllib.request.urlopen(_build_request(url, headers, body), timeout=timeout) as response:
        return json.load(response)


def _as_provider_error(err):
    if isinstance(err, urllib.error.HTTPError):
        return ProviderError(_http_error(err), err.code, "http")
    kind = "network" if isinstance(err, OSError) else "format"
    return ProviderError(str(err), None, kind)


def _http_error(err):
    message = "HTTP " + str(err.code) + " " + str(err.reason)
    try:
        payload = json.loads(err.read().decode("utf-8", "replace"))
    except (OSError, ValueError, AttributeError):
        return message
    detail = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            detail = error.get("message")
        if not detail:
            detail = payload.get("detail") or payload.get("message")
    if isinstance(detail, str) and detail:
        message += ": " + detail[:200]
    return message


def check_key(provider, key):
    request = urllib.request.Request(models_url(provider), headers=_headers(provider, key))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return "ok" if response.status == 200 else "error"
    except urllib.error.HTTPError as err:
        return "rejected" if err.code in (400, 401, 403) else "error"
    except OSError:
        return "error"


def list_models(provider, key):
    try:
        data = _request(models_url(provider), _headers(provider, key), None, 15)
    except (urllib.error.HTTPError, OSError, ValueError) as err:
        raise _as_provider_error(err) from err
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ProviderError("Unexpected response from provider", None, "format")
    return [item["id"] for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)]


def _read_stream(response, anthropic, on_text, on_thinking=None):
    parts = []
    for raw_line in response:
        line = raw_line.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            event = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        piece = None
        thought = None
        if anthropic:
            delta = event.get("delta")
            if event.get("type") == "content_block_delta" and isinstance(delta, dict):
                if delta.get("type") == "text_delta":
                    piece = delta.get("text")
                elif delta.get("type") == "thinking_delta":
                    thought = delta.get("thinking")
        else:
            choices = event.get("choices") or []
            if choices and isinstance(choices[0], dict):
                delta = choices[0].get("delta") or {}
                if isinstance(delta, dict):
                    piece = delta.get("content")
                    thought = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(thought, str) and thought and on_thinking is not None:
            on_thinking(thought)
        if isinstance(piece, str) and piece:
            parts.append(piece)
            on_text(piece)
    text = "".join(parts)
    if not text:
        raise ProviderError("Empty response from provider", None, "empty")
    return text


def _openai_content(content):
    if not isinstance(content, list):
        return content
    parts = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            parts.append({"type": "text", "text": str(part.get("text") or "")})
        elif part.get("type") == "image":
            data = str(part.get("data") or "")
            media = str(part.get("media_type") or "image/png")
            parts.append({"type": "image_url", "image_url": {"url": "data:" + media + ";base64," + data}})
    return parts or ""


def _anthropic_content(content):
    if not isinstance(content, list):
        return content
    parts = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            parts.append({"type": "text", "text": str(part.get("text") or "")})
        elif part.get("type") == "image":
            parts.append({"type": "image", "source": {
                "type": "base64",
                "media_type": str(part.get("media_type") or "image/png"),
                "data": str(part.get("data") or ""),
            }})
    return parts or ""


def _request_messages(messages, anthropic):
    convert = _anthropic_content if anthropic else _openai_content
    result = []
    for message in messages:
        if isinstance(message, dict) and isinstance(message.get("content"), list):
            result.append(dict(message, content=convert(message["content"])))
        else:
            result.append(message)
    return result


def complete(provider, key, model, system, messages, on_text=None, on_thinking=None):
    headers = _headers(provider, key)
    anthropic = provider.get("kind") == "anthropic"
    if anthropic:
        body = {"model": model, "max_tokens": 4096, "system": system, "messages": _request_messages(messages, True)}
    else:
        body = {"model": model, "messages": [{"role": "system", "content": system}] + _request_messages(messages, False)}
    if provider["id"] == "nvidia":
        body["chat_template_kwargs"] = {"enable_thinking": False}
    streaming = on_text is not None or on_thinking is not None
    if streaming:
        body["stream"] = True
    request = _build_request(chat_url(provider), headers, body)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            if streaming:
                return _read_stream(response, anthropic, on_text or (lambda piece: None), on_thinking)
            data = json.load(response)
    except (urllib.error.HTTPError, OSError, ValueError) as err:
        raise _as_provider_error(err) from err
    try:
        if anthropic:
            return "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, AttributeError) as err:
        raise ProviderError("Unexpected response from provider", None, "format") from err
