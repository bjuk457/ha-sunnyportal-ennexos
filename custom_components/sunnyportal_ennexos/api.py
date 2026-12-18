"""Async client for Sunny Portal powered by ennexOS (read only).

The SMA ID login mirrors the portal web app's PKCE OAuth2 flow. The login and token code is
adapted from JordyThery/ha-sunnyportal-battery (MIT), which builds on MauroDruwel/SMA-ennexOS-cloud (MIT).
The web API is not published by SMA and may change without notice.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import re
import time
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import aiohttp

from .const import API_BASE, AUTH_URL, CLIENT_ID, PORTAL_ORIGIN, REDIRECT_URI, TOKEN_URL

_LOGGER = logging.getLogger(__name__)

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
_API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Origin": PORTAL_ORIGIN,
    "Referer": f"{PORTAL_ORIGIN}/",
}
# The portal sometimes takes minutes before answering 504; don't wait that long.
_REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)
_FORM_ACTION_RE = re.compile(r'<form[^>]*\saction=["\']([^"\']+)["\']', re.IGNORECASE)
_RETRY = object()


class SunnyPortalError(Exception):
    """Generic Sunny Portal error."""


class SunnyPortalAuthError(SunnyPortalError):
    """Login failed or the credentials were rejected."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _pkce() -> tuple[str, str]:
    verifier = _b64url(os.urandom(32))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge


class SunnyPortalClient:
    """Login, token refresh and the read-only endpoints this integration uses."""

    def __init__(self, username: str, password: str) -> None:
        self._username = username
        self._password = password
        self._session: aiohttp.ClientSession | None = None
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            # A private cookie jar keeps the SMA ID login cookies away from other integrations.
            self._session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(), headers=_BROWSER_HEADERS)
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    # ---------- authentication ----------

    async def login(self) -> None:
        session = await self._get_session()
        verifier, challenge = _pkce()
        params = {
            "response_type": "code",
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "scope": "openid profile",
            "state": _b64url(os.urandom(24)),
            "nonce": _b64url(os.urandom(24)),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        try:
            async with session.get(AUTH_URL, params=params, timeout=_REQUEST_TIMEOUT) as resp:
                if resp.status != 200:
                    raise SunnyPortalError(f"SMA ID login page returned HTTP {resp.status}")
                html = await resp.text()
            match = _FORM_ACTION_RE.search(html)
            if not match:
                raise SunnyPortalError("SMA ID login form not found")
            form_url = urljoin(AUTH_URL, unescape(match.group(1)))
            async with session.post(
                form_url,
                data={"username": self._username, "password": self._password, "credentialId": ""},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                allow_redirects=False,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                location = resp.headers.get("Location")
                if resp.status not in (302, 303) or not location:
                    raise SunnyPortalAuthError("SMA ID rejected the username or password")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SunnyPortalError(f"SMA ID login failed: {type(err).__name__}") from err
        code = parse_qs(urlparse(location).query).get("code", [None])[0]
        if not code:
            raise SunnyPortalAuthError("SMA ID did not return an authorization code")
        await self._token_request(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "code_verifier": verifier,
                "client_id": CLIENT_ID,
            }
        )

    async def _refresh(self) -> None:
        if not self._refresh_token:
            await self.login()
            return
        try:
            await self._token_request(
                {"grant_type": "refresh_token", "refresh_token": self._refresh_token, "client_id": CLIENT_ID}
            )
        except SunnyPortalError:
            await self.login()

    async def _token_request(self, data: dict[str, str]) -> None:
        session = await self._get_session()
        try:
            async with session.post(
                TOKEN_URL,
                data=data,
                headers={"Origin": PORTAL_ORIGIN, "Referer": f"{PORTAL_ORIGIN}/"},
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise SunnyPortalAuthError(f"Token request failed with HTTP {resp.status}")
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SunnyPortalError(f"Token request failed: {type(err).__name__}") from err
        self._access_token = payload["access_token"]
        self._refresh_token = payload.get("refresh_token", self._refresh_token)
        self._expires_at = time.monotonic() + int(payload.get("expires_in", 300)) - 30

    async def _ensure_token(self) -> None:
        async with self._lock:
            if not self._access_token:
                await self.login()
            elif time.monotonic() >= self._expires_at:
                await self._refresh()

    # ---------- transport ----------

    async def _request(self, method: str, path: str, params: dict | None = None, json_body: Any = None) -> Any:
        await self._ensure_token()
        session = await self._get_session()
        for attempt in (1, 2):
            headers = {**_API_HEADERS, "Authorization": f"Bearer {self._access_token}"}
            try:
                result = await self._send(session, method, path, params, json_body, headers, attempt)
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise SunnyPortalError(f"{method} {path} failed: {type(err).__name__}") from err
            if result is not _RETRY:
                return result
        raise SunnyPortalAuthError("Access denied after refreshing the token")

    async def _send(self, session, method, path, params, json_body, headers, attempt) -> Any:
        async with session.request(
            method, f"{API_BASE}{path}", params=params, json=json_body, headers=headers, timeout=_REQUEST_TIMEOUT
        ) as resp:
            if resp.status == 401 and attempt == 1:
                async with self._lock:
                    await self._refresh()
                return _RETRY
            if resp.status >= 400:
                text = (await resp.text())[:200]
                raise SunnyPortalError(f"{method} {path} failed with HTTP {resp.status}: {text}")
            if resp.status == 204:
                return None
            return await resp.json(content_type=None)

    # ---------- endpoints ----------

    async def get_plants(self) -> list[dict[str, str]]:
        """Return [{'id': ..., 'name': ...}] for the plants of this account."""
        nav = await self._request("GET", "/navigation")
        items = nav if isinstance(nav, list) else [nav]
        return [
            {"id": str(i["componentId"]), "name": i.get("name") or str(i["componentId"])}
            for i in items
            if isinstance(i, dict) and i.get("componentType") in (None, "Plant") and "componentId" in i
        ]

    async def get_plant(self, plant_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/plants/{plant_id}")

    async def get_devices(self, plant_id: str) -> list[dict[str, Any]]:
        return await self._request("GET", f"/plants/{plant_id}/devices") or []

    async def get_channels(self, plant_id: str) -> list[dict[str, Any]]:
        return await self._request(
            "GET", "/measurements/atp/channels", params={"viewType": "AnalyzeToolPro", "componentId": plant_id}
        ) or []

    async def get_widget(self, name: str, component_id: str) -> dict[str, Any] | None:
        """Live widget data: energybalance, battery, emobility."""
        return await self._request("GET", f"/widgets/{name}", params={"componentId": component_id})

    async def search(self, query_items: list[dict[str, Any]], begin: str, end: str) -> list[dict[str, Any]]:
        body = {"queryItems": query_items, "dateTimeBegin": begin, "dateTimeEnd": end}
        return await self._request("POST", "/measurements/search", json_body=body) or []
