# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import ctypes
import os
import shutil
import subprocess
import sys

MIN_CONTEXT = 2048
MAX_AUTO_CONTEXT = 32768
DEFAULT_CONTEXT = 4096
RESERVE_BYTES = 768 * 1024 * 1024


def size(n):
    value = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return str(int(value)) + " " + unit
            return "%.1f %s" % (value, unit)
        value /= 1024.0
    return str(n) + " B"


def count(n):
    if n >= 1000000:
        return "%.1fM" % (n / 1000000.0)
    if n >= 1000:
        return "%.1fK" % (n / 1000.0)
    return str(int(n or 0))


def _windows_memory():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total", ctypes.c_ulonglong),
            ("available", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("available_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("available_virtual", ctypes.c_ulonglong),
            ("available_extended", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(MemoryStatus)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return {"total": int(status.total), "available": int(status.available)}
    return {}


def _linux_memory():
    values = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as file:
            for line in file:
                parts = line.split()
                if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                    values[parts[0]] = int(parts[1]) * 1024
    except (OSError, ValueError):
        return {}
    if "MemTotal:" not in values:
        return {}
    total = values["MemTotal:"]
    return {"total": total, "available": values.get("MemAvailable:", total // 2)}


def _macos_memory():
    try:
        done = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
        total = int((done.stdout or "").strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return {"total": total, "available": total} if total > 0 else {}


def memory_info():
    try:
        if os.name == "nt":
            result = _windows_memory()
        elif sys.platform == "darwin":
            result = _macos_memory()
        else:
            result = _linux_memory()
    except (AttributeError, OSError, ValueError):
        result = {}
    if not result:
        return {"total": 0, "available": 0}
    return result


def vulkan_available():
    if os.name == "nt":
        root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or "C:\\Windows"
        return os.path.exists(os.path.join(root, "System32", "vulkan-1.dll"))
    if sys.platform.startswith("linux"):
        if shutil.which("vulkaninfo"):
            return True
        for folder in ("/usr/share/vulkan/icd.d", "/etc/vulkan/icd.d"):
            try:
                if any(name.endswith(".json") for name in os.listdir(folder)):
                    return True
            except OSError:
                pass
        if os.path.isdir("/dev/dri"):
            return True
    return False


def _positive(value):
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else 0
    return 0


def auto_context(info, model_bytes=0, memory=None):
    info = info if isinstance(info, dict) else {}
    max_context = _positive(info.get("max_context")) or 8192
    max_context = max(min(max_context, MAX_AUTO_CONTEXT), 256)
    floor = min(MIN_CONTEXT, max_context)
    layers = _positive(info.get("layers"))
    heads = _positive(info.get("heads"))
    kv_heads = _positive(info.get("kv_heads")) or heads
    head_dim = _positive(info.get("head_dim"))
    value_dim = _positive(info.get("value_dim")) or head_dim
    if not (layers and kv_heads and head_dim):
        return max(min(max_context, DEFAULT_CONTEXT), floor)
    per_token = layers * kv_heads * (head_dim + value_dim) * 2
    memory = memory if isinstance(memory, dict) else memory_info()
    available = _positive(memory.get("available")) or _positive(memory.get("total"))
    if not available:
        return max(min(max_context, 8192), floor)
    budget = available - int(_positive(model_bytes) * 1.15) - RESERVE_BYTES
    if budget <= 0:
        return floor
    fit = budget // per_token if per_token else max_context
    target = int(fit // 1024) * 1024
    target = max(target, floor)
    return int(min(target, max_context))
