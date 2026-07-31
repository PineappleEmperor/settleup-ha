"""Services for the Settle Up integration."""
from __future__ import annotations

import logging
import time
from typing import Any, cast

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    template as template_helper,
)

from .const import DOMAIN
from .coordinator import SettleUpCoordinator

_LOGGER = logging.getLogger(__name__)

SERVICE_ADD_TRANSACTION = "add_transaction"
SERVICE_SETTLE_DEBT     = "settle_debt"

ADD_TRANSACTION_SCHEMA = vol.Schema(
    {
        vol.Required("group"):                           cv.string,
        vol.Required("purpose"):                         cv.string,
        vol.Required("amount"):                          vol.Any(vol.Coerce(float), cv.template),
        vol.Optional("currency_code"):                   vol.All(cv.string, vol.Length(min=3, max=3)),
        vol.Required("paid_by"):                         cv.entity_id,
        vol.Required("for_members"):                     vol.All(cv.ensure_list, [cv.entity_id]),
        vol.Optional("weights"):                         vol.Any(
                                                             vol.All(cv.ensure_list, [vol.Coerce(float)]),
                                                             cv.template,
                                                         ),
        vol.Optional("member_amounts"):                  vol.Any(
                                                             vol.All(cv.ensure_list, [vol.Coerce(float)]),
                                                             cv.template,
                                                         ),
        vol.Optional("category", default="general"):     cv.template,
    }
)

SETTLE_DEBT_SCHEMA = vol.Schema(
    {
        vol.Required("group"):                           cv.string,
        vol.Required("from_member"):                     cv.entity_id,
        vol.Required("to_member"):                       cv.entity_id,
        vol.Required("amount"):                          vol.Coerce(float),
        vol.Optional("currency_code"):                   vol.All(cv.string, vol.Length(min=3, max=3)),
    }
)

# ---------------------------------------------------------------------------

def _get_coordinator(hass: HomeAssistant) -> SettleUpCoordinator:
    """Return the coordinator of the loaded config entry."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        # runtime_data only exists once setup succeeded; an entry still retrying
        # would raise AttributeError instead of a translated, actionable error.
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise HomeAssistantError(
        translation_domain=DOMAIN, translation_key="no_integration_loaded"
    )


def _group_id_from_device(hass: HomeAssistant, device_id: str) -> str:
    """Resolve an HA device ID → Firebase group_id via device identifiers."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="device_not_found",
            translation_placeholders={"device": device_id},
        )
    for domain, identifier in device.identifiers:
        if domain == DOMAIN:
            return identifier
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="not_a_group_device",
        translation_placeholders={"device": device_id},
    )


def _member_id_from_entity(hass: HomeAssistant, entity_id: str, group_id: str) -> str:
    """Resolve a member sensor entity_id → Firebase member_id."""
    registry = er.async_get(hass)
    entry    = registry.async_get(entity_id)
    if not entry or not entry.unique_id:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="unknown_entity",
            translation_placeholders={"entity": entity_id},
        )
    uid    = entry.unique_id
    prefix = f"{DOMAIN}_{group_id}_"
    suffix = "_balance"
    if uid.startswith(prefix) and uid.endswith(suffix):
        return uid[len(prefix):-len(suffix)]
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="not_a_member_sensor",
        translation_placeholders={"entity": entity_id, "group": group_id},
    )


def _group_currency(coordinator: SettleUpCoordinator, group_id: str) -> str:
    """Return the group's configured currency, falling back to GBP."""
    if coordinator.data:
        for group in coordinator.data:
            if group.group_id == group_id:
                return group.converted_to_currency
    return "GBP"


def _resolve(hass: HomeAssistant, value: Any) -> Any:
    """Render value if it is a Jinja2 Template, otherwise return as-is."""
    if isinstance(value, template_helper.Template):
        value.hass = hass
        return value.async_render(parse_result=True)
    return value


def _resolve_float_list(hass: HomeAssistant, value: Any) -> list[float]:
    """Resolve a value that is either a list of floats or a template rendering one."""
    rendered = _resolve(hass, value)
    if isinstance(rendered, list):
        items = cast("list[Any]", rendered)
        return [float(v) for v in items]
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="expected_number_list",
        translation_placeholders={"value": repr(rendered)},
    )

# ---------------------------------------------------------------------------

def async_setup_services(hass: HomeAssistant) -> None:
    """Register Settle Up services."""

    async def handle_add_transaction(call: ServiceCall) -> None:
        """Add an expense transaction to a Settle Up group."""
        coordinator    = _get_coordinator(hass)
        group_id       = _group_id_from_device(hass, call.data["group"])
        paid_by_id     = _member_id_from_entity(hass, call.data["paid_by"], group_id)
        for_ids        = [
            _member_id_from_entity(hass, eid, group_id)
            for eid in call.data["for_members"]
        ]
        amount         = float(_resolve(hass, call.data["amount"]))
        weights        = _resolve_float_list(hass, call.data["weights"]) if "weights" in call.data else None
        member_amounts = _resolve_float_list(hass, call.data["member_amounts"]) if "member_amounts" in call.data else None
        currency       = call.data.get("currency_code") or _group_currency(coordinator, group_id)
        category       = str(_resolve(hass, call.data["category"]))

        if weights and member_amounts:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="weights_and_amounts"
            )

        if weights:
            if len(weights) != len(for_ids):
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="length_mismatch",
                    translation_placeholders={
                        "field": "weights",
                        "count": str(len(weights)),
                        "expected": str(len(for_ids)),
                    },
                )
            items: list[dict[str, Any]] = [
                {
                    "amount"  : str(amount),
                    "forWhom" : [
                        {"memberId": mid, "weight": str(w)}
                        for mid, w in zip(for_ids, weights, strict=True)
                    ],
                }
            ]

        elif member_amounts:
            if len(member_amounts) != len(for_ids):
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="length_mismatch",
                    translation_placeholders={
                        "field": "member_amounts",
                        "count": str(len(member_amounts)),
                        "expected": str(len(for_ids)),
                    },
                )
            items = [
                {"amount": str(a), "forWhom": [{"memberId": mid, "weight": "1"}]}
                for mid, a in zip(for_ids, member_amounts, strict=True)
            ]

        else:
            n      = len(for_ids)
            weight = str(round(1 / n, 6)) if n > 1 else "1"
            items  = [
                {
                    "amount"  : str(amount),
                    "forWhom" : [{"memberId": mid, "weight": weight} for mid in for_ids],
                }
            ]

        transaction: dict[str, Any] = {
            "type"              : "expense",
            "purpose"           : call.data["purpose"],
            "category"          : category,
            "currencyCode"      : currency,
            "dateTime"          : int(time.time() * 1000),
            "fixedExchangeRate" : False,
            "whoPaid"           : [{"memberId": paid_by_id, "weight": str(amount)}],
            "items"             : items,
        }
        try:
            key = await coordinator.api.add_transaction(group_id, transaction)
            _LOGGER.debug("Added transaction %s to group %s", key, group_id)
        except RuntimeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="api_error",
                translation_placeholders={"error": str(err)},
            ) from err

    async def handle_settle_debt(call: ServiceCall) -> None:
        """Record a debt settlement between two members of a Settle Up group."""
        coordinator = _get_coordinator(hass)
        group_id    = _group_id_from_device(hass, call.data["group"])
        from_member = _member_id_from_entity(hass, call.data["from_member"], group_id)
        to_member   = _member_id_from_entity(hass, call.data["to_member"], group_id)
        amount      = call.data["amount"]
        currency    = call.data.get("currency_code") or _group_currency(coordinator, group_id)

        transaction: dict[str, Any] = {
            "type"              : "transfer",
            "purpose"           : "Settlement",
            "category"          : "general",
            "currencyCode"      : currency,
            "dateTime"          : int(time.time() * 1000),
            "fixedExchangeRate" : False,
            "whoPaid"           : [{"memberId": from_member, "weight": str(amount)}],
            "items"             : [
                {
                    "amount"  : str(amount),
                    "forWhom" : [{"memberId": to_member, "weight": "1"}],
                }
            ],
        }
        try:
            key = await coordinator.api.add_transaction(group_id, transaction)
            _LOGGER.debug("Recorded settlement %s in group %s", key, group_id)
        except RuntimeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="api_error",
                translation_placeholders={"error": str(err)},
            ) from err

    hass.services.async_register(
        DOMAIN, SERVICE_ADD_TRANSACTION, handle_add_transaction, schema=ADD_TRANSACTION_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SETTLE_DEBT, handle_settle_debt, schema=SETTLE_DEBT_SCHEMA
    )
