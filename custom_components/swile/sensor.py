"""Total and daily balance sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CURRENCY_EURO
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Wallet
from .const import DOMAIN
from .coordinator import SwileConfigEntry, SwileCoordinator

PARALLEL_UPDATES = 0  # the coordinator does the polling


@dataclass(frozen=True, kw_only=True)
class SwileSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Wallet], float]


SENSORS = (
    SwileSensorDescription(
        key="total",
        translation_key="total",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_fn=lambda wallet: wallet.balance,
    ),
    # Resets every day, so it has no state class.
    SwileSensorDescription(
        key="today",
        translation_key="today",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_fn=lambda wallet: wallet.daily_available,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SwileConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of one Swile account."""
    coordinator = entry.runtime_data
    async_add_entities(
        SwileSensor(coordinator, entry, description) for description in SENSORS
    )


class SwileSensor(CoordinatorEntity[SwileCoordinator], SensorEntity):
    """A value of the meal voucher wallet."""

    _attr_has_entity_name = True
    entity_description: SwileSensorDescription

    def __init__(
        self,
        coordinator: SwileCoordinator,
        entry: SwileConfigEntry,
        description: SwileSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        user_id = entry.unique_id
        assert user_id is not None  # always set by the config flow
        self._attr_unique_id = f"{user_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, user_id)},
            name=f"Swile {entry.title}",
            manufacturer="Swile",
        )

    @property
    def native_value(self) -> float:
        return self.entity_description.value_fn(self.coordinator.data)
