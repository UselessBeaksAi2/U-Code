# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */


def explain(provider, err):
    name = provider["name"]
    kind = getattr(err, "kind", "")
    if kind == "network":
        if provider["id"] == "local":
            return name + " is not running. Run /local start to start it, or /local to set up a model."
        if provider["id"] == "freellmapi":
            return name + " is not running. Start FreeLLMAPI (http://localhost:3001) and try again, or run /onboarding to install it."
        return name + " could not be reached. Check your internet connection and try again."
    if kind == "empty":
        return name + " sent an empty reply. Try again, or pick another model with /models change."
    if kind == "format":
        return name + " sent a reply that could not be read. Try another model with /models change."
    code = getattr(err, "code", None)
    detail = str(err)
    if code == 401:
        return name + " rejected your API key (" + detail + ").\nRun /providers key to set a new key. Get one at " + (provider.get("key_url") or provider["url"])
    if code == 402:
        return name + " says your account is out of credit (" + detail + ").\nAdd credit at " + provider["url"]
    if code == 403:
        text = name + " refused the request (403: access denied). Your key may not have access to this model or feature."
        if provider["id"] == "nvidia":
            text += '\nNVIDIA accounts also need the "Public API Endpoints" permission on their organization.'
        return text + "\nTry /models change to pick another model, or /providers change."
    if code == 404:
        return name + " could not find that model (404).\nPick another model with /models change."
    if code == 429:
        if provider["id"] == "freellmapi":
            return name + " has no free capacity now (429). Add more provider keys at " + (provider.get("key_url") or "http://localhost:3001") + ", wait, or set /providers fallback."
        return name + " rate limit reached (429). Wait a moment and try again, or set /providers fallback."
    if code is not None and code >= 500:
        return name + " had a server error (" + detail + "). Try again shortly, or set /providers fallback."
    return name + " error: " + detail
