# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import shutil
import sys

from .. import providers
from ..app import config
from . import tools

FALLBACK_FOLDER = "DeepSeek"
MAX_TEXT = 200000
DEFAULT_FOLDERS = ("ChatGpt", "Claude", "DeepSeek", "Gemini", "Grok", "Mistral", "Qwen", "Kimi")
ALIASES = {
    "ChatGpt": ("chatgpt", "openai", "codex", "gpt"),
    "Claude": ("claude", "anthropic"),
    "DeepSeek": ("deepseek",),
    "Gemini": ("gemini", "google", "bard"),
    "Grok": ("grok", "xai"),
    "Mistral": ("mistral", "minstral"),
}


def is_enabled(data=None):
    data = data if isinstance(data, dict) else config.load()
    return bool(data.get("auto_prompt"))


def set_enabled(enabled):
    data = config.load()
    data["auto_prompt"] = bool(enabled)
    config.save(data)


def note(data=None):
    data = data if isinstance(data, dict) else config.load()
    value = data.get("auto_prompt_note")
    return value.strip() if isinstance(value, str) else ""


def set_note(text):
    data = config.load()
    text = str(text or "").strip()
    if text:
        data["auto_prompt_note"] = text
    else:
        data.pop("auto_prompt_note", None)
    config.save(data)


def _norm(text):
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def appdata_dir():
    return os.path.join(os.path.dirname(config.path()), "abliterations")


def is_built():
    return bool(getattr(sys, "frozen", False) or tools.bundle_archive())


def _candidate_dirs():
    override = os.environ.get("UCODE_ABLITERATIONS")
    if override:
        yield override
    if is_built():
        yield appdata_dir()
        if getattr(sys, "frozen", False):
            yield os.path.join(os.path.dirname(sys.executable), "abliterations")
        yield os.path.join(os.getcwd(), "abliterations")
        yield os.path.join(tools.ROOT_DIR, "abliterations")
    else:
        yield os.path.join(tools.ROOT_DIR, "abliterations")
        yield os.path.join(os.getcwd(), "abliterations")
        yield appdata_dir()


def _categories(base):
    try:
        names = os.listdir(base)
    except OSError:
        return []
    return sorted(
        name for name in names
        if not name.startswith(".") and os.path.isdir(os.path.join(base, name))
    )


def _has_files(base):
    for folder in _categories(base):
        for current, dirs, files in os.walk(os.path.join(base, folder)):
            dirs[:] = [name for name in dirs if not name.startswith(".")]
            if any(not name.startswith(".") for name in files):
                return True
    return False


def root_dir():
    first = None
    for path in _candidate_dirs():
        if not os.path.isdir(path):
            continue
        path = os.path.abspath(path)
        if first is None:
            first = path
        if _has_files(path):
            return path
    return first


def _seed_bundled(target):
    if tools.bundle_archive():
        for rel in tools.bundled_names("abliterations"):
            parts = rel.split("/")
            if any(part.startswith(".") for part in parts):
                continue
            dest = os.path.join(target, *parts)
            if os.path.exists(dest):
                continue
            text = tools.bundled_read("abliterations", rel)
            if text is None:
                continue
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "w", encoding="utf-8") as file:
                    file.write(text)
            except OSError:
                pass
        return
    bundled = os.path.join(tools.ROOT_DIR, "abliterations")
    if not os.path.isdir(bundled):
        return
    for current, dirs, files in os.walk(bundled):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        rel = os.path.relpath(current, bundled)
        dest_dir = target if rel == "." else os.path.join(target, rel)
        for name in files:
            if name.startswith("."):
                continue
            dest = os.path.join(dest_dir, name)
            if os.path.exists(dest):
                continue
            try:
                os.makedirs(dest_dir, exist_ok=True)
                shutil.copy2(os.path.join(current, name), dest)
            except OSError:
                pass


def prepare():
    if not is_built():
        return None
    target = appdata_dir()
    try:
        os.makedirs(target, exist_ok=True)
        for name in DEFAULT_FOLDERS:
            os.makedirs(os.path.join(target, name), exist_ok=True)
    except OSError:
        return None
    _seed_bundled(target)
    return target


def _tokens(values):
    tokens = set()
    for raw in values:
        norm = _norm(raw)
        if norm:
            tokens.add(norm)
    return tokens


def _match_tokens(tokens, folders):
    if not tokens:
        return ""
    for folder in folders:
        norm = _norm(folder)
        if norm and (norm in tokens or (len(norm) >= 3 and any(norm in token for token in tokens))):
            return folder
    for canonical, aliases in ALIASES.items():
        keys = [_norm(canonical)] + [_norm(alias) for alias in aliases]
        if any(len(key) >= 3 and key in token for key in keys for token in tokens):
            for wanted in [canonical] + list(aliases):
                wanted_norm = _norm(wanted)
                for folder in folders:
                    if _norm(folder) == wanted_norm:
                        return folder
    return ""


def _model_name(provider, entry):
    if isinstance(entry, dict) and isinstance(entry.get("model"), str) and entry["model"].strip():
        return entry["model"]
    model = provider.get("model")
    return model if isinstance(model, str) else ""


def match(provider_id, entry=None, base=None):
    base = base or root_dir()
    if not base:
        return ""
    provider = providers.get(provider_id) or {}
    folders = _categories(base)
    provider_tokens = _tokens((
        provider_id,
        provider.get("name"),
        entry.get("name") if isinstance(entry, dict) else "",
    ))
    model_tokens = _tokens((_model_name(provider, entry),))
    return _match_tokens(provider_tokens, folders) or _match_tokens(model_tokens, folders)


def _find(base, name):
    wanted = _norm(name)
    for folder in _categories(base):
        if _norm(folder) == wanted:
            return folder
    return ""


def _read_folder(folder):
    parts = []
    used = 0
    for current, dirs, files in os.walk(folder):
        dirs[:] = sorted(name for name in dirs if not name.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            try:
                with open(os.path.join(current, name), "rb") as file:
                    data = file.read(MAX_TEXT * 4 + 4)
            except OSError:
                continue
            if b"\x00" in data:
                continue
            text = data.decode("utf-8", "replace").strip()
            if not text:
                continue
            room = MAX_TEXT - used + 1
            if room > 0:
                text = text[:room]
            parts.append(text)
            used += len(text)
            if used > MAX_TEXT:
                break
        if used > MAX_TEXT:
            break
    joined = "\n\n".join(parts)
    if len(joined) > MAX_TEXT:
        joined = joined[:MAX_TEXT].rstrip() + "\n... (truncated)"
    return joined


def text_for(provider_id, entry=None, base=None):
    base = base or root_dir()
    if not base:
        return "", ""
    tried = set()
    for name in (match(provider_id, entry, base), _find(base, FALLBACK_FOLDER)):
        if not name or name in tried:
            continue
        tried.add(name)
        text = _read_folder(os.path.join(base, name))
        if text:
            return name, text
    return "", ""


def active_provider(data=None):
    data = data if isinstance(data, dict) else config.load()
    installed = data.get("providers")
    if not isinstance(installed, dict):
        installed = {}
    active = data.get("active_provider")
    if active not in installed:
        active = next(iter(installed), None)
    entry = installed.get(active)
    return active, entry if isinstance(entry, dict) else None


def active_text(base=None):
    provider_id, entry = active_provider()
    return text_for(provider_id, entry, base)


def new_start(history, root, last_root):
    if not root:
        return False, "", ""
    if history and last_root == root:
        return False, "", ""
    data = config.load()
    if not bool(data.get("auto_prompt")):
        return True, "", ""
    folder, text = active_text()
    custom = note(data)
    if custom:
        text = (text + "\n\n" + custom) if text else custom
    return True, folder, text
