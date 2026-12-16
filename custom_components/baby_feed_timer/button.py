"""Button platform for logging diapers, bottle feeds, and undo in Home Assistant."""

from typing import List

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import BabyFeedTimerError
from .const import DOMAIN
from .coordinator import BabyFeedTimerCoordinator
from .models import build_bottle_log, build_delete_log, build_diaper_log


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Baby Feed Timer button entities from a config entry."""
    coordinator: BabyFeedTimerCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: List[ButtonEntity] = [
        LogDiaperButton(coordinator, "wet", "Log Wet Diaper", "mdi:water"),
        LogDiaperButton(coordinator, "dirty", "Log Dirty Diaper", "mdi:emoticon-poop"),
        LogDiaperButton(
            coordinator,
            "wet_and_dirty",
            "Log Wet and Dirty Diaper",
            "mdi:diaper-outline",
        ),
        LogBottleFeedButton(coordinator),
        UndoLastLogButton(coordinator),
    ]
    async_add_entities(entities)


class BabyFeedTimerBaseButton(CoordinatorEntity, ButtonEntity):
    """Base button entity grouped under the child's HA Device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BabyFeedTimerCoordinator,
        key: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._attr_unique_id = "{}_{}".format(coordinator.child_sync_id, key)
        self._attr_name = name
        self._attr_icon = icon
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.child_sync_id)},
            name=coordinator.child_name,
            manufacturer="Fehners Software",
            model="Baby Feed Timer",
        )


class LogDiaperButton(BabyFeedTimerBaseButton):
    """Button entity that logs a wet, dirty, or mixed diaper change."""

    def __init__(
        self,
        coordinator: BabyFeedTimerCoordinator,
        condition: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator, "log_diaper_{}".format(condition), name, icon)
        self._condition = condition

    async def async_press(self) -> None:
        """Log the diaper change and refresh sensors."""
        try:
            record = build_diaper_log(
                child_sync_id=self._coordinator.child_sync_id,
                condition=self._condition,
            )
            await self._coordinator.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err


class LogBottleFeedButton(BabyFeedTimerBaseButton):
    """Button entity that logs a bottle feed using the configured mL amount and milk type."""

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator,
            "log_bottle_feed",
            "Log Bottle Feed",
            "mdi:baby-bottle",
        )

    async def async_press(self) -> None:
        """Log a bottle feed with the current Bottle Feed Amount and Bottle Milk Type."""
        try:
            record = build_bottle_log(
                child_sync_id=self._coordinator.child_sync_id,
                amount_ml=self._coordinator.bottle_amount_ml,
                milk_type=self._coordinator.bottle_milk_type,
            )
            await self._coordinator.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err


class UndoLastLogButton(BabyFeedTimerBaseButton):
    """Button entity that deletes the most recent Home Assistant-created log."""

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(
            coordinator,
            "undo_last_log",
            "Undo Last Log",
            "mdi:undo-variant",
        )

    async def async_press(self) -> None:
        """Delete the last log created through Home Assistant."""
        target_sync_id = self._coordinator.last_created_sync_id
        if not target_sync_id:
            raise HomeAssistantError("No recent Home Assistant log found to undo")
        try:
            record = build_delete_log(
                child_sync_id=self._coordinator.child_sync_id,
                target_sync_id=target_sync_id,
            )
            await self._coordinator.async_push_and_refresh(record, is_delete=True)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err
