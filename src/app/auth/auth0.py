"""Auth0 登入（瀏覽器和 LINE）的 access token 驗證。"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections import OrderedDict
from urllib.parse import quote

import httpx
import jwt
from fastapi import HTTPException, status
from loguru import logger

from src.application.models.identity import NTHUSA_PROVIDER, VerifiedIdentity

ALGORITHM = "RS256"
# 完整 Auth0 user_id 可含多個 |，必須是單一 Firestore 文件 ID，不可接受未帶 provider 的值。
AUTH0_USER_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\|[^/|\s\x00-\x1f\x7f\ud800-\udfff]+)+")
LINE_USER_ID = re.compile(r"^U[0-9a-f]{32}$")
# 簽章金鑰快取一小時；遇到不認得的 kid（金鑰輪替）才提早重抓，但最多每分鐘一次，避免被偽造的 kid 拖著打 Auth0
JWKS_TTL_SECONDS = 3600
JWKS_MIN_REFRESH_SECONDS = 60
# 時鐘誤差容忍
LEEWAY_SECONDS = 30


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid access token")


def _unavailable(error: Exception) -> HTTPException:
    logger.warning("Auth0 endpoint unreachable: {}", type(error).__name__)
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "auth backend unavailable")


class Auth0Directory:
    """以後端專用 read:users 憑證查詢主帳號。只保留登入及 LINE 反查所需欄位。"""

    def __init__(
        self, http: httpx.AsyncClient, domain: str, client_id: str, secret: str, connection: str
    ):
        self._http = http
        self._base = f"https://{domain}"
        self._client_id = client_id
        self._secret = secret
        self._connection = connection
        self._lock = asyncio.Lock()
        self._token = None
        self._expires = 0.0

    async def _access_token(self) -> str:
        async with self._lock:
            if self._token and time.monotonic() < self._expires:
                return self._token
            response = await self._http.post(
                f"{self._base}/oauth/token",
                json={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._secret,
                    "audience": f"{self._base}/api/v2/",
                    "scope": "read:users",
                },
                timeout=5,
            )
            response.raise_for_status()
            data = response.json()
            token = data["access_token"]
            if not isinstance(token, str) or not token:
                raise ValueError("Invalid Management API token")
            self._expires = time.monotonic() + int(data["expires_in"]) - 60
            self._token = token
            return token

    async def resolve(self, sub: str) -> VerifiedIdentity:
        try:
            token = await self._access_token()
            response = await self._http.get(
                f"{self._base}/api/v2/users/{quote(sub, safe='')}",
                headers={"Authorization": f"Bearer {token}"},
                params={
                    "fields": "user_id,identities,blocked,name,nickname,picture",
                    "include_fields": "true",
                },
                timeout=5,
            )
            if response.status_code == 404:
                raise _unauthorized()
            if response.status_code == 401 and self._token == token:
                self._token = None
            response.raise_for_status()
            info = response.json()
            if info["user_id"] != sub or info.get("blocked"):
                raise _unauthorized()
            identities = info["identities"]
            if not isinstance(identities, list) or not identities:
                raise ValueError("No identities")
            lines = [
                item["user_id"]
                for item in identities
                if item["provider"] == "line" and item["connection"] == self._connection
            ]
            if len(lines) > 1 or (
                lines and (not isinstance(lines[0], str) or not LINE_USER_ID.fullmatch(lines[0]))
            ):
                raise ValueError("Invalid LINE identity")
            if sub.startswith("line|") and lines != [sub[5:]]:
                raise _unauthorized()
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as error:
            # 查詢失敗不能當成解除綁定，亦不可將含有主鍵的 URL 寫入日誌。
            raise _unavailable(error) from None

        name = info.get("name") or info.get("nickname")
        picture = info.get("picture")
        return VerifiedIdentity(
            provider=NTHUSA_PROVIDER,
            provider_user_id=sub,
            display_name=name[:100] if isinstance(name, str) and name else None,
            picture_url=picture
            if isinstance(picture, str) and picture.startswith("https://")
            else None,
            linked=tuple(
                VerifiedIdentity(provider="line", provider_user_id=value) for value in lines
            ),
        )


class Auth0Authenticator:
    """
    在本地驗證 Auth0 簽發給這個 API 的 access token（JWT）。

    以 tenant 的 JWKS 驗簽（只接受 RS256），並檢查 `iss`（這個網域）、`aud`（這個環境的 API）、
    `exp`，以及 `azp`（必須是 chat 自己的 Application）：同一個 tenant 裡其他 Application
    即使取得同一個 audience 的 token 也不會被接受。

    以完整的 sub（Auth0 主帳號的 user_id）作為資料主鍵。
    透過唯讀 Management API 取得 LINE 綁定，驗證結果最多快取 60 秒。
    """

    provider = "auth0"

    def __init__(
        self,
        domain: str,
        audience: str,
        client_id: str,
        http: httpx.AsyncClient,
        directory: Auth0Directory,
        max_cache: int = 2048,
    ):
        self._base = f"https://{domain}"
        self._directory = directory
        self._issuer = f"{self._base}/"
        self._audience = audience
        self._client_id = client_id
        self._http = http
        self._cache: OrderedDict[str, tuple[float, VerifiedIdentity]] = OrderedDict()
        self._max_cache = max_cache
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_fetched_at = float("-inf")
        self._keys_lock = asyncio.Lock()

    async def verify(self, token: str) -> VerifiedIdentity:
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = time.time()
        cached = self._cache.get(key)
        if cached and cached[0] > now:
            self._cache.move_to_end(key)
            return cached[1]

        claims = await self._decode(token)
        identity = await self._directory.resolve(claims["sub"])
        self._cache[key] = (min(float(claims["exp"]), now + 60), identity)
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_cache:
            self._cache.popitem(last=False)
        return identity

    async def _decode(self, token: str) -> dict:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise _unauthorized() from None
        kid = header.get("kid")
        if header.get("alg") != ALGORITHM or not isinstance(kid, str) or not kid:
            raise _unauthorized()
        signing_key = await self._signing_key(kid)
        try:
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=[ALGORITHM],
                audience=self._audience,
                issuer=self._issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError:
            raise _unauthorized() from None
        sub = claims.get("sub")
        if (
            claims.get("azp") != self._client_id
            or not isinstance(sub, str)
            or not AUTH0_USER_ID.fullmatch(sub)
            or len(sub.encode("utf-8")) > 1500
        ):
            raise _unauthorized()
        return claims

    async def _signing_key(self, kid: str) -> jwt.PyJWK:
        key = self._keys.get(kid)
        if key and time.monotonic() - self._keys_fetched_at < JWKS_TTL_SECONDS:
            return key
        async with self._keys_lock:
            age = time.monotonic() - self._keys_fetched_at
            # 別的請求剛抓過，或距離上次抓取不到一分鐘：不再打 Auth0
            if (
                kid not in self._keys and age >= JWKS_MIN_REFRESH_SECONDS
            ) or age >= JWKS_TTL_SECONDS:
                await self._fetch_keys()
        key = self._keys.get(kid)
        if key is None:
            raise _unauthorized()
        return key

    async def _fetch_keys(self) -> None:
        try:
            response = await self._http.get(f"{self._base}/.well-known/jwks.json", timeout=10)
            response.raise_for_status()
            jwks = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as error:
            # 抓不到新金鑰時沿用舊的；完全沒有金鑰才回 503
            if not self._keys:
                raise _unavailable(error) from error
            logger.warning("Auth0 JWKS refresh failed: {}", type(error).__name__)
            self._keys_fetched_at = time.monotonic()
            return
        self._keys = {
            k.key_id: k
            for k in jwks.keys
            if k.key_id and k.key_type == "RSA" and k.public_key_use in (None, "sig")
        }
        self._keys_fetched_at = time.monotonic()
