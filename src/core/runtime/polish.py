# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import re
import shutil
import tempfile

from ..app import config
from . import preview

PASSES = 2
MIN_PASSES = 1
MAX_PASSES = 5
MAX_REQUEST = 1200
IGNORED_DIRS = preview.IGNORED_DIRS
WEBSITE_EXTENSIONS = preview.UI_EXTENSIONS

WEBSITE_STEPS = """- Use the check tool at the start of every pass and fix every problem it lists.
- You cannot open a browser yourself. U-Code takes real screenshots of the page with a headless browser when Chrome or Edge is installed, and attaches them to this message. If screenshots are attached, look at each one and fix what you see. If none are attached, you have no way to see the rendered page: do not claim that you viewed it.
- Start a local server on 127.0.0.1 in the background (for example: python -m http.server 8000) and load each page with the web tool to confirm it is served. Read the HTML, CSS and JS files to check behaviour and layout.
- Run any tests, build or linter the project has.
- Stop the server and every other job you started before the pass ends."""

CODE_STEPS = """- Run the tests, build, type check or linter if the project has them. If it has none, run the program or import the changed code to prove that it works.
- Stop every background job you started before the pass ends."""

WEBSITE_CHECKS = """- The CSS handles 320, 768 and 1280 pixels wide: no fixed widths that overflow, no sideways scroll, no clipped or overlapping text.
- Every link, image, script and font points to a file that exists or to an id in the page. Nothing loads from a CDN or a remote URL.
- Every id, class and data attribute the script uses exists in the HTML. Trace the event and keyboard code for the menu, tabs, filters, forms and dialogs. Escape closes overlays and focus returns to the button that opened them. The page behind an open overlay is inert.
- Body text has a contrast of at least 4.5:1 on its real background. Focus rings are visible. Every image has correct alt text. Every field has a label and shows its error next to the field.
- Type scale, spacing, colors, radii and shadows are consistent. Body text has a line height of at least 1.5.
- The layout looks finished: aligned edges, balanced whitespace, a clear visual hierarchy, hover and active states, and no placeholder copy, lorem ipsum or missing images.
- The design has a clear point of view and does not look like a generic template. The copy is short and concrete."""

CODE_CHECKS = """- The result meets every part of the request.
- Edge cases and failure paths are handled and give clear messages.
- There is no dead code, debug output, unused import or leftover temporary file.
- The code matches the project style and changes nothing outside the task."""

SHOT_NOTES = {
    "attached": (
        "Screenshots of the page at 320, 768 and 1280 pixels wide are attached to this message. "
        "They show the page as a real browser renders it. Look at each image and fix the problems you see."
    ),
    "saved": (
        "Screenshots at 320, 768 and 1280 pixels wide were saved, but they are not attached to this message, "
        "so you cannot see them. Do not claim that you saw them. Files: {paths}. "
        "The user can open this gallery: {gallery}."
    ),
    "no_browser": (
        "U-Code found no Chrome or Edge browser, so it could not take screenshots. "
        "You have no way to see the rendered page. Do not claim that you saw it."
    ),
    "no_pages": "U-Code found no HTML page to screenshot. Build the page first, then check it with the check tool.",
    "failed": (
        "U-Code tried to take screenshots but the browser failed. You have no screenshots to look at. "
        "Do not claim that you saw the page."
    ),
}

KIND_LABELS = {
    "website": "website",
    "discord_bot": "Discord bot",
    "python": "Python app",
    "node": "Node.js app",
    "unknown": "project",
}
BOT_IMPORTS = re.compile(r"^\s*(?:import|from)\s+(?:discord|nextcord|pycord|disnake|hikari)\b", re.M)
MAX_SCAN_FILES = 60

TEST_BODIES = {
    "website": (
        "Your job: test the website like a user would.\n"
        "1. Call the check tool with {\"path\": \".\"} and read the result.\n"
        "2. Start a local server on 127.0.0.1 in the background (for example: python -m http.server 8000 in the folder with index.html). Load the page with the web tool to confirm it is served. Fetch each local page, stylesheet and script to confirm it loads.\n"
        "3. Run the tests, build or linter the project has, if any.\n"
        "4. Read the HTML, CSS and JS. Check that every id and data attribute the script uses is in the HTML, that links go to real files or ids, that the mobile menu, tabs, filters, forms and dialogs work, and that Escape closes overlays.\n"
        "5. Report real problems only: what is wrong, file:line and what you ran."
    ),
    "discord_bot": (
        "Your job: test the Discord bot without connecting to Discord and without any real token.\n"
        "1. Read the entry point, commands, cogs and config. Never print, copy or use a token from .env or config.\n"
        "2. Compile every Python file (for example: python -m py_compile bot.py). Run the tests, linter or type check the project has, if any.\n"
        "3. From the system temp folder, run short python scripts that import the command modules with a fake token environment variable and network calls stubbed. Check that each cog and command loads, that command names and aliases do not clash, and that commands that change server data have permission or admin checks.\n"
        "4. Read the event handlers for real bugs: blocking calls inside async functions, missing await, missing intents for the events used, uncaught exceptions.\n"
        "5. Report real problems only: what is wrong, file:line and what you ran."
    ),
    "python": (
        "Your job: test the Python app with real commands.\n"
        "1. Run the tests, linter or type check the project has (for example: python -m unittest, python -m pytest, ruff, mypy). If it has none, compile every file with python -m py_compile and import the modules.\n"
        "2. Run each entry point with --help or a small valid input, and check the exit codes and error messages.\n"
        "3. Exercise the main feature from the user's request with real input. If the app starts a server, start it on 127.0.0.1 and call it with the web tool or a python command. Use the temp folder for any output files.\n"
        "4. Report real problems only: what is wrong, file:line and the command you ran."
    ),
    "node": (
        "Your job: test the Node.js app with real commands.\n"
        "1. Run the tests and build scripts the project has (npm test, npm run build, if defined in package.json).\n"
        "2. Run the program or import the changed modules with node to prove that it works. If it starts a server, start it on 127.0.0.1 and call it with the web tool.\n"
        "3. Check the main feature from the user's request with real input. Use the temp folder for any output files.\n"
        "4. Report real problems only: what is wrong, file:line and the command you ran."
    ),
    "unknown": (
        "Your job: test the project with real commands.\n"
        "1. Run the tests, build or linter the project has, if any. If it has none, run or import the changed code to prove that it works.\n"
        "2. Exercise the main feature from the user's request with real input. Start any server on 127.0.0.1 and call it with the web tool.\n"
        "3. Report real problems only: what is wrong, file:line and what you ran."
    ),
}

SECURITY_BODIES = {
    "website": (
        "Your job: security review the website. Report real risks only; do not invent problems and do not fix anything.\n"
        "1. Read the HTML, the scripts, the forms and any server code. Look for real risks: cross-site scripting (innerHTML, insertAdjacentHTML, document.write or eval with user or URL input), links that put URL input into location, target=\"_blank\" without rel=\"noopener\", forms that send data to remote URLs or over http, unsafe postMessage handlers, secrets or API keys in the page or scripts, and remote scripts.\n"
        "2. Use grep for secret-like strings and http:// or https:// loads. Report the file and key name, never the value.\n"
        "3. Report each finding with severity (high, medium, low), file:line, the risk and the smallest fix."
    ),
    "discord_bot": (
        "Your job: security review the Discord bot. Report real risks only; do not invent problems and do not fix anything.\n"
        "1. Read the bot code and config handling. Look for real risks: hardcoded tokens or keys, tokens or keys printed to logs, commands that change server data without permission or admin checks, user or message input passed to eval, exec, subprocess or shell, SQL or file paths without validation, @everyone or role ping abuse, unsafe pickle or yaml.load, and secrets committed in .env or config files (report the file and key name, never the value).\n"
        "2. Use grep for token-like strings, eval, exec, shell=True and pickle. Read the permission checks on moderation and admin commands.\n"
        "3. Report each finding with severity (high, medium, low), file:line, the risk and the smallest fix."
    ),
    "python": (
        "Your job: security review the Python app. Report real risks only; do not invent problems and do not fix anything.\n"
        "1. Read the code. Look for real risks: eval or exec with input, subprocess with shell=True or input in commands, SQL built with string formatting, unsafe pickle or yaml.load, path traversal by joining input into file paths without checks, secrets or tokens in source or logs, weak validation on entry points, and loose file permissions.\n"
        "2. Use grep for eval, exec, shell=True, pickle, yaml.load, password, token and secret. Report the file and key name, never the value.\n"
        "3. Report each finding with severity (high, medium, low), file:line, the risk and the smallest fix."
    ),
    "node": (
        "Your job: security review the Node.js app. Report real risks only; do not invent problems and do not fix anything.\n"
        "1. Read the code. Look for real risks: eval or new Function with input, child_process with input in commands, cross-site scripting via innerHTML, secrets in source, path traversal by joining input into file paths, and unsafe dependencies.\n"
        "2. Use grep for eval, exec, spawn, innerHTML, token and secret. Report the file and key name, never the value.\n"
        "3. Report each finding with severity (high, medium, low), file:line, the risk and the smallest fix."
    ),
    "unknown": (
        "Your job: security review the project. Report real risks only; do not invent problems and do not fix anything.\n"
        "1. Read the code and look for real risks: injection, unsafe input handling, secrets in source or logs, path traversal, and unsafe deserialization.\n"
        "2. Use grep for eval, exec, shell=True, pickle, password, token and secret. Report the file and key name, never the value.\n"
        "3. Report each finding with severity (high, medium, low), file:line, the risk and the smallest fix."
    ),
}

FRONTEND_BODY = (
    "Your job: review the UI code for usability and accessibility problems. Report real problems only; do not invent problems and do not fix anything.\n"
    "1. Read the HTML, CSS and scripts. Check labels for every field, alt text for every image, heading order, visible focus styles, keyboard use (Tab, Enter, Space, Escape), text contrast on the real background, touch target sizes, and layout rules for 320, 768 and 1280 pixels wide.\n"
    "2. Check the copy: placeholder text, unclear buttons, unlabeled icons, empty states.\n"
    "3. Report each problem with file:line and the smallest fix."
)

REVIEW_BODY = (
    "Your job: code review the project for real bugs. Report must-fix problems only; do not fix anything.\n"
    "1. Read the main code paths, entry points and error handling. Look for correctness bugs, edge cases, unhandled errors, blocking calls inside async code and missing await.\n"
    "2. Run the tests or compile the code if that helps you confirm a suspected bug. Do not change files.\n"
    "3. Report each problem with file:line, why it is wrong and the smallest fix."
)

FIRST_LEAD = "Step 2: Review the work. Find real problems and weak spots, then fix them:"
FINAL_LEAD = "Step 2: Review again with fresh eyes. Pass 1 fixed the first problems. Find what still falls short and make it better:"
FINAL_NOTE = (
    "This is the last pass. Do not undo correct work. Raise the quality of what the user sees first: "
    "layout, wording, states and polish. Make the result as good as it can be."
)


def is_enabled():
    value = config.load().get("polish")
    return True if value is None else bool(value)


def set_enabled(enabled):
    data = config.load()
    data["polish"] = bool(enabled)
    config.save(data)


def passes():
    try:
        value = int(config.load().get("polish_passes"))
    except (TypeError, ValueError):
        return PASSES
    return value if MIN_PASSES <= value <= MAX_PASSES else PASSES


def set_passes(count):
    count = int(count)
    if not MIN_PASSES <= count <= MAX_PASSES:
        raise ValueError("Polish passes must be between " + str(MIN_PASSES) + " and " + str(MAX_PASSES) + ".")
    data = config.load()
    data["polish_passes"] = count
    config.save(data)


def has_website(root):
    try:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name not in IGNORED_DIRS and not name.startswith(".")]
            rel = os.path.relpath(folder, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth >= 2:
                dirs[:] = []
            if any(name.lower().endswith(WEBSITE_EXTENSIONS) for name in files):
                return True
    except OSError:
        return False
    return False


def snapshot(root):
    files = {}
    root = os.path.abspath(root)
    try:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [name for name in dirs if name not in IGNORED_DIRS and not name.startswith(".")]
            for name in names:
                full = os.path.join(folder, name)
                try:
                    info = os.stat(full)
                except OSError:
                    continue
                files[os.path.relpath(full, root)] = (info.st_size, info.st_mtime_ns)
    except OSError:
        pass
    return files


def _walk_files(root, extensions, max_depth=2):
    found = []
    root = os.path.abspath(root)
    try:
        for folder, dirs, names in os.walk(root):
            dirs[:] = sorted(name for name in dirs if name not in IGNORED_DIRS and not name.startswith("."))
            rel = os.path.relpath(folder, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth >= max_depth:
                dirs[:] = []
            for name in sorted(names):
                if name.lower().endswith(extensions):
                    found.append(os.path.join(folder, name))
    except OSError:
        pass
    return found


def _small_text(path, limit=200000):
    try:
        if os.path.getsize(path) > limit:
            return ""
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read(limit)
    except OSError:
        return ""


def _is_discord_bot(root):
    for name in ("requirements.txt", "pyproject.toml", "Pipfile", "package.json"):
        text = _small_text(os.path.join(root, name))
        if not text:
            continue
        low = text.lower()
        if any(word in low for word in ("discord.py", "discord.js", "nextcord", "py-cord", "pycord", "disnake")):
            return True
        if re.search(r"(?m)^\s*discord\s*(?:[<>=~!\[;]|$)", low):
            return True
    for path in _walk_files(root, (".py", ".js", ".mjs", ".ts", ".jsx", ".tsx"))[:MAX_SCAN_FILES]:
        text = _small_text(path)
        if not text:
            continue
        if BOT_IMPORTS.search(text):
            return True
        low = text.lower()
        if "discord.js" in low and ("require(" in low or "import " in low):
            return True
    return False


def project_kind(root):
    root = os.path.abspath(root)
    if _is_discord_bot(root):
        return "discord_bot"
    if has_website(root):
        return "website"
    if os.path.isfile(os.path.join(root, "package.json")):
        return "node"
    if _walk_files(root, (".py",))[:1]:
        return "python"
    return "unknown"


def _same_bytes(first, second):
    try:
        if os.path.getsize(first) != os.path.getsize(second):
            return False
        with open(first, "rb") as file_a, open(second, "rb") as file_b:
            while True:
                chunk_a = file_a.read(65536)
                chunk_b = file_b.read(65536)
                if chunk_a != chunk_b:
                    return False
                if not chunk_a:
                    return True
    except OSError:
        return False


def backup_tree(root):
    folder = tempfile.mkdtemp(prefix="ucode-check-")
    root = os.path.abspath(root)
    for rel in snapshot(root):
        target = os.path.join(folder, rel)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(os.path.join(root, rel), target)
        except OSError:
            pass
    return folder


def restore_tree(root, folder, before):
    root = os.path.abspath(root)
    changed = False
    now = snapshot(root)
    for rel in list(now):
        if rel not in before:
            try:
                os.remove(os.path.join(root, rel))
                changed = True
            except OSError:
                pass
    for rel in before:
        source = os.path.join(folder, rel)
        target = os.path.join(root, rel)
        if not os.path.isfile(source):
            continue
        if os.path.isfile(target) and _same_bytes(source, target):
            continue
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
            changed = True
        except OSError:
            pass
    return changed


def discard_tree(folder):
    if folder:
        shutil.rmtree(folder, ignore_errors=True)


def _task(label, request, body):
    lines = [
        "Final check of this " + label + " before the work goes to the user.",
        "The user asked for: " + (request or "(see the project files)"),
        "Work in the project folder now. This is real testing, not a plan.",
        "Rules: Do not create, edit or delete any project file. Use only read, ls, glob, grep, check, web, bash, jobs, job_output and kill. "
        "Put any scratch file in the system temp folder and delete it when done. Stop every server or background job you start. "
        "Never use real credentials or tokens or contact outside services.",
        body,
        "End with a short report: the problems you found (file:line and how you tested them), then what passed. "
        "If you found nothing, say what you ran. Do not fix anything; the main agent fixes the code.",
    ]
    return "\n".join(lines)


def subagent_tasks(root, request=""):
    kind = project_kind(root)
    label = KIND_LABELS.get(kind, "project")
    request = " ".join(str(request or "").split())
    if len(request) > MAX_REQUEST:
        request = request[:MAX_REQUEST - 3].rstrip() + "..."
    wanted = ["test", "security"]
    if kind == "website":
        wanted.append("frontend")
    elif kind != "unknown":
        wanted.append("review")
    tasks = []
    for name in wanted:
        if name == "test":
            body = TEST_BODIES[kind]
        elif name == "security":
            body = SECURITY_BODIES[kind]
        elif name == "frontend":
            body = FRONTEND_BODY
        else:
            body = REVIEW_BODY
        tasks.append({"agent": name, "task": _task(label, request, body)})
    return tasks


def review_prompt(number, total, request, website, check_text="", shot_state="", shot_paths=(), gallery="", team_reports=""):
    request = " ".join(str(request or "").split())
    if len(request) > MAX_REQUEST:
        request = request[:MAX_REQUEST - 3].rstrip() + "..."
    final = number >= total
    lines = [
        "Automatic polish pass " + str(number) + " of " + str(total) + ". Do not ask the user anything. Work on your own.",
        "The user's request was: " + (request or "(see the conversation above)"),
        "",
        "Step 1: Test the work.",
        WEBSITE_STEPS if website else CODE_STEPS,
    ]
    if website:
        if shot_state in SHOT_NOTES:
            note = SHOT_NOTES[shot_state]
            if shot_state == "saved":
                note = note.format(paths=", ".join(shot_paths) or "(none)", gallery=gallery or "(none)")
            lines += ["", note]
        if check_text:
            lines += ["", "Built-in site check result:", check_text]
    if team_reports:
        lines += [
            "",
            "Subagents already tested this project in real time and did not change files. "
            "Use their reports. Fix every real problem they found:",
            "",
            team_reports,
        ]
    lines += ["", FINAL_LEAD if final else FIRST_LEAD, WEBSITE_CHECKS if website else CODE_CHECKS]
    if final:
        lines += ["", FINAL_NOTE]
    lines += [
        "",
        "Step 3: Test again after your fixes. " + (
            "Run the check tool again and fix what still fails." if website else "Run the tests again and fix what still fails."
        ),
        "Do not add features or services the user did not ask for. Keep the work that is correct.",
        "Step 4: End with a short report: what you tested, what you fixed, and anything still open. Say what you ran and what you checked from the code. Do not claim tests you did not run. Keep it to 2 or 3 sentences.",
    ]
    return "\n".join(lines)
