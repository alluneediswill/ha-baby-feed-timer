"""The Baby Feed Timer Home Assistant integration."""

from datetime import datetime
import logging
from typing import Any, Dict, Optional

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util import dt as dt_util

from .api import BabyFeedTimerApiClient, BabyFeedTimerError
from .const import (
    CONF_ACCOUNT_ID,
    CONF_CHILD_NAME,
    CONF_CHILD_SYNC_ID,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    SERVICE_CANCEL_TIMER,
    SERVICE_DELETE_LOG,
    SERVICE_LOG_BOTTLE,
    SERVICE_LOG_BREAST_FEED,
    SERVICE_LOG_DIAPER,
    SERVICE_LOG_EXPRESS,
    SERVICE_LOG_GROWTH,
    SERVICE_LOG_SLEEP,
    SERVICE_LOG_SOLID,
    SERVICE_REFRESH,
    SERVICE_START_TIMER,
    SERVICE_STOP_TIMER,
    SERVICE_UPDATE_LAST_BOTTLE_AMOUNT,
)
from .coordinator import BabyFeedTimerCoordinator
from .models import (
    build_bottle_log,
    build_breast_feed_log,
    build_delete_log,
    build_diaper_log,
    build_express_log,
    build_growth_log,
    build_sleep_log,
    build_solid_log,
    build_update_bottle_records,
    find_last_bottle_feed,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SELECT]
SERVICES_REGISTERED_KEY = "_services_registered"


def _parse_optional_dt(value: Any) -> Optional[datetime]:
    """Parse an optional datetime/string service parameter into UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return dt_util.as_utc(value)
    parsed = dt_util.parse_datetime(str(value))
    if parsed is None:
        raise HomeAssistantError("Could not parse timestamp: {}".format(value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return dt_util.as_utc(parsed)


def _resolve_coordinator(
    hass: HomeAssistant, child_sync_id: Optional[str] = None
) -> BabyFeedTimerCoordinator:
    """Resolve target coordinator by optional child_sync_id (or default when only one)."""
    domain_data = hass.data.get(DOMAIN, {})
    coordinators = [
        v for k, v in domain_data.items() if isinstance(v, BabyFeedTimerCoordinator)
    ]
    if not coordinators:
        raise HomeAssistantError("No Baby Feed Timer integration is configured")

    if child_sync_id:
        for coord in coordinators:
            if coord.child_sync_id == child_sync_id:
                return coord
        raise HomeAssistantError(
            "No configured Baby Feed Timer child matches child_sync_id '{}'".format(
                child_sync_id
            )
        )

    if len(coordinators) == 1:
        return coordinators[0]

    raise HomeAssistantError(
        "Multiple children are configured; specify 'child_sync_id' in the service call"
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Baby Feed Timer from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    session = async_create_clientsession(hass)
    client = BabyFeedTimerApiClient(
        session=session,
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        account_id=entry.data.get(CONF_ACCOUNT_ID),
    )

    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS)
    coordinator = BabyFeedTimerCoordinator(
        hass=hass,
        client=client,
        child_sync_id=entry.data[CONF_CHILD_SYNC_ID],
        child_name=entry.data.get(CONF_CHILD_NAME, "Baby"),
        scan_interval_seconds=scan_interval,
    )
    await coordinator.async_load_state()
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if not hass.data[DOMAIN].get(SERVICES_REGISTERED_KEY):
        _async_register_services(hass)
        hass.data[DOMAIN][SERVICES_REGISTERED_KEY] = True

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Baby Feed Timer config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: Optional[BabyFeedTimerCoordinator] = hass.data[DOMAIN].pop(
            entry.entry_id, None
        )
        # Close dedicated aiohttp session created for this entry
        if coordinator is not None:
            session = getattr(coordinator.client, "_session", None)
            if session is not None and not session.closed:
                await session.close()

        remaining = [
            v
            for v in hass.data.get(DOMAIN, {}).values()
            if isinstance(v, BabyFeedTimerCoordinator)
        ]
        if not remaining and hass.data[DOMAIN].get(SERVICES_REGISTERED_KEY):
            for svc in (
                SERVICE_LOG_DIAPER,
                SERVICE_LOG_BOTTLE,
                SERVICE_UPDATE_LAST_BOTTLE_AMOUNT,
                SERVICE_LOG_BREAST_FEED,
                SERVICE_LOG_EXPRESS,
                SERVICE_LOG_SLEEP,
                SERVICE_LOG_SOLID,
                SERVICE_LOG_GROWTH,
                SERVICE_START_TIMER,
                SERVICE_STOP_TIMER,
                SERVICE_CANCEL_TIMER,
                SERVICE_DELETE_LOG,
                SERVICE_REFRESH,
            ):
                hass.services.async_remove(DOMAIN, svc)
            hass.data[DOMAIN][SERVICES_REGISTERED_KEY] = False

    return unload_ok


def _async_register_services(hass: HomeAssistant) -> None:
    """Register Baby Feed Timer Home Assistant actions."""

    async def handle_log_diaper(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            record = build_diaper_log(
                child_sync_id=coord.child_sync_id,
                condition=call.data["condition"],
                start_time=_parse_optional_dt(call.data.get("start_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_bottle(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            record = build_bottle_log(
                child_sync_id=coord.child_sync_id,
                amount_ml=call.data.get("amount_ml"),
                amount_oz=call.data.get("amount_oz"),
                milk_type=call.data.get("milk_type", "formula"),
                start_time=_parse_optional_dt(call.data.get("start_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_update_last_bottle_amount(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            # Always fetch fresh logs first so we never edit a stale feed entry
            logs = await coord.client.async_get_child_logs(
                coord.child_sync_id, force_refresh=True
            )
            existing = find_last_bottle_feed(
                logs, target_sync_id=call.data.get("sync_id")
            )
            delete_rec, create_rec = build_update_bottle_records(
                child_sync_id=coord.child_sync_id,
                existing_log=existing,
                amount_ml=call.data.get("amount_ml"),
                amount_oz=call.data.get("amount_oz"),
                add_ml=call.data.get("add_ml"),
                milk_type=call.data.get("milk_type"),
                notes=call.data.get("notes"),
            )
            res = await coord.async_push_batch_and_refresh(
                [delete_rec, create_rec],
                new_created_sync_id=create_rec["syncId"],
            )
            res["old_sync_id"] = delete_rec["syncId"]
            res["old_amount_ml"] = round(float(existing.get("amount") or 0.0), 1)
            res["new_amount_ml"] = create_rec["amount"]
            return res
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_breast_feed(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            dur_sec = int(call.data.get("duration_minutes", 0) * 60) + int(
                call.data.get("duration_seconds", 0)
            )
            dur_right_sec = int(call.data.get("duration_right_minutes", 0) * 60) + int(
                call.data.get("duration_right_seconds", 0)
            )
            record = build_breast_feed_log(
                child_sync_id=coord.child_sync_id,
                side=call.data.get("side", "left"),
                duration_seconds=dur_sec,
                duration_right_seconds=dur_right_sec,
                last_breast=call.data.get("last_breast"),
                start_time=_parse_optional_dt(call.data.get("start_time")),
                end_time=_parse_optional_dt(call.data.get("end_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_express(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            dur_sec = int(call.data.get("duration_minutes", 0) * 60) + int(
                call.data.get("duration_seconds", 0)
            )
            record = build_express_log(
                child_sync_id=coord.child_sync_id,
                amount_ml=call.data.get("amount_ml"),
                amount_oz=call.data.get("amount_oz"),
                side=call.data.get("side", "both"),
                duration_seconds=dur_sec,
                start_time=_parse_optional_dt(call.data.get("start_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_sleep(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            dur_min = call.data.get("duration_minutes")
            dur_sec_param = call.data.get("duration_seconds")
            dur_sec = None
            if dur_min is not None or dur_sec_param is not None:
                dur_sec = int((dur_min or 0) * 60) + int(dur_sec_param or 0)
            record = build_sleep_log(
                child_sync_id=coord.child_sync_id,
                duration_seconds=dur_sec,
                start_time=_parse_optional_dt(call.data.get("start_time")),
                end_time=_parse_optional_dt(call.data.get("end_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_solid(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            record = build_solid_log(
                child_sync_id=coord.child_sync_id,
                title=call.data["title"],
                reaction=call.data.get("reaction", "liked"),
                start_time=_parse_optional_dt(call.data.get("start_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_log_growth(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        try:
            record = build_growth_log(
                child_sync_id=coord.child_sync_id,
                weight_kg=float(call.data.get("weight_kg", 0.0)),
                height_cm=float(call.data.get("height_cm", 0.0)),
                start_time=_parse_optional_dt(call.data.get("start_time")),
                notes=call.data.get("notes"),
            )
            return await coord.async_push_and_refresh(record)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_start_timer(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        timer_type = call.data["timer_type"]
        return await coord.async_start_timer(timer_type, call.data.get("notes"))

    async def handle_stop_timer(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        timer = coord.active_timer
        start_dt = coord.get_active_timer_start()
        if not timer or not start_dt:
            raise HomeAssistantError("No active Baby Feed Timer is currently running")

        end_dt = dt_util.utcnow()
        duration_sec = max(1, int((end_dt - start_dt).total_seconds()))
        notes = call.data.get("notes") or timer.get("notes") or None
        timer_type = timer.get("type")

        try:
            if timer_type == "feed_left":
                record = build_breast_feed_log(
                    child_sync_id=coord.child_sync_id,
                    side="left",
                    duration_seconds=duration_sec,
                    start_time=start_dt,
                    end_time=end_dt,
                    notes=notes,
                )
            elif timer_type == "feed_right":
                record = build_breast_feed_log(
                    child_sync_id=coord.child_sync_id,
                    side="right",
                    duration_seconds=duration_sec,
                    start_time=start_dt,
                    end_time=end_dt,
                    notes=notes,
                )
            elif timer_type == "sleep":
                record = build_sleep_log(
                    child_sync_id=coord.child_sync_id,
                    duration_seconds=duration_sec,
                    start_time=start_dt,
                    end_time=end_dt,
                    notes=notes,
                )
            else:
                raise HomeAssistantError("Unknown active timer type: {}".format(timer_type))

            result = await coord.async_push_and_refresh(record)
            await coord.async_cancel_timer()
            result["duration_seconds"] = duration_sec
            return result
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_cancel_timer(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        prev = await coord.async_cancel_timer()
        return {"cancelled": prev is not None}

    async def handle_delete_log(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        target_sync_id = call.data.get("sync_id") or coord.last_created_sync_id
        if not target_sync_id:
            raise HomeAssistantError(
                "No sync_id provided and no recent HA-created log found to undo"
            )
        try:
            record = build_delete_log(
                child_sync_id=coord.child_sync_id,
                target_sync_id=str(target_sync_id),
            )
            return await coord.async_push_and_refresh(record, is_delete=True)
        except (ValueError, BabyFeedTimerError) as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_refresh(call: ServiceCall) -> Dict[str, Any]:
        coord = _resolve_coordinator(hass, call.data.get("child_sync_id"))
        await coord.async_request_refresh()
        return {"refreshed": True}

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_DIAPER,
        handle_log_diaper,
        schema=vol.Schema(
            {
                vol.Required("condition", default="wet"): vol.In(
                    ["wet", "dirty", "wet_and_dirty", "mixed"]
                ),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_BOTTLE,
        handle_log_bottle,
        schema=vol.Schema(
            {
                vol.Optional("amount_ml"): vol.Coerce(float),
                vol.Optional("amount_oz"): vol.Coerce(float),
                vol.Optional("milk_type", default="formula"): vol.In(
                    ["formula", "breast_milk", "breastmilk"]
                ),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_LAST_BOTTLE_AMOUNT,
        handle_update_last_bottle_amount,
        schema=vol.Schema(
            {
                vol.Optional("amount_ml"): vol.Coerce(float),
                vol.Optional("amount_oz"): vol.Coerce(float),
                vol.Optional("add_ml"): vol.Coerce(float),
                vol.Optional("milk_type"): vol.In(
                    ["formula", "breast_milk", "breastmilk"]
                ),
                vol.Optional("notes"): cv.string,
                vol.Optional("sync_id"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_BREAST_FEED,
        handle_log_breast_feed,
        schema=vol.Schema(
            {
                vol.Optional("side", default="left"): vol.In(["left", "right", "both"]),
                vol.Optional("duration_minutes", default=0): vol.Coerce(float),
                vol.Optional("duration_seconds", default=0): vol.Coerce(int),
                vol.Optional("duration_right_minutes", default=0): vol.Coerce(float),
                vol.Optional("duration_right_seconds", default=0): vol.Coerce(int),
                vol.Optional("last_breast"): vol.In(["left", "right"]),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("end_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_EXPRESS,
        handle_log_express,
        schema=vol.Schema(
            {
                vol.Optional("amount_ml"): vol.Coerce(float),
                vol.Optional("amount_oz"): vol.Coerce(float),
                vol.Optional("side", default="both"): vol.In(["left", "right", "both"]),
                vol.Optional("duration_minutes", default=0): vol.Coerce(float),
                vol.Optional("duration_seconds", default=0): vol.Coerce(int),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_SLEEP,
        handle_log_sleep,
        schema=vol.Schema(
            {
                vol.Optional("duration_minutes"): vol.Coerce(float),
                vol.Optional("duration_seconds"): vol.Coerce(int),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("end_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_SOLID,
        handle_log_solid,
        schema=vol.Schema(
            {
                vol.Required("title"): cv.string,
                vol.Optional("reaction", default="liked"): vol.In(
                    ["liked", "neutral", "disliked"]
                ),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_GROWTH,
        handle_log_growth,
        schema=vol.Schema(
            {
                vol.Optional("weight_kg", default=0.0): vol.Coerce(float),
                vol.Optional("height_cm", default=0.0): vol.Coerce(float),
                vol.Optional("notes"): cv.string,
                vol.Optional("start_time"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_START_TIMER,
        handle_start_timer,
        schema=vol.Schema(
            {
                vol.Required("timer_type"): vol.In(["feed_left", "feed_right", "sleep"]),
                vol.Optional("notes"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_STOP_TIMER,
        handle_stop_timer,
        schema=vol.Schema(
            {
                vol.Optional("notes"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_TIMER,
        handle_cancel_timer,
        schema=vol.Schema({vol.Optional("child_sync_id"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_LOG,
        handle_delete_log,
        schema=vol.Schema(
            {
                vol.Optional("sync_id"): cv.string,
                vol.Optional("child_sync_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH,
        handle_refresh,
        schema=vol.Schema({vol.Optional("child_sync_id"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
