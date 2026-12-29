"""Small shared utilities."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

UTC = timezone.utc


def now_utc() -> datetime:
    return datetime.now(UTC)


def local_tz(name: str = "Asia/Hong_Kong"):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001
            pass
    return timezone(timedelta(hours=8))


def local_today(tz_name: str = "Asia/Hong_Kong") -> date:
    return datetime.now(local_tz(tz_name)).date()


class _TextExtractor(HTMLParser):
    """HTML -> plain text, skipping script/style content."""

    SKIP = {"script", "style", "noscript", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in self.SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):  # noqa: ANN001
        if self._skip_depth == 0:
            self.parts.append(data)


def strip_html(html_text: str | None) -> str:
    if not html_text:
        return ""
    parser = _TextExtractor()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:  # noqa: BLE001
        return clean_ws(re.sub(r"<[^>]+>", " ", html_text))
    return clean_ws(" ".join(parser.parts))


def clean_ws(text: str | None) -> str:
    if not text:
        return ""
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in ("\n\n", "\n", ". ", "。", " "):
        idx = cut.rfind(sep)
        if idx > limit * 0.6:
            return cut[: idx + len(sep)].rstrip()
    return cut.rstrip()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def is_mostly_english(text: str, threshold: float = 0.72) -> bool:
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 30:
        return False
    ascii_letters = sum(1 for c in letters if ord(c) < 128)
    return ascii_letters / len(letters) >= threshold


def parse_datetime(value, default_tz_name: str = "UTC") -> datetime | None:
    """Parse a wide range of date/datetime representations into aware UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=UTC)
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        num = float(raw)
        if num > 10**11:
            num /= 1000.0
        if 946684800 <= num <= 4102444800:
            return datetime.fromtimestamp(num, tz=UTC)
    except Exception:  # noqa: BLE001
        pass
    iso = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=local_tz(default_tz_name))
        return dt.astimezone(UTC)
    except Exception:  # noqa: BLE001
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        pass
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%Y%m%d",
    ):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=UTC)
        except Exception:  # noqa: BLE001
            continue
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+20\d{2}\b",
        raw,
    )
    if m:
        for fmt in ("%B %d, %Y", "%B %d %Y"):
            try:
                return datetime.strptime(m.group(0).replace(",", ", ").replace("  ", " ").replace(", ", " "), fmt).replace(tzinfo=UTC)
            except Exception:  # noqa: BLE001
                continue
    return None


def to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def date_only(value: str | None) -> str | None:
    dt = from_iso(value)
    return dt.astimezone(UTC).date().isoformat() if dt else None


def fmt_date(value: str | None, tz_name: str = "Asia/Hong_Kong") -> str:
    dt = from_iso(value)
    if not dt:
        return ""
    return dt.astimezone(local_tz(tz_name)).strftime("%Y-%m-%d")


def weekday_zh(d: date) -> str:
    return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]


def md_link_text(url: str) -> str:
    return url
