# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from getpass import getpass

from . import config
from .. import providers
from ..providers import freellmapi
from ...ui import theme

INTRO = (
    "Hello! We will now ask a few questions. If you do not feel comfortable "
    'answering a question, feel free to type "skip".'
)
EXPIRED = "Key seems to be expired. Please generate a new one."
UNREACHABLE = "Could not verify the key. Check your connection and try again."


def _ask(prompt):
    return input(theme.WHITE + prompt + theme.RESET).strip()


def _choose():
    print(theme.WHITE + "Please read these provider options and tell us what you would like to integrate first:" + theme.RESET)
    for index, provider in enumerate(providers.PROVIDERS, 1):
        print(
            theme.MUTED + str(index).rjust(3) + ". " + theme.WHITE + providers.label(provider).ljust(24)
            + theme.DIM + "get a key: " + provider["url"] + theme.RESET
        )
    while True:
        choice = _ask("Pick a provider by number or name (or type skip to finish): ")
        if choice.lower() == "skip":
            return None
        provider = providers.find(choice)
        if provider:
            return provider
        print(theme.DIM + "Not a valid option. Try again." + theme.RESET)


def _freellmapi(provider):
    print()
    if freellmapi.running():
        print(theme.DIM + "FreeLLMAPI is running at " + freellmapi.DASHBOARD_URL + "." + theme.RESET)
        return True
    print(theme.WHITE + "FreeLLMAPI runs on this computer at " + freellmapi.DASHBOARD_URL + ". It is not running now." + theme.RESET)
    print(theme.MUTED + "U-Code can run the official installer for you:" + theme.RESET)
    print(theme.WHITE + "  " + freellmapi.command_text() + theme.RESET)
    print(theme.DIM + "The installer downloads and runs code from freellmapi.co. Docker must be installed and running." + theme.RESET)
    print(theme.DIM + "It creates " + freellmapi.INSTALL_DIR + " in your home folder and starts a server on " + freellmapi.DASHBOARD_URL + "." + theme.RESET)
    answer = _ask("Run the installer now? (y/N): ")
    if not answer or answer.strip().lower() not in ("y", "yes"):
        print(theme.DIM + "Install skipped. Run the installer yourself, then run /onboarding again. More: " + provider["url"] + theme.RESET)
        return False
    print(theme.MUTED + "Running the FreeLLMAPI installer. This can take a few minutes..." + theme.RESET, flush=True)
    error = freellmapi.install()
    if error:
        print(theme.WHITE + "The FreeLLMAPI installer failed: " + error + theme.RESET)
        return False
    print(theme.DIM + "FreeLLMAPI is running at " + freellmapi.DASHBOARD_URL + "." + theme.RESET)
    return True


def _key(provider):
    print()
    print(theme.WHITE + provider["name"] + theme.RESET + theme.MUTED + " API key" + theme.RESET)
    if provider.get("key_url"):
        print(theme.DIM + "Open " + provider["key_url"] + " (create the dashboard account on first visit), add your free provider keys on the Keys page, and copy your unified key from the top of the page." + theme.RESET)
    while True:
        key = getpass(theme.WHITE + "Paste your key (or type skip): " + theme.RESET).strip()
        if not key or key.lower() == "skip":
            return None
        status = providers.check_key(provider, key)
        if status == "ok":
            print(theme.DIM + "Key accepted." + theme.RESET)
            return key
        if status == "rejected":
            print(theme.WHITE + EXPIRED + theme.DIM + " " + (provider.get("key_url") or provider["url"]) + theme.RESET)
        else:
            hint = " Make sure FreeLLMAPI is running at " + provider["key_url"] + "." if provider.get("key_url") else ""
            print(theme.WHITE + UNREACHABLE + hint + theme.RESET)


def run():
    data = config.load()
    data.setdefault("providers", {})
    print(theme.WHITE + INTRO + theme.RESET)
    print()
    name = _ask("What would you like Codie to call you? ")
    if name and name.lower() != "skip":
        data["name"] = name
    while True:
        provider = _choose()
        if provider is None:
            break
        if provider["id"] == "freellmapi" and not _freellmapi(provider):
            continue
        key = _key(provider)
        if key is None:
            continue
        data["providers"][provider["id"]] = {"name": provider["name"], "api_key": key, "model": provider["model"]}
        if not data.get("active_provider"):
            data["active_provider"] = provider["id"]
        more = _ask("Would you like to add another model? (yes/finish) ")
        if more.lower() not in ("y", "yes"):
            break
    data["onboarded"] = True
    try:
        config.save(data)
    except OSError as err:
        print(theme.DIM + "Could not save config: " + str(err) + theme.RESET)
        return
    print()
    print(theme.WHITE + "You're all set! Onboarding is finished." + theme.RESET)
    print(theme.DIM + "Config saved to " + config.path() + theme.RESET)
