from typing import Any, cast

import pytest
import requests

from app.github.client import GitHubClient, GitHubHTTPError


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        payload: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = "" if payload is None else str(payload)

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("响应没有 JSON body")
        return self._payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse | Exception]) -> None:
        self._responses = list(responses)
        self.headers: dict[str, str] = {}
        self.calls: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: tuple[float, float] | None = None,
    ) -> FakeResponse:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers or {},
                "timeout": timeout,
            }
        )
        if not self._responses:
            raise AssertionError(f"多了一次请求：{url}")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self) -> None:
        pass


def make_client(
    responses: list[FakeResponse | Exception],
    *,
    now: float = 1_000_000.0,
    max_sleep: float = 60.0,
) -> tuple[GitHubClient, FakeSession, list[float]]:
    session = FakeSession(responses)
    slept: list[float] = []
    client = GitHubClient(
        "test-token",
        session=cast(requests.Session, session),
        sleep=slept.append,
        now=lambda: now,
        max_sleep=max_sleep,
    )
    return client, session, slept


def test_get_builds_headers_and_params() -> None:
    client, session, _ = make_client([FakeResponse(200, {"id": 7})])

    data, from_cache = client.get(
        "/repos/o/n", {"only_active": True, "limit": 5, "x": None}
    )

    assert data == {"id": 7}
    assert from_cache is False
    expected_url = "https://api.github.com/repos/o/n?limit=5&only_active=true"
    assert session.calls[0]["url"] == expected_url
    assert session.calls[0]["timeout"] == (5.0, 20.0)
    assert session.headers["Authorization"] == "Bearer test-token"
    assert session.headers["Accept"] == "application/vnd.github+json"
    assert session.headers["User-Agent"] == "pulse/0.9"


def test_get_304_returns_cached_body() -> None:
    client, session, _ = make_client(
        [
            FakeResponse(200, {"id": 7}, {"ETag": '"v1"'}),
            FakeResponse(304),
        ]
    )

    first, first_cached = client.get("/repos/o/n")
    second, second_cached = client.get("/repos/o/n")

    assert (first, first_cached) == ({"id": 7}, False)
    assert (second, second_cached) == ({"id": 7}, True)
    assert session.calls[1]["headers"]["If-None-Match"] == '"v1"'


def test_paginate_follows_link_and_stops_at_max_items() -> None:
    page2 = "https://api.github.com/repos/o/n/commits?per_page=2&page=2"
    page3 = "https://api.github.com/repos/o/n/commits?per_page=2&page=3"
    next_two = f'<{page2}>; rel="next"'
    next_three = f'<{page3}>; rel="next"'
    client, session, _ = make_client(
        [
            FakeResponse(200, [{"sha": "a"}, {"sha": "b"}], {"Link": next_two}),
            FakeResponse(200, [{"sha": "c"}, {"sha": "d"}], {"Link": next_three}),
        ]
    )

    items = list(client.paginate("/repos/o/n/commits", {"per_page": 2}, max_items=3))

    assert [item["sha"] for item in items] == ["a", "b", "c"]
    assert len(session.calls) == 2
    assert session.calls[1]["url"] == page2


@pytest.mark.parametrize(
    ("status", "headers", "expected_sleep"),
    [
        (
            403,
            {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1000002"},
            4.0,
        ),
        (429, {"Retry-After": "2"}, 2.0),
    ],
)
def test_rate_limit_waits_then_retries(
    status: int, headers: dict[str, str], expected_sleep: float
) -> None:
    client, session, slept = make_client(
        [
            FakeResponse(status, {"message": "rate limited"}, headers),
            FakeResponse(200, {"ok": True}),
        ]
    )

    data, from_cache = client.get("/rate_limit")

    assert (data, from_cache) == ({"ok": True}, False)
    assert slept == [expected_sleep]
    assert len(session.calls) == 2


def test_forbidden_without_rate_headers_raises_immediately() -> None:
    client, session, slept = make_client(
        [FakeResponse(403, {"message": "Must have admin rights"}, {})]
    )

    with pytest.raises(GitHubHTTPError) as excinfo:
        client.get("/repos/o/n")

    assert excinfo.value.status_code == 403
    assert slept == []
    assert len(session.calls) == 1
