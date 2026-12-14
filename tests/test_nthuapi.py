from types import SimpleNamespace

import httpx
import pytest

from chatbot.utils import nthuapi


class FakeResponse:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        return self.result


class FakeAsyncClient:
    def __init__(self, response):
        self.response = response
        self.get_kwargs = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, _exc_type, _exc, _tb):
        return False

    async def get(self, *args, **kwargs):
        self.get_kwargs = kwargs
        return self.response


async def test_get_omits_fixed_host_and_params_from_logs(monkeypatch):
    nthuapi._cache.clear()
    constructor_kwargs = {}
    log_calls = []
    fake = FakeAsyncClient(FakeResponse({"ok": True}))

    def async_client(**kwargs):
        constructor_kwargs.update(kwargs)
        return fake

    monkeypatch.setattr(nthuapi.httpx, "AsyncClient", async_client)
    monkeypatch.setattr(
        nthuapi,
        "logger",
        SimpleNamespace(
            info=lambda *args: log_calls.append(args),
            error=lambda *args: log_calls.append(args),
        ),
    )

    result = await nthuapi.get("/locations", params={"name": "SECRET_LOCATION"})

    assert result == {"ok": True}
    assert "Host" not in constructor_kwargs["headers"]
    assert fake.get_kwargs["params"] == {"name": "SECRET_LOCATION"}
    assert "SECRET_LOCATION" not in repr(log_calls)


async def test_http_status_error_logs_status_not_request_url(monkeypatch):
    nthuapi._cache.clear()
    request = httpx.Request("GET", "https://api.nthusa.tw/locations?name=SECRET_LOCATION")
    response = httpx.Response(503, request=request)
    error = httpx.HTTPStatusError("secret URL", request=request, response=response)
    fake = FakeAsyncClient(FakeResponse(error=error))
    log_calls = []

    monkeypatch.setattr(nthuapi.httpx, "AsyncClient", lambda **_kwargs: fake)
    monkeypatch.setattr(
        nthuapi,
        "logger",
        SimpleNamespace(
            info=lambda *args: log_calls.append(args),
            error=lambda *args: log_calls.append(args),
        ),
    )

    with pytest.raises(ValueError, match="HTTP 503"):
        await nthuapi.get("/locations", params={"name": "SECRET_LOCATION"})

    rendered = repr(log_calls)
    assert "SECRET_LOCATION" not in rendered
    assert "api.nthusa.tw" not in rendered


async def test_transport_error_logs_type_not_exception_text(monkeypatch):
    nthuapi._cache.clear()
    request = httpx.Request("GET", "https://api.nthusa.tw/locations?name=SECRET_LOCATION")
    error = httpx.ConnectTimeout("secret URL", request=request)
    fake = FakeAsyncClient(FakeResponse(error=error))
    log_calls = []

    monkeypatch.setattr(nthuapi.httpx, "AsyncClient", lambda **_kwargs: fake)
    monkeypatch.setattr(
        nthuapi,
        "logger",
        SimpleNamespace(
            info=lambda *args: log_calls.append(args),
            error=lambda *args: log_calls.append(args),
        ),
    )

    with pytest.raises(ValueError, match="ConnectTimeout"):
        await nthuapi.get("/locations", params={"name": "SECRET_LOCATION"})

    rendered = repr(log_calls)
    assert "SECRET_LOCATION" not in rendered
    assert "api.nthusa.tw" not in rendered
