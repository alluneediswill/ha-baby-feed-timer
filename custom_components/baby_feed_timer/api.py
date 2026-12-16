"""Async HTTP client for Baby Feed Timer (syncserver1 + my.babyfeedtimer.app)."""

import asyncio
import logging
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from .const import (
    CLIENT_LEVEL,
    SYNC_SERVER_BASE_URL,
    WEB_PORTAL_BASE_URL,
)
from .models import format_sync_timestamp, utc_now

_LOGGER = logging.getLogger(__name__)

JSON_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
}


class BabyFeedTimerError(Exception):
    """Base exception for Baby Feed Timer API failures."""


class BabyFeedTimerAuthError(BabyFeedTimerError):
    """Authentication failed (invalid email or password)."""


class BabyFeedTimerLockError(BabyFeedTimerError):
    """Failed to acquire the account sync lock after retries."""


class BabyFeedTimerApiClient:
    """Async client combining lock-free portal reads and syncserver1 writes."""

    def __init__(
        self,
        session: Any,
        username: str,
        password: str,
        account_id: Optional[str] = None,
        sync_base_url: str = SYNC_SERVER_BASE_URL,
        portal_base_url: str = WEB_PORTAL_BASE_URL,
        lock_max_retries: int = 4,
        lock_retry_base_delay: float = 1.0,
    ) -> None:
        self._session = session
        self._username = username.strip().lower()
        self._password = password.strip()
        self._account_id = account_id
        self._sync_base = sync_base_url.rstrip("/")
        self._portal_base = portal_base_url.rstrip("/")
        self._lock_max_retries = lock_max_retries
        self._lock_retry_base_delay = lock_retry_base_delay

        # Serialize write transactions so concurrent HA triggers never fight over the lock
        self._write_mutex = asyncio.Lock()
        self._portal_logged_in = False
        self._etag_by_child: Dict[str, str] = {}
        self._cached_logs_by_child: Dict[str, List[Dict[str, Any]]] = {}

    @property
    def account_id(self) -> Optional[str]:
        """Return resolved syncserver account ID."""
        return self._account_id

    # ------------------------------------------------------------------
    # Account discovery & write path (syncserver1.fehnerssoftware.com)
    # ------------------------------------------------------------------

    async def async_resolve_account_id(self) -> str:
        """Resolve and cache the MongoDB account `_id` from syncserver1."""
        encoded_pw = quote(self._password, safe="")
        encoded_user = quote(self._username, safe="")
        url = "{}/account?password={}&username={}".format(
            self._sync_base, encoded_pw, encoded_user
        )
        try:
            async with self._session.get(url, headers=JSON_HEADERS) as resp:
                if resp.status in (401, 403, 404):
                    raise BabyFeedTimerAuthError(
                        "Invalid Baby Feed Timer credentials (HTTP {})".format(
                            resp.status
                        )
                    )
                if resp.status != 200:
                    raise BabyFeedTimerError(
                        "Account lookup failed (HTTP {})".format(resp.status)
                    )
                payload = await resp.json(content_type=None)
        except BabyFeedTimerError:
            raise
        except Exception as err:
            raise BabyFeedTimerError(
                "Network error contacting Baby Feed Timer sync server"
            ) from err

        account_id = payload.get("_id") if isinstance(payload, dict) else None
        if not account_id:
            raise BabyFeedTimerAuthError("Account lookup response missing '_id'")

        self._account_id = str(account_id)
        return self._account_id

    async def _async_acquire_lock(self) -> str:
        """Acquire the syncserver1 account lock with backoff retries."""
        if not self._account_id:
            await self.async_resolve_account_id()

        encoded_pw = quote(self._password, safe="")
        url = "{}/account/{}/lock?password={}&clientLevel={}".format(
            self._sync_base, self._account_id, encoded_pw, CLIENT_LEVEL
        )

        last_status = None
        for attempt in range(self._lock_max_retries):
            try:
                async with self._session.get(url, headers=JSON_HEADERS) as resp:
                    last_status = resp.status
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        secret = data.get("secret") if isinstance(data, dict) else None
                        if not secret:
                            raise BabyFeedTimerError(
                                "Lock response missing 'secret' token"
                            )
                        return str(secret)
                    if resp.status in (401, 403):
                        raise BabyFeedTimerAuthError(
                            "Sync lock rejected credentials (HTTP {})".format(
                                resp.status
                            )
                        )
            except BabyFeedTimerAuthError:
                raise
            except BabyFeedTimerError:
                raise
            except Exception as err:
                _LOGGER.warning(
                    "Sync lock attempt %d/%d failed with network error: %s",
                    attempt + 1,
                    self._lock_max_retries,
                    type(err).__name__,
                )

            if attempt < self._lock_max_retries - 1:
                delay = self._lock_retry_base_delay * (2 ** attempt)
                _LOGGER.debug(
                    "Sync lock busy (status=%s); retrying in %.1fs",
                    last_status,
                    delay,
                )
                await asyncio.sleep(delay)

        raise BabyFeedTimerLockError(
            "Unable to acquire Baby Feed Timer sync lock after {} attempts (last HTTP {})".format(
                self._lock_max_retries, last_status
            )
        )

    async def _async_post_sync(
        self, secret: str, sync_logs: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Upload syncLogs and release the account sync lock."""
        url = "{}/sync".format(self._sync_base)
        body = {
            "accountID": self._account_id,
            "secret": secret,
            "syncLogs": sync_logs,
        }
        async with self._session.post(url, headers=JSON_HEADERS, json=body) as resp:
            if resp.status != 200:
                raise BabyFeedTimerError(
                    "Sync upload failed (HTTP {})".format(resp.status)
                )
            data = await resp.json(content_type=None)
            return data if isinstance(data, dict) else {}

    async def _async_pull_delta_while_locked(self, secret: str) -> None:
        """Perform lightweight GET /sync matching mobile client lock lifecycle."""
        last_sync = format_sync_timestamp(utc_now())
        url = "{}/sync?accountID={}&secret={}&lastSync={}".format(
            self._sync_base,
            self._account_id,
            quote(secret, safe=""),
            quote(last_sync or "", safe=""),
        )
        async with self._session.get(url, headers=JSON_HEADERS) as resp:
            if resp.status != 200:
                raise BabyFeedTimerError(
                    "Sync delta step failed (HTTP {})".format(resp.status)
                )
            # Drain body to keep connection clean
            await resp.read()

    async def async_push_logs(self, sync_logs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Atomically acquire lock, push log record(s), and release lock."""
        if not sync_logs:
            return {}

        async with self._write_mutex:
            secret = await self._async_acquire_lock()
            uploaded = False
            try:
                await self._async_pull_delta_while_locked(secret)
                result = await self._async_post_sync(secret, sync_logs)
                uploaded = True
                return result
            finally:
                if not uploaded:
                    # Best-effort lock release with empty syncLogs so phones aren't blocked
                    try:
                        await self._async_post_sync(secret, [])
                    except Exception:
                        _LOGGER.warning(
                            "Failed to release Baby Feed Timer sync lock during error cleanup"
                        )

    # ------------------------------------------------------------------
    # Lock-free read path (my.babyfeedtimer.app)
    # ------------------------------------------------------------------

    async def async_portal_login(self) -> None:
        """Authenticate session cookie on my.babyfeedtimer.app for lock-free reads."""
        url = "{}/open/login".format(self._portal_base)
        form = {"username": self._username, "password": self._password}
        try:
            async with self._session.post(url, data=form) as resp:
                if resp.status in (401, 403):
                    self._portal_logged_in = False
                    raise BabyFeedTimerAuthError(
                        "Web portal login rejected credentials (HTTP {})".format(
                            resp.status
                        )
                    )
                if resp.status != 200:
                    self._portal_logged_in = False
                    raise BabyFeedTimerError(
                        "Web portal login failed (HTTP {})".format(resp.status)
                    )
                self._portal_logged_in = True
        except BabyFeedTimerError:
            raise
        except Exception as err:
            self._portal_logged_in = False
            raise BabyFeedTimerError(
                "Network error contacting my.babyfeedtimer.app"
            ) from err

    async def async_get_children(self) -> List[Dict[str, Any]]:
        """Fetch child profiles from `/auth/sync/childLogs` (auto-reauthenticates once)."""
        if not self._portal_logged_in:
            await self.async_portal_login()

        url = "{}/auth/sync/childLogs".format(self._portal_base)
        for attempt in range(2):
            async with self._session.get(url, headers={"Accept": "application/json"}) as resp:
                if resp.status in (401, 403) and attempt == 0:
                    await self.async_portal_login()
                    continue
                if resp.status != 200:
                    raise BabyFeedTimerError(
                        "Failed to fetch child list (HTTP {})".format(resp.status)
                    )
                data = await resp.json(content_type=None)
                return data if isinstance(data, list) else []
        raise BabyFeedTimerAuthError("Unable to authenticate with web portal")

    async def async_get_child_logs(
        self, child_sync_id: str, force_refresh: bool = False
    ) -> List[Dict[str, Any]]:
        """Fetch synced logs for a child using ETag / 304 caching (lock-free)."""
        if not self._portal_logged_in:
            await self.async_portal_login()

        url = "{}/auth/sync?child={}".format(
            self._portal_base, quote(child_sync_id, safe="")
        )

        for attempt in range(2):
            headers: Dict[str, str] = {"Accept": "application/json"}
            etag = None if force_refresh else self._etag_by_child.get(child_sync_id)
            if etag:
                headers["If-None-Match"] = etag

            async with self._session.get(url, headers=headers) as resp:
                if resp.status in (401, 403) and attempt == 0:
                    await self.async_portal_login()
                    continue
                if resp.status == 304 and child_sync_id in self._cached_logs_by_child:
                    return self._cached_logs_by_child[child_sync_id]
                if resp.status != 200:
                    raise BabyFeedTimerError(
                        "Failed to fetch child logs (HTTP {})".format(resp.status)
                    )
                new_etag = resp.headers.get("ETag")
                if new_etag:
                    self._etag_by_child[child_sync_id] = new_etag
                data = await resp.json(content_type=None)
                logs = data if isinstance(data, list) else []
                self._cached_logs_by_child[child_sync_id] = logs
                return logs

        raise BabyFeedTimerAuthError("Unable to authenticate with web portal")

    async def async_validate_credentials(self) -> Dict[str, Any]:
        """Verify credentials on both syncserver1 and web portal; return account & children."""
        account_id = await self.async_resolve_account_id()
        await self.async_portal_login()
        children = await self.async_get_children()
        return {
            "account_id": account_id,
            "children": children,
        }
