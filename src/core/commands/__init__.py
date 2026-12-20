# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import webbrowser

from . import connector_commands, init_commands, local_commands, memory_commands, model_commands, placeholder_commands, polish_commands, preview_commands, provider_commands, session_commands, skill_commands, theme_commands, update_commands
from ..app import projects
from ..runtime import tools, undo

DISCORD_URL = "https://useless.best/discord"
CLEAR = object()
EXIT = object()
ONBOARD = object()
CHAT = object()
THINKING = object()
POLISH_NOW = object()
DONE = object()


class Compact:
    def __init__(self, args=""):
        self.args = args


class BuildMode:
    def __init__(self, args=""):
        self.args = args


class Context:
    pass


GO_WORDS = {"go", "yes", "yeah", "yep", "ok", "okay", "sure", "build", "proceed", "start", "approved", "do it", "go ahead", "yes go", "lets go", "let's go"}


def is_go(text):
    return text.strip().lower().strip("!., ") in GO_WORDS

OPTIONS = [
    ("/chat", "Talk to [U] Code in chat mode"),
    ("/buildmode", "Switch between build mode and plan mode ([plan|build])"),
    ("/polish", "Test and improve the result after a build ([on|off|passes N|now])"),
    (placeholder_commands.COMMAND, "Auto-send provider text on a new project ([on|off])"),
    ("/preview", "Serve the site on 127.0.0.1 and open it in your browser ([stop|shots])"),
    ("/theme", "Change the color theme (/theme <name>)"),
    ("/connectors", "Browse and add MCP connectors"),
    ("/skills", "Browse skills.sh, search, and install skills"),
    ("/local", "Search Hugging Face, download and run a local model"),
    ("/thinking", "Show what the model last thought"),
    ("/compact", "Replace the chat history with a summary"),
    ("/sessions", "List, open, or delete saved sessions"),
    ("/undo", "Undo file changes from the last turn"),
    ("/diff", "Show file changes made in this session"),
    ("/context", "Show estimated context use"),
    ("/create", "Create a project folder with a .ucode folder"),
    ("/init", "Write a starter UCODE.md for this project"),
    ("/memory", "Show or save notes for every project (/memory add <text>)"),
    ("/jobs", "List or stop background jobs (/jobs [kill <id>])"),
    ("/clear", "Start a new conversation (/reset, /new)"),
    ("/exit", "Leave the CLI (/quit)"),
    ("/cd <path>", "Move the session to another working directory"),
    ("/providers", "Manage providers (installed, change, uninstall, key, fallback, info)"),
    ("/models", "Manage models (change, fallback, info)"),
    ("/discord", "Open useless.best/discord"),
    ("/onboarding", "Set up U-Code and add providers"),
    ("/update", "Download and install the latest release"),
    ("/uninstall", "Remove U-Code (built executable only)"),
    ("/help", "Show this list"),
    ("/version", "Show the current version"),
]


def _chat(args, version):
    return CHAT


def _thinking(args, version):
    return THINKING


def _buildmode(args, version):
    return BuildMode(args)


def _polish(args, version):
    if args.strip().lower() == "now":
        return POLISH_NOW
    polish_commands.run(args)
    return DONE


def _placeholder(args, version):
    placeholder_commands.run(args)
    return DONE


def _preview(args, version):
    preview_commands.run(args)
    return DONE


def _theme(args, version):
    theme_commands.run(args)
    return DONE


def _connectors(args, version):
    connector_commands.run(args)
    return DONE


def _skills(args, version):
    skill_commands.run(args)
    return DONE


def _local(args, version):
    local_commands.run(args)
    return DONE


def _compact(args, version):
    return Compact(args)


def _sessions(args, version):
    return session_commands.run(args, os.getcwd())


def _undo(args, version):
    note = "Note: changes made by bash commands are not tracked."
    result = undo.undo()
    if result is None:
        return ["Nothing to undo in this session.", note]
    lines = []
    if result["restored"]:
        lines.append("Restored " + str(len(result["restored"])) + " file(s): " + ", ".join(undo.short(path) for path in result["restored"]))
    if result["removed"]:
        lines.append("Removed " + str(len(result["removed"])) + " new file(s): " + ", ".join(undo.short(path) for path in result["removed"]))
    if not lines:
        if result.get("skipped") and not result["errors"]:
            lines.append("Nothing was changed back because the file is over 500 KB.")
        elif not result["errors"]:
            lines.append("Undid the last change.")
    for error in result["errors"]:
        lines.append("Could not restore: " + error)
    if result.get("skipped"):
        lines.append("Skipped (over 500 KB): " + ", ".join(undo.short(path) for path in result["skipped"]))
    lines.append(note)
    return lines


def _diff(args, version):
    note = "Note: changes made by bash commands are not tracked."
    text = undo.diff()
    if not text:
        return ["No tracked changes in this session.", note]
    return text.splitlines() + ["", note]


def _context(args, version):
    return Context()


def _init(args, version):
    init_commands.run(args)
    return DONE


def _memory(args, version):
    memory_commands.run(args)
    return DONE


def _jobs(args, version):
    parts = args.strip().split()
    if len(parts) == 2 and parts[0].lower() in ("kill", "stop"):
        return [tools.run("kill", {"id": parts[1]}, os.getcwd())]
    return tools.jobs_report()


def _create(args, version):
    return projects.create(args)


def _providers(args, version):
    provider_commands.run(args)
    return DONE


def _models(args, version):
    model_commands.run(args)
    return DONE


def _update(args, version):
    update_commands.run(args)
    return DONE


def _uninstall(args, version):
    return ["/uninstall is only available in the built executable."]


def _clear(args, version):
    return CLEAR


def _exit(args, version):
    return EXIT


def _cd(args, version):
    if not args:
        return ["Usage: /cd <path>"]
    try:
        os.chdir(os.path.expanduser(args))
    except OSError as err:
        return ["/cd: " + (err.strerror or str(err)) + ": " + args]
    return [os.getcwd()]


def _discord(args, version):
    if webbrowser.open(DISCORD_URL):
        return ["Opening " + DISCORD_URL]
    return ["Could not open a browser. Visit " + DISCORD_URL]


def _onboarding(args, version):
    return ONBOARD


def _help(args, version):
    return ["Options:"] + ["  " + name.ljust(13) + desc for name, desc in OPTIONS]


def _version(args, version):
    return ["Version: " + version]


HANDLERS = {
    "/chat": _chat,
    "/buildmode": _buildmode,
    "/polish": _polish,
    placeholder_commands.COMMAND: _placeholder,
    "/preview": _preview,
    "/theme": _theme,
    "/connectors": _connectors,
    "/skills": _skills,
    "/local": _local,
    "/compact": _compact,
    "/sessions": _sessions,
    "/undo": _undo,
    "/diff": _diff,
    "/context": _context,
    "/init": _init,
    "/memory": _memory,
    "/jobs": _jobs,
    "/thinking": _thinking,
    "/create": _create,
    "/clear": _clear,
    "/exit": _exit,
    "/cd": _cd,
    "/discord": _discord,
    "/providers": _providers,
    "/models": _models,
    "/onboarding": _onboarding,
    "/update": _update,
    "/uninstall": _uninstall,
    "/help": _help,
    "/version": _version,
}

ALIASES = {
    "/reset": "/clear",
    "/new": "/clear",
    "/quit": "/exit",
    "clear": "/clear",
    "quit": "/exit",
    "exit": "/exit",
    "help": "/help",
    "version": "/version",
}


def run(line, version=""):
    parts = line.strip().split(maxsplit=1)
    if not parts:
        return []
    name = parts[0].lower()
    handler = HANDLERS.get(ALIASES.get(name, name))
    if handler is None:
        return ['Unknown command "' + parts[0] + '". Type /help for options.']
    return handler(parts[1].strip() if len(parts) > 1 else "", version)
