"""Favicon fetcher with on-disk caching.

Fetches favicons from Google's free service (no API key needed) and caches
them in ~/.vaultx/favicons/<domain>.png. Falls back to None if no URL or
fetch fails — caller decides what to render in that case.

Threading model: requests run in background threads, but all callbacks fire
on the GUI thread via Qt's queued signal/slot mechanism. This is required
because Qt widgets are not thread-safe.
"""

import re
import threading
from pathlib import Path
from typing import Optional, Callable
from urllib.parse import urlparse

from PyQt6.QtCore import QObject, pyqtSignal, Qt
from PyQt6.QtGui import QPixmap

try:
    import requests
except ImportError:
    requests = None

# Cache directory — sibling of vault.db
CACHE_DIR = Path.home() / ".vaultx" / "favicons"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Valid domain pattern — basic sanity check before hitting the network
_DOMAIN_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$")


def extract_domain(url: str) -> Optional[str]:
    """Pull a hostname out of a URL string. Tolerant of missing schema."""
    if not url:
        return None
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        host = urlparse(url).hostname
    except Exception:
        return None
    if not host:
        return None
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]
    if not _DOMAIN_RE.match(host):
        return None
    return host


def _cache_path(domain: str) -> Path:
    """Where this domain's favicon is cached on disk."""
    safe = domain.replace(".", "_")
    return CACHE_DIR / f"{safe}.png"


def get_cached(domain: str) -> Optional[QPixmap]:
    """Return a cached favicon as a QPixmap, or None if not cached."""
    if not domain:
        return None
    path = _cache_path(domain)
    if not path.exists():
        return None
    pix = QPixmap(str(path))
    if pix.isNull():
        try:
            path.unlink()
        except Exception:
            pass
        return None
    return pix


def _fetch_blocking(domain: str, size: int = 64) -> Optional[bytes]:
    """Fetch favicon bytes from Google's service. Blocking."""
    if requests is None:
        return None
    url = f"https://www.google.com/s2/favicons?domain={domain}&sz={size}"
    try:
        resp = requests.get(url, timeout=4)
        if resp.status_code != 200:
            return None
        if not resp.content or len(resp.content) < 200:
            return None
        return resp.content
    except Exception:
        return None


class FaviconFetcher(QObject):
    """Background favicon fetcher with thread-safe GUI callbacks.

    Don't instantiate directly — use ``get_fetcher()`` which returns a
    process-wide singleton. PyQt6 QObjects don't play nicely with __new__
    based singletons, so we use a module-level holder instead.
    """

    # Internal signal — emitted from worker thread, listened to on GUI thread.
    # Carries (domain, success-bool). The actual QPixmap is loaded from disk
    # on the GUI thread because QPixmap is not thread-safe.
    _result_signal = pyqtSignal(str, bool)

    def __init__(self):
        super().__init__()
        self._inflight = set()
        self._lock = threading.Lock()
        self._waiters: dict = {}  # domain → list of pending callbacks
        self._result_signal.connect(
            self._dispatch_result, Qt.ConnectionType.QueuedConnection
        )

    def get(self, url: str, callback: Callable[[Optional[QPixmap]], None]):
        """Fetch favicon for ``url``. Calls ``callback(pixmap | None)`` on GUI thread."""
        domain = extract_domain(url)
        if not domain:
            callback(None)
            return

        # Cache hit — fire immediately
        cached = get_cached(domain)
        if cached is not None:
            callback(cached)
            return

        with self._lock:
            self._waiters.setdefault(domain, []).append(callback)
            if domain in self._inflight:
                return  # someone else is already fetching this
            self._inflight.add(domain)

        threading.Thread(
            target=self._fetch_worker,
            args=(domain,),
            daemon=True,
        ).start()

    def _fetch_worker(self, domain: str):
        """Background thread — fetch + cache, emit signal to GUI thread."""
        data = _fetch_blocking(domain)
        ok = False
        if data:
            try:
                _cache_path(domain).write_bytes(data)
                ok = True
            except Exception:
                pass
        # NOTE: we don't construct a QPixmap on this thread.
        # The dispatcher loads it on the GUI thread via QueuedConnection.
        self._result_signal.emit(domain, ok)

    def _dispatch_result(self, domain: str, success: bool):
        """Runs on GUI thread. Loads pixmap and fires queued callbacks."""
        pix = None
        if success:
            try:
                pix = QPixmap(str(_cache_path(domain)))
                if pix.isNull():
                    pix = None
            except Exception:
                pix = None

        with self._lock:
            self._inflight.discard(domain)
            callbacks = self._waiters.pop(domain, [])

        for cb in callbacks:
            try:
                cb(pix)
            except Exception:
                pass


# Module-level singleton holder. Created lazily on first call.
_fetcher_instance: Optional[FaviconFetcher] = None


def get_fetcher() -> FaviconFetcher:
    """Return the process-wide FaviconFetcher singleton."""
    global _fetcher_instance
    if _fetcher_instance is None:
        _fetcher_instance = FaviconFetcher()
    return _fetcher_instance