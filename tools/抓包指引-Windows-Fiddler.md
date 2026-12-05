# Windows 抓包指引（PC 微信 + Fiddler Classic）

目标：在你自己的 Windows 电脑上，把上游自习室小程序的网络请求抓成 HAR 文件，交回后端解析对接。
云电脑是 Linux、没有小程序运行时，这一步只能在你本机做。

## 一、准备

1. **PC 微信**：Windows 版微信，扫码登录自己的账号。
2. **Fiddler Classic**（免费、非商用）：
   - 官网下载：https://www.telerik.com/fiddler/fiddler-classic
   - 或在 PowerShell / 终端运行：`winget install Telerik.Fiddler.Classic`
   - 要求 Windows 10（1809+）或 Windows 11。

## 二、配置 Fiddler（只做一次）

1. 安装并启动 Fiddler Classic。
2. 顶部菜单 **Tools → Options → HTTPS**：
   - 勾选 **Decrypt HTTPS traffic**（解密 HTTPS 流量）；
   - 弹出证书信任向导，一路点**是**（把 Fiddler 根证书装入「受信任的根证书颁发机构」）；
   - 可点 **Actions → Export Root Certificate to Desktop** 把根证书导出到桌面备用。
3. **Options → Connections**：确认端口 `8888`；需要时勾选 **Allow other computers to connect**。
4. 重启 Fiddler 使证书生效。

## 三、抓包操作

1. 先在 Fiddler 左侧会话列表清空（Remove All Sessions），避免混入旧请求。
2. 在 PC 微信里打开**目标自习室小程序**：
   - 最省事：手机微信把该小程序转发到「文件传输助手」，PC 微信点开；
   - 或在 PC 微信小程序面板里搜索打开。
3. 依次浏览下面这些页面（**只浏览，不要真下单 / 抵扣 / 支付**）：
   - 门店列表（全城、定位城市）
   - 点进任意一门店，看座位图、可选时段
   - 我的订单、卡券 / 年卡余额页
   - 人脸录入页（进到上传界面即可，先别真上传照片）
4. 每进一个页面等 1–2 秒，让请求发完。

## 四、导出 HAR

1. Fiddler 菜单 **File → Export Sessions → All Sessions**；
2. 格式选 **HTTPArchive v1.2 (.har)**；
3. 保存到桌面，文件名自取（如 `capture.har`）；
4. 把这个 `.har` 文件发到对话里给我。

## 五、排错兜底

- **小程序请求没出现在 Fiddler 列表**：
  - 确认 Fiddler 左下角 **File → Capture Traffic** 已勾选；
  - 完全退出 PC 微信（托盘也退）重开，再进小程序；
  - 若网页能抓、小程序始终抓不到，说明小程序进程没走系统代理，告诉我，改走手机连代理方案。
- **小程序提示证书 / 网络错误**：根证书没装到受信任根，回第二步重装，然后重启微信和 Fiddler。
- **导出时找不到 HAR 格式**：Fiddler Classic 导出类型里选 `HTTPArchive`（.har）。

## 六、安全说明

- HAR 里包含你账号的登录凭证（token），**等同于实名账号**，只用于本项目对接，不要发给他人；
- 对接完成后，本地这份 `.har` 可以删除；后端凭证只存你自己服务器的私有目录，不进仓库。
