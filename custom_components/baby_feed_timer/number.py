"""Number platform for configuring Bottle Feed Amount (mL) in Home Assistant."""

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BabyFeedTimerCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Baby Feed Timer number entities from a config entry."""
    coordinator: BabyFeedTimerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([BottleFeedAmountNumber(coordinator)])


class BottleFeedAmountNumber(CoordinatorEntity, NumberEntity):
    """Configurable bottle volume (mL) used when pressing Log Bottle Feed."""

    _attr_has_entity_name = True
    _attr_name = "Bottle Feed Amount"
    _attr_icon = "mdi:cup-water"
    _attr_device_class = NumberDeviceClass.VOLUME
    _attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
    _attr_native_min_value = 5.0
    _attr_native_max_value = 500.0
    _attr_native_step = 5.0
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._attr_unique_id = "{}_bottle_feed_amount".format(
            coordinator.child_sync_id
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.child_sync_id)},
            name=coordinator.child_name,
            manufacturer="Fehners Software",
            model="Baby Feed Timer",
        )

    @property
    def native_value(self) -> float:
        return float(self._coordinator.bottle_amount_ml)

    async def async_set_native_value(self, value: float) -> None:
        await self._coordinator.async_set_bottle_amount_ml(value)
