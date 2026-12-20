# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from getpass import getpass

from .. import providers
from ..app import config
from ...ui import theme

USAGE = [
    "/providers installed - show installed providers",
    "/providers change - change the current provider",
    "/providers uninstall - remove an installed provider",
    "/providers key - change a provider's API key",
    "/providers fallback - set the fallback provider",
    "/providers info - show provider details",
]


def _show(lines):
    print("\n".join(theme.MUTED + line + theme.RESET for line in lines))
    print()


def _ask(prompt):
    try:
        return input(theme.WHITE + prompt + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _active_id(data):
    installed = data.get("providers", {})
    pid = data.get("active_provider")
    if pid in installed:
        return pid
    return next(iter(installed), None)


def _label(pid, entry):
    return (entry.get("name") or pid) + providers.free_mark(providers.get(pid))


def _pick_installed(data, prompt):
    installed = data.get("providers", {})
    if not installed:
        _show(["No providers installed. Run /onboarding to add one."])
        return None
    ids = list(installed)
    for index, pid in enumerate(ids, 1):
        entry = installed[pid]
        print(theme.MUTED + str(index).rjust(3) + ". " + theme.WHITE + _label(pid, entry) + theme.RESET)
    choice = _ask(prompt)
    if not choice:
        return None
    if choice.isdigit():
        index = int(choice)
        return ids[index - 1] if 1 <= index <= len(ids) else None
    if choice in installed:
        return choice
    for pid in ids:
        if (installed[pid].get("name") or "").lower() == choice.lower():
            return pid
    _show(["Not a valid option."])
    return None


def _installed(data):
    installed = data.get("providers", {})
    if not installed:
        _show(["No providers installed. Run /onboarding to add one."])
        return
    active = _active_id(data)
    lines = ["Installed providers:"]
    for pid, entry in installed.items():
        provider = providers.get(pid)
        model = entry.get("model") or (provider["model"] if provider else "")
        marks = []
        if pid == active:
            marks.append("active")
        if pid == data.get("fallback_provider"):
            marks.append("fallback")
        suffix = " (" + ", ".join(marks) + ")" if marks else ""
        lines.append("  " + pid.ljust(12) + _label(pid, entry).ljust(20) + model + suffix)
    _show(lines)


def _change(data):
    pid = _pick_installed(data, "Select the provider to use: ")
    if pid is None:
        return
    data["active_provider"] = pid
    config.save(data)
    entry = data["providers"][pid]
    provider = providers.get(pid)
    model = entry.get("model") or (provider["model"] if provider else "")
    _show(["Using " + (entry.get("name") or pid) + " with model " + model + "."])


def _uninstall(data):
    pid = _pick_installed(data, "Select the provider to uninstall: ")
    if pid is None:
        return
    entry = data["providers"].pop(pid)
    if data.get("active_provider") == pid:
        data["active_provider"] = next(iter(data["providers"]), None)
    if data.get("fallback_provider") == pid:
        data["fallback_provider"] = None
    config.save(data)
    _show(["Uninstalled " + (entry.get("name") or pid) + "."])


def _key(data):
    pid = _pick_installed(data, "Select the provider to change the key for: ")
    if pid is None:
        return
    provider = providers.get(pid)
    if provider is None:
        _show(["Unknown provider: " + pid])
        return
    if provider.get("auth") == "none":
        _show([provider["name"] + " is local and needs no API key."])
        return
    provider = providers.with_entry(provider, data["providers"][pid])
    if provider.get("key_url"):
        _show(["Get the key from " + provider["key_url"] + " (Keys page)."])
    try:
        key = getpass(theme.WHITE + "Paste the new key: " + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return
    if not key:
        return
    status = providers.check_key(provider, key)
    if status == "ok":
        data["providers"][pid]["api_key"] = key
        config.save(data)
        _show(["Key updated for " + provider["name"] + "."])
    elif status == "rejected":
        _show(["Key seems to be expired. Please generate a new one.", "Get one at " + (provider.get("key_url") or provider["url"])])
    else:
        hint = " Make sure FreeLLMAPI is running at " + provider["key_url"] + "." if provider.get("key_url") else ""
        _show(["Could not verify the key. Check your connection and try again." + hint])


def _fallback(data):
    installed = data.get("providers", {})
    if not installed:
        _show(["No providers installed. Run /onboarding to add one."])
        return
    ids = list(installed)
    lines = ["Fallback provider (used when the active provider fails):"]
    for index, pid in enumerate(ids, 1):
        lines.append("  " + str(index).rjust(3) + ". " + _label(pid, installed[pid]))
    lines.append("    0. none")
    _show(lines)
    choice = _ask("Pick the fallback provider (0 for none): ")
    if not choice:
        return
    if choice in ("0", "none"):
        data["fallback_provider"] = None
    elif choice.isdigit() and 1 <= int(choice) <= len(ids):
        data["fallback_provider"] = ids[int(choice) - 1]
    else:
        _show(["Not a valid option."])
        return
    config.save(data)
    fallback = data.get("fallback_provider")
    name = (data["providers"][fallback].get("name") or fallback) if fallback else "none"
    _show(["Fallback provider: " + name + "."])


def _info(data):
    installed = data.get("providers", {})
    active = _active_id(data)
    lines = ["Providers:"]
    if not installed:
        lines.append("  none installed. Run /onboarding to add one.")
    for pid, entry in installed.items():
        provider = providers.get(pid)
        model = entry.get("model") or (provider["model"] if provider else "")
        lines.append("  " + _label(pid, entry) + (" (active)" if pid == active else ""))
        lines.append("    id:    " + pid)
        lines.append("    model: " + model)
        if provider and provider.get("auth") == "none":
            lines.append("    key:   none needed")
            lines.append("    server: " + str(entry.get("base_url") or provider["base_url"]))
        else:
            key = entry.get("api_key", "")
            masked = ("..." + key[-4:]) if len(key) > 4 else "****"
            lines.append("    key:   " + masked)
        if provider:
            lines.append("    docs:  " + provider["url"])
    fallback = data.get("fallback_provider")
    fallback_name = (installed[fallback].get("name") or fallback) if fallback in installed else "none"
    lines.append("Fallback provider: " + fallback_name)
    lines.append("Fallback model: " + (data.get("fallback_model") or "none"))
    _show(lines)


def run(args):
    parts = args.split(maxsplit=1)
    sub = parts[0].lower() if parts else ""
    data = config.load()
    if sub in ("", "help"):
        _show(USAGE)
    elif sub == "installed":
        _installed(data)
    elif sub == "change":
        _change(data)
    elif sub == "uninstall":
        _uninstall(data)
    elif sub == "key":
        _key(data)
    elif sub == "fallback":
        _fallback(data)
    elif sub == "info":
        _info(data)
    else:
        _show(['Unknown /providers option "' + sub + '".'] + USAGE)
