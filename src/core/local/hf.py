# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import http.client
import json
import os
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

HF_SEARCH_URL = "https://huggingface.co/api/models"
HF_MODEL_URL = "https://huggingface.co/api/models/"
HF_RESOLVE_URL = "https://huggingface.co/"
SPLIT_RE = re.compile(r"^(.*?)-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
_GGUF_TYPES = {0: ("B", 1), 1: ("B", 1), 2: ("H", 2), 3: ("h", 2), 4: ("I", 4), 5: ("i", 4), 6: ("f", 4), 7: ("?", 1), 10: ("Q", 8), 11: ("q", 8), 12: ("d", 8)}
_GGUF_FIELDS = {
    "context_length": "max_context",
    "block_count": "layers",
    "embedding_length": "embedding",
    "attention.head_count": "heads",
    "attention.head_count_kv": "kv_heads",
    "attention.key_length": "key_dim",
    "attention.value_length": "value_dim",
}
_MAX_METADATA = 100000
_MAX_STRING = 8 * 1024 * 1024


class LocalError(Exception):
    pass


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "U-Code", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.load(res)
    except urllib.error.HTTPError as err:
        raise LocalError("HTTP " + str(err.code) + " from " + urllib.parse.urlparse(url).netloc)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as err:
        raise LocalError("network error: " + str(err))


def hf_search(query, limit=100):
    params = {"filter": "gguf", "sort": "downloads", "direction": "-1", "limit": str(limit)}
    if query:
        params["search"] = query
    data = get_json(HF_SEARCH_URL + "?" + urllib.parse.urlencode(params))
    items = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if entry.get("gated"):
            continue
        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        if "gguf" not in [str(tag).lower() for tag in tags] and "gguf" not in entry["id"].lower():
            continue
        items.append({
            "id": entry["id"],
            "downloads": int(entry.get("downloads") or 0),
            "likes": int(entry.get("likes") or 0),
        })
    return items


def hf_files(repo):
    data = get_json(HF_MODEL_URL + urllib.parse.quote(repo, safe="/") + "?blobs=true")
    files = []
    siblings = data.get("siblings") if isinstance(data, dict) else None
    for item in siblings or []:
        if not isinstance(item, dict):
            continue
        name = item.get("rfilename")
        if not isinstance(name, str) or not name.lower().endswith(".gguf"):
            continue
        if "mmproj" in name.lower():
            continue
        size = item.get("size")
        if not size and isinstance(item.get("lfs"), dict):
            size = item["lfs"].get("size")
        try:
            size = int(size or 0)
        except (TypeError, ValueError):
            size = 0
        files.append({"name": name, "size": size})
    files.sort(key=lambda entry: (entry["size"] == 0, entry["size"], entry["name"]))
    return files


def group_files(files):
    singles = []
    groups = {}
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"]
        folder = os.path.dirname(name)
        match = SPLIT_RE.match(os.path.basename(name))
        if not match:
            size = int(item.get("size") or 0)
            singles.append({"name": name, "size": size, "parts": [{"name": name, "size": size}]})
            continue
        prefix = match.group(1)
        index = int(match.group(2))
        total = int(match.group(3))
        if total < 1 or not 1 <= index <= total:
            continue
        key = (folder, prefix.lower(), total)
        display = prefix if prefix.lower().endswith(".gguf") else prefix + ".gguf"
        entry = groups.setdefault(key, {"name": display, "folder": folder, "total": total, "parts": {}})
        entry["parts"][index] = item
    entries = list(singles)
    for entry in groups.values():
        total = entry["total"]
        parts = entry["parts"]
        if len(parts) != total or any(index not in parts for index in range(1, total + 1)):
            continue
        ordered = [parts[index] for index in range(1, total + 1)]
        name = (entry["folder"] + "/" + entry["name"]) if entry["folder"] else entry["name"]
        size = sum(int(part.get("size") or 0) for part in ordered)
        entries.append({"name": name, "size": size, "parts": ordered})
    entries.sort(key=lambda entry: ("q4_k_m" not in entry["name"].lower(), entry["size"] == 0, entry["size"], entry["name"]))
    return entries


def resolve_url(repo, filename):
    return HF_RESOLVE_URL + urllib.parse.quote(repo, safe="/") + "/resolve/main/" + urllib.parse.quote(filename)


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def download(url, target, on_progress=None):
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    part = target + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "U-Code", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res, open(part, "wb") as out:
            length = res.headers.get("Content-Length") if res.headers is not None else None
            try:
                total = int(length) if length else 0
            except (TypeError, ValueError):
                total = 0
            done = 0
            last = 0.0
            while True:
                chunk = res.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                now = time.time()
                if on_progress and now - last >= 0.5:
                    last = now
                    on_progress(done, total)
            if on_progress:
                on_progress(done, total)
        if total and done != total:
            remove(part)
            raise LocalError("download stopped early: got " + str(done) + " of " + str(total) + " bytes")
        os.replace(part, target)
    except urllib.error.HTTPError as err:
        remove(part)
        raise LocalError("download failed (HTTP " + str(err.code) + "): " + url)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as err:
        remove(part)
        raise LocalError("download failed: " + str(err))


def _read_exact(handle, count):
    data = handle.read(count)
    if len(data) != count:
        raise ValueError("short GGUF header")
    return data


def _read_string(handle):
    length = struct.unpack("<Q", _read_exact(handle, 8))[0]
    if length > _MAX_STRING:
        raise ValueError("string too long")
    return _read_exact(handle, length).decode("utf-8", "replace")


def _skip_value(handle, kind, depth=0):
    if kind == 8:
        length = struct.unpack("<Q", _read_exact(handle, 8))[0]
        if length > _MAX_STRING:
            raise ValueError("string too long")
        handle.seek(length, 1)
    elif kind == 9:
        if depth > 2:
            raise ValueError("array too deep")
        elem_kind, count = struct.unpack("<IQ", _read_exact(handle, 12))
        _skip_elements(handle, elem_kind, count, depth + 1)
    elif kind in _GGUF_TYPES:
        handle.seek(_GGUF_TYPES[kind][1], 1)
    else:
        raise ValueError("unknown GGUF type")


def _skip_elements(handle, kind, count, depth=0):
    if kind in _GGUF_TYPES:
        handle.seek(_GGUF_TYPES[kind][1] * count, 1)
    elif kind == 8:
        for _ in range(count):
            _skip_value(handle, 8)
    elif kind == 9:
        if depth > 2:
            raise ValueError("array too deep")
        for _ in range(count):
            _skip_value(handle, 9, depth + 1)
    else:
        raise ValueError("unknown GGUF type")


def _read_scalar(handle, kind):
    fmt, length = _GGUF_TYPES[kind]
    return struct.unpack("<" + fmt, _read_exact(handle, length))[0]


def _as_int(value):
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def _max_int(value):
    if isinstance(value, list):
        numbers = [_as_int(item) for item in value]
        return max(numbers) if numbers else 0
    return _as_int(value)


def gguf_info(path):
    found = {}
    try:
        with open(path, "rb") as handle:
            if _read_exact(handle, 4) != b"GGUF":
                return {}
            version = struct.unpack("<I", _read_exact(handle, 4))[0]
            if version not in (2, 3):
                return {}
            _tensor_count, kv_count = struct.unpack("<QQ", _read_exact(handle, 16))
            if kv_count > _MAX_METADATA:
                return {}
            arch = None
            for _ in range(kv_count):
                key = _read_string(handle)
                kind = struct.unpack("<I", _read_exact(handle, 4))[0]
                if key == "general.architecture" and kind == 8:
                    arch = _read_string(handle)
                    continue
                field = None
                if arch:
                    for name, target in _GGUF_FIELDS.items():
                        if key == arch + "." + name:
                            field = target
                            break
                if field is None:
                    _skip_value(handle, kind)
                    continue
                if kind == 9 and field == "kv_heads":
                    elem_kind, count = struct.unpack("<IQ", _read_exact(handle, 12))
                    if elem_kind in _GGUF_TYPES and count <= 4096:
                        found[field] = [_read_scalar(handle, elem_kind) for _ in range(count)]
                    else:
                        _skip_elements(handle, elem_kind, count, 1)
                    continue
                if kind in _GGUF_TYPES:
                    found[field] = _read_scalar(handle, kind)
                else:
                    _skip_value(handle, kind)
    except (OSError, ValueError, struct.error, OverflowError):
        return {}
    if not found:
        return {}
    layers = _as_int(found.get("layers"))
    embedding = _as_int(found.get("embedding"))
    heads = _max_int(found.get("heads"))
    kv_heads = _max_int(found.get("kv_heads")) or heads
    head_dim = _as_int(found.get("key_dim")) or (embedding // heads if heads and embedding else 0)
    value_dim = _as_int(found.get("value_dim")) or head_dim
    return {
        "max_context": _as_int(found.get("max_context")),
        "layers": layers,
        "embedding": embedding,
        "heads": heads,
        "kv_heads": kv_heads,
        "head_dim": head_dim,
        "value_dim": value_dim,
    }
