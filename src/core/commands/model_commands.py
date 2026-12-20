# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from .. import providers
from ..app import config, errors
from ...ui import theme

USAGE = [
    "/models - list the models for the current provider",
    "/models change - change the model you are talking to",
    "/models fallback - set the fallback model",
    "/models info - show model details",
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


def _active(data):
    installed = data.get("providers", {})
    pid = data.get("active_provider")
    if pid not in installed:
        pid = next(iter(installed), None)
    if pid is None:
        return None, None
    provider = providers.get(pid)
    if provider is None:
        return None, None
    return providers.with_entry(provider, installed[pid]), installed[pid]


def _models(data):
    provider, entry = _active(data)
    if provider is None:
        _show(["No provider installed. Run /onboarding to add one."])
        return None
    try:
        models = providers.list_models(provider, entry.get("api_key", ""))
    except providers.ProviderError as err:
        _show([errors.explain(provider, err)])
        return None
    if not models:
        _show(["No models returned by " + provider["name"] + "."])
        return None
    return provider, entry, models


def _print_models(provider, entry, models, data):
    current = entry.get("model") or provider["model"]
    fallback = data.get("fallback_model")
    lines = ["Models for " + provider["name"] + ":"]
    for index, model in enumerate(models, 1):
        marks = []
        if model == current:
            marks.append("current")
        if model == fallback:
            marks.append("fallback")
        suffix = " (" + ", ".join(marks) + ")" if marks else ""
        lines.append("  " + str(index).rjust(3) + ". " + model + suffix)
    _show(lines)


def _list(data):
    found = _models(data)
    if found:
        provider, entry, models = found
        _print_models(provider, entry, models, data)


def _change(data):
    found = _models(data)
    if not found:
        return
    provider, entry, models = found
    _print_models(provider, entry, models, data)
    choice = _ask("Select the model: ")
    if not choice:
        return
    if choice.isdigit() and 1 <= int(choice) <= len(models):
        model = models[int(choice) - 1]
    elif choice in models:
        model = choice
    else:
        _show(["Not a valid option."])
        return
    entry["model"] = model
    config.save(data)
    _show(["Model set to " + model + "."])


def _fallback(data):
    found = _models(data)
    if not found:
        return
    provider, entry, models = found
    _print_models(provider, entry, models, data)
    choice = _ask("Pick the fallback model (0 for none): ")
    if not choice:
        return
    if choice in ("0", "none"):
        data["fallback_model"] = None
    elif choice.isdigit() and 1 <= int(choice) <= len(models):
        data["fallback_model"] = models[int(choice) - 1]
    elif choice in models:
        data["fallback_model"] = choice
    else:
        _show(["Not a valid option."])
        return
    config.save(data)
    _show(["Fallback model: " + (data.get("fallback_model") or "none") + "."])


def _info(data):
    provider, entry = _active(data)
    lines = []
    if provider is None:
        lines.append("No provider installed. Run /onboarding to add one.")
    else:
        lines.append("Provider: " + providers.label(provider))
        lines.append("Model: " + (entry.get("model") or provider["model"]))
        lines.append("Default model for " + provider["name"] + ": " + provider["model"])
    lines.append("Fallback model: " + (data.get("fallback_model") or "none"))
    _show(lines)


def run(args):
    parts = args.split(maxsplit=1)
    sub = parts[0].lower() if parts else ""
    data = config.load()
    if sub in ("", "list", "installed"):
        _list(data)
    elif sub == "change":
        _change(data)
    elif sub == "fallback":
        _fallback(data)
    elif sub == "info":
        _info(data)
    else:
        _show(['Unknown /models option "' + sub + '".'] + USAGE)
