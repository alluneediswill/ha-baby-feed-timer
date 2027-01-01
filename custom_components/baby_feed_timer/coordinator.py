"""DataUpdateCoordinator and persistent timer state for Baby Feed Timer."""

from datetime import datetime, timedelta
import logging
from typing import Any, Dict, List, Optional

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import BabyFeedTimerApiClient, BabyFeedTimerAuthError, BabyFeedTimerError
from .const import (
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    STORAGE_KEY_PREFIX,
    STORAGE_VERSION,
)
from .models import parse_sync_timestamp, summarize_logs

_LOGGER = logging.getLogger(__name__)


class BabyFeedTimerCoordinator(DataUpdateCoordinator):
    """Coordinator managing lock-free polling, writes, and active HA timers."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: BabyFeedTimerApiClient,
        child_sync_id: str,
        child_name: str,
        scan_interval_seconds: int = DEFAULT_SCAN_INTERVAL_SECONDS,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name="{}_{}".format(DOMAIN, child_sync_id),
            update_interval=timedelta(seconds=scan_interval_seconds),
        )
        self.client = client
        self.child_sync_id = child_sync_id
        self.child_name = child_name
        self._store = Store(
            hass,
            STORAGE_VERSION,
            "{}_{}".format(STORAGE_KEY_PREFIX, child_sync_id),
        )
        self.active_timer: Optional[Dict[str, Any]] = None
        self.last_created_sync_id: Optional[str] = None
        self.bottle_amount_ml: float = 120.0
        self.bottle_milk_type: str = "formula"

    async def async_load_state(self) -> None:
        """Restore active timer, last created syncId, and bottle presets from HA storage."""
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self.active_timer = stored.get("active_timer")
            self.last_created_sync_id = stored.get("last_created_sync_id")
            if stored.get("bottle_amount_ml") is not None:
                self.bottle_amount_ml = float(stored["bottle_amount_ml"])
            if stored.get("bottle_milk_type") in ("formula", "breast_milk"):
                self.bottle_milk_type = str(stored["bottle_milk_type"])

    async def _async_save_state(self) -> None:
        """Persist active timer, last created syncId, and bottle presets to HA storage."""
        await self._store.async_save(
            {
                "active_timer": self.active_timer,
                "last_created_sync_id": self.last_created_sync_id,
                "bottle_amount_ml": self.bottle_amount_ml,
                "bottle_milk_type": self.bottle_milk_type,
            }
        )

    async def async_set_bottle_amount_ml(self, amount_ml: float) -> None:
        """Update and persist the bottle feed amount used by the Log Bottle button."""
        self.bottle_amount_ml = round(float(amount_ml), 1)
        await self._async_save_state()
        self.async_update_listeners()

    async def async_set_bottle_milk_type(self, milk_type: str) -> None:
        """Update and persist the milk type used by the Log Bottle button."""
        self.bottle_milk_type = str(milk_type)
        await self._async_save_state()
        self.async_update_listeners()

    async def async_start_timer(
        self, timer_type: str, notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """Start a local HA-tracked timer (`feed_left`, `feed_right`, `sleep`)."""
        now_utc = dt_util.utcnow()
        self.active_timer = {
            "type": timer_type,
            "start_time": now_utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "notes": notes or "",
        }
        await self._async_save_state()
        self.async_update_listeners()
        return dict(self.active_timer)

    async def async_cancel_timer(self) -> Optional[Dict[str, Any]]:
        """Cancel any active local timer without logging to cloud."""
        prev = self.active_timer
        self.active_timer = None
        await self._async_save_state()
        self.async_update_listeners()
        return prev

    def get_active_timer_start(self) -> Optional[datetime]:
        """Return active timer start time as UTC datetime, if running."""
        if not self.active_timer:
            return None
        return parse_sync_timestamp(self.active_timer.get("start_time"))

    async def async_push_and_refresh(
        self,
        record: Dict[str, Any],
        is_delete: bool = False,
    ) -> Dict[str, Any]:
        """Push a SyncRecord to syncserver1 and immediately refresh sensors."""
        result = await self.client.async_push_logs([record])
        sync_id = record.get("syncId")
        if not is_delete and sync_id:
            self.last_created_sync_id = str(sync_id)
            await self._async_save_state()
        elif is_delete and sync_id and sync_id == self.last_created_sync_id:
            self.last_created_sync_id = None
            await self._async_save_state()

        # Force-bypass ETag cache so HA sensors reflect the new entry right away
        try:
            logs = await self.client.async_get_child_logs(
                self.child_sync_id, force_refresh=True
            )
            summary = summarize_logs(logs, now_local=dt_util.now())
            self.async_set_updated_data(summary)
        except Exception as err:
            _LOGGER.warning(
                "Log uploaded (syncId=%s), but immediate sensor refresh failed: %s",
                sync_id,
                err,
            )

        return {
            "sync_id": sync_id,
            "sync_date": result.get("syncDate"),
            "child_sync_id": self.child_sync_id,
        }

    async def async_push_batch_and_refresh(
        self,
        records: List[Dict[str, Any]],
        new_created_sync_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Atomically push multiple SyncRecords (e.g., delete + create edit) and refresh."""
        result = await self.client.async_push_logs(records)
        if new_created_sync_id:
            self.last_created_sync_id = str(new_created_sync_id)
            await self._async_save_state()

        try:
            logs = await self.client.async_get_child_logs(
                self.child_sync_id, force_refresh=True
            )
            summary = summarize_logs(logs, now_local=dt_util.now())
            self.async_set_updated_data(summary)
        except Exception as err:
            _LOGGER.warning(
                "Batch sync uploaded (new syncId=%s), but immediate sensor refresh failed: %s",
                new_created_sync_id,
                err,
            )

        return {
            "sync_id": new_created_sync_id,
            "sync_date": result.get("syncDate"),
            "child_sync_id": self.child_sync_id,
        }

    async def _async_update_data(self) -> Dict[str, Any]:
        """Poll my.babyfeedtimer.app using ETag caching (lock-free)."""
        try:
            logs = await self.client.async_get_child_logs(self.child_sync_id)
        except BabyFeedTimerAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BabyFeedTimerError as err:
            raise UpdateFailed(str(err)) from err
        except Exception as err:
            raise UpdateFailed("Unexpected error updating Baby Feed Timer") from err

        return summarize_logs(logs, now_local=dt_util.now())
