"""Select platform for configuring Bottle Milk Type in Home Assistant."""

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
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
    """Set up Baby Feed Timer select entities from a config entry."""
    coordinator: BabyFeedTimerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([BottleMilkTypeSelect(coordinator)])


class BottleMilkTypeSelect(CoordinatorEntity, SelectEntity):
    """Configurable milk type used when pressing Log Bottle Feed."""

    _attr_has_entity_name = True
    _attr_name = "Bottle Milk Type"
    _attr_icon = "mdi:baby-bottle-outline"
    _attr_options = ["formula", "breast_milk"]

    def __init__(self, coordinator: BabyFeedTimerCoordinator) -> None:
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._attr_unique_id = "{}_bottle_milk_type".format(coordinator.child_sync_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.child_sync_id)},
            name=coordinator.child_name,
            manufacturer="Fehners Software",
            model="Baby Feed Timer",
        )

    @property
    def current_option(self) -> str:
        return self._coordinator.bottle_milk_type

    async def async_select_option(self, option: str) -> None:
        await self._coordinator.async_set_bottle_milk_type(option)
