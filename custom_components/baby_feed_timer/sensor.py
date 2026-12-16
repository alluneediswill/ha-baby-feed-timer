"""Sensor platform for Baby Feed Timer."""

from typing import Any, Dict, List, Optional

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BabyFeedTimerCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Baby Feed Timer sensors from a config entry."""
    coordinator: BabyFeedTimerCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: List[SensorEntity] = [
        LastFeedSensor(coordinator),
        LastFeedSummarySensor(coordinator),
        LastDiaperSensor(coordinator),
        LastSleepSensor(coordinator),
        BottleVolumeTodaySensor(coordinator),
        FeedsTodaySensor(coordinator),
        DiapersTodaySensor(coordinator),
        SleepTodaySensor(coordinator),
        ActiveTimerSensor(coordinator),
        LastLogSyncIdSensor(coordinator),
    ]
    async_add_entities(entities)


class BabyFeedTimerBaseSensor(CoordinatorEntity, SensorEntity):
    """Base entity grouping all sensors under one Device per child."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BabyFeedTimerCoordinator,
        key: str,
        name: str,
        icon: Optional[str] = None,
    ) -> None:
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._attr_unique_id = "{}_{}".format(coordinator.child_sync_id, key)
        self._attr_name = name
        if icon:
            self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.child_sync_id)},
            name=coordinator.child_name,
            manufacturer="Fehners Software",
            model="Baby Feed Timer",
        )

    @property
    def _summary(self) -> Dict[str, Any]:
        return self._coordinator.data or {}


class LastFeedSensor(BabyFeedTimerBaseSensor):
    """Timestamp and details of the most recent breast or bottle feed."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "last_feed", "Last Feed", "mdi:baby-bottle")

    @property
    def native_value(self) -> Any:
        entry = self._summary.get("last_feed")
        return entry.get("start_time") if entry else None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        entry = self._summary.get("last_feed") or {}
        attrs = {
            k: v
            for k, v in entry.items()
            if k not in ("start_time", "end_time") and v is not None
        }
        if entry.get("end_time"):
            attrs["end_time"] = entry["end_time"].isoformat()
        return attrs


class LastFeedSummarySensor(BabyFeedTimerBaseSensor):
    """Voice-friendly summary of the last feed (plus previous if <=2h) and daily total."""

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator,
            "last_feed_summary",
            "Last Feed Summary",
            "mdi:text-box-outline",
        )

    @property
    def native_value(self) -> Optional[str]:
        return self._summary.get("last_feed_summary")

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        feeds = self._summary.get("recent_feeds") or []
        serialized: List[Dict[str, Any]] = []
        for entry in feeds:
            item = {
                k: v
                for k, v in entry.items()
                if k not in ("start_time", "end_time") and v is not None
            }
            if entry.get("start_time"):
                item["start_time"] = entry["start_time"].isoformat()
            if entry.get("end_time"):
                item["end_time"] = entry["end_time"].isoformat()
            serialized.append(item)
        return {
            "count": len(serialized),
            "feeds": serialized,
        }


class LastDiaperSensor(BabyFeedTimerBaseSensor):
    """Timestamp and condition of the most recent diaper change."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "last_diaper", "Last Diaper", "mdi:diaper-outline")

    @property
    def native_value(self) -> Any:
        entry = self._summary.get("last_diaper")
        return entry.get("start_time") if entry else None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        entry = self._summary.get("last_diaper") or {}
        return {
            "condition": entry.get("condition"),
            "notes": entry.get("notes", ""),
            "sync_id": entry.get("sync_id"),
        }


class LastSleepSensor(BabyFeedTimerBaseSensor):
    """Timestamp and duration of the most recent sleep session."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "last_sleep", "Last Sleep", "mdi:sleep")

    @property
    def native_value(self) -> Any:
        entry = self._summary.get("last_sleep")
        return entry.get("start_time") if entry else None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        entry = self._summary.get("last_sleep") or {}
        attrs: Dict[str, Any] = {
            "duration_minutes": entry.get("duration_minutes"),
            "notes": entry.get("notes", ""),
            "sync_id": entry.get("sync_id"),
        }
        if entry.get("end_time"):
            attrs["end_time"] = entry["end_time"].isoformat()
        return attrs


class BottleVolumeTodaySensor(BabyFeedTimerBaseSensor):
    """Total bottle volume logged today (in mL)."""

    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator, "bottle_volume_today", "Bottle Volume Today", "mdi:cup-water"
        )

    @property
    def native_value(self) -> float:
        return float(self._summary.get("bottle_ml_today", 0.0))

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        return {
            "amount_oz": self._summary.get("bottle_oz_today", 0.0),
            "bottle_count": self._summary.get("bottle_count_today", 0),
        }


class FeedsTodaySensor(BabyFeedTimerBaseSensor):
    """Total number of feeds (bottle + breast) logged today."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator, "feeds_today", "Feeds Today", "mdi:baby-bottle-outline"
        )

    @property
    def native_value(self) -> int:
        return int(self._summary.get("feeds_today", 0))

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        return {
            "bottle_count": self._summary.get("bottle_count_today", 0),
            "breast_count": self._summary.get("breast_count_today", 0),
            "breast_minutes": self._summary.get("breast_minutes_today", 0.0),
            "express_ml": self._summary.get("express_ml_today", 0.0),
        }


class DiapersTodaySensor(BabyFeedTimerBaseSensor):
    """Total number of diaper changes logged today."""

    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "diapers_today", "Diapers Today", "mdi:human-baby-changing-table")

    @property
    def native_value(self) -> int:
        return int(self._summary.get("diapers_today", 0))

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        return {
            "wet": self._summary.get("diaper_wet_today", 0),
            "dirty": self._summary.get("diaper_dirty_today", 0),
            "wet_and_dirty": self._summary.get("diaper_mixed_today", 0),
        }


class SleepTodaySensor(BabyFeedTimerBaseSensor):
    """Total sleep duration logged today (in minutes)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "sleep_today", "Sleep Today", "mdi:power-sleep")

    @property
    def native_value(self) -> float:
        return float(self._summary.get("sleep_minutes_today", 0.0))


class ActiveTimerSensor(BabyFeedTimerBaseSensor):
    """Current Home Assistant-tracked timer state (`idle`, `feed_left`, `feed_right`, `sleep`)."""

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator, "active_timer", "Active Timer", "mdi:timer-outline")

    @property
    def native_value(self) -> str:
        timer = self._coordinator.active_timer
        if not timer:
            return "idle"
        return str(timer.get("type", "idle"))

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        timer = self._coordinator.active_timer
        if not timer:
            return {}
        start_dt = self._coordinator.get_active_timer_start()
        elapsed_min = None
        if start_dt:
            elapsed_min = round((dt_util.utcnow() - start_dt).total_seconds() / 60.0, 1)
        return {
            "start_time": timer.get("start_time"),
            "elapsed_minutes": elapsed_min,
            "notes": timer.get("notes", ""),
        }


class LastLogSyncIdSensor(BabyFeedTimerBaseSensor):
    """Sync ID of the most recent log (useful for one-click Undo automations)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator, "last_log_sync_id", "Last Log Sync ID", "mdi:identifier"
        )

    @property
    def native_value(self) -> Optional[str]:
        if self._coordinator.last_created_sync_id:
            return self._coordinator.last_created_sync_id
        last_log = self._summary.get("last_log")
        return last_log.get("sync_id") if last_log else None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        last_log = self._summary.get("last_log") or {}
        return {
            "last_synced_log_type": last_log.get("log_type"),
            "last_ha_created_sync_id": self._coordinator.last_created_sync_id,
            "child_sync_id": self._coordinator.child_sync_id,
        }
