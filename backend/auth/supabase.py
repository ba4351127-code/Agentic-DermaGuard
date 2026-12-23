"""Backend-only Supabase Auth adapter. Tokens never enter history storage."""

from urllib.parse import urlsplit
from uuid import UUID

import httpx

from backend.history.errors import Problem


class SupabaseAuth:
    def __init__(self, url, publishable_key, transport=None):
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.path.strip("/")
            or parts.query
            or parts.fragment
            or not publishable_key.startswith("sb_publishable_")
        ):
            raise ValueError(
                "Configure an HTTPS project origin and its publishable key."
            )
        self.url = url.rstrip("/") + "/auth/v1/"
        self.key = publishable_key
        self.transport = transport

    async def call(self, path, *, body=None, bearer=None):
        headers = {"apikey": self.key}
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        try:
            async with httpx.AsyncClient(
                transport=self.transport, trust_env=False, timeout=10
            ) as client:
                response = await client.request(
                    "GET" if path == "user" else "POST",
                    self.url + path,
                    headers=headers,
                    json=body,
                )
            if response.status_code == 429:
                raise Problem(429, "RATE_LIMITED", "Please try again later.")
            if response.status_code in (400, 401, 403, 422):
                raise Problem(
                    401, "AUTH_FAILED", "Credentials were rejected or expired."
                )
            response.raise_for_status()
            return response.json() if response.content else {}
        except (httpx.HTTPError, ValueError) as exc:
            raise Problem(
                503, "AUTH_UNAVAILABLE", "Authentication is unavailable."
            ) from exc

    async def identity(self, bearer):
        user = await self.call("user", bearer=bearer)
        if user.get("is_anonymous") or user.get("role") != "authenticated":
            raise Problem(401, "AUTH_FAILED", "Sign in to continue.")
        try:
            return str(UUID(user["id"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise Problem(401, "AUTH_FAILED", "Invalid session identity.") from exc

    async def session(self, path, body):
        result = await self.call(path, body=body)
        if path == "signup" and "access_token" not in result:
            return {"confirmation_required": True}
        return {
            k: result[k]
            for k in ("access_token", "refresh_token", "expires_in", "token_type")
        }
