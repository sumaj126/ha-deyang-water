# 德阳自来水 Home Assistant 集成

只读接入德阳市自来水公司的两个网上营业厅：

- **PC 网上营业厅**（pcwt.deyangwater.com.cn）：手机号 + 短信验证码自动登录
- **微信网厅**（servicehall.wegist.cn，wegist 水务 SaaS）：用抓包得到的 token 登录

> 这是非官方集成。接口来自网页前端分析，供水公司可能随时调整，导致集成失效。仅用于查询你本人名下的户号数据，请勿高频请求或用于缴费。

## 功能

- 两种数据来源可选：PC 网厅（短信登录）、微信网厅（手动 token）
- 平时不打扰：定时刷新或 HA 重启时遇到 token 过期会静默跳过、用上次缓存的数据，**不弹告警**；只有你在集成页面手动点「重新加载」时才弹重新认证输入框（PC 网厅重新发验证码，微信网厅粘贴新 token）
- 一个配置条目支持账号下绑定的多个户号，每个户号一个设备
- 默认每 30 天刷新（用水量每月才变一次），可在集成选项（齿轮按钮）里改为 1 小时–1 年。token 过期后不会弹告警、数据保持上次的值；想更新时到集成页面点「重新加载」，这时才弹输入框，粘贴新 token 即刷新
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

设置 → 设备与服务 → 添加集成 → 搜索「德阳自来水」，先选数据来源。

### 方式一：PC 网上营业厅

1. 输入网厅绑定的手机号
2. 收到短信后输入验证码
3. 完成后自动创建设备和传感器

### 方式二：微信网厅（获取 token）

微信网厅的短信接口返回「不支持的短信推送」，设密码/重置密码也要短信，账号又是「户名绑定微信」登录（没有密码），因此无法自动登录，只能手动提供 token。token 由服务端签发、跟微信绑定关系走，**没有永久 token，也无法自动续期**（换微信、过期都要重新取一次）。

**推荐：手机微信点一下链接，不用装抓包工具**

1. 用**绑定了户号的那个微信**，在手机微信里打开下面这条链接（可以发到「文件传输助手」再点，注意要在**手机**微信点，电脑微信内嵌浏览器完成不了授权）：

   ```
   https://apiservicehall.wegist.cn/index.php/auth/Auth/getCustomerInfo?caid=918&callbackh5=https%3A%2F%2Fservicehall.wegist.cn%2Fwbtoken
   ```

2. 微信弹出授权确认 → 点**同意**
3. 页面会跳到一个 nginx 404（正常现象），点顶部地址栏展开完整网址，里面有一段 `token=OUQwVG5...==`（后面那个 `tokenbak` 是同一个值，随便取一个）
4. 添加集成时选「微信网厅」，粘贴 token

> 备用：也可以用抓包工具（Android：HttpCanary / 小黄鸟；iPhone：Stream）在微信网厅里抓任意一条发往 `apiservicehall.wegist.cn` 的请求，复制**请求头 `token`**。

token 会过期（实测约 3 小时）。过期后重新取一次即可。不想每次都进 HA 界面重新认证的话，用下面的 **webhook 一键推送**。

### 手机一键推送 token（推荐）

集成注册了一个 webhook，手机抓到新 token 后直接推给 HA，集成会自动校验、保存并刷新数据，**不用再进 HA 界面操作**。

Webhook 地址：

```
https://<你的HA外部地址>/api/webhook/deyang_water_push_token
```

请求方式：`POST`，请求体（JSON）：

```json
{"token": "这里填抓到的token"}
```

也支持 `POST` 纯文本 token。**只能用 `POST`**——浏览器地址栏直接打开是 `GET`，会被 HA 拦成 `405`，这不是 bug。集成会先调用网厅接口校验 token，通过才保存；失败返回 `401`，没配置微信网厅条目返回 `404`，成功返回 `{"ok": true, "accounts": 2}`。

前提条件：手机要能从外网访问到你的 HA（Nabu Casa、反向代理或 VPN 均可）。webhook 地址本身相当于密码，**不要外传**。

**iPhone（快捷指令 App）**

1. 新建快捷指令，添加动作「获取剪贴板」→「获取 URL 内容」
2. URL 填上面的 webhook 地址，方法选 `POST`，请求体选「JSON」，内容 `{"token": "<剪贴板内容>"}`
3. 以后抓到 token 先复制到剪贴板，点一下这个快捷指令即可

**Android（Tasker + HTTP 请求，或任意支持自定义请求的 App）**

1. 新建一个任务，添加「HTTP 请求」动作
2. 方法 `POST`，URL 填 webhook 地址，Body 类型 `JSON`，内容 `{"token": "抓到的token"}`
3. 在桌面放个快捷方式，抓到新 token 后点一下；也可配合自动复制 token 实现全自动

> 也可以先用 `tools/wegist_probe.py` 验证 token 是否可用并导出原始字段：
> `python tools/wegist_probe.py --token "<token>"`

手机号和 Token 只保存在 HA 本地配置中，不会写入此 GitHub 仓库。

## 实体与字段

由于网厅接口未公开文档，初版对返回字段做了容错匹配（例如余额会尝试 `Balance` / `AccountBalance` / `PrestoreBalance` 等键名）。首次接入后，如果发现某个传感器一直是 `unknown`，请开启调试日志并把脱敏后的接口响应发到 Issue，我会在下一版补上字段名。

调试日志：

```yaml
logger:
  logs:
    custom_components.deyang_water: debug
```

## 最近 12 个月用水量柱状图

「本期用水量」传感器带一个 `history_12m` 属性，内含最近 12 个月的用量（接口本身返回约 5 年历史，集成取最后 12 条）：

```yaml
history_12m:
  - month: "2026-01"
    usage: 3.0
    money: 8.25
  # ... 共 12 条，按月份升序
```

用 **ApexCharts Card**（HACS 安装）读这个属性就能画柱状图。注意 `month` 是**账单月**，比实际用水月晚一个月（12 月账单 = 11 月用水），所以 `data_generator` 里要用 `setMonth(getMonth()-1)` 把柱子前移到实际用水月；同时 `span` 窗口也要前移，否则最后一根柱子会落在窗口外：

```yaml
type: custom:apexcharts-card
apex_config:
  chart:
    height: 260
    width: 100%
    animations:
      enabled: false
  xaxis:
    labels:
      format: yy/MM
graph_span: 12month
span:
  end: month
  offset: -1month
header:
  show: true
  show_states: true
  title: 用水量（近 12 个月）
series:
  - entity: sensor.<你的用水量实体 ID>
    type: column
    name: 用水量
    unit: m³
    color: '#2196F3'
    data_generator: |
      return (entity.attributes.history_12m || []).map(function (r) {
        var d = new Date(r.month + "-01T00:00:00");
        d.setMonth(d.getMonth() - 1);
        return [d.getTime(), r.usage];
      });
```

**实体 ID 怎么找**：设置 → 设备与服务 → 实体，或开发者工具 → 状态，搜「本期用水量」。实体 ID 是**设备名的拼音 slug**（形如 `sensor.de_yang_zi_lai_shui_..._current_usage`），不是 `deyang_water` 前缀；以开发者工具 → 状态里看到的为准。

如果有两块水表，复制一个 `series` 条目、换实体 ID 并取对比明显的颜色即可（例如 `#2196F3` 蓝 / `#FF9800` 橙）。

**apexcharts-card 窗口配置要点**（踩过的坑）：

- `offset` 是 `span` 的**子选项**，写在顶层会报配置错误；值必须带符号和单位（如 `-1month`）。
- `span.end` / `span.start` 只接受时间单位（`minute` / `hour` / `day` / `week` / `month` / `year` / `isoWeek`），二选一，**不接受 `now`**。这里用 `end: month` + `offset: -1month`，让 12 个月窗口以上一个整月为终点往前推。
- 不写 `span` 时窗口默认以「现在」为终点往前推 `graph_span`（例如 `graph_span: 360d` 的用电图就不需要 span）。
- 别用 `span.start: month`：那会让窗口从本月往**后**排 12 个月（全是未来），数据被挤到边缘。

属性会随集成刷新（默认 30 天）一起更新。不用等 HA 长期统计攒数据——历史月份直接来自网厅接口。

## 已知限制

- PC 网厅只返回它自己能看到的水表；另一个只在微信网厅可见的户号必须走微信网厅方式。
- 微信网厅 token 有效期未知，过期后需要重新抓包。
- PC 网厅的账号密码登录需要图形验证码（`/api/Captcha/Index` 实测返回 500），未实现。
- 微信网厅响应为 AES-128-CBC 加密（`encode_data` 双重 base64，key = token 前 16 位，IV = `bbbbbbbbbbbbbbbb`），已按前端 `script/env/env.js` 实现。
- 微信网厅的「账户状态」直接取 `accountinfo[].status`，该字段可能为空字符串，此时传感器显示 `unknown`。

## 隐私

仓库不包含任何真实户号、手机号、姓名、地址、Token 或账单数据。示例和测试数据均为合成数据。HA 的备份文件包含你的本地凭据，请按私密资料对待。

设备名只包含水表号（没有表号时用户号），不显示户名和地址；PC 网厅条目的标题里手机号中间四位打码。传感器属性里也不会出现户名和地址。

升级后如果留下旧版本建的重复设备（名字里没有表号），集成会在下次刷新时自动清理它们及其残留实体，不需要手动禁用。

## HACS 版本号显示为提交哈希

HACS 只把**最新一个 GitHub Release 的标签名**当作版本号。仓库没有已发布的 Release 时，它会退回"提交跟踪模式"，显示最新提交哈希的前 7 位（例如 `b93aa91`），这与 `manifest.json` 里写的版本号无关。

注意：**只打 tag 是不够的，必须发布 Release**（HACS 官方文档原话：Just publishing tags is not enough, you need to publish releases）。

本仓库用 GitHub Actions 自动发版，无需手动操作：

1. 改 `custom_components/deyang_water/manifest.json` 里的 `version`（例如 `0.3.3`）
2. 提交并推送到 `main`
3. `.github/workflows/release.yml` 会自动读取版本号：若该版本的 Release 还不存在，就打 tag 并发布 Release；已存在则跳过

发布后如果 HACS 没立刻更新，点右上角菜单 → **Reload data** 强制刷新（否则要等它自己轮询）。

首次接入时仓库里还没有任何 Release，需要手动发一次（Releases → Draft a new release，tag 填当前版本号，目标分支 `main`）；之后都走自动流程。

如果 Actions 没有跑：仓库 Settings → Actions → General → Workflow permissions 需选中 **Read and write permissions**。

## 许可

MIT
