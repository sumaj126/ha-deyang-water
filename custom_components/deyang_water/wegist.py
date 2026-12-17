"""Client for the WeChat service hall (wegist SaaS) used by Deyang Water.

The WeChat hall is a multi-tenant water SaaS (apiservicehall.wegist.cn). Its
login cannot be automated (the SMS gateway refuses to send codes), so this
client authenticates with a token captured from the WeChat webview and pasted
by the user. The token is sent in the ``token`` request header and is also the
AES key material for the encrypted response body.

Response decryption (verified against the live frontend ``script/env/env.js``):

* ``encode_data`` is base64 encoded **twice**;
* AES-128-CBC, key = first 16 ASCII characters of the token;
* IV = ``bbbbbbbbbbbbbbbb``; PKCS#7 padding.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from typing import Any

import aiohttp
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    WEGIST_AES_IV,
    WEGIST_CAID,
    WEGIST_ENDPOINT_ACCOUNTS,
    WEGIST_ENDPOINT_ARREARS,
    WEGIST_ENDPOINT_PAYMENTS,
    WEGIST_ENDPOINT_WATER,
    WEGIST_HEADERS,
    WEGIST_API_BASE,
)

_LOGGER = logging.getLogger(__name__)


class WegistError(Exception):
    """Base exception for the WeChat hall client."""


class WegistAuthError(WegistError):
    """Token missing, expired or rejected."""


class WegistApiError(WegistError):
    """The API returned a business error or an undecryptable body."""


def decrypt_payload(encode_data: str, token: str) -> Any:
    """Decrypt the ``encode_data`` field of a response into parsed JSON."""
    key = token[:16].encode("utf-8")
    if len(key) != 16:
        raise WegistApiError("token 长度不足 16 位，无法作为 AES 密钥")

    try:
        # The frontend runs window.atob() twice before decrypting.
        inner = base64.b64decode(encode_data, validate=False)
        ciphertext = base64.b64decode(inner, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise WegistApiError(f"base64 解码失败: {exc}") from exc

    if not ciphertext or len(ciphertext) % 16:
        raise WegistApiError("密文长度不是 16 的倍数")

    decryptor = Cipher(algorithms.AES(key), modes.CBC(WEGIST_AES_IV)).decryptor()
    try:
        plain = decryptor.update(ciphertext) + decryptor.finalize()
    except InvalidTag as exc:  # pragma: no cover - CBC has no tag
        raise WegistApiError(f"AES 解密失败: {exc}") from exc

    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        # Wrong key/token: padding will not validate.
        raise WegistApiError("解密结果填充无效，token 可能已失效")
    plain = plain[:-pad]

    try:
        return json.loads(plain.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WegistApiError(f"解密结果不是 JSON: {exc}") from exc


def _first(data: Any, keys: tuple[str, ...], default: Any = None) -> Any:
    """First non-empty value among ``keys`` (one nested level deep)."""
    if not isinstance(data, dict):
        return default
    for key in keys:
        value = data.get(key)
        if value not in (None, "", [], {}):
            return value
    for value in data.values():
        if isinstance(value, dict):
            nested = _first(value, keys, None)
            if nested not in (None, "", [], {}):
                return nested
    return default


def _rows(data: Any) -> list[dict[str, Any]]:
    """Normalise a list-ish payload into a list of dicts."""
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in ("list", "rows", "data", "record", "records", "info"):
            value = data.get(key)
            if isinstance(value, list):
                return [d for d in value if isinstance(d, dict)]
    return []


# --- Normalisation to the PC hall field names -----------------------------
# Verified against a live token on 2026-12-17:
#   query_all_account      -> accountinfo[]: customer_code, name, address,
#                             companyid, companyname, status
#   query_account_arrearage-> Money (arrears), PrepayAmt (prepaid balance),
#                             LateFee, Cnt, Infos
#   query_waterrecord      -> [{month, allMoney, allAmount, infos[]}], newest
#                             month first; infos[]: MeterCode, BeginScale,
#                             EndScale, Amount, Money, LateFee, IsPay
#   query_payrecord        -> [{meterCode, money, chargedate, paytype}]


def _month_label(month: Any) -> str | None:
    """Turn ``202612`` into ``2026-12``."""
    text = str(month or "").strip()
    if len(text) == 6 and text.isdigit():
        return f"{text[:4]}-{text[4:]}"
    return text or None


def _normalize_account(raw: dict[str, Any], customer_code: str) -> dict[str, Any]:
    return {
        "CustomerCode": customer_code,
        "CustomerName": raw.get("name") or raw.get("customer_name"),
        "Address": raw.get("address"),
        "CompanyId": raw.get("companyid") or raw.get("company_id"),
        "CompanyName": raw.get("companyname"),
        "StatusDisplay": raw.get("status") or None,
    }


def _normalize_arrears(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    return {
        "ArrearMoney": raw.get("Money"),
        "PrepayAmt": raw.get("PrepayAmt"),
        "LateFee": raw.get("LateFee"),
        "Cnt": raw.get("Cnt"),
        "Infos": raw.get("Infos"),
        "real_money": raw.get("real_money"),
    }


def _normalize_water(raw: Any) -> list[dict[str, Any]]:
    """Flatten monthly records into bill rows, oldest first.

    The API returns the newest month first; sensors read the last row, so the
    order is reversed here.
    """
    rows: list[dict[str, Any]] = []
    for month_entry in _rows(raw):
        month = month_entry.get("month")
        for info in _rows(month_entry.get("infos")):
            rows.append(
                {
                    "Month": _month_label(month),
                    "Amount": info.get("Amount"),
                    "Money": info.get("Money"),
                    "LateFee": info.get("LateFee"),
                    "MeterCode": info.get("MeterCode"),
                    "BeginScale": info.get("BeginScale"),
                    "EndScale": info.get("EndScale"),
                    "IsPay": info.get("IsPay"),
                    "BillingTime": info.get("BillingTime") or None,
                }
            )
    rows.reverse()
    return rows


def _normalize_payments(raw: Any) -> list[dict[str, Any]]:
    return [
        {
            "Amount": row.get("money"),
            "PayDate": row.get("chargedate"),
            "PayType": row.get("paytype"),
            "MeterCode": row.get("meterCode"),
        }
        for row in _rows(raw)
    ]


def _meter_codes(rows: list[dict[str, Any]], fallback: str) -> list[str]:
    codes: list[str] = []
    for row in rows:
        code = str(row.get("MeterCode") or "").strip()
        if code and code not in codes:
            codes.append(code)
    return codes or [fallback]


class WegistApi:
    """Small async client for the WeChat service hall."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        caid: str = WEGIST_CAID,
    ) -> None:
        self._session = session
        self.token = token
        self.caid = caid

    def _headers(self) -> dict[str, str]:
        headers = dict(WEGIST_HEADERS)
        headers["token"] = self.token
        return headers

    async def _request(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        method: str = "GET",
    ) -> Any:
        url = f"{WEGIST_API_BASE}{path}"
        query = {"caid": self.caid}
        if params:
            query.update({k: v for k, v in params.items() if v not in (None, "")})

        try:
            async with self._session.request(
                method,
                url,
                params=query,
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                if response.status == 401:
                    raise WegistAuthError("token 已失效")
                try:
                    body = await response.json(content_type=None)
                except Exception as exc:  # noqa: BLE001
                    raise WegistApiError(f"响应不是 JSON: {exc}") from exc
        except (WegistAuthError, WegistApiError):
            raise
        except aiohttp.ClientError as exc:
            raise WegistApiError(f"网络请求失败: {exc}") from exc

        if not isinstance(body, dict):
            raise WegistApiError("响应格式异常")

        code = str(body.get("code") or "")
        if code == "401":
            raise WegistAuthError(str(body.get("msg") or "token 已失效"))
        if code != "9999":
            raise WegistApiError(str(body.get("msg") or f"接口错误 {code}"))

        encode_data = body.get("encode_data")
        if encode_data:
            return decrypt_payload(str(encode_data), self.token)
        return body.get("data")

    async def async_get_accounts(self) -> list[dict[str, Any]]:
        """All bound account numbers (``data.accountinfo``)."""
        data = await self._request(WEGIST_ENDPOINT_ACCOUNTS)
        accounts = _rows(_first(data, ("accountinfo", "account_info", "accounts"), data))
        _LOGGER.debug("微信网厅账户数=%d", len(accounts))
        for acc in accounts:
            _LOGGER.debug(
                "微信网厅账户字段=%s 户号尾号=%s",
                sorted(acc.keys()),
                str(_first(acc, ("customer_code", "customerCode", "CustomerCode"), ""))[-4:],
            )
        return accounts

    async def async_get_arrears(self, customer_code: str, company_id: Any = None) -> Any:
        return await self._request(
            WEGIST_ENDPOINT_ARREARS,
            params={"customer_code": customer_code, "company_id": company_id},
        )

    async def async_get_water_records(
        self, customer_code: str, company_id: Any = None
    ) -> Any:
        return await self._request(
            WEGIST_ENDPOINT_WATER,
            params={"customer_code": customer_code, "company_id": company_id},
        )

    async def async_get_payments(self, customer_code: str, company_id: Any = None) -> Any:
        return await self._request(
            WEGIST_ENDPOINT_PAYMENTS,
            params={"customer_code": customer_code, "company_id": company_id},
        )

    async def async_fetch_all(self) -> list[dict[str, Any]]:
        """Fetch every account, shaped like the PC hall payload.

        The sensor layer only understands the PC hall field names, so the
        WeChat payloads are normalised here (raw copies stay under ``raw_*``
        keys for debugging). One item is produced per water meter.
        """
        accounts = await self.async_get_accounts()
        results: list[dict[str, Any]] = []

        for account in accounts:
            customer_code = str(
                _first(account, ("customer_code", "customerCode", "CustomerCode"), "")
            ).strip()
            if not customer_code:
                continue
            company_id = _first(account, ("companyid", "company_id", "companyId"))

            raw: dict[str, Any] = {}
            for key, call in (
                ("arrears", self.async_get_arrears),
                ("water", self.async_get_water_records),
                ("payments", self.async_get_payments),
            ):
                try:
                    raw[key] = await call(customer_code, company_id)
                except WegistAuthError:
                    raise
                except WegistError as exc:
                    _LOGGER.debug("跳过 %s (%s): %s", key, customer_code[-4:], exc)
                    raw[key] = None

            account_norm = _normalize_account(account, customer_code)
            arrears_norm = _normalize_arrears(raw["arrears"])
            water_rows = _normalize_water(raw["water"])
            payment_rows = _normalize_payments(raw["payments"])

            # Account-level values shared by every meter of this account.
            detail = dict(account_norm)
            detail["Balance"] = arrears_norm.get("PrepayAmt")
            detail["ArrearMoney"] = arrears_norm.get("ArrearMoney")

            _LOGGER.debug(
                "微信网厅 %s: 欠费=%s 余额=%s 用水行数=%d 缴费=%d",
                customer_code[-4:],
                arrears_norm.get("ArrearMoney"),
                arrears_norm.get("PrepayAmt"),
                len(water_rows),
                len(payment_rows),
            )

            for meter_code in _meter_codes(water_rows, customer_code):
                rows = [r for r in water_rows if str(r.get("MeterCode")) == meter_code]
                payments = [
                    p
                    for p in payment_rows
                    if str(p.get("MeterCode") or "") in (meter_code, "")
                ] or payment_rows

                results.append(
                    {
                        "source": "wechat",
                        "meter_code": meter_code,
                        "account": account_norm,
                        "detail": detail,
                        "arrears": arrears_norm,
                        "payments": payments,
                        "home_bills": {"WaterInfos": rows},
                        "raw_account": account,
                        "raw_arrears": raw["arrears"],
                        "raw_water": raw["water"],
                        "raw_payments": raw["payments"],
                    }
                )

        return results
