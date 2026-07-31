from __future__ import annotations

import json
import base64
from pathlib import Path
from typing import Any


SENSITIVE_NAME_PARTS = ("token", "csrf", "xsrf", "session", "auth")


class BrowserStorageState:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = self._load(path)

    @staticmethod
    def _load(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {"cookies": [], "origins": []}
        return json.loads(path.read_text(encoding="utf-8"))

    def cookies_for_url(self, url: str) -> dict[str, str]:
        host = _host_from_url(url)
        cookies: dict[str, str] = {}
        for cookie in self.data.get("cookies", []):
            domain = str(cookie.get("domain", "")).lstrip(".")
            if not domain:
                continue
            if host == domain or host.endswith(f".{domain}"):
                name = cookie.get("name")
                value = cookie.get("value")
                if name and value is not None:
                    cookies[str(name)] = str(value)
        return cookies

    def local_storage_for_origin(self, origin_url: str) -> dict[str, str]:
        expected_origin = _origin_from_url(origin_url)
        for origin in self.data.get("origins", []):
            if origin.get("origin") == expected_origin:
                return {
                    str(item.get("name")): str(item.get("value"))
                    for item in origin.get("localStorage", [])
                    if item.get("name") is not None
                }
        return {}

    def update_local_storage_for_origin(self, origin_url: str, values: dict[str, str]) -> None:
        expected_origin = _origin_from_url(origin_url)
        origins = self.data.setdefault("origins", [])
        target_origin = None
        for origin in origins:
            if origin.get("origin") == expected_origin:
                target_origin = origin
                break
        if target_origin is None:
            target_origin = {"origin": expected_origin, "localStorage": []}
            origins.append(target_origin)

        items = target_origin.setdefault("localStorage", [])
        by_name = {str(item.get("name")): item for item in items if item.get("name") is not None}
        for name, value in values.items():
            if value is None:
                continue
            item = by_name.get(name)
            if item is None:
                items.append({"name": name, "value": str(value)})
            else:
                item["value"] = str(value)

    def update_cookies_from_jar(self, cookie_jar: Any) -> None:
        cookies = self.data.setdefault("cookies", [])
        by_key = {
            (
                str(cookie.get("domain", "")),
                str(cookie.get("path", "")),
                str(cookie.get("name", "")),
            ): cookie
            for cookie in cookies
            if cookie.get("name")
        }
        for cookie in cookie_jar:
            cookie_data = {
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "path": cookie.path or "/",
                "expires": cookie.expires if cookie.expires is not None else -1,
                "httpOnly": _cookie_http_only(cookie),
                "secure": bool(cookie.secure),
            }
            same_site = _cookie_same_site(cookie)
            if same_site:
                cookie_data["sameSite"] = same_site

            key = (cookie_data["domain"], cookie_data["path"], cookie_data["name"])
            existing = by_key.get(key)
            if existing is None:
                cookies.append(cookie_data)
                by_key[key] = cookie_data
            else:
                existing.update(cookie_data)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        temporary_path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary_path.replace(self.path)

    def inferred_headers(self, origin_url: str) -> dict[str, str]:
        local_storage = self.local_storage_for_origin(origin_url)
        headers: dict[str, str] = {}
        csrf = _find_first_value(local_storage, ("csrf", "xsrf"))
        if csrf:
            headers["x-csrf-token"] = csrf

        bearer = _find_first_value(local_storage, ("access_token", "accesstoken", "jwt", "id_token", "auth"))
        if bearer:
            headers["authorization"] = bearer if bearer.lower().startswith("bearer ") else f"Bearer {bearer}"

        fingerprint = _find_first_value(local_storage, ("fingerprint", "device", "browser_fingerprint"))
        if fingerprint:
            headers["x-device-fingerprint"] = fingerprint
        return headers

    def redacted_summary(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "cookie_count": len(self.data.get("cookies", [])),
            "origins": [
                {
                    "origin": origin.get("origin"),
                    "local_storage_keys": [
                        _redact_key_name(str(item.get("name", "")))
                        for item in origin.get("localStorage", [])
                    ],
                }
                for origin in self.data.get("origins", [])
            ],
        }


def _find_first_value(values: dict[str, str], name_parts: tuple[str, ...]) -> str | None:
    for key, value in values.items():
        lowered = " ".join(_candidate_key_names(key)).lower()
        if any(part.lower() in lowered for part in name_parts) and value:
            return value
    return None


def _candidate_key_names(key: str) -> list[str]:
    names = [key]
    try:
        decoded = base64.b64decode(key).decode("utf-8")
        if decoded and decoded not in names:
            names.append(decoded)
    except Exception:
        pass
    return names


def _redact_key_name(name: str) -> str:
    lowered = " ".join(_candidate_key_names(name)).lower()
    if any(part in lowered for part in SENSITIVE_NAME_PARTS):
        return f"{name[:3]}***"
    return name


def _cookie_http_only(cookie: Any) -> bool:
    try:
        return bool(cookie.has_nonstandard_attr("HttpOnly"))
    except Exception:
        return False


def _cookie_same_site(cookie: Any) -> str | None:
    rest = getattr(cookie, "_rest", {}) or {}
    raw = rest.get("SameSite") or rest.get("samesite")
    if not raw:
        return None
    normalized = str(raw).lower()
    if normalized == "lax":
        return "Lax"
    if normalized == "strict":
        return "Strict"
    if normalized == "none":
        return "None"
    return None


def _host_from_url(url: str) -> str:
    without_scheme = url.split("://", 1)[-1]
    return without_scheme.split("/", 1)[0].split(":", 1)[0]


def _origin_from_url(url: str) -> str:
    if "://" not in url:
        return url.rstrip("/")
    scheme, rest = url.split("://", 1)
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}"
