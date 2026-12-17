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

DEFAULT_SCAN_INTERVAL_HOURS = 6

PLATFORMS = ["sensor"]
