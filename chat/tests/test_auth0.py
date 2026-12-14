import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from src.app.auth import auth0
from src.app.auth.auth0 import Auth0Authenticator, Auth0Directory

DOMAIN = "auth.example.test"
ISSUER = f"https://{DOMAIN}/"
AUDIENCE = "https://chat.example.test/api"
CLIENT_ID = "chatClientId123"
SUB = "oauth2|nthu|example"
LINE_USER_ID = "U" + "0123456789abcdef" * 2


def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING_KEY = rsa_key()
OTHER_KEY = rsa_key()


def jwk(private_key, kid: str) -> dict:
    data = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    return {**data, "kid": kid, "use": "sig", "alg": "RS256"}


def claims(**overrides) -> dict:
    now = int(time.time())
    values = {
        "iss": ISSUER,
        "sub": SUB,
        "aud": [AUDIENCE, f"https://{DOMAIN}/userinfo"],
        "azp": CLIENT_ID,
        "iat": now,
        "exp": now + 600,
        "scope": "openid profile",
    }
    values.update(overrides)
    return {key: value for key, value in values.items() if value is not None}


def token(private_key=SIGNING_KEY, kid="k1", **overrides) -> str:
    return jwt.encode(claims(**overrides), private_key, algorithm="RS256", headers={"kid": kid})


class FakeAuth0:
    """假的 Auth0：提供 JWKS 與 Management API，並記錄呼叫次數。"""

    def __init__(self):
        self.keys = [jwk(SIGNING_KEY, "k1")]
        self.jwks_calls = 0
        self.userinfo_calls = 0
        self.issued = 0
        self.userinfo = {
            "user_id": SUB,
            "identities": [{"provider": "oauth2", "connection": "nthu", "user_id": "nthu|example"}],
            "name": "王小明",
            "picture": "https://lh3.googleusercontent.com/a/x",
        }
        self.userinfo_status = 200
        self.jwks_status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/jwks.json":
            assert request.url.host == DOMAIN
            self.jwks_calls += 1
            return httpx.Response(self.jwks_status, json={"keys": self.keys})
        assert request.url.host == "tenant.example.test"
        if request.url.path == "/oauth/token":
            body = json.loads(request.content)
            assert body["audience"] == "https://tenant.example.test/api/v2/"
            assert body["scope"] == "read:users"
            self.issued += 1
            return httpx.Response(200, json={"access_token": "m2m", "expires_in": 3600})
        if request.url.path.startswith("/api/v2/users/"):
            assert b"%7C" in request.url.raw_path
            assert "identities" in request.url.params["fields"]
            self.userinfo_calls += 1
            assert request.headers["authorization"] == "Bearer m2m"
            return httpx.Response(self.userinfo_status, json=self.userinfo)
        return httpx.Response(404)


@pytest.fixture
async def fake():
    return FakeAuth0()


@pytest.fixture
async def verifier(fake):
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        yield Auth0Authenticator(
            DOMAIN,
            AUDIENCE,
            CLIENT_ID,
            http,
            Auth0Directory(http, "tenant.example.test", "machine", "fake", "line"),
        )


async def test_access_token_verified_and_cached(verifier, fake):
    access_token = token()
    first = await verifier.verify(access_token)
    second = await verifier.verify(access_token)
    assert first.provider == "nthusa"
    assert first.provider_user_id == SUB
    assert first.linked == ()
    assert first.display_name == "王小明"
    assert first.picture_url == "https://lh3.googleusercontent.com/a/x"
    assert SUB not in repr(first)  # 外部 ID 不出現在 repr / log
    assert first == second
    assert (fake.jwks_calls, fake.userinfo_calls) == (1, 1)


async def test_single_audience_string_is_accepted(verifier):
    identity = await verifier.verify(token(aud=AUDIENCE))
    assert identity.provider_user_id == SUB


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "https://other.example.test/api"},  # 別的 API
        {"iss": "https://evil.example.test/"},  # 別的 tenant
        {"azp": "someOtherApp123"},  # 同 tenant 的其他 Application
        {"azp": None},
        {"sub": None},
        {"exp": int(time.time()) - 120},  # 過期（超過容忍範圍）
        {"iat": None},
        {"sub": ""},
        {"sub": 123},
        {"sub": "bare-id"},
        {"sub": "oauth2|nthu|"},
        {"sub": "line|" + LINE_USER_ID},
        {"sub": "__reserved|key__"},
        {"sub": "oauth2|nthu|account/subcollection/doc"},
        {"sub": "oauth2|nthu|bad\n"},
        {"sub": "oauth2|" + "字" * 500},
    ],
)
async def test_bad_claims_are_rejected(verifier, overrides):
    with pytest.raises(HTTPException) as error:
        await verifier.verify(token(**overrides))
    assert error.value.status_code == 401


async def test_signature_from_another_key_is_rejected(verifier):
    with pytest.raises(HTTPException) as error:
        await verifier.verify(token(private_key=OTHER_KEY))
    assert error.value.status_code == 401


async def test_symmetric_algorithm_is_rejected(verifier):
    """alg confusion：以 HS256 簽、key 用公開資訊，也不能通過。"""
    forged = jwt.encode(
        claims(), "not-a-secret-but-long-enough-32b!", algorithm="HS256", headers={"kid": "k1"}
    )
    with pytest.raises(HTTPException) as error:
        await verifier.verify(forged)
    assert error.value.status_code == 401


@pytest.mark.parametrize("value", ["", "garbage", "a.b.c"])
async def test_malformed_tokens_are_rejected(verifier, value):
    with pytest.raises(HTTPException) as error:
        await verifier.verify(value)
    assert error.value.status_code == 401


async def test_unknown_kid_refetches_at_most_once_a_minute(verifier, fake):
    await verifier.verify(token())
    for _ in range(3):
        with pytest.raises(HTTPException):
            await verifier.verify(token(private_key=OTHER_KEY, kid="forged"))
    assert fake.jwks_calls == 1


async def test_rotated_key_is_picked_up(verifier, fake, monkeypatch):
    await verifier.verify(token())
    fake.keys.append(jwk(OTHER_KEY, "k2"))
    # 超過最短重抓間隔後，新的 kid 會觸發重抓
    monkeypatch.setattr(auth0, "JWKS_MIN_REFRESH_SECONDS", 0)
    identity = await verifier.verify(token(private_key=OTHER_KEY, kid="k2"))
    assert identity.provider_user_id == SUB
    assert fake.jwks_calls == 2


async def test_unreachable_jwks_returns_503(verifier, fake):
    fake.jwks_status = 500
    with pytest.raises(HTTPException) as error:
        await verifier.verify(token())
    assert error.value.status_code == 503


@pytest.mark.parametrize("status,expected", [(404, 401), (429, 503), (403, 503), (500, 503)])
async def test_directory_failure_is_not_an_unlink(verifier, fake, status, expected):
    fake.userinfo_status = status
    with pytest.raises(HTTPException) as error:
        await verifier.verify(token())
    assert error.value.status_code == expected


async def test_non_https_picture_is_dropped(verifier, fake):
    fake.userinfo.update(name=None, nickname="ming", picture="http://example.test/a.png")
    identity = await verifier.verify(token())
    assert identity.display_name == "ming"
    assert identity.picture_url is None


def line_identity(value=LINE_USER_ID):
    return {"provider": "line", "connection": "line", "user_id": value}


@pytest.mark.parametrize(
    "lines", [[], [line_identity("Uabc")], [line_identity(42)], [line_identity(), line_identity()]]
)
async def test_malformed_or_ambiguous_directory_is_rejected(verifier, fake, lines):
    fake.userinfo["identities"] = lines
    with pytest.raises(HTTPException) as error:
        await verifier.verify(token())
    assert error.value.status_code == 503


async def test_only_directory_can_establish_link(verifier, fake):
    fake.userinfo["identities"].append({**line_identity(), "connection": "another"})
    identity = await verifier.verify(
        token(
            **{
                "https://nthusa.tw/usr": "usr_legacy",
                "https://nthusa.tw/line_user_id": LINE_USER_ID,
            }
        )
    )
    assert identity.provider_user_id == SUB
    assert identity.linked == ()
    fake.userinfo["identities"].append(line_identity())
    linked = await verifier.verify(token(jti="second"))
    assert linked.linked[0].provider_user_id == LINE_USER_ID
    assert LINE_USER_ID not in repr(linked)
    assert fake.issued == 1


async def test_directory_rejects_wrong_account_or_block(verifier, fake):
    for attr in ({"user_id": "other|user"}, {"blocked": True, "user_id": SUB}):
        fake.userinfo.update(attr)
        with pytest.raises(HTTPException) as error:
            await verifier.verify(token())
        assert error.value.status_code == 401


async def test_linking_sign_in_methods_changes_the_lookup_but_does_not_merge_chats(verifier, fake):
    from src.app.auth.service import IdentityService
    from src.application.services.chat_store import MemoryChatStore
    from src.application.services.user_store import MemoryUserStore

    users, chats = MemoryUserStore(), MemoryChatStore()
    service = IdentityService(users)
    primary = await service.resolve(await verifier.verify(token()))
    fake.userinfo.update(user_id="line|" + LINE_USER_ID, identities=[line_identity()])
    secondary = await service.resolve(await verifier.verify(token(sub="line|" + LINE_USER_ID)))
    await chats.create_session(secondary.user_id, "舊帳號")
    assert await service.find_line_user(LINE_USER_ID) == secondary.user_id

    fake.userinfo.update(
        user_id=SUB,
        identities=[
            {"provider": "oauth2", "connection": "nthu", "user_id": "nthu|example"},
            line_identity(),
            {"provider": "github", "user_id": 123},
        ],
    )
    linked = await service.resolve(await verifier.verify(token(jti="linked")))
    assert linked.user_id == primary.user_id == SUB
    assert await service.find_line_user(LINE_USER_ID) == SUB
    assert users.identities[SUB]["line"]["linked_nthusa_id"] == SUB
    assert "line" not in users.identities[secondary.user_id]
    assert await chats.list_sessions(primary.user_id) == []
    assert len(await chats.list_sessions(secondary.user_id)) == 1
