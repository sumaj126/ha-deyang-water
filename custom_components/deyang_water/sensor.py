"""Sensors for Deyang Water."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DEFAULT_NAME,
    DOMAIN,
    MANUFACTURER,
    device_key as device_key_for,
)
from .coordinator import DeyangWaterCoordinator

PARALLEL_UPDATES = 0


def _pick(data: Any, keys: tuple[str, ...], default: Any = None) -> Any:
    """Return the first non-empty value from a dict, including one nested level."""
    if not isinstance(data, dict):
        return default
    for key in keys:
        value = data.get(key)
        if value not in (None, "", [], {}):
            return value
    for value in data.values():
        if isinstance(value, dict):
            nested = _pick(value, keys, None)
            if nested not in (None, "", [], {}):
                return nested
    return default


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").replace("元", "").strip())
    except (TypeError, ValueError):
        return None


def _date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%Y年%m月%d日"):
        try:
            return datetime.strptime(text[:10] if len(text) > 10 else text, fmt).date().isoformat()
        except ValueError:
            continue
    return text[:32]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from a config entry."""
    coordinator: DeyangWaterCoordinator = hass.data[DOMAIN][entry.entry_id]
    seen: set[str] = set()

    @callback
    def _add_new() -> None:
        new: list[SensorEntity] = []
        for item in coordinator.data or []:
            account = item.get("account") or {}
            customer_code = str(account.get("CustomerCode") or "").strip()
            meter_code = str(item.get("meter_code") or "").strip()
            key = (customer_code, meter_code)
            if not customer_code or key in seen:
                continue
            seen.add(key)
            new.extend(
                _build_sensors(
                    coordinator,
                    customer_code,
                    meter_code,
                    account,
                    str(item.get("source") or "pc"),
                )
            )
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


def _build_sensors(
    coordinator: DeyangWaterCoordinator,
    customer_code: str,
    meter_code: str,
    account: dict[str, Any],
    source: str = "pc",
) -> list[SensorEntity]:
    # Device names stay free of personal data: only the meter number (or the
    # account number when the API does not expose a meter) is shown.
    device_key = device_key_for(customer_code, meter_code)
    device_name = f"{DEFAULT_NAME} {meter_code or customer_code}"
    device = DeviceInfo(
        identifiers={(DOMAIN, device_key)},
        name=device_name,
        manufacturer=MANUFACTURER,
        model="微信网厅" if source == "wechat" else "网上营业厅",
    )
    common = {
        "coordinator": coordinator,
        "customer_code": customer_code,
        "meter_code": meter_code,
        "device": device,
        "source": source,
    }
    return [
        BalanceSensor(**common),
        ArrearsSensor(**common),
        UsageSensor(**common),
        BillAmountSensor(**common),
        ReadDateSensor(**common),
        LastPaymentSensor(**common),
        StatusSensor(**common),
    ]


class DeyangWaterSensor(CoordinatorEntity[DeyangWaterCoordinator], SensorEntity):
    """Base sensor for one water account."""

    _attr_has_entity_name = True
    _key = "base"

    def __init__(
        self,
        coordinator: DeyangWaterCoordinator,
        customer_code: str,
        meter_code: str,
        device: DeviceInfo,
        source: str = "pc",
    ) -> None:
        super().__init__(coordinator)
        self._customer_code = customer_code
        self._meter_code = meter_code
        self._source = source
        self._attr_device_info = device
        suffix = f"_{meter_code}" if meter_code else ""
        self._attr_unique_id = f"{customer_code}{suffix}_{self._key}"

    @property
    def _item(self) -> dict[str, Any]:
        for item in self.coordinator.data or []:
            account = item.get("account") or {}
            if (
                str(account.get("CustomerCode") or "").strip() == self._customer_code
                and str(item.get("meter_code") or "").strip() == self._meter_code
            ):
                return item
        return {}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._item
        attrs: dict[str, Any] = {
            "customer_code": self._customer_code,
            "meter_code": self._meter_code,
            "source": self._source,
            "company_id": (item.get("account") or {}).get("CompanyId"),
        }

        # Latest bill row: month, meter readings, late fee, paid flag.
        infos = (item.get("home_bills") or {}).get("WaterInfos") or []
        if isinstance(infos, list) and infos and isinstance(infos[-1], dict):
            latest = infos[-1]
            for src, dst in (
                ("Month", "billing_month"),
                ("BeginScale", "meter_read_begin"),
                ("EndScale", "meter_read_end"),
                ("LateFee", "late_fee"),
                ("IsPay", "is_paid"),
            ):
                if latest.get(src) not in (None, ""):
                    attrs[dst] = latest.get(src)

        payments = item.get("payments")
        if isinstance(payments, list) and payments and isinstance(payments[0], dict):
            for src, dst in (("PayDate", "last_payment_date"), ("PayType", "last_payment_type")):
                if payments[0].get(src) not in (None, ""):
                    attrs[dst] = payments[0].get(src)

        return attrs


class BalanceSensor(DeyangWaterSensor):
    _key = "balance"
    _attr_translation_key = "balance"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cash"

    @property
    def native_value(self) -> float | None:
        return _number(
            _pick(
                self._item.get("detail"),
                (
                    "Balance",
                    "AccountBalance",
                    "PrestoreBalance",
                    "PreBalance",
                    "YuE",
                    "balance",
                    "account_balance",
                    "prestore_balance",
                    "remain_money",
                    "ye",
                ),
            )
        )

    @property
    def native_unit_of_measurement(self) -> str:
        return "CNY"


class ArrearsSensor(DeyangWaterSensor):
    _key = "arrears"
    _attr_translation_key = "arrears"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:alert-circle-outline"

    @property
    def native_value(self) -> float | None:
        item = self._item
        value = _pick(
            item.get("arrears"),
            (
                "FullAmount",
                "Arrearage",
                "Arrears",
                "OweAmount",
                "Amount",
                "arrear_money",
                "arrearage_money",
                "owe_money",
                "due_money",
                "total_money",
            ),
        )
        if value is None:
            value = _pick(
                item.get("detail"),
                (
                    "ArrearMoney",
                    "DueMoney",
                    "Arrearage",
                    "FullAmount",
                    "Arrears",
                    "OweAmount",
                    "arrear_money",
                    "due_money",
                    "owe_money",
                ),
            )
        return _number(value)

    @property
    def native_unit_of_measurement(self) -> str:
        return "CNY"


class UsageSensor(DeyangWaterSensor):
    _key = "usage"
    _attr_translation_key = "usage"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:water"

    @property
    def native_value(self) -> float | None:
        item = self._item
        bills = item.get("home_bills") or {}
        infos = bills.get("WaterInfos") or []
        if isinstance(infos, list) and infos:
            value = _pick(
                infos[-1],
                (
                    "Amount",
                    "ConsumedVolume",
                    "WaterAmount",
                    "Usage",
                    "Dosage",
                    "use_water",
                    "water_amount",
                    "use_amount",
                    "water_num",
                    "consume_water",
                    "dosage",
                ),
            )
            if value is not None:
                return _number(value)
        value = _pick(
            bills,
            (
                "ConsumedVolume",
                "WaterAmount",
                "Usage",
                "Dosage",
                "UsedWater",
                "CurrentWater",
                "use_water",
            ),
        )
        return _number(value)

    @property
    def native_unit_of_measurement(self) -> str:
        return "m³"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the last 12 monthly readings for chart cards.

        The API returns roughly five years of monthly rows but the sensors
        only surface the latest one. Chart cards such as ApexCharts can read
        ``history_12m`` and draw a bar chart immediately, without waiting for
        Home Assistant to accumulate its own statistics.
        """
        attrs = super().extra_state_attributes
        infos = (self._item.get("home_bills") or {}).get("WaterInfos") or []
        if not isinstance(infos, list):
            return attrs

        history: list[dict[str, Any]] = []
        for row in infos[-12:]:
            if not isinstance(row, dict):
                continue
            month = _pick(
                row,
                ("Month", "BillDate", "ReadDate", "Date", "抄表时间", "month"),
            )
            usage = _number(
                _pick(
                    row,
                    (
                        "Amount",
                        "ConsumedVolume",
                        "WaterAmount",
                        "Usage",
                        "Dosage",
                        "use_water",
                        "water_amount",
                        "use_amount",
                        "water_num",
                        "consume_water",
                        "dosage",
                    ),
                )
            )
            if month in (None, "") or usage is None:
                continue
            entry: dict[str, Any] = {"month": str(month), "usage": usage}
            money = _number(
                _pick(row, ("Money", "BillAmount", "bill_money", "pay_money"))
            )
            if money is not None:
                entry["money"] = money
            history.append(entry)

        if history:
            attrs["history_12m"] = history
        return attrs


class BillAmountSensor(DeyangWaterSensor):
    _key = "bill_amount"
    _attr_translation_key = "bill_amount"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:receipt-text"

    @property
    def native_value(self) -> float | None:
        item = self._item
        bills = item.get("home_bills") or {}
        infos = bills.get("WaterInfos") or []
        if isinstance(infos, list) and infos:
            value = _pick(
                infos[-1],
                (
                    "Money",
                    "BillAmount",
                    "DefaultAmount",
                    "PayablePrincipal",
                    "bill_money",
                    "pay_money",
                    "should_pay",
                ),
            )
            if value is not None:
                return _number(value)
        value = _pick(
            bills,
            (
                "Money",
                "BillAmount",
                "DefaultAmount",
                "PayablePrincipal",
                "TotalAmount",
                "bill_money",
                "pay_money",
            ),
        )
        return _number(value)

    @property
    def native_unit_of_measurement(self) -> str:
        return "CNY"


class ReadDateSensor(DeyangWaterSensor):
    _key = "read_date"
    _attr_translation_key = "read_date"
    _attr_icon = "mdi:calendar-clock"

    @property
    def native_value(self) -> str | None:
        item = self._item
        value = _pick(
            item.get("detail"),
            ("ReadCycle", "抄表时间", "read_date", "read_time", "bill_date"),
        )
        if value is not None:
            return _date(value)
        bills = item.get("home_bills") or {}
        value = _pick(
            bills,
            ("NextReadDate", "ReadDate", "BillDate", "Date", "read_date", "record_date"),
        )
        if value is None:
            infos = bills.get("WaterInfos") or []
            if isinstance(infos, list) and infos:
                value = _pick(
                    infos[-1],
                    (
                        "Month",
                        "NextReadDate",
                        "ReadDate",
                        "BillDate",
                        "Date",
                        "read_date",
                        "record_date",
                        "month",
                    ),
                )
        return _date(value)


class LastPaymentSensor(DeyangWaterSensor):
    _key = "last_payment"
    _attr_translation_key = "last_payment"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cash-check"

    @property
    def native_value(self) -> float | None:
        payments = self._item.get("payments")
        keys = (
            "Amount",
            "PayAmount",
            "Money",
            "Fee",
            "pay_money",
            "pay_amount",
            "money",
            "amount",
        )
        if isinstance(payments, list) and payments:
            return _number(_pick(payments[0], keys))
        if isinstance(payments, dict):
            rows = payments.get("PageData") or payments.get("Data") or []
            if isinstance(rows, list) and rows:
                return _number(_pick(rows[0], keys))
        return None

    @property
    def native_unit_of_measurement(self) -> str:
        return "CNY"


class StatusSensor(DeyangWaterSensor):
    _key = "status"
    _attr_translation_key = "status"
    _attr_icon = "mdi:information-outline"

    @property
    def native_value(self) -> str | None:
        value = _pick(
            self._item.get("detail"),
            (
                "StatusDisplay",
                "StatusName",
                "AccountStatus",
                "State",
                "CodeInfo",
                "status",
                "account_status",
                "state",
            ),
        )
        if isinstance(value, dict):
            value = _pick(value, ("StatusDisplay", "StatusName", "Status", "status"))
        return str(value) if value is not None else None
