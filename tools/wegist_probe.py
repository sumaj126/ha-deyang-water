"""Probe the WeChat service hall (wegist) with a captured token.

Standalone helper, not part of the Home Assistant integration. Use it to check
whether a token works and to dump the raw field names of every endpoint, so the
sensor mapping in the integration can be confirmed.

Usage (PowerShell / bash):

    python tools/wegist_probe.py --token "<token from the request header>"

The token is read from the command line or the WEGIST_TOKEN environment
variable. Nothing is written to disk unless --out is given.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://apiservicehall.wegist.cn/index.php/"
CAID = "918"
IV = b"bbbbbbbbbbbbbbbb"

ENDPOINTS = {
    "accounts": "wap/Customer/query_all_account",
    "arrears": "wap/Customeraccount/query_account_arrearage",
    "water": "wap/Customeraccount/query_waterrecord",
    "payments": "wap/Customeraccount/query_payrecord",
}


def decrypt(encode_data: str, token: str) -> object:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = token[:16].encode()
    if len(key) != 16:
        raise SystemExit("token 长度不足 16 位，无法作为 AES 密钥")

    inner = base64.b64decode(encode_data, validate=False)
    ciphertext = base64.b64decode(inner, validate=False)
    decryptor = Cipher(algorithms.AES(key), modes.CBC(IV)).decryptor()
    plain = decryptor.update(ciphertext) + decryptor.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        raise SystemExit("解密填充无效，token 可能不匹配或已失效")
    return json.loads(plain[:-pad].decode("utf-8"))


def call(path: str, token: str, params: dict[str, str] | None = None) -> object:
    query = {"caid": CAID}
    if params:
        query.update({k: v for k, v in params.items() if v})
    url = API_BASE + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(
        url,
        headers={
            "token": token,
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://servicehall.wegist.cn/",
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.30",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read()[:200]!r}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"网络错误: {exc}") from exc

    code = str(body.get("code"))
    if code == "401":
        raise SystemExit(f"token 已失效: {body.get('msg')}")
    if code != "9999":
        raise SystemExit(f"接口返回错误 code={code} msg={body.get('msg')}")

    if body.get("encode_data"):
        return decrypt(body["encode_data"], token)
    return body.get("data")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token", default=os.environ.get("WEGIST_TOKEN", ""))
    parser.add_argument("--out", help="把原始响应写入该 JSON 文件")
    args = parser.parse_args()

    token = args.token.strip()
    if not token:
        parser.error("需要 --token 或环境变量 WEGIST_TOKEN")

    dump: dict[str, object] = {}
    accounts = call(ENDPOINTS["accounts"], token)
    dump["accounts"] = accounts
    print("== query_all_account ==")
    print(json.dumps(accounts, ensure_ascii=False, indent=2)[:4000])

    rows = accounts if isinstance(accounts, list) else []
    if isinstance(accounts, dict):
        for key in ("accountinfo", "account_info", "list", "data"):
            if isinstance(accounts.get(key), list):
                rows = accounts[key]
                break

    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(
            row.get("customer_code") or row.get("customerCode") or row.get("CustomerCode") or ""
        )
        if not code:
            continue
        company = row.get("company_id") or row.get("companyId") or ""
        print(f"\n=== 户号 {code} ===")
        for name in ("arrears", "water", "payments"):
            try:
                value = call(ENDPOINTS[name], token, {"customer_code": code, "company_id": company})
            except SystemExit as exc:
                print(f"[{name}] 失败: {exc}")
                continue
            dump[f"{name}_{code}"] = value
            print(f"-- {name} --")
            print(json.dumps(value, ensure_ascii=False, indent=2)[:3000])

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(dump, handle, ensure_ascii=False, indent=2)
        print(f"\n已写入 {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
