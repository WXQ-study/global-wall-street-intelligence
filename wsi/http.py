"""HTTP helpers: retries, polite user agent, optional robots.txt check."""
from __future__ import annotations

import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

DEFAULT_UA = (
    "GlobalWallStreetIntel/0.1 (public research digest; +local; python-requests)"
)
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def decode_response(resp: requests.Response) -> str:
    content_type = resp.headers.get("content-type", "")
    if "charset=" in content_type.lower():
        try:
            return resp.content.decode(resp.encoding or "utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    try:
        return resp.content.decode("utf-8")
    except Exception:  # noqa: BLE001
        return resp.content.decode(resp.apparent_encoding or "utf-8", errors="replace")


class HttpClient:
    def __init__(
        self,
        user_agent: str | None = None,
        timeout: int = 40,
        retries: int = 3,
        backoff: float = 1.5,
        respect_robots: bool = True,
        delay: float = 0.4,
    ) -> None:
        self.timeout = timeout
        self.delay = delay
        self.respect_robots = respect_robots
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent or BROWSER_UA,
                "Accept-Language": "en-US,en;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }
        )
        retry = Retry(
            total=retries,
            connect=retries,
            read=retries,
            status=retries,
            backoff_factor=backoff,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET", "HEAD"]),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_request = 0.0

    def _throttle(self) -> None:
        if self.delay <= 0:
            return
        elapsed = time.time() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_request = time.time()

    def allowed_by_robots(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        if host not in self._robots:
            parser: RobotFileParser | None = None
            try:
                resp = self.session.get(host + "/robots.txt", timeout=min(self.timeout, 20))
                if resp.status_code == 200:
                    parser = RobotFileParser()
                    parser.set_url(host + "/robots.txt")
                    parser.parse(resp.text.splitlines())
                elif resp.status_code in (401, 403):
                    parser = None
                else:
                    parser = None
            except Exception:  # noqa: BLE001
                parser = None
            self._robots[host] = parser
        parser = self._robots[host]
        if parser is None:
            return True
        try:
            return parser.can_fetch(self.session.headers.get("User-Agent", BROWSER_UA), url)
        except Exception:  # noqa: BLE001
            return True

    def get(self, url: str, **kwargs) -> requests.Response:
        timeout = kwargs.pop("timeout", self.timeout)
        self._throttle()
        return self.session.get(url, timeout=timeout, **kwargs)

    def get_text(self, url: str, check_robots: bool | None = None, **kwargs) -> str:
        if check_robots is None:
            check_robots = self.respect_robots
        if check_robots and not self.allowed_by_robots(url):
            raise PermissionError(f"robots.txt disallows: {url}")
        resp = self.get(url, **kwargs)
        resp.raise_for_status()
        return decode_response(resp)
