"""Network access: plain web pages, the NY Senate Open Legislation API, and the Anthropic API.

Standard library only, so the GitHub runner needs nothing installed.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENLEG_BASE = "https://legislation.nysenate.gov/api/3"


class FetchError(Exception):
    pass


def _decode(raw: bytes, header_charset: str | None) -> str:
    candidates = []
    if header_charset:
        candidates.append(header_charset)
    m = re.search(rb'charset=["\']?([A-Za-z0-9_\-]+)', raw[:4096])
    if m:
        candidates.append(m.group(1).decode("ascii", "ignore"))
    candidates += ["utf-8", "cp1252"]
    for cs in candidates:
        try:
            return raw.decode(cs)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def get_text(url: str, *, user_agent: str, timeout: int = 60, retries: int = 3) -> str:
    """GET a URL and return its text, retrying transient failures."""
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset()
            return _decode(raw, charset)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404, 410):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
        time.sleep(2 * (attempt + 1))
    raise FetchError(f"{url}: {last}")


def get_json(url: str, *, user_agent: str, timeout: int = 60, retries: int = 4) -> dict:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError) as e:
            last = e
        time.sleep(2 * (attempt + 1))
    raise FetchError(f"{_redact(url)}: {last}")


def _redact(url: str) -> str:
    return re.sub(r"key=[^&]+", "key=***", url)


def openleg(path: str, *, key: str, user_agent: str, **params) -> dict:
    """Call the Open Legislation API. `path` starts after /api/3, e.g. '/bills/2025/S1234'."""
    params = {k: v for k, v in params.items() if v is not None}
    params["key"] = key
    query = urllib.parse.urlencode(params, safe=":", quote_via=urllib.parse.quote)
    return get_json(f"{OPENLEG_BASE}{path}?{query}", user_agent=user_agent)


class AIError(Exception):
    pass


class CreditError(AIError):
    """The Anthropic account has no credit left; every further call will fail the same way."""


class RefusalError(AIError):
    """The model declined; carries the token counts so the budget still records the cost."""
    def __init__(self, message: str, usage: dict):
        super().__init__(message)
        self.usage = usage


def claude(model: str, system: str, prompt: str, *, api_key: str, max_tokens: int = 1500,
           retries: int = 7) -> tuple[str, dict]:
    """One Messages API call; returns the reply's text and the API's token counts.

    A new API account starts with low rate limits, so busy or rate-limited replies (429, 529, 5xx)
    are retried, waiting as long as the API's retry-after header asks (up to 90 seconds)."""
    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(ANTHROPIC_URL, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            if data.get("stop_reason") == "refusal":
                # Some decisions describe abuse or violence in detail; the model can decline to process them.
                raise RefusalError("the AI declined to process this text", data.get("usage") or {})
            usage = dict(data.get("usage") or {})
            usage["stop_reason"] = data.get("stop_reason")   # "max_tokens" means the reply was cut off
            return text, usage
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            last = AIError(f"HTTP {e.code}: {detail}")
            if "credit balance" in detail.lower():
                raise CreditError(f"HTTP {e.code}: {detail}")
            if e.code in (429, 500, 502, 503, 504, 529):
                try:
                    wait = float(e.headers.get("retry-after") or 0)
                except (TypeError, ValueError):
                    wait = 0
                time.sleep(min(90, max(wait, 5 * 2 ** attempt)))
                continue
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
            time.sleep(min(60, 5 * 2 ** attempt))
    raise AIError(str(last))


def parse_json_reply(text: str) -> dict:
    """Pull the JSON object out of a model reply."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start:end + 1])
