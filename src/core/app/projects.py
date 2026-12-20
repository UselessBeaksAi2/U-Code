# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os
import uuid


def root():
    return os.path.join(os.path.expanduser("~"), "ucode", "ucode-desktop", "projects")


def current(start=None):
    path = os.path.abspath(start or os.getcwd())
    while True:
        marker = os.path.join(path, ".ucode", "project.json")
        if os.path.isfile(marker):
            try:
                with open(marker, encoding="utf-8") as file:
                    data = json.load(file)
            except (OSError, ValueError):
                data = {}
            return path, data if isinstance(data, dict) else {}
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def create(name, base=None):
    name = name.strip()
    if not name:
        return ["Usage: /create <project name>"]
    project_id = uuid.uuid4().hex
    folder = os.path.join(base or root(), project_id)
    try:
        os.makedirs(os.path.join(folder, ".ucode"))
        with open(os.path.join(folder, ".ucode", "project.json"), "w", encoding="utf-8") as file:
            json.dump({"id": project_id, "name": name}, file, indent=2)
    except OSError as err:
        return ["Could not create project: " + str(err)]
    return ['Created project "' + name + '"', "  folder: " + folder, "  project id: " + project_id]
