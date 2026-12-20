# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os
import sys
import threading
import urllib.request

from src.core import commands
from src.core.app import config, onboarding, projects
from src.core.commands import local_commands, session_commands
from src.core.runtime import agent, autoprompt, chat, polish, preview, screenshot, tools, undo, updates
from src.ui import theme, thinking

VERSION_URL = "https://raw.githubusercontent.com/UselessBreaksAi/U-Code/refs/heads/main/version.json"

BANNER = [
    "████╗██╗   ██╗████╗         ██████╗               ██╗",
    "██╔═╝██║   ██║╚═██║       ██╔═════╝  ████╗    ██████║  ████╗",
    "██║  ██║   ██║  ██║       ██║      ██╔═══██╗██╔═══██║████████╗",
    "██║  ██║   ██║  ██║       ██║      ██║   ██║██║   ██║██╔═════╝",
    "████╗╚═████╔═╝████║       ╚═██████╗╚═████╔═╝╚═██████║╚═██████╗",
    "╚═══╝  ╚═══╝  ╚═══╝         ╚═════╝  ╚═══╝    ╚═════╝  ╚═════╝",
]


def fetch_version():
    try:
        with urllib.request.urlopen(VERSION_URL, timeout=5) as res:
            data = json.load(res)
        version = data.get("version") if isinstance(data, dict) else None
    except (OSError, ValueError):
        version = None
    return version if isinstance(version, str) and version else "unavailable"


def startup_info():
    result = {"version": "unavailable", "notice": None}

    def load_version():
        try:
            result["version"] = fetch_version()
        except Exception:
            result["version"] = "unavailable"

    def load_notice():
        try:
            result["notice"] = updates.check()
        except Exception:
            result["notice"] = None

    threads = [
        threading.Thread(target=load_version, daemon=True),
        threading.Thread(target=load_notice, daemon=True),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return result["version"], result["notice"]


def show_header(version, notice=""):
    print(theme.WHITE + "\n".join(BANNER) + theme.RESET)
    print()
    print(theme.MUTED + "Version: " + theme.WHITE + version + theme.RESET)
    print(theme.DIM + "type " + theme.WHITE + "help" + theme.DIM + " for options" + theme.RESET)
    if not config.is_onboarded():
        print(theme.MUTED + "Please run " + theme.WHITE + "/onboarding" + theme.MUTED + " to get started" + theme.RESET)
    if notice:
        print()
        print(theme.WHITE + notice + theme.RESET)
    print()


def main():
    if os.name == "nt":
        os.system("")
        sys.stdout.reconfigure(encoding="utf-8")
    saved_theme = config.load().get("theme")
    if isinstance(saved_theme, str):
        theme.use(saved_theme)
    autoprompt.prepare()
    updates.cleanup_old()
    version, notice = startup_info()
    show_header(version, notice)
    local_commands.ensure_running()
    current_session = session_commands.create(os.getcwd())
    history = []
    chat_mode = False
    build_mode = "build"
    plan_pending = False
    undo.use(current_session["id"])
    last_thinking = [""]
    last_request = [""]

    def save_session():
        if not history and not current_session.get("updated"):
            return
        try:
            session_commands.save(current_session, history, chat_mode, build_mode, plan_pending, os.getcwd())
        except (OSError, ValueError):
            pass

    def open_session(state):
        nonlocal current_session, chat_mode, build_mode, plan_pending
        save_session()
        current_session = state
        undo.use(current_session["id"])
        history[:] = [item for item in current_session.get("history") or [] if isinstance(item, dict)]
        chat_mode = bool(current_session.get("chat_mode"))
        build_mode = current_session.get("build_mode") if current_session.get("build_mode") in ("plan", "build") else "build"
        plan_pending = bool(current_session.get("plan_pending"))
        last_request[0] = ""
        tools.clear_todos()

    def new_session():
        nonlocal current_session
        save_session()
        current_session = session_commands.create(os.getcwd())
        undo.use(current_session["id"])
        history.clear()
        last_request[0] = ""
        tools.clear_todos()

    def turn_handlers(view, printed):
        def show_piece(piece):
            view.finish()
            printed[0] = True
            print(theme.WHITE + piece + theme.RESET, end="", flush=True)

        def show_tool(name, args):
            view.finish()
            summary = json.dumps(args, ensure_ascii=False)
            if name.lower() == "agent" and isinstance(args, dict) and args.get("prompt"):
                summary = str(args.get("agent") or "subagent") + ": " + str(args["prompt"])
            if len(summary) > 80:
                summary = summary[:77] + "..."
            print(theme.MUTED + "  [" + name + "] " + summary + theme.RESET)

        def show_tool_result(name, args, result):
            if name.lower() in ("todo", "todowrite", "todo_write") and not result.startswith("Error:"):
                print(theme.MUTED + "\n".join("  " + line for line in result.splitlines()) + theme.RESET)

        def show_polish(number, total):
            view.finish()
            print("\n" + theme.MUTED + "Polish pass " + str(number) + " of " + str(total) + ": testing and improving the result." + theme.RESET, flush=True)

        return show_piece, show_tool, show_tool_result, show_polish

    def start_stream():
        printed = [False]
        view = thinking.ThinkingView()
        show_piece, show_tool, show_tool_result, show_polish = turn_handlers(view, printed)
        stop = threading.Event()
        watcher = None
        if sys.stdin.isatty() and sys.stdout.isatty():
            watcher = threading.Thread(target=thinking.start_tab_watcher, args=(view.toggle, stop), daemon=True)
            watcher.start()
        return {
            "view": view, "printed": printed, "piece": show_piece, "tool": show_tool,
            "result": show_tool_result, "polish": show_polish, "stop": stop, "watcher": watcher,
        }

    def stop_watcher(stream):
        stream["stop"].set()
        if stream["watcher"]:
            stream["watcher"].join(timeout=0.5)
            stream["watcher"] = None

    def offer_preview(root):
        try:
            answer = input(theme.WHITE + "Open a preview of the site in your browser? (y/n) " + theme.RESET)
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if answer.strip().lower() not in ("y", "yes"):
            return
        try:
            info = preview.start(root)
        except preview.PreviewError as err:
            print(theme.MUTED + str(err) + theme.RESET)
            return
        opened = preview.open_browser(info["url"])
        print(theme.MUTED + "Preview: " + theme.WHITE + info["url"] + theme.RESET)
        if not opened:
            print(theme.MUTED + "Could not open a browser. Open the URL above yourself." + theme.RESET)

    flags = [arg.lower() for arg in sys.argv[1:]]
    if "--continue" in flags:
        saved = session_commands.latest(os.getcwd())
        if saved is not None:
            open_session(saved)
            print(theme.MUTED + "Resumed session: " + (current_session.get("title") or "New session") + theme.RESET)
        else:
            print(theme.MUTED + "No saved session for this folder." + theme.RESET)
    elif "--resume" in flags:
        action = session_commands.run("", os.getcwd())
        if action is not None and action.kind == "open" and action.session is not None:
            open_session(action.session)
            print(theme.MUTED + "Resumed session: " + (current_session.get("title") or "New session") + theme.RESET)
    start_project = projects.current()
    last_root = [start_project[0] if start_project else os.getcwd()]
    while True:
        try:
            raw = input(theme.WHITE + "> " + theme.RESET)
        except (EOFError, KeyboardInterrupt):
            tools.stop_all_jobs()
            preview.stop()
            print()
            return
        text = raw.strip()
        if not text:
            continue
        project = projects.current()
        if not text.startswith("/") and (chat_mode or project):
            try:
                if chat.auto_compact(history, config.load()):
                    print(theme.MUTED + "Context auto-compacted." + theme.RESET)
            except chat.ChatError as err:
                print(theme.MUTED + "Could not auto-compact context: " + str(err) + theme.RESET)
            auto_text = ""
            if not chat_mode:
                started, folder, auto_text = autoprompt.new_start(history, project[0], last_root[0])
                if started:
                    if autoprompt.is_enabled():
                        if auto_text:
                            source = folder + " text" if folder else "custom note"
                            if folder and autoprompt.note():
                                source += " and custom note"
                            print(theme.MUTED + "Auto prompt: sending the " + source + " to the AI for this new project." + theme.RESET)
                        else:
                            print(theme.MUTED + "Auto prompt is on, but no text was found in the abliterations folder." + theme.RESET)
                    last_root[0] = project[0]
            stream = start_stream()
            view = stream["view"]
            printed = stream["printed"]
            offer = False
            gallery_before = screenshot.last_gallery()
            try:
                if chat_mode:
                    chat.send(text, history, stream["piece"], view.on_thinking)
                else:
                    mode = build_mode
                    prompt_text = text
                    if plan_pending and commands.is_go(text):
                        build_mode = "build"
                        plan_pending = False
                        mode = "build"
                        prompt_text = text + "\n\n(User approved the plan. Build it now in build mode.)"
                        print(theme.MUTED + "Plan approved. Switching to build mode." + theme.RESET)
                    before_site = polish.snapshot(project[0]) if mode == "build" else None
                    agent.run(
                        prompt_text, history, project[0], stream["piece"], stream["tool"],
                        view.on_thinking, view.finish, mode=mode,
                        on_tool_result=stream["result"],
                        auto_polish=polish.is_enabled(), on_polish=stream["polish"],
                        auto_prompt=auto_text or None,
                    )
                    last_request[0] = text
                    if mode == "plan":
                        plan_pending = True
                    if before_site is not None and preview.changed_web(before_site, polish.snapshot(project[0])) and preview.find_site(project[0]) is not None:
                        stop_watcher(stream)
                        offer = True
                view.finish()
                save_session()
            except chat.ChatError as err:
                view.finish()
                if printed[0]:
                    print()
                print(theme.MUTED + ("Chat failed: " if chat_mode else "Agent failed: ") + str(err) + theme.RESET)
                print()
                continue
            finally:
                stop_watcher(stream)
            gallery_after = screenshot.last_gallery()
            if gallery_after and gallery_after != gallery_before:
                print(theme.DIM + "Screenshots saved: " + gallery_after + " (/preview shots opens them)" + theme.RESET)
            if offer:
                offer_preview(project[0])
            if view.text:
                last_thinking[0] = view.text
            print()
            print()
            continue
        result = commands.run(raw, version)
        if result is commands.POLISH_NOW:
            project = projects.current()
            if project is None:
                print(theme.MUTED + "No project folder here. Use /create or /cd first." + theme.RESET)
            elif not history:
                print(theme.MUTED + "Nothing to polish yet. Build or change something first." + theme.RESET)
            else:
                stream = start_stream()
                view = stream["view"]
                gallery_before = screenshot.last_gallery()
                try:
                    agent.polish_now(
                        history, project[0], on_text=stream["piece"], on_tool=stream["tool"],
                        on_thinking=view.on_thinking, on_step=view.finish,
                        on_tool_result=stream["result"], on_polish=stream["polish"],
                        request=last_request[0],
                    )
                    view.finish()
                    save_session()
                except chat.ChatError as err:
                    view.finish()
                    print(theme.MUTED + "Polish failed: " + str(err) + theme.RESET)
                finally:
                    stop_watcher(stream)
                gallery_after = screenshot.last_gallery()
                if gallery_after and gallery_after != gallery_before:
                    print(theme.DIM + "Screenshots saved: " + gallery_after + " (/preview shots opens them)" + theme.RESET)
                if view.text:
                    last_thinking[0] = view.text
            print()
            continue
        if result is commands.EXIT:
            tools.stop_all_jobs()
            preview.stop()
            print()
            return
        if result is commands.CLEAR:
            new_session()
            plan_pending = False
            print("\033[H\033[2J", end="")
            show_header(version)
            continue
        if result is commands.ONBOARD:
            try:
                onboarding.run()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            print()
            show_header(version)
            continue
        if result is commands.CHAT:
            if chat_mode:
                new_session()
                plan_pending = False
                chat_mode = False
                print(theme.MUTED + "Chat mode off." + theme.RESET)
            elif not config.load().get("providers"):
                print(theme.MUTED + "No provider installed. Run /onboarding to add one." + theme.RESET)
            else:
                new_session()
                plan_pending = False
                chat_mode = True
                print(theme.MUTED + "Chat mode on. Type a message to talk to [U] Code. Use / commands as usual, or /chat again to leave." + theme.RESET)
            print()
            continue
        if isinstance(result, commands.BuildMode):
            choice = result.args.strip().lower()
            if choice in ("plan", "build"):
                build_mode = choice
            elif not choice:
                build_mode = "plan" if build_mode == "build" else "build"
            else:
                print(theme.MUTED + "Usage: /buildmode [plan|build]" + theme.RESET)
                print()
                continue
            if build_mode == "build":
                plan_pending = False
            print(theme.MUTED + "Build mode: " + build_mode + theme.RESET)
            print()
            continue
        if result is commands.THINKING:
            if not last_thinking[0]:
                print(theme.MUTED + "Nothing to show yet." + theme.RESET)
            else:
                print(theme.DIM + "Thinking:" + theme.RESET)
                print(theme.MUTED + last_thinking[0] + theme.RESET)
            print()
            continue
        if isinstance(result, commands.Compact):
            try:
                chat.compact(history, result.args)
            except chat.ChatError as err:
                print(theme.MUTED + "Compact failed: " + str(err) + theme.RESET)
            else:
                print(theme.MUTED + "Conversation compacted. Context replaced with a summary." + theme.RESET)
            print()
            continue
        if isinstance(result, commands.Context):
            lines = chat.context_lines(history, config.load())
            print("\n".join(theme.MUTED + line + theme.RESET for line in lines))
            print()
            continue
        if isinstance(result, session_commands.Action):
            if result.kind == "open" and result.session is not None:
                open_session(result.session)
                opened_project = projects.current()
                last_root[0] = opened_project[0] if opened_project else os.getcwd()
                print(theme.MUTED + "Opened session: " + (current_session.get("title") or "New session") + theme.RESET)
            elif result.kind == "new":
                new_session()
                plan_pending = False
                print(theme.MUTED + "Started a new session." + theme.RESET)
            print()
            continue
        if result is commands.DONE:
            continue
        print("\n".join(theme.MUTED + line + theme.RESET for line in result))
        print()


if __name__ == "__main__":
    main()
