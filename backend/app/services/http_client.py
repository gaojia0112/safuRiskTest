from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings
from app.services.auth_state import BrowserStorageState


SAFURISK_AUTH_TOKEN_KEY = "AUTH_AhF5PuH9Z"
SAFURISK_AUTH_USER_KEY = "USER_N6W6EDBZ"
SAFURISK_REFRESH_TOKEN_KEY = "refresh_token"
TOKEN_EXPIRED_CODES = {10002, "10002"}
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class ApiClient:
    def __init__(self, base_url: str, web_origin: str, storage_state: BrowserStorageState) -> None:
        self.base_url = base_url.rstrip("/")
        self.web_origin = web_origin.rstrip("/")
        self.storage_state = storage_state

    async def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        return await self._request_json("GET", path, params=params)

    async def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request_json("POST", path, json=payload)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        allow_refresh: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = self._headers(include_auth=True)
        cookies = self.storage_state.cookies_for_url(url)
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds, follow_redirects=True) as client:
            response = await client.request(
                method,
                url,
                params=params,
                json=json,
                headers=headers,
                cookies=cookies,
            )
            if allow_refresh and response.status_code in {401, 403} and await self._refresh_auth(client):
                return await self._request_json(
                    method,
                    path,
                    params=params,
                    json=json,
                    allow_refresh=False,
                )
            response.raise_for_status()
            data = response.json()
            if allow_refresh and _is_token_expired(data) and await self._refresh_safurisk_token(client):
                return await self._request_json(
                    method,
                    path,
                    params=params,
                    json=json,
                    allow_refresh=False,
                )
            return data

    def _headers(self, *, include_auth: bool) -> dict[str, str]:
        headers = {
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "origin": self.web_origin,
            "referer": self._referer(),
            "user-agent": BROWSER_USER_AGENT,
        }
        inferred = self.storage_state.inferred_headers(self.web_origin)
        if not include_auth:
            inferred.pop("authorization", None)
        headers.update(inferred)
        return headers

    def _referer(self) -> str:
        if "sigmarisk.com.au" in self.web_origin:
            return f"{self.web_origin}/time-decay"
        return f"{self.web_origin}/"

    async def _refresh_auth(self, client: httpx.AsyncClient) -> bool:
        if "sigmarisk.com.au" in self.base_url:
            return await self._login_riskhub(client)
        return await self._refresh_safurisk_token(client)

    async def _login_riskhub(self, client: httpx.AsyncClient) -> bool:
        if not settings.riskhub_user or not settings.riskhub_password:
            return False

        response = await client.post(
            f"{self.base_url}/api/v1/rh-auth",
            json={
                "broker": settings.riskhub_broker,
                "email": settings.riskhub_user,
                "password": settings.riskhub_password,
            },
            headers={
                "accept": "application/json, text/plain, */*",
                "content-type": "application/json",
                "origin": self.web_origin,
                "referer": f"{self.web_origin}/login",
                "user-agent": BROWSER_USER_AGENT,
            },
        )
        if response.status_code >= 400:
            return False

        data = response.json()
        if not isinstance(data, dict) or not response.cookies:
            return False

        self.storage_state.update_cookies_from_jar(response.cookies.jar)
        self.storage_state.update_local_storage_for_origin(
            self.web_origin,
            {
                "permission": _json_text(data.get("permission")),
                "userId": str(data.get("id") or ""),
                "username": str(data.get("username") or settings.riskhub_user),
                "locale": "en",
                "version": "prod",
            },
        )
        try:
            self.storage_state.save()
        except OSError:
            pass
        return True

    async def _refresh_safurisk_token(self, client: httpx.AsyncClient) -> bool:
        if "safurisk.com" not in self.base_url:
            return False
        refresh_token = self.storage_state.local_storage_for_origin(self.web_origin).get(SAFURISK_REFRESH_TOKEN_KEY)
        if not refresh_token:
            return False

        response = await client.post(
            f"{self.base_url}/api/auth/refresh",
            json={"refreshToken": refresh_token},
            headers=self._headers(include_auth=False),
            cookies=self.storage_state.cookies_for_url(f"{self.base_url}/api/auth/refresh"),
        )
        response.raise_for_status()
        data = response.json()
        if data.get("code") not in {200, "200"} or not isinstance(data.get("data"), dict):
            return False

        auth_data = data["data"]
        updates: dict[str, str] = {}
        if auth_data.get("token"):
            updates[SAFURISK_AUTH_TOKEN_KEY] = str(auth_data["token"])
        if auth_data.get("refreshToken"):
            updates[SAFURISK_REFRESH_TOKEN_KEY] = str(auth_data["refreshToken"])
        if auth_data.get("user") is not None:
            import json as json_module

            updates[SAFURISK_AUTH_USER_KEY] = json_module.dumps(auth_data["user"], ensure_ascii=False)
        if not updates:
            return False

        self.storage_state.update_local_storage_for_origin(self.web_origin, updates)
        try:
            self.storage_state.save()
        except OSError:
            pass
        return True


def _is_token_expired(data: Any) -> bool:
    return isinstance(data, dict) and data.get("code") in TOKEN_EXPIRED_CODES


def _json_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    import json

    return json.dumps(value if value is not None else {}, ensure_ascii=False)
