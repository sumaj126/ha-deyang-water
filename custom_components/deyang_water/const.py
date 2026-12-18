"""Constants for the Deyang Water integration."""

from __future__ import annotations

DOMAIN = "deyang_water"

DEFAULT_NAME = "德阳自来水"
MANUFACTURER = "德阳市自来水有限公司"

API_BASE = "https://pcwt.deyangwater.com.cn"

HEADERS = {
    "OriginDomain": "pcwt.deyangwater.com.cn",
    "caid": "918",
}

ENDPOINT_SEND_SMS = "/api/account/sendvalidatecode"
ENDPOINT_LOGIN_PHONE = "/api/account/loginphone"
ENDPOINT_ACCOUNTS = "/api/Customer/GetAllAccountList"
ENDPOINT_ACCOUNT_DETAIL = "/api/CustomerAccount/GetAccountDetail"
ENDPOINT_HOME_BILLS = "/api/CustomerAccount/GetHomeWaterBills"
ENDPOINT_WATER_BILLS = "/api/CustomerAccount/GetWaterBills"
ENDPOINT_PAYMENTS = "/api/CustomerAccount/GetPaymentReCords"
ENDPOINT_ARREARS = "/api/CustomerAccount/GetAccountArrearge"

CONF_PHONE = "phone"
CONF_TOKEN = "token"
CONF_SCAN_INTERVAL = "scan_interval"

# Data source selection
CONF_SOURCE = "source"
SOURCE_PC = "pc"
SOURCE_WECHAT = "wechat"

# 用水量每月才变化一次：拉长刷新间隔，避免 token 在两次刷新之间过期后
# 每几小时就弹一次「需要重新认证」。到点刷新时 token 多半已过期，
# 届时弹一次重新认证、用户粘贴新 token 即可刷新数据。
DEFAULT_SCAN_INTERVAL_HOURS = 720  # 30 天

PLATFORMS = ["sensor"]

# Webhook endpoint for pushing a fresh WeChat hall token from a phone.
WEBHOOK_ID = "deyang_water_push_token"


def device_key(customer_code: str, meter_code: str) -> str:
    """Stable device identifier for one water meter of one account.

    Kept free of personal data: the identifier only carries the account and
    meter numbers, never the account holder name or address.
    """
    return f"{customer_code}_{meter_code}" if meter_code else customer_code

# --- WeChat service hall (wegist SaaS) -------------------------------------
WEGIST_API_BASE = "https://apiservicehall.wegist.cn/index.php/"
WEGIST_CAID = "918"
WEGIST_AES_IV = b"bbbbbbbbbbbbbbbb"

WEGIST_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://servicehall.wegist.cn/",
}

WEGIST_ENDPOINT_ACCOUNTS = "wap/Customer/query_all_account"
WEGIST_ENDPOINT_ARREARS = "wap/Customeraccount/query_account_arrearage"
WEGIST_ENDPOINT_WATER = "wap/Customeraccount/query_waterrecord"
WEGIST_ENDPOINT_PAYMENTS = "wap/Customeraccount/query_payrecord"
