# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import http.client
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from ...ui import theme
from ..runtime import tools

HOME_URL = "https://skills.sh/"
SEARCH_URL = "https://skills.sh/api/search"
TREE_URL = "https://api.github.com/repos/{source}/git/trees/HEAD?recursive=1"
RAW_URL = "https://raw.githubusercontent.com/{source}/HEAD/{path}"
USER_AGENT = "Mozilla/5.0 (compatible; U-Code)"
PAGE_SIZE = 8
MAX_FILES = 200
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 5 * 1024 * 1024
RESERVED = {"agent", "docs", "p", "site", "official", "trending", "hot", "packs", "api", "security", "leaderboard"}
USAGE = "Type a number to see a skill and install it, s <words> to search, n/p for pages, installed to list yours, all for popular skills, q to quit."


class SkillError(Exception):
    pass


def _get(url, accept="application/json", limit=3000000, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.read(limit)
    except urllib.error.HTTPError as err:
        raise SkillError("HTTP " + str(err.code))
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as err:
        raise SkillError(str(getattr(err, "reason", err)))


def _text(url, accept="application/json", limit=3000000, timeout=20):
    return _get(url, accept, limit, timeout).decode("utf-8", "replace")


def _entry(source, skill, name=None, installs=0):
    source = str(source or "").strip().strip("/")
    skill = str(skill or "").strip().strip("/")
    if not source or not skill or "/" in skill:
        return None
    try:
        count = max(int(installs or 0), 0)
    except (TypeError, ValueError):
        count = 0
    return {
        "id": source + "/" + skill,
        "source": source,
        "skill": skill,
        "name": str(name or skill).strip() or skill,
        "installs": count,
    }


def _count(value):
    try:
        value = int(value or 0)
    except (TypeError, ValueError):
        return ""
    if value >= 1000000:
        return ("%.1f" % (value / 1000000.0)).rstrip("0").rstrip(".") + "M installs"
    if value >= 1000:
        return ("%.1f" % (value / 1000.0)).rstrip("0").rstrip(".") + "K installs"
    return str(value) + (" install" if value == 1 else " installs")


def parse_popular(page):
    items = []
    seen = set()
    for match in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page, re.S):
        raw = match.group(1)
        if "initialSkills" not in raw:
            continue
        try:
            text = json.loads('"' + raw + '"')
        except ValueError:
            text = raw.replace('\\"', '"').replace("\\\\", "\\")
        for source, skill, name, installs in re.findall(
            r'\{"source":"([^"]+)","skillId":"([^"]+)","name":"([^"]+)","installs":(\d+)', text
        ):
            item = _entry(source, skill, name, installs)
            if item and item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)
    if items:
        return items
    for owner, repo, skill in re.findall(r'href="/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)"', page):
        if owner.lower() in RESERVED:
            continue
        item = _entry(owner + "/" + repo, skill)
        if item and item["id"] not in seen:
            seen.add(item["id"])
            items.append(item)
    return items


def popular():
    items = parse_popular(_text(HOME_URL, accept="text/html,application/xhtml+xml"))
    if not items:
        raise SkillError("skills.sh returned no skills")
    return items


def search(query):
    query = query.strip()
    if len(query) < 2:
        raise SkillError("type at least 2 characters to search")
    url = SEARCH_URL + "?" + urllib.parse.urlencode({"q": query})
    try:
        data = json.loads(_text(url))
    except ValueError:
        raise SkillError("skills.sh returned an unexpected answer")
    entries = data.get("skills") if isinstance(data, dict) else None
    items = []
    seen = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        skill = entry.get("skillId") or str(entry.get("id") or "").rsplit("/", 1)[-1]
        item = _entry(entry.get("source"), skill, entry.get("name") or skill, entry.get("installs"))
        if item and item["id"] not in seen:
            seen.add(item["id"])
            items.append(item)
    return items


def _github(source):
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", source or "")) and not (source or "").startswith(".")


def _folder_name(skill):
    return re.sub(r"[^a-z0-9._-]+", "-", str(skill or "").lower()).strip(".-")


def _tree(source):
    try:
        data = json.loads(_text(TREE_URL.format(source=source), accept="application/vnd.github+json"))
    except ValueError:
        raise SkillError("GitHub returned an unexpected answer for " + source)
    tree = data.get("tree") if isinstance(data, dict) else None
    if not isinstance(tree, list):
        message = data.get("message") if isinstance(data, dict) else ""
        raise SkillError("GitHub could not list " + source + (": " + str(message) if message else ""))
    return [
        item for item in tree
        if isinstance(item, dict) and item.get("type") == "blob" and isinstance(item.get("path"), str)
    ]


def _raw_url(source, path):
    return RAW_URL.format(source=source, path=urllib.parse.quote(path, safe="/"))


def _match_folder(source, blobs, wanted):
    mains = [item for item in blobs if item["path"].rsplit("/", 1)[-1] == "SKILL.md"]

    def folder_of(path):
        return path.rsplit("/", 1)[0] if "/" in path else ""

    hits = [item for item in mains if folder_of(item["path"]).rsplit("/", 1)[-1].lower() == wanted]
    if not hits:
        for item in sorted(mains, key=lambda entry: len(entry["path"]))[:40]:
            try:
                text = _text(_raw_url(source, item["path"]), accept="*/*", limit=MAX_FILE_BYTES + 1)
            except SkillError:
                continue
            info = tools.parse_frontmatter(text)
            names = (str(info.get("name", "")).lower(), _folder_name(info.get("name")))
            if wanted in names:
                hits = [item]
                break
    if not hits:
        return None
    hits.sort(key=lambda entry: (len(entry["path"].split("/")), len(entry["path"])))
    return folder_of(hits[0]["path"])


def _locate(source, wanted):
    blobs = _tree(source)
    prefix = _match_folder(source, blobs, wanted)
    if prefix is None:
        raise SkillError("could not find " + wanted + " in " + source)
    if prefix:
        entries = [entry for entry in blobs if entry["path"].startswith(prefix + "/")]
    else:
        entries = [entry for entry in blobs if entry["path"] == "SKILL.md"]
    return entries, prefix


def _about(source, entries, prefix):
    target = (prefix + "/" if prefix else "") + "SKILL.md"
    entry = next((item for item in entries if item["path"] == target), None)
    if entry is None:
        return ""
    try:
        text = _text(_raw_url(source, entry["path"]), accept="*/*", limit=MAX_FILE_BYTES + 1)
    except SkillError:
        return ""
    desc = tools.parse_frontmatter(text).get("description", "")
    if len(desc) > 300:
        desc = desc[:297].rstrip() + "..."
    return desc


def install(item, located=None):
    source = str(item.get("source") or "")
    wanted = str(item.get("skill") or "").strip().lower()
    name = _folder_name(wanted)
    if not name:
        raise SkillError("bad skill name")
    if not _github(source):
        raise SkillError("this skill is hosted on " + source + ", not on GitHub. Use: npx skills add " + source)
    if tools.find_skill(name):
        raise SkillError(name + " is already installed")
    entries, prefix = located if located is not None else _locate(source, wanted)
    if len(entries) > MAX_FILES:
        raise SkillError("this skill has too many files (" + str(len(entries)) + ")")
    files = []
    total = 0
    for entry in entries:
        try:
            size = int(entry.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        if size > MAX_FILE_BYTES:
            continue
        path = entry["path"]
        rel = path[len(prefix) + 1:] if prefix else path
        parts = [part for part in rel.split("/") if part not in ("", ".")]
        if not parts or any(part == ".." or ":" in part for part in parts):
            continue
        data = _get(_raw_url(source, path), accept="*/*", limit=MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            continue
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise SkillError("this skill is too large to install")
        files.append((parts, data))
    if not any(parts == ["SKILL.md"] for parts, _ in files):
        raise SkillError("the skill folder has no usable SKILL.md")
    root = tools.user_skills_dir()
    target = os.path.join(root, name)
    temp = None
    try:
        os.makedirs(root, exist_ok=True)
        temp = tempfile.mkdtemp(prefix=".install-", dir=root)
        for parts, data in files:
            dest = os.path.join(temp, *parts)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as file:
                file.write(data)
        if os.path.isdir(target):
            shutil.rmtree(target)
        os.replace(temp, target)
        temp = None
    except OSError as err:
        raise SkillError("could not save the skill: " + str(err))
    finally:
        if temp and os.path.isdir(temp):
            shutil.rmtree(temp, ignore_errors=True)
    return name


def _show(lines):
    print("\n".join(theme.MUTED + line + theme.RESET for line in lines))
    print()


def _ask(label):
    try:
        return input(theme.WHITE + label + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _show_installed():
    print(theme.MUTED + "Installed skills:" + theme.RESET)
    items = tools.list_skills()
    if not items:
        print(theme.DIM + "  none" + theme.RESET)
    for name in sorted(items):
        desc = tools.skill_description(items[name], 90)
        line = theme.WHITE + "  " + name + theme.RESET
        if desc:
            line += theme.DIM + "  " + desc + theme.RESET
        print(line)
    print()


def _show_page(items, page, query=""):
    pages = max((len(items) + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    page = min(max(page, 0), pages - 1)
    if query:
        count = str(len(items)) + (" match" if len(items) == 1 else " matches")
        head = 'skills.sh search "' + query + '": page ' + str(page + 1) + "/" + str(pages) + " (" + count + ")"
    else:
        head = "Popular skills on skills.sh: page " + str(page + 1) + "/" + str(pages) + " (" + str(len(items)) + " skills)"
    print(theme.MUTED + head + theme.RESET)
    chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    if not chunk:
        print(theme.DIM + "  No skills match." + theme.RESET)
    for index, item in enumerate(chunk, start=1):
        line = theme.MUTED + "  " + str(index).rjust(2) + ". " + theme.WHITE + item["name"] + theme.RESET
        line += theme.DIM + "  " + item["source"] + theme.RESET
        if item["installs"]:
            line += theme.DIM + "  " + _count(item["installs"]) + theme.RESET
        if tools.find_skill(_folder_name(item["skill"])):
            line += theme.DIM + " (installed)" + theme.RESET
        print(line)
    print(theme.DIM + USAGE + theme.RESET)
    print()
    return pages


def _pick(item):
    name = _folder_name(item["skill"])
    github = _github(item["source"])
    page_url = HOME_URL + (item["source"] if github else "site/" + item["source"]) + "/" + item["skill"]
    lines = [
        "Skill:    " + item["name"],
        "Source:   " + item["source"],
        "Installs: " + (_count(item["installs"]) if item["installs"] else "unknown"),
        "Page:     " + page_url,
    ]
    if item["name"].lower() != item["skill"].lower():
        lines.insert(1, "Slug:     " + item["skill"])
    _show(lines)
    if tools.find_skill(name):
        _show([name + " is already installed. Your agent can use it with: skill {\"name\": \"" + name + "\"}"])
        return
    if not github:
        _show([
            "This skill is hosted on " + item["source"] + ", not GitHub. U-Code cannot install it automatically.",
            "Open " + page_url + " for its install command.",
        ])
        return
    try:
        located = _locate(item["source"], item["skill"].strip().lower())
    except SkillError as err:
        _show(["Could not read " + item["name"] + " from GitHub: " + str(err)])
        return
    about = _about(item["source"], located[0], located[1])
    if about:
        _show(["About:    " + about])
    answer = _ask("Install " + item["name"] + " from " + item["source"] + "? (y/N): ")
    if answer is None:
        return
    if answer.lower() not in ("y", "yes"):
        _show(["Not installed."])
        return
    print(theme.MUTED + "Downloading " + item["skill"] + " from GitHub..." + theme.RESET, flush=True)
    try:
        folder = install(item, located)
    except SkillError as err:
        _show(["Could not install " + item["name"] + ": " + str(err)])
        return
    _show([
        "Installed " + folder + " into " + os.path.join(tools.user_skills_dir(), folder),
        "Your agent can use it now: skill {\"name\": \"" + folder + "\"}",
    ])


def _install_by_id(text):
    parts = [part for part in text.strip().split("/") if part]
    if len(parts) == 2 and "." in parts[0]:
        source, skill = parts[0], parts[1]
    elif len(parts) == 3:
        source, skill = parts[0] + "/" + parts[1], parts[2]
    else:
        _show(["Usage: /skills install <owner>/<repo>/<skill>", "Example: /skills install vercel-labs/skills/find-skills"])
        return
    item = _entry(source, skill)
    if item is None:
        _show(["Usage: /skills install <owner>/<repo>/<skill>"])
        return
    _pick(item)


def _browse(query):
    current = query
    if current and len(current) < 2:
        _show(["Type at least 2 characters to search."])
        return
    page = 0
    while True:
        try:
            items = search(current) if current else popular()
        except SkillError as err:
            if current:
                _show(["Could not search skills.sh: " + str(err)])
            else:
                _show(["Could not load skills from skills.sh: " + str(err), "Check your connection, or try /skills search <words>."])
            return
        if not items:
            if current:
                _show(['No skills found for "' + current + '". Try fewer words.'])
            else:
                _show(["skills.sh returned no skills."])
            return
        while True:
            pages = _show_page(items, page, current)
            answer = _ask("Skills > ")
            if answer is None:
                return
            choice = answer.strip()
            lower = choice.lower()
            if lower in ("q", "quit", "exit", ""):
                return
            if lower in ("n", "next"):
                page = min(page + 1, pages - 1)
            elif lower in ("p", "prev", "back"):
                page = max(page - 1, 0)
            elif lower in ("installed", "list"):
                _show_installed()
            elif lower == "all":
                if current:
                    current = ""
                    page = 0
                    break
            elif lower.startswith(("s ", "search ", "find ")):
                text_query = choice.split(None, 1)[1].strip()
                if len(text_query) < 2:
                    _show(["Type at least 2 characters to search."])
                    continue
                current = text_query
                page = 0
                break
            elif lower.isdigit():
                chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
                number = int(lower)
                if not chunk or number < 1 or number > len(chunk):
                    _show(["Pick a number from 1 to " + str(len(chunk)) + "."])
                    continue
                _pick(chunk[number - 1])
            else:
                _show(["Unknown choice."])


def run(args):
    arg = args.strip()
    lower = arg.lower()
    if lower in ("installed", "list"):
        _show_installed()
        return
    if lower in ("install", "add"):
        _install_by_id("")
        return
    if lower.startswith(("install ", "add ")):
        _install_by_id(arg.split(None, 1)[1].strip())
        return
    query = ""
    if lower.startswith(("search ", "find ", "s ")):
        query = arg.split(None, 1)[1].strip()
    elif lower and lower not in ("search", "find", "popular", "top", "browse"):
        query = arg
    _browse(query)
