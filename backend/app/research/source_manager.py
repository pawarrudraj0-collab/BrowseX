"""Source management with canonical URL normalization, duplicate detection, and redirect tracking."""

from datetime import datetime, timezone
import logging
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.research.schemas import SourceRecord

logger = logging.getLogger(__name__)

TRACKING_QUERY_PARAMS = {
    "fbclid",
    "gclid",
    "gclsrc",
    "dclid",
    "msclkid",
    "yclid",
    "twclid",
    "igshid",
    "_ga",
    "_gl",
    "mc_cid",
    "mc_eid",
}


def _is_tracking_parameter(param_name: str) -> bool:
    """Return True if parameter is an advertising or analytics tracking token."""
    norm = param_name.lower().strip()
    return norm.startswith("utm_") or norm in TRACKING_QUERY_PARAMS


def canonicalize_url(url: str) -> str:
    """Normalize a URL to its canonical form for deduplication.

    - Lowers scheme and hostname.
    - Strips default ports (:80, :443).
    - Removes fragments.
    - Strips tracking / analytics query parameters (e.g. utm_*, fbclid, gclid).
    - Alphabetically sorts remaining query parameters.
    - Normalizes trailing slashes on non-root paths.
    """
    if not url or url.strip() == "":
        return url

    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    # Normalize default ports
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]

    # Normalize path
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    # Strip tracking parameters and sort remaining query params
    filtered_query_pairs: list[tuple[str, str]] = []
    if parsed.query:
        for k, v in parse_qsl(parsed.query, keep_blank_values=True):
            if not _is_tracking_parameter(k):
                filtered_query_pairs.append((k, v))
        filtered_query_pairs.sort(key=lambda item: item[0])

    normalized_query = urlencode(filtered_query_pairs) if filtered_query_pairs else ""

    # Clear fragment
    fragment = ""

    return urlunparse((scheme, netloc, path, parsed.params, normalized_query, fragment))


class SourceManager:
    """Manages visited sources, canonical URL deduplication, and task source tracking."""

    def __init__(self) -> None:
        # Key: (task_id, canonical_url) -> SourceRecord
        self._sources_by_canonical: dict[tuple[str, str], SourceRecord] = {}
        # Key: (task_id, source_id) -> SourceRecord
        self._sources_by_id: dict[tuple[str, str], SourceRecord] = {}

    def register_or_update(
        self,
        task_id: str,
        url: str,
        title: str | None = None,
        http_status: int | None = None,
        redirect_chain: list[str] | None = None,
    ) -> SourceRecord:
        """Register a visited URL or update an existing canonical source record."""
        canonical = canonicalize_url(url)
        key = (task_id, canonical)

        existing = self._sources_by_canonical.get(key)
        now = datetime.now(timezone.utc)

        if existing is not None:
            existing.visit_count += 1
            existing.last_visited_at = now
            if title:
                existing.title = title
            if http_status is not None:
                existing.http_status = http_status
            if redirect_chain:
                for r in redirect_chain:
                    if r not in existing.redirect_history:
                        existing.redirect_history.append(r)
            return existing

        # Create new source record
        redirect_history: list[str] = []
        if redirect_chain:
            redirect_history = [r for r in redirect_chain if r != url]

        record = SourceRecord(
            task_id=task_id,
            url=url,
            canonical_url=canonical,
            title=title,
            http_status=http_status,
            first_visited_at=now,
            last_visited_at=now,
            visit_count=1,
            redirect_history=redirect_history,
        )

        self._sources_by_canonical[key] = record
        self._sources_by_id[(task_id, record.source_id)] = record
        return record

    def get_sources(self, task_id: str) -> list[SourceRecord]:
        """Return all sources recorded for a specific task."""
        return [
            s
            for (t_id, _), s in self._sources_by_canonical.items()
            if t_id == task_id
        ]

    def get_source(self, task_id: str, source_id: str) -> SourceRecord | None:
        """Return source by ID for a specific task."""
        return self._sources_by_id.get((task_id, source_id))

    def get_source_by_url(self, task_id: str, url: str) -> SourceRecord | None:
        """Return source by raw or canonical URL."""
        canonical = canonicalize_url(url)
        return self._sources_by_canonical.get((task_id, canonical))

    def add_existing_source(self, source: SourceRecord) -> None:
        """Hydrate an existing source record (e.g. from persistence)."""
        key = (source.task_id, source.canonical_url)
        self._sources_by_canonical[key] = source
        self._sources_by_id[(source.task_id, source.source_id)] = source

    def evict_task(self, task_id: str) -> None:
        """Evict all cached sources for a completed/terminated task to avoid unbounded growth."""
        for key in [k for k in self._sources_by_canonical if k[0] == task_id]:
            self._sources_by_canonical.pop(key, None)
        for key in [k for k in self._sources_by_id if k[0] == task_id]:
            self._sources_by_id.pop(key, None)
