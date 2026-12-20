# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from . import chat, polish, preview, screenshot, sitecheck

MAX_REPORT = 5000


def last_request(history):
    for item in reversed(history):
        if not isinstance(item, dict) or item.get("role") != "user":
            continue
        content = item.get("content")
        if not isinstance(content, str):
            continue
        text = content.strip()
        if not text or text.startswith(("Automatic polish pass", "<tool_result")):
            continue
        return text
    return ""


def _note(on_text, reply, note):
    if on_text is not None:
        on_text(note)
        return reply
    return (reply or "") + note


def _image_message(text, shots):
    parts = [{"type": "text", "text": text}]
    for shot in shots:
        parts.append({"type": "image", "media_type": "image/png", "data": shot["data"]})
    return {"role": "user", "content": parts}


def _flatten_shots(history, mark, shots):
    item = history[mark]
    content = item.get("content")
    if not isinstance(content, list):
        return
    text = "".join(
        str(part.get("text") or "") for part in content if isinstance(part, dict) and part.get("type") == "text"
    )
    paths = ", ".join(shot["path"] for shot in shots)
    item["content"] = text + "\n\n[Screenshots were attached to this message: " + paths + "]"


def take_shots(root):
    try:
        info = preview.find_site(root)
    except preview.PreviewError:
        info = None
    if info is None:
        return [], "no_pages", ""
    if screenshot.find_browser() is None:
        return [], "no_browser", ""
    was_running = preview.url() is not None
    try:
        info = preview.start(root)
    except preview.PreviewError:
        return [], "no_pages", ""
    try:
        result = screenshot.capture(info["url"])
    finally:
        if not was_running:
            preview.stop()
    if result.get("error") or not result.get("shots"):
        return [], "failed", ""
    shots = []
    for shot in result["shots"]:
        data = screenshot.read_data(shot["path"])
        if data:
            shots.append({"width": shot["width"], "height": shot["height"], "path": shot["path"], "data": data})
    if not shots:
        return [], "failed", ""
    return shots, "attached", screenshot.gallery(shots)


def _append(history, text, use_images, shots):
    if use_images:
        history.append(_image_message(text, shots))
    else:
        history.append({"role": "user", "content": text})


def _run_team(root, request, spawn, agents, on_tool):
    try:
        entries = polish.subagent_tasks(root, request)
    except Exception:
        return ""
    if agents is not None:
        entries = [entry for entry in entries if entry["agent"] in agents]
    blocks = []
    for entry in entries:
        kind = entry["agent"]
        task = entry["task"]
        if on_tool:
            on_tool("agent", {"agent": kind, "prompt": task})
        try:
            report = str(spawn(kind, task) or "").strip()
        except Exception as err:
            report = "Error: subagent failed: " + str(err)
        if len(report) > MAX_REPORT:
            report = report[:MAX_REPORT] + "\n... (report shortened)"
        blocks.append("[" + kind + " subagent]\n" + (report or "(no report)"))
    return "\n\n".join(blocks)


def run_passes(loop, history, root, user_text, on_polish, on_text, reply, spawn=None, agents=None, on_tool=None):
    total = polish.passes()
    site = polish.has_website(root)
    shots = []
    shot_state = ""
    gallery = ""
    shot_tree = None
    vision = True
    for number in range(1, total + 1):
        if on_polish:
            on_polish(number, total)
        stopped = "Polish pass " + str(number) + " of " + str(total)
        team_reports = ""
        if number == 1 and spawn is not None:
            team_reports = _run_team(root, user_text, spawn, agents, on_tool)
        check_text = ""
        use_images = False
        if site:
            check_text = sitecheck.report(root)
            tree = polish.snapshot(root)
            retry_shots = shot_state == ""
            if not retry_shots and tree != shot_tree:
                retry_shots = (bool(shots) and vision and shot_state == "attached") or shot_state in ("no_pages", "failed")
            if retry_shots:
                shots, shot_state, gallery = take_shots(root)
                shot_tree = tree
            use_images = bool(shots) and vision and shot_state == "attached"
        state = "attached" if use_images else shot_state
        text = polish.review_prompt(
            number, total, user_text, site, check_text=check_text, shot_state=state,
            shot_paths=[shot["path"] for shot in shots], gallery=gallery, team_reports=team_reports,
        )
        mark = len(history)
        _append(history, text, use_images, shots)
        try:
            reply = loop()
        except chat.StepLimitError:
            _flatten_shots(history, mark, shots)
            return _note(on_text, reply, "\n" + stopped + " stopped at the tool-step limit. Its changes are saved.")
        except Exception as err:
            if use_images and len(history) == mark + 1:
                del history[mark:]
                vision = False
                shot_state = "saved"
                text = polish.review_prompt(
                    number, total, user_text, site, check_text=check_text, shot_state="saved",
                    shot_paths=[shot["path"] for shot in shots], gallery=gallery, team_reports=team_reports,
                )
                history.append({"role": "user", "content": text})
                try:
                    reply = loop()
                except chat.StepLimitError:
                    return _note(on_text, reply, "\n" + stopped + " stopped at the tool-step limit. Its changes are saved.")
                except Exception as follow_up:
                    del history[mark:]
                    return _note(on_text, reply, "\n" + stopped + " stopped: " + str(follow_up))
            else:
                del history[mark:]
                return _note(on_text, reply, "\n" + stopped + " stopped: " + str(err))
        else:
            if use_images:
                _flatten_shots(history, mark, shots)
    return reply
