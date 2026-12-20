# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os


def path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "U-Code", "config.json")


def load():
    try:
        with open(path(), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data):
    target = path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    if os.name != "nt":
        os.chmod(target, 0o600)


def is_onboarded():
    return bool(load().get("onboarded"))
