# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os

from ...ui import theme
from .. import providers
from ..app import config
from ..runtime import autoprompt

# Change this string to rename the command. Keep the leading "/".
COMMAND = "/abliterate"
USAGE = "Usage: Enabling Auto JB! To Add Custom Jailbreaks Check AppData! " + COMMAND + " [on [note]|off [note]|note <text>|note clear]"


def _usage():
    print(theme.MUTED + USAGE + theme.RESET)
    print()


def _state_line(enabled):
    state = "on" if enabled else "off"
    print(theme.MUTED + "Auto prompt: " + theme.WHITE + state + theme.RESET)


def _note_line():
    custom = autoprompt.note()
    print(theme.MUTED + "Custom note: " + theme.WHITE + (custom or "none") + theme.RESET)


def _describe():
    base = autoprompt.root_dir()
    provider_id, entry = autoprompt.active_provider()
    provider = providers.get(provider_id) if provider_id else None
    name = providers.label(provider) if provider else (provider_id or "none")
    print(theme.MUTED + "Provider: " + theme.WHITE + name + theme.RESET)
    if not base:
        print(theme.MUTED + "Abliterations folder: " + theme.WHITE + "not found" + theme.RESET)
        print(
            theme.DIM + "Create an abliterations folder with one subfolder for each provider (for example DeepSeek and Claude). "
            "Put it next to U-Code, in the folder where you start U-Code, or in "
            + autoprompt.appdata_dir() + theme.RESET
        )
        _note_line()
        return
    print(theme.MUTED + "Abliterations folder: " + theme.WHITE + base + theme.RESET)
    folder, text = autoprompt.text_for(provider_id, entry, base)
    if text:
        print(
            theme.MUTED + "Auto prompt text: " + theme.WHITE + folder + " folder ("
            + str(len(text)) + " characters)" + theme.RESET
        )
    else:
        print(
            theme.MUTED + "Auto prompt text: " + theme.WHITE + "none found (put text files in the "
            + autoprompt.FALLBACK_FOLDER + " folder at least)" + theme.RESET
        )
    _note_line()


def run(args):
    raw = args.strip()
    if not raw:
        _state_line(autoprompt.is_enabled())
        _describe()
        print(
            theme.DIM + "When on, U-Code sends the matching text and your custom note to the AI at the start of each new project. "
            "Use " + COMMAND + " on, " + COMMAND + " off, or " + COMMAND + " note <text>." + theme.RESET
        )
        print()
        return
    head, _, rest = raw.partition(" ")
    word = head.lower()
    rest = rest.strip()
    if word in ("on", "off"):
        try:
            autoprompt.set_enabled(word == "on")
            if rest:
                autoprompt.set_note(rest)
        except OSError as err:
            print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
            print()
            return
        _state_line(word == "on")
        _describe()
        print()
        return
    if word == "note":
        if not rest:
            _note_line()
            _usage()
            return
        if rest.lower() in ("clear", "none", "off"):
            rest = ""
        try:
            autoprompt.set_note(rest)
        except OSError as err:
            print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
            print()
            return
        if rest:
            print(theme.MUTED + "Custom note saved: " + theme.WHITE + rest + theme.RESET)
        else:
            print(theme.MUTED + "Custom note cleared." + theme.RESET)
        print()
        return
    _usage()
