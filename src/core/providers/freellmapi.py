# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import subprocess
import urllib.error
import urllib.request

DASHBOARD_URL = "http://localhost:3001"
PING_URL = "http://127.0.0.1:3001/api/ping"
SH_URL = "https://freellmapi.co/install.sh"
PS1_URL = "https://freellmapi.co/install.ps1"
INSTALL_DIR = "~/freellmapi"
INSTALL_TIMEOUT = 900


def running(timeout=2):
    try:
        with urllib.request.urlopen(PING_URL, timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.HTTPError, OSError, ValueError):
        return False


def command_text():
    if os.name == "nt":
        return "iwr -useb " + PS1_URL + " | iex"
    return "curl -fsSL " + SH_URL + " | bash"


def command():
    if os.name == "nt":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command_text()]
    return ["bash", "-c", command_text()]


def install(timeout=INSTALL_TIMEOUT):
    try:
        done = subprocess.run(command(), timeout=timeout)
    except subprocess.TimeoutExpired:
        return "The installer took too long."
    except (OSError, subprocess.SubprocessError) as err:
        return str(err)
    if done.returncode != 0:
        return "The installer stopped with exit code " + str(done.returncode) + "."
    return None
