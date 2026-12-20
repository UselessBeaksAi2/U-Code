# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from ...ui import theme
from ..runtime import updates


def _say(text):
    print(theme.MUTED + text + theme.RESET)
    print()


def run(args):
    target = updates.target_path()
    if not target:
        _say("Run /update in the built U-Code.exe. You can download the latest release here: " + updates.RELEASES_PAGE)
        return
    release = updates.fetch_latest()
    if not release:
        _say("Could not find a release on GitHub. Check your connection and try again later.")
        return
    label = str(release.get("tag_name") or release.get("name") or "latest")
    asset = updates.pick_asset(release)
    if asset is None:
        _say("The latest release (" + label + ") has no file for this system.")
        _say("Download it here: " + str(release.get("html_url") or updates.RELEASES_PAGE))
        return
    print(
        theme.MUTED + "Downloading " + str(asset.get("name") or "the update")
        + " (" + label + ")..." + theme.RESET,
        flush=True,
    )
    try:
        updates.install(release, target=target)
    except updates.UpdateError as err:
        _say("Update failed: " + str(err))
        return
    latest = updates.release_hash(release)
    if latest:
        try:
            updates.save_hash(latest)
        except OSError:
            pass
    _say("Updated to " + label + ". Restart U-Code to use the new version.")
