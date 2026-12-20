# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from ..app import config, errors
from .. import providers
from .prompts import CHAT_SYSTEM

COMPACT_PROMPT = (
    "Summarize the conversation so far for your own future reference. Keep the important facts, "
    "decisions, code details, user preferences and open tasks. Reply with a concise summary only."
)
DEFAULT_CONTEXT_LIMIT = 100000
AUTO_COMPACT_PERCENT = 80
SUMMARY_CONTEXT_SHARE = 0.6


class ChatError(Exception):
    pass


class StepLimitError(ChatError):
    pass


def _candidates(data):
    installed = data.get("providers", {})
    active = data.get("active_provider")
    if active not in installed:
        active = next(iter(installed), None)
    if active is None:
        return []
    candidates = []
    entry = installed[active]
    provider = providers.get(active)
    if provider:
        provider = providers.with_entry(provider, entry)
        key = entry.get("api_key", "")
        model = entry.get("model") or provider["model"]
        candidates.append((provider, key, model))
        fallback_model = data.get("fallback_model")
        if fallback_model and fallback_model != model:
            candidates.append((provider, key, fallback_model))
    fallback_id = data.get("fallback_provider")
    if fallback_id in installed and fallback_id != active:
        fallback_provider = providers.get(fallback_id)
        if fallback_provider:
            fallback_entry = installed[fallback_id]
            candidates.append(
                (
                    providers.with_entry(fallback_provider, fallback_entry),
                    fallback_entry.get("api_key", ""),
                    fallback_entry.get("model") or fallback_provider["model"],
                )
            )
    return candidates


def _complete(candidates, system, messages, on_text=None, on_thinking=None):
    if not candidates:
        raise ChatError("No provider installed. Run /onboarding to add one.")
    failures = []
    for provider, key, model in candidates:
        if not key and provider.get("auth") != "none":
            continue
        try:
            return providers.complete(provider, key, model, system, messages, on_text, on_thinking)
        except providers.ProviderError as err:
            failures.append(errors.explain(provider, err))
    if not failures:
        raise ChatError("No provider is configured with a key. Run /onboarding to add one.")
    raise ChatError("\n".join(failures))


def send(user_text, history, on_text=None, on_thinking=None):
    messages = list(history) + [{"role": "user", "content": user_text}]
    answer = _complete(_candidates(config.load()), CHAT_SYSTEM, messages, on_text, on_thinking)
    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": answer})
    return answer


def _text_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                parts.append(str(part.get("text") or ""))
            elif part.get("type") == "image":
                parts.append("[screenshot]")
        return "\n".join(parts)
    return ""


def estimate_tokens(messages):
    chars = 0
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            chars += len(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    chars += len(str(part.get("text") or ""))
                elif part.get("type") == "image":
                    chars += 3200
    return chars // 4


def context_limit(data=None):
    data = data if isinstance(data, dict) else config.load()
    if data.get("active_provider") == "local":
        settings = data.get("local")
        if isinstance(settings, dict):
            try:
                value = int(settings.get("context") or 0)
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                return value
    return DEFAULT_CONTEXT_LIMIT


def context_usage(messages, data=None):
    limit = context_limit(data)
    tokens = estimate_tokens(messages)
    percent = int(tokens * 100 / limit) if limit > 0 else 0
    return {"tokens": tokens, "limit": limit, "percent": percent, "messages": len(messages or [])}


def context_lines(messages, data=None):
    info = context_usage(messages, data)
    return [
        "Context: " + str(info["tokens"]) + " / " + str(info["limit"]) + " tokens (" + str(info["percent"]) + "%)",
        "Messages: " + str(info["messages"]),
    ]


def _fit_for_summary(history, prompt, data):
    limit = context_limit(data)
    budget = max(int(limit * SUMMARY_CONTEXT_SHARE * 4) - len(prompt), 400)
    chosen = []
    used = 0
    for message in reversed(history):
        if not isinstance(message, dict):
            continue
        content = _text_content(message.get("content"))
        if not content:
            continue
        if used + len(content) > budget:
            room = budget - used
            if not chosen and room > 0:
                chosen.append({"role": message.get("role", "user"), "content": content[-room:]})
            break
        chosen.append({"role": message.get("role", "user"), "content": content})
        used += len(content)
    chosen.reverse()
    return chosen


def auto_compact(history, data=None):
    if not history:
        return False
    data = data if isinstance(data, dict) else config.load()
    if context_usage(history, data)["percent"] < AUTO_COMPACT_PERCENT:
        return False
    compact(history)
    return True


def compact(history, extra=""):
    if not history:
        raise ChatError("Nothing to compact yet.")
    prompt = COMPACT_PROMPT
    if extra:
        prompt += "\n\nExtra instructions: " + extra
    data = config.load()
    messages = _fit_for_summary(list(history), prompt, data) + [{"role": "user", "content": prompt}]
    summary = _complete(_candidates(data), CHAT_SYSTEM, messages)
    history.clear()
    history.append({"role": "user", "content": "Summary of the earlier conversation:\n" + summary})
    return summary
