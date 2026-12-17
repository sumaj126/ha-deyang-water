# 德阳自来水 Home Assistant 集成

只读接入德阳市自来水公司网上营业厅（pcwt.deyangwater.com.cn）的账户、水费与账单数据。

> 这是非官方集成。接口来自网页前端分析，供水公司可能随时调整，导致集成失效。仅用于查询你本人名下的户号数据，请勿高频请求或用于缴费。

## 功能

- 通过手机号 + 短信验证码登录，Token 失效时自动发起 reauth
- 一个配置条目支持账号下绑定的多个户号，每个户号一个设备
- 默认每 6 小时刷新，可在集成选项中改为 1–168 小时
- 传感器：账户余额、当前欠费、本期用水量、本期水费、抄表日期、最近缴费、账户状态
- 用水量传感器带 `water` device class，可接入能源仪表盘
- 只读，不提供缴费、绑定/解绑等写操作

## 安装

### HACS 自定义仓库

1. HACS → 集成 → 右上角菜单 → 自定义仓库
2. 填入 `https://github.com/sumaj126/ha-deyang-water`，类别选「集成」
3. 搜索「Deyang Water」并安装，重启 Home Assistant

### 手动安装

把 `custom_components/deyang_water` 复制到 HA 配置目录的 `custom_components/` 下，重启 HA。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索「德阳自来水」。

1. 输入网厅绑定的手机号
2. 收到短信后输入验证码
3. 完成后自动创建设备和传感器

手机号和 Token 只保存在 HA 本地配置中，不会写入此 GitHub 仓库。

## 实体与字段

由于网厅接口未公开文档，初版对返回字段做了容错匹配（例如余额会尝试 `Balance` / `AccountBalance` / `PrestoreBalance` 等键名）。首次接入后，如果发现某个传感器一直是 `unknown`，请开启调试日志并把脱敏后的接口响应发到 Issue，我会在下一版补上字段名。

调试日志：

```yaml
logger:
  logs:
    custom_components.deyang_water: debug
```

## 已知限制

- 仅实现短信验证码登录。账号密码登录需要图形验证码，后续版本再评估。
- Token 有效期未知；过期后 HA 会提示重新输入验证码。
- 不处理数字人民币、支付宝生活号、微信公众号内的登录态。

## 隐私

仓库不包含任何真实户号、手机号、姓名、地址、Token 或账单数据。示例和测试数据均为合成数据。HA 的备份文件包含你的本地凭据，请按私密资料对待。

## 推送到 GitHub

当前目录已初始化为本地 Git 仓库并包含一次初始提交：

```bash
git remote add origin https://github.com/sumaj126/ha-deyang-water.git
git branch -M main
git push -u origin main
```

如果你要我直接推送，需要先提供仅仓库权限的 fine-grained Token（不要发主密码；不慎泄露请立即撤销）。

## 许可

MIT
