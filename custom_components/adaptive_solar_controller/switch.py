from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import AUTHORS, DOMAIN, VERSION


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    c = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        ControllerEnableSwitch(c, entry),
        FlightRecorderSwitch(c, entry),
        BatteryCalibrationSwitch(c, entry),
        EmergencyReserveSwitch(c, entry),
        PassthroughAutoSwitch(c, entry),
        ManualOffPrioritySwitch(c, entry),
    ])


class _BaseSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    def __init__(self, coordinator, entry, key: str):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": "Adaptive Solar Controller",
            "manufacturer": AUTHORS, "model": f"ASC v{VERSION}",
        }


class ControllerEnableSwitch(_BaseSwitch):
    _attr_name = "Controller enabled"; _attr_icon = "mdi:power"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "enabled")
    @property
    def is_on(self): return self.coordinator.controller.enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_enabled(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_enabled(False); self.async_write_ha_state()


class FlightRecorderSwitch(_BaseSwitch):
    _attr_name = "14 day flight recorder"; _attr_icon = "mdi:airplane-clock"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "flight_recorder")
    @property
    def is_on(self): return self.coordinator.controller.state.flight_recorder_enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_flight_recorder(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_flight_recorder(False); self.async_write_ha_state()


class BatteryCalibrationSwitch(_BaseSwitch):
    _attr_name = "Battery calibration"; _attr_icon = "mdi:battery-sync-outline"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "battery_calibration")
    @property
    def is_on(self): return self.coordinator.controller.state.battery_calibration_enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_battery_calibration(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_battery_calibration(False); self.async_write_ha_state()


class EmergencyReserveSwitch(_BaseSwitch):
    """Notstrom-Vorsorge: ASC inverter stays off, the battery is kept full by PV."""
    _attr_name = "Emergency power reserve"; _attr_icon = "mdi:battery-heart-variant"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "emergency_reserve")
    @property
    def is_on(self): return self.coordinator.controller.state.emergency_reserve_enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_emergency_reserve(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_emergency_reserve(False); self.async_write_ha_state()


class PassthroughAutoSwitch(_BaseSwitch):
    """Tagesmodus PV-Durchleitung: Planer darf morgens entscheiden (Standard an)."""
    _attr_name = "PV passthrough automatic"; _attr_icon = "mdi:solar-power-variant"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "passthrough_auto")
    @property
    def is_on(self): return self.coordinator.controller.state.passthrough_auto_enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_passthrough_auto(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_passthrough_auto(False); self.async_write_ha_state()


class ManualOffPrioritySwitch(_BaseSwitch):
    """Hand-Vorrang: ein vor der Notabschaltung von Hand ausgeschalteter Haupt-WR bleibt nach FULL aus (Standard aus)."""
    _attr_name = "Manual off priority"; _attr_icon = "mdi:hand-back-right-outline"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "manual_off_priority")
    @property
    def is_on(self): return self.coordinator.controller.state.manual_off_priority_enabled
    async def async_turn_on(self, **kwargs): await self.coordinator.async_set_manual_off_priority(True); self.async_write_ha_state()
    async def async_turn_off(self, **kwargs): await self.coordinator.async_set_manual_off_priority(False); self.async_write_ha_state()
