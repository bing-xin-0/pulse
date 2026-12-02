"""GitHub REST API 客户端。

只做三件事：复用连接、条件请求（ETag / 304）、限流等待。
这里不做业务判断，也不写数据库。
"""

import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import TracebackType
from typing import Any
from urllib.parse import urlencode

import requests

API_ROOT = "https://api.github.com"
DEFAULT_TIMEOUT = (5.0, 20.0)
MAX_CACHE_ENTRIES = 256
MAX_RETRIES = 3
DEFAULT_MAX_SLEEP = 60.0
RESET_BUFFER_SECONDS = 2.0


class GitHubError(RuntimeError):
    """客户端可预期错误的基类。"""


class GitHubHTTPError(GitHubError):
    """非 200/304，且不属于可重试限流的响应。"""

    def __init__(self, status_code: int, url: str, body: str) -> None:
        message = f"GitHub 返回 {status_code}：{url}；响应前 200 字：{body[:200]}"
        super().__init__(message)
        self.status_code = status_code
        self.url = url
        self.body = body


class RateLimitError(GitHubError):
    """限流等待超过上限，或重试次数用尽。"""

    def __init__(self, *, reset_at: float | None, wait_seconds: float) -> None:
        message = f"GitHub 限流：需等待 {wait_seconds:.0f}s（reset_at={reset_at}）"
        super().__init__(message)
        self.reset_at = reset_at
        self.wait_seconds = wait_seconds


@dataclass(frozen=True)
class _CacheEntry:
    """一次 200 响应的本地副本；Link 也要存，304 不保证带它。"""

    etag: str
    data: Any
    link: str | None


class GitHubClient:
    """GitHub REST API 的最小客户端。"""

    def __init__(
        self,
        token: str,
        *,
        base_url: str = API_ROOT,
        session: requests.Session | None = None,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
        max_sleep: float = DEFAULT_MAX_SLEEP,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        if not token:
            raise ValueError("GitHub token 不能为空")

        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_sleep = max_sleep
        self._sleep = sleep
        self._now = now
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()

        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "pulse/0.9",
            }
        )

    def close(self) -> None:
        """释放连接池。长时间运行的进程退出前应调用。"""
        self._session.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def get(self, path: str, params: dict[str, Any] | None = None) -> tuple[Any, bool]:
        """GET 一个资源，返回 (data, from_cache)。

        from_cache=True 表示这次是 304，data 来自本地缓存。
        """
        data, _link, from_cache = self._fetch(self._build_url(path, params))
        return data, from_cache

    def paginate(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        max_items: int = 1000,
    ) -> Iterator[dict[str, Any]]:
        """按响应里的 Link: rel="next" 翻页，最多产出 max_items 条。

        不猜 page 参数；下一页地址完全以 GitHub 返回的为准。
        """
        if max_items <= 0:
            return

        url: str | None = self._build_url(path, params)
        yielded = 0
        while url is not None and yielded < max_items:
            data, link, _from_cache = self._fetch(url)
            if not isinstance(data, list):
                raise GitHubError(
                    f"分页接口应返回数组，实际是 {type(data).__name__}：{url}"
                )
            if not data:
                return
            for item in data:
                if yielded >= max_items:
                    return
                yield item
                yielded += 1
            url = _next_link(link)

    def _fetch(self, url: str) -> tuple[Any, str | None, bool]:
        """发一次 GET（含限流重试），返回 (data, link, from_cache)。"""
        for attempt in range(MAX_RETRIES + 1):
            cached = self._cache.get(url)
            headers: dict[str, str] = {}
            if cached is not None:
                headers["If-None-Match"] = cached.etag

            response = self._session.request(
                "GET", url, headers=headers, timeout=self._timeout
            )

            if response.status_code == 304:
                if cached is None:
                    raise GitHubError(f"收到 304，但本地没有 {url} 的缓存")
                self._cache.move_to_end(url)
                return cached.data, cached.link, True

            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError as exc:
                    raise GitHubError(f"响应不是合法 JSON：{url}") from exc
                etag = response.headers.get("ETag")
                link = response.headers.get("Link")
                if etag:
                    entry = _CacheEntry(etag=etag, data=data, link=link)
                    self._remember(url, entry)
                return data, link, False

            if response.status_code in (403, 429):
                wait = self._rate_limit_wait(response)
                if wait is None:
                    raise GitHubHTTPError(response.status_code, url, response.text)
                reset_at = self._reset_at(response)
                if attempt >= MAX_RETRIES or wait > self._max_sleep:
                    raise RateLimitError(reset_at=reset_at, wait_seconds=wait)
                self._sleep(wait)
                continue

            raise GitHubHTTPError(response.status_code, url, response.text)

        raise GitHubError(f"重试次数用尽：{url}")

    def _rate_limit_wait(self, response: requests.Response) -> float | None:
        """算出该等多少秒；返回 None 表示这不是限流，别重试。"""
        headers = response.headers

        retry_after = headers.get("Retry-After")
        if retry_after is not None:
            try:
                return max(float(retry_after), 0.0)
            except ValueError:
                return 60.0

        if headers.get("X-RateLimit-Remaining") == "0":
            reset_at = self._reset_at(response)
            if reset_at is None:
                return None
            return max(reset_at - self._now() + RESET_BUFFER_SECONDS, 1.0)

        return None

    @staticmethod
    def _reset_at(response: requests.Response) -> float | None:
        raw = response.headers.get("X-RateLimit-Reset")
        if raw is None:
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    def _remember(self, url: str, entry: _CacheEntry) -> None:
        self._cache[url] = entry
        self._cache.move_to_end(url)
        while len(self._cache) > MAX_CACHE_ENTRIES:
            self._cache.popitem(last=False)

    def _build_url(self, path: str, params: dict[str, Any] | None = None) -> str:
        if path.startswith(("http://", "https://")):
            url = path
        else:
            url = f"{self._base_url}/{path.lstrip('/')}"
        if params:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{_encode_params(params)}"
        return url


def _encode_params(params: dict[str, Any]) -> str:
    """把参数按 key 排序后编码；顺序稳定，缓存键才稳定。"""
    pairs: list[tuple[str, str]] = []
    for key in sorted(params):
        value = params[key]
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        pairs.append((key, str(value)))
    return urlencode(pairs)


def _next_link(link_header: str | None) -> str | None:
    """从 Link 头里挑出 rel="next" 的地址；没有就返回 None。"""
    if not link_header:
        return None
    for part in link_header.split(","):
        pieces = part.split(";")
        target = pieces[0].strip()
        if not (target.startswith("<") and target.endswith(">")):
            continue
        for attribute in pieces[1:]:
            if attribute.strip() == 'rel="next"':
                return target[1:-1]
    return None
