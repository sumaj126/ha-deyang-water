"""API client for the Deyang Water online business hall.

This is an unofficial client built from the public web frontend. The
endpoints may change without notice.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

import aiohttp

from .const import (
    API_BASE,
    ENDPOINT_ACCOUNT_DETAIL,
    ENDPOINT_ACCOUNTS,
    ENDPOINT_ARREARS,
    ENDPOINT_HOME_BILLS,
    ENDPOINT_LOGIN_PHONE,
    ENDPOINT_PAYMENTS,
    ENDPOINT_SEND_SMS,
    ENDPOINT_WATER_BILLS,
    HEADERS,
)

_LOGGER = logging.getLogger(__name__)


class DeyangWaterError(Exception):
    """Base exception."""


class DeyangWaterAuthError(DeyangWaterError):
    """Authentication failed or token expired."""


class DeyangWaterApiError(DeyangWaterError):
    """API returned a business error."""


class DeyangWaterApi:
    """Small async client for pcwt.deyangwater.com.cn."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str | None = None,
    ) -> None:
        self._session = session
        self.token = token

    def _headers(self, authenticated: bool) -> dict[str, str]:
        headers = dict(HEADERS)
        headers["Accept"] = "application/json, text/plain, */*"
        if authenticated and self.token:
            headers["token"] = self.token
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> Any:
        url = f"{API_BASE}{path}"
        try:
            async with self._session.request(
                method,
                url,
                params=params,
                json=payload,
                headers=self._headers(authenticated),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                if response.status == 401:
                    raise DeyangWaterAuthError("登录已失效")
                try:
                    body = await response.json(content_type=None)
                except Exception as exc:  # noqa: BLE001
                    raise DeyangWaterApiError(f"响应不是 JSON: {exc}") from exc
        except (DeyangWaterAuthError, DeyangWaterApiError):
            raise
        except aiohttp.ClientError as exc:
            raise DeyangWaterApiError(f"网络请求失败: {exc}") from exc

        if not isinstance(body, dict):
            raise DeyangWaterApiError("响应格式异常")

        code = body.get("Code")
        if code == 100:
            return body.get("Data")
        if code == 401:
            raise DeyangWaterAuthError(str(body.get("Desc") or "登录已失效"))
        raise DeyangWaterApiError(str(body.get("Desc") or f"接口错误 {code}"))

    async def async_send_sms(self, phone: str) -> None:
        """Request a login SMS code."""
        await self._request(
            "POST",
            ENDPOINT_SEND_SMS,
            payload={"Phone": phone, "Type": 1},
            authenticated=False,
        )

    async def async_login_by_phone(self, phone: str, code: str) -> dict[str, Any]:
        """Login with phone number and SMS code; store the returned token."""
        data = await self._request(
            "POST",
            ENDPOINT_LOGIN_PHONE,
            payload={"Phone": phone, "ValidateCode": code},
            authenticated=False,
        )
        user_info = (data or {}).get("UserInfo") or {}
        token = user_info.get("Token")
        if not token:
            raise DeyangWaterAuthError("登录响应中没有 Token")
        self.token = token
        return user_info

    async def async_get_accounts(self) -> list[dict[str, Any]]:
        """Return all water accounts bound to the user.

        AssembleType=0 is the raw, complete account list used by the web
        account-management page and may be paginated ({PageData, TotalCount}).
        AssembleType=2 is an assembled/summarised list used on the home page
        that can merge several account numbers into a single entry, hiding
        additional water meters. Prefer the raw list, then fall back.
        """
        # Raw account list (AssembleType=0) is paginated. Fetch every page.
        all_accounts: list[dict[str, Any]] = []
        page_index = 0
        page_size = 100
        try:
            while True:
                data = await self._request(
                    "GET",
                    ENDPOINT_ACCOUNTS,
                    params={
                        "AssembleType": 0,
                        "PageIndex": page_index,
                        "PageSize": page_size,
                    },
                )
                if isinstance(data, list):
                    all_accounts.extend(d for d in data if isinstance(d, dict))
                    break
                if not isinstance(data, dict):
                    break
                rows = data.get("PageData") or data.get("Data") or []
                if not isinstance(rows, list):
                    break
                all_accounts.extend(d for d in rows if isinstance(d, dict))
                total = data.get("TotalCount") or len(all_accounts)
                try:
                    if len(all_accounts) >= int(total) or not rows:
                        break
                except (TypeError, ValueError):
                    break
                page_index += 1
                if page_index > 50:  # safety guard
                    break
        except DeyangWaterError as exc:
            _LOGGER.debug("原始账户列表失败: %s", exc)

        if all_accounts:
            _LOGGER.debug("账户列表: 共 %d 个", len(all_accounts))
            for acc in all_accounts:
                _LOGGER.debug(
                    "账户字段=%s CustomerCode尾号=%s",
                    sorted(acc.keys()),
                    str(acc.get("CustomerCode") or "")[-4:],
                )
            return all_accounts

        # Fall back to the assembled home-page list.
        try:
            data = await self._request(
                "GET", ENDPOINT_ACCOUNTS, params={"AssembleType": 2}
            )
        except DeyangWaterError as exc:
            _LOGGER.debug("组装账户列表失败: %s", exc)
            return []
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []

    async def async_get_account_detail(self, customer_code: str) -> dict[str, Any]:
        data = await self._request(
            "GET", ENDPOINT_ACCOUNT_DETAIL, params={"CustomerCode": customer_code}
        )
        return data if isinstance(data, dict) else {}

    async def async_get_home_bills(
        self,
        customer_code: str,
        company_id: Any,
        begin: str,
        end: str,
        meter_code: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "CustomerCode": customer_code,
            "BeginDate": begin,
            "EndDate": end,
        }
        if company_id not in (None, ""):
            params["CompanyId"] = company_id
        if meter_code:
            params["MeterCode"] = meter_code
        data = await self._request("GET", ENDPOINT_HOME_BILLS, params=params)
        return data if isinstance(data, dict) else {}

    async def async_get_payments(
        self, customer_code: str, company_id: Any, begin: str, end: str
    ) -> Any:
        params: dict[str, Any] = {
            "CustomerCode": customer_code,
            "BeginDate": begin,
            "EndDate": end,
        }
        if company_id not in (None, ""):
            params["CompanyId"] = company_id
        return await self._request("GET", ENDPOINT_PAYMENTS, params=params)

    async def async_get_arrears(self, customer_code: str) -> Any:
        return await self._request(
            "GET", ENDPOINT_ARREARS, params={"CustomerCode": customer_code}
        )

    @staticmethod
    def _meter_codes(bills: dict[str, Any]) -> list[str]:
        """Extract all meter codes from a home-bills response."""
        raw = bills.get("MeterCodeList") or []
        if not isinstance(raw, list):
            return []
        codes: list[str] = []
        for entry in raw:
            if isinstance(entry, dict):
                code = entry.get("MeterCode") or entry.get("Code") or entry.get("Value")
            else:
                code = entry
            code = str(code).strip() if code is not None else ""
            if code and code not in codes:
                codes.append(code)
        return codes

    async def async_fetch_all(self, months: int = 13) -> list[dict[str, Any]]:
        """Fetch data for every bound account, one device per water meter.

        A single account (CustomerCode) can hold several water meters
        (MeterCode). Account-level data (detail/arrears/payments) is shared,
        while billing data is fetched separately for each meter.
        """
        end = datetime.now()
        start = end - timedelta(days=30 * months)
        begin_date = f"{start.month}/{start.day}/{start.year}"
        end_date = f"{end.month}/{end.day}/{end.year}"

        accounts = await self.async_get_accounts()
        results: list[dict[str, Any]] = []

        for account in accounts:
            customer_code = str(account.get("CustomerCode") or "").strip()
            if not customer_code:
                continue
            company_id = account.get("CompanyId")

            # Account-level data, shared across all meters of this account.
            shared: dict[str, Any] = {}
            for name, call in (
                ("detail", lambda: self.async_get_account_detail(customer_code)),
                ("arrears", lambda: self.async_get_arrears(customer_code)),
                (
                    "payments",
                    lambda: self.async_get_payments(
                        customer_code, company_id, begin_date, end_date
                    ),
                ),
            ):
                try:
                    shared[name] = await call()
                except DeyangWaterAuthError:
                    raise
                except DeyangWaterError as exc:
                    _LOGGER.debug("跳过 %s (%s): %s", name, customer_code, exc)
                    shared[name] = None

            # First call (no MeterCode) reveals the list of meters on the account.
            try:
                default_bills = await self.async_get_home_bills(
                    customer_code, company_id, begin_date, end_date
                )
            except DeyangWaterAuthError:
                raise
            except DeyangWaterError as exc:
                _LOGGER.debug("跳过 home_bills (%s): %s", customer_code, exc)
                default_bills = {}

            _LOGGER.debug(
                "账单响应字段(尾号%s)=%s MeterCodeList=%s",
                customer_code[-4:],
                sorted(default_bills.keys()),
                default_bills.get("MeterCodeList"),
            )
            meter_codes = self._meter_codes(default_bills)
            # Fall back to a single synthetic meter when the API omits the list.
            if not meter_codes:
                meter_codes = [""]

            for meter_code in meter_codes:
                bills = dict(shared)
                bills["account"] = account
                bills["meter_code"] = meter_code

                if not meter_code:
                    bills["home_bills"] = default_bills
                else:
                    try:
                        bills["home_bills"] = await self.async_get_home_bills(
                            customer_code, company_id, begin_date, end_date, meter_code
                        )
                    except DeyangWaterAuthError:
                        raise
                    except DeyangWaterError as exc:
                        _LOGGER.debug(
                            "跳过账单 %s/%s: %s", customer_code, meter_code, exc
                        )
                        bills["home_bills"] = default_bills

                results.append(bills)

        return results
