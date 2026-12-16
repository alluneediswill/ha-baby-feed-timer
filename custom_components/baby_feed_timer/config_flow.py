"""Config flow for Baby Feed Timer integration."""

import logging
from typing import Any, Dict, List, Optional, Tuple

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import BabyFeedTimerApiClient, BabyFeedTimerAuthError, BabyFeedTimerError
from .const import (
    CONF_ACCOUNT_ID,
    CONF_CHILD_NAME,
    CONF_CHILD_SYNC_ID,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    MAX_SCAN_INTERVAL_SECONDS,
    MIN_SCAN_INTERVAL_SECONDS,
)
from .models import extract_children_list

_LOGGER = logging.getLogger(__name__)


class BabyFeedTimerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a UI config flow for Baby Feed Timer."""

    VERSION = 1

    def __init__(self) -> None:
        self._username: str = ""
        self._password: str = ""
        self._account_id: str = ""
        self._children: List[Tuple[str, str]] = []

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow handler."""
        return BabyFeedTimerOptionsFlow()

    async def async_step_user(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Step 1: Collect Baby Feed Timer email & password and validate."""
        errors: Dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip().lower()
            password = user_input[CONF_PASSWORD].strip()

            session = async_create_clientsession(self.hass)
            client = BabyFeedTimerApiClient(session, username, password)
            try:
                info = await client.async_validate_credentials()
            except BabyFeedTimerAuthError:
                errors["base"] = "invalid_auth"
            except BabyFeedTimerError:
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception validating Baby Feed Timer login")
                errors["base"] = "unknown"
            else:
                children = extract_children_list(info["children"])
                if not children:
                    errors["base"] = "no_children"
                else:
                    self._username = username
                    self._password = password
                    self._account_id = info["account_id"]
                    self._children = children

                    if len(children) == 1:
                        child_sync_id, child_name = children[0]
                        return await self._async_create_child_entry(
                            child_sync_id, child_name
                        )
                    return await self.async_step_child()
            finally:
                if not session.closed:
                    await session.close()

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_child(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Step 2: Let user pick which child to track (when account has >1)."""
        child_options = {sync_id: name for sync_id, name in self._children}

        if user_input is not None:
            child_sync_id = user_input[CONF_CHILD_SYNC_ID]
            child_name = child_options.get(child_sync_id, "Baby")
            return await self._async_create_child_entry(child_sync_id, child_name)

        schema = vol.Schema(
            {
                vol.Required(CONF_CHILD_SYNC_ID): vol.In(child_options),
            }
        )
        return self.async_show_form(step_id="child", data_schema=schema)

    async def _async_create_child_entry(
        self, child_sync_id: str, child_name: str
    ) -> Dict[str, Any]:
        """Finalize and create the ConfigEntry for a specific child."""
        unique_id = "{}_{}".format(self._account_id, child_sync_id)
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title="Baby Feed Timer ({})".format(child_name),
            data={
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_ACCOUNT_ID: self._account_id,
                CONF_CHILD_SYNC_ID: child_sync_id,
                CONF_CHILD_NAME: child_name,
            },
            options={
                CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL_SECONDS,
            },
        )


class BabyFeedTimerOptionsFlow(config_entries.OptionsFlow):
    """Options flow for configuring polling interval."""

    async def async_step_init(
        self, user_input: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Manage the integration options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current_interval): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_SCAN_INTERVAL_SECONDS,
                        max=MAX_SCAN_INTERVAL_SECONDS,
                    ),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
