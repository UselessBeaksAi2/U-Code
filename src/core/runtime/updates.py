# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import hashlib
import http.client
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

from ..app import config
from . import tools

RELEASES_PAGE = "https://github.com/UselessBreaksAi/U-Code/releases"
RELEASES_API = "https://api.github.com/repos/UselessBreaksAi/U-Code/releases?per_page=1"
HASH_NAME = "latest_hash"
TIMEOUT = 5
DOWNLOAD_TIMEOUT = 120
MAX_DOWNLOAD = 200 * 1024 * 1024
MESSAGE = "U-Code needs to update. Please run /update."


class UpdateError(Exception):
    pass


def hash_path():
    return os.path.join(os.path.dirname(config.path()), HASH_NAME)


def target_path():
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    archive = tools.bundle_archive()
    return os.path.abspath(archive) if archive else None


def backup_path(target):
    return target + ".old"


def release_hash(release):
    if not isinstance(release, dict):
        return ""
    assets = []
    raw_assets = release.get("assets")
    if isinstance(raw_assets, list):
        for item in raw_assets:
            if isinstance(item, dict):
                assets.append([
                    str(item.get("name") or ""),
                    str(item.get("size") or ""),
                    str(item.get("updated_at") or ""),
                ])
    data = {
        "id": release.get("id"),
        "tag": release.get("tag_name") or "",
        "name": release.get("name") or "",
        "published": release.get("published_at") or "",
        "assets": sorted(assets),
    }
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def fetch_latest(url=RELEASES_API, timeout=TIMEOUT):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "U-Code",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    if isinstance(data, dict):
        return None if data.get("draft") else data
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and not item.get("draft"):
                return item
    return None


def save_hash(value):
    target = hash_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as file:
        file.write(value + "\n")


def saved_hash():
    try:
        with open(hash_path(), encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        return ""


def _needs_notice_when_unsaved(release):
    value = release.get("published_at") if isinstance(release, dict) else None
    if not isinstance(value, str) or not value:
        return False
    try:
        published = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    target = target_path()
    if not target:
        return False
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    try:
        built = datetime.fromtimestamp(os.path.getmtime(target), timezone.utc)
    except OSError:
        return False
    return built < published


def check():
    try:
        release = fetch_latest()
        if not release:
            return None
        latest = release_hash(release)
        if not latest:
            return None
        saved = saved_hash()
        if not saved:
            if _needs_notice_when_unsaved(release):
                return MESSAGE
            try:
                save_hash(latest)
            except OSError:
                pass
            return None
        if saved == latest:
            return None
        return MESSAGE
    except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException):
        return None


def pick_asset(release, windows=None):
    if windows is None:
        windows = os.name == "nt"
    raw_assets = release.get("assets") if isinstance(release, dict) else None
    assets = [
        item for item in (raw_assets if isinstance(raw_assets, list) else [])
        if isinstance(item, dict)
        and isinstance(item.get("browser_download_url"), str)
        and item.get("browser_download_url")
    ]
    if not assets:
        return None

    def named(item):
        return str(item.get("name") or "").lower()

    if windows:
        for want in ("u-code.exe", "ucode.exe"):
            for item in assets:
                if named(item) == want:
                    return item
        for item in assets:
            if named(item).endswith(".exe"):
                return item
        return None
    for want in ("u-code", "ucode"):
        for item in assets:
            if named(item) == want:
                return item
    skip = (".exe", ".zip", ".msi", ".dmg", ".pkg", ".tar.gz", ".tgz", ".txt", ".md", ".json", ".sig", ".asc", ".sha256")
    for item in assets:
        name = named(item)
        if not (name.startswith("u-code") or name.startswith("ucode")):
            continue
        if name.endswith(skip):
            continue
        return item
    return None


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def cleanup_old():
    target = target_path()
    if not target:
        return
    backup = backup_path(target)
    if os.path.exists(backup):
        _remove(backup)


def _download(url, dest, timeout=DOWNLOAD_TIMEOUT):
    request = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream",
        "User-Agent": "U-Code",
    })
    size = 0
    digest = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        with open(dest, "wb") as file:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise ValueError("The update file is too large.")
                digest.update(chunk)
                file.write(chunk)
    return size, digest.hexdigest()


def swap_file(target, downloaded):
    backup = backup_path(target)
    _remove(backup)
    moved = False
    try:
        os.replace(target, backup)
        moved = True
    except OSError:
        moved = False
    try:
        os.replace(downloaded, target)
    except OSError as err:
        if moved:
            try:
                os.replace(backup, target)
            except OSError:
                pass
        raise UpdateError("Could not replace the program file. Close U-Code and try again.") from err
    if moved:
        _remove(backup)


def install(release, target=None, windows=None):
    target = target or target_path()
    if not target:
        raise UpdateError("Run /update in the built U-Code.exe.")
    asset = pick_asset(release, windows)
    if not asset:
        raise UpdateError("The latest release has no file for this system.")
    name = str(asset.get("name") or "update")
    temp = target + ".new"
    try:
        size, checksum = _download(asset["browser_download_url"], temp)
    except (OSError, ValueError, http.client.HTTPException) as err:
        _remove(temp)
        raise UpdateError("Download failed: " + (str(err) or "try again")) from err
    except BaseException:
        _remove(temp)
        raise
    try:
        expected_size = asset.get("size")
        if isinstance(expected_size, int) and expected_size > 0 and size != expected_size:
            raise UpdateError("The download is incomplete. Try /update again.")
        digest = asset.get("digest")
        if isinstance(digest, str) and digest.lower().startswith("sha256:"):
            if checksum != digest.split(":", 1)[1].strip().lower():
                raise UpdateError("The downloaded file is damaged. Try /update again.")
        if size < 1024:
            raise UpdateError("The downloaded file is too small.")
        with open(temp, "rb") as file:
            head = file.read(2)
        if target.lower().endswith(".exe") and head != b"MZ":
            raise UpdateError("The downloaded file is not a Windows program.")
        if os.name != "nt":
            try:
                os.chmod(temp, 0o755)
            except OSError:
                pass
        swap_file(target, temp)
    except UpdateError:
        _remove(temp)
        raise
    except OSError as err:
        _remove(temp)
        raise UpdateError("Could not install the update: " + (err.strerror or str(err))) from err
    except BaseException:
        _remove(temp)
        raise
    return name
