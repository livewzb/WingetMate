# 真实案例（可直接抄改）

以下 JSON 都是 WingetMate 的导入/`rule.json` 格式（camelCase）。`--rule` 文件直接存这些内容即可。

## 1. 火绒安全软件（JSON 接口 + 无静默参数 + 只读注册表检测）

- 官网 `https://www.huorong.cn/` 页面上的下载按钮是 `product/downloadHr60.php?pro=hr60&plat=x64UrlAll`（302 跳到 `down-tencent.huorong.cn/sysdiag-all-x64-6.0.13.5-2026.12.22.1.exe`）。
- 页面正文没有当前版本（只有一个旧 PDF 标题 `6.0.13.0`，别用）。版本接口是在论坛页面 `bbs.huorong.cn` 的 `common.js` 里发现的：`https://www.huorong.cn/product/versionShow60.php`，返回 JSON：
  ```json
  {"version":"6.0.13.5","virustime":"2026-12-22","x64UrlAll":"https:\/\/down-tencent.huorong.cn\/sysdiag-all-x64-6.0.13.5-2026.12.22.1.exe","x64Filesize":"68.93M", ...}
  ```
- 本机注册表：`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HuorongSysdiag` → `火绒安全软件 / 6.0.13.3 / 北京火绒网络科技有限公司`。
- 个人版安装包**不支持静默安装**（官方论坛回复：`/S` 只在企业版终端有效）→ `silentArgs=""`、`autoUpdate=false`，更新页显示「需点向导」。
- 安装包 68.9 MB，Authenticode **有效**；文件版本资源是 `6.0.0.0`（`bin\HipsMain.exe` 也是 6.0.0.0），不能用于判新旧，所以 `detectFile` 留空。

```json
{
  "id": "huorong",
  "name": "火绒安全软件",
  "homepage": "https://www.huorong.cn/",
  "pageUrl": "https://www.huorong.cn/product/versionShow60.php",
  "versionRegex": "\"version\"\\s*:\\s*\"([\\d.]+)\"",
  "downloadRegex": "\"x64UrlAll\"\\s*:\\s*\"(https:\\\\/\\\\/[^\"]+?\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "^火绒安全软件$",
  "detectPublisher": "火绒",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": false,
  "enabled": true,
  "notes": "官网规则：读取火绒官方版本接口（JSON）里的 version 与 x64 安装包直链；个人版安装包没有静默参数，更新时会弹出安装向导，需手动点「极速安装」，所以未开启自动更新。"
}
```

## 2. Everything（页面正则 + 相对链接 + `/S` 静默）

- 页面 `https://www.voidtools.com/zh-cn/downloads/`，Beta 区有文字 `下载 Everything 1.5.0.1424b Beta` 和相对链接 `/Everything-1.5.0.1424b.x64-Setup.exe`。
- 检测：`^Everything\b` + 发布者 `voidtools`；文件兜底 `%ProgramFiles%\Everything\Everything.exe`。

```json
{
  "id": "everything",
  "name": "Everything",
  "homepage": "https://www.voidtools.com/zh-cn/",
  "pageUrl": "https://www.voidtools.com/zh-cn/downloads/",
  "versionRegex": "下载 Everything\\s+([\\d.]+b?)\\s+Beta",
  "downloadRegex": "href=\"(/Everything-1\\.5\\.[\\d.]+b\\.x64-Setup\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^Everything\\b",
  "detectPublisher": "voidtools",
  "detectFile": "%ProgramFiles%\\Everything\\Everything.exe",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "官网示例：跟踪 Everything 1.5 Beta 通道；本机若装的是旧版 1.5 Beta 会直接提示可更新。"
}
```

## 3. 7-Zip（首页正则 + GitHub 直链 + 官方包无签名）

- 首页 `https://www.7-zip.org/` 有 `Download 7-Zip 26.06` 和 GitHub release 链接。
- 官方安装包**没有数字签名** → `requireSignature=false`（`--download-check` 会显示“没有数字签名”）。
- 7-Zip 不在注册表检测（未装），检测兜底文件 `%ProgramFiles%\7-Zip\7zFM.exe`；`/S` 可静默。

```json
{
  "id": "7zip",
  "name": "7-Zip",
  "homepage": "https://www.7-zip.org/",
  "pageUrl": "https://www.7-zip.org/",
  "versionRegex": "Download 7-Zip\\s+([\\d.]+)",
  "downloadRegex": "href=\"(https://github\\.com/ip7z/7zip/releases/download/[^\"]*?-x64\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^7-Zip\\b",
  "detectPublisher": "Igor Pavlov",
  "detectFile": "%ProgramFiles%\\7-Zip\\7zFM.exe",
  "elevate": true,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "官方示例：首页提取版本与 x64 直链；7-Zip 安装包没有数字签名，所以关闭了签名校验。"
}
```

## 4. 微信官网（参考；winget 已收录 `Tencent.WeChat.Universal`，默认不用写）

- 页面 `https://windows.weixin.qq.com/` 同时有版本号和官方 CDN 直链。
- 注意：页面写的版本是 `4.2.1`，安装包构建号是 `4.2.1.57`，winget 清单能区分到构建号；规则按版本段比较（`4.2.1` == `4.2.1.0`），如果本机装的是 `4.2.1.11` 会被判为“已是最新”，不会提示。想精确到构建号就改版本正则或干脆用 winget。
- 安装包路径是固定 URL 原地覆盖（`WeChatWin_4.2.1.exe`，文件名不带构建号）→ 也可以改用 `downloadUrl` 固定地址。

```json
{
  "id": "wechat-site",
  "name": "微信（官网规则）",
  "homepage": "https://windows.weixin.qq.com/",
  "pageUrl": "https://windows.weixin.qq.com/",
  "versionRegex": "下载\\s+(\\d+(?:\\.\\d+)+)\\s*\\(64位\\)",
  "downloadRegex": "href=\"(https://dldir1v6\\.qq\\.com/weixin/Universal/Windows/WeChatWin_[\\d.]+\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^微信$",
  "detectPublisher": "腾讯科技(深圳)有限公司",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "参考示例：直接盯微信官网；日常用 winget 的 Tencent.WeChat.Universal 即可。安装包是否有数字签名请先 --download-check。"
}
```

## 4b. FlClash（GitHub Releases API + Windows exe + 无 Authenticode 签名）

- 仓库 `https://github.com/concord-net/FlClash`（其实就是大家说的 chen08209/FlClash），最新 Release 用 API 读：`tag_name` 是 `v0.9.7`，资产 `FlClash-0.9.7-windows-amd64-setup.exe`（36.5 MB，Inno Setup）。
- 注册表显示名是 `FlClash 版本 0.9.5+2026112607`（不是干净的 `FlClash`），发布者 `chen08209`；版本带 `+构建号`，引擎按数字段比较，`0.9.7` > `0.9.5+2026…`、`0.9.7+…` > `0.9.7` 都能判对。
- 官方安装包**没有 Authenticode 签名**（Release 里附 `FlClash-x.y.z-SHA256SUMS`，实测哈希一致）→ `requireSignature: false`；Inno Setup 静默参数 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`。
- winget 社区清单里已有 `chen08209.FlClash`，所以列表会出现两条（winget + 官网规则），选一条更新即可。

```json
{
  "id": "flclash",
  "name": "FlClash",
  "homepage": "https://github.com/concord-net/FlClash",
  "pageUrl": "https://api.github.com/repos/concord-net/FlClash/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/concord-net/FlClash/releases/download/[^\"]*?FlClash-[\\d.]+-windows-amd64-setup\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART",
  "detectNameRegex": "^FlClash(?:\\s+(?:版本|version)\\b.*)?$",
  "detectPublisher": "chen08209",
  "detectFile": "",
  "elevate": true,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub Releases API 取最新 tag 与 Windows x64 安装包（Inno Setup 静默参数）；官方安装包没有 Authenticode 数字签名（开放源代码项目，GitHub Release 另附 SHA256SUMS），所以要关闭验签才能更新；本机注册表显示名为“FlClash 版本 x.y.z”，用 ^FlClash(?:\\s+(?:版本|version)\\b.*)?$ 精确匹配。"
}
```

## 4c. 奥维互动地图（静态下载页 + CDN 直链 + 未知静默参数 → 向导模式）

- 下载页 `https://www.ovital.com/download/` 直接列出各平台版本；版本号从 `Windows 客户端 v10.7.8` 取，64 位按钮 `https://cdn.ovital.com/pub/omapX64V1078Setup.exe`（约 97 MB，签名有效）。
- 安装包是厂商自制外壳（97 MB `.rsrc`），未确认静默参数 → `silentArgs=""`、`autoUpdate=false`：更新时弹官方向导。
- 本机未安装时状态 `not_installed`；显示名按 `^奥维互动地图`、发布者 `北京元生华网软件有限公司` 预估。

```json
{
  "id": "ovital",
  "name": "奥维互动地图",
  "homepage": "https://www.ovital.com/",
  "pageUrl": "https://www.ovital.com/download/",
  "versionRegex": "Windows 客户端\\s*v([\\d.]+)",
  "downloadRegex": "href=\"(https://cdn\\.ovital\\.com/pub/omapX64V\\d+Setup\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "^奥维互动地图",
  "detectPublisher": "北京元生华网软件有限公司",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": false,
  "enabled": true,
  "notes": "官网下载页：从「Windows 客户端 v10.7.8」取版本，从 64 位按钮取 CDN 直链（omapX64V<版本>Setup.exe）；安装包是厂商自制外壳、未确认静默参数，更新时会弹出官方安装向导，所以不参与自动更新。"
}
```

## 4d. 果核看图（SPA 站点的下载 JSON 接口 + 无扩展名下载地址）

- 官网 `https://pic.ghxi.com/` 是 Vite SPA；从页面脚本里找到 API 基址 `https://rj.lovestu.com`，下载接口 `https://rj.lovestu.com/download/gh_view` 返回 JSON：`files[0].name` 是 `GuoheView_v3.6.0.141-安装包.exe`（含完整版本号），`files[0].url` 是 `/api/v1/release-files/269/download`。
- 下载地址不带 `.exe` 后缀但直接返回 PE 文件；引擎会自动补本地文件名 `.exe`。NSIS 安装包 `/S` 静默，签名有效，文件版本 3.6.0.141。
- 注册表名 `GuoheView`（不是中文名），发布者 `果核剥壳`。

```json
{
  "id": "guoheview",
  "name": "果核看图",
  "homepage": "https://pic.ghxi.com/",
  "pageUrl": "https://rj.lovestu.com/download/gh_view",
  "versionRegex": "\"name\"\\s*:\\s*\"GuoheView_v([\\d.]+)-安装包\\.exe\"",
  "downloadRegex": "\"name\"\\s*:\\s*\"GuoheView_v[\\d.]+-安装包\\.exe\"\\s*,\\s*\"url\"\\s*:\\s*\"(https:[^\"]+)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^GuoheView$",
  "detectPublisher": "果核剥壳",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "官网下载接口（JSON）：从安装包文件名 GuoheView_v3.6.0.141-安装包.exe 取完整版本号，下载地址是同一文件条目的 url；NSIS 安装包，/S 静默；注册表显示名为 GuoheView、发布者 果核剥壳。"
}
```

## 4e. 华为家庭存储（下载跳转 → zip 包 → 内层 NSIS exe）

- 服务页 `https://consumer.huawei.com/cn/support/memo-space/` 里有 `版本：3.0.3.386` 和下载按钮 `https://consumer-tkb.huawei.com/weknow/servlet/download/public?contextNo=W00044110&view=true`。
- 这个地址 302 到 `consumer-tkbdownload.huawei.com/...`，落地是约 140 MB 的 zip（`MemoSpace_Setup_3.0.3.386_x64/MemoSpace_Setup_3.0.3.386.exe` + `.asc` 签名文件）。
- 引擎会自动解压 zip、选最大的 exe、对它验签（华为签名有效）并按 `/S` 静默安装；`installerType` 仍填 `exe`。
- 注意 `probe_site.py --probe` 对这类 140 MB 跳转只会取 2 字节，能报落地 Content-Length/文件名；`--download-check` 会完整下载并验证内层 exe。

```json
{
  "id": "huaweimemospace",
  "name": "华为家庭存储",
  "homepage": "https://consumer.huawei.com/cn/support/memo-space/",
  "pageUrl": "https://consumer.huawei.com/cn/support/memo-space/",
  "versionRegex": "版本[：:]\\s*([\\d.]+)",
  "downloadRegex": "href=\"(https://consumer-tkb\\.huawei\\.com/weknow/servlet/download/public\\?contextNo=W00044110[^\"]*)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^华为家庭存储$",
  "detectPublisher": "Huawei Technologies",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "华为官网服务页：版本号取自「版本：3.0.3.386」，下载按钮指向官方跳转，落地是约 140 MB 的 zip（内含 NSIS 安装程序 MemoSpace_Setup_x.y.z.exe）；引擎会自动解压压缩包、校验内层安装程序签名后静默安装。"
}
```

## 4f. WeGame（PC 客户端版本在腾讯软件中心页 + 固定在线引导安装器 + 注册表缺版本号）

- 官网 `https://www.wegame.com.cn/home/` 是 JS 渲染；官方配置 `https://wegame.gtimg.com/bin_res/ossjson/wegame_home_configs.js` 只有 `WeGameMiniLoader.std.x.y.z.exe`（引导器版本，不等于客户端版本）。
- 版本号改从腾讯软件中心页面 `https://pc.qq.com/detail/1/detail_23761.html` 的版本栏提取；下载用固定 `downloadUrl` 指向官方引导器（6.9 MB，NSIS，签名有效）。
- 注册表 `DisplayName=WeGame` 没有 `DisplayVersion` → 引擎回退读 `detectFile` `%ProgramFiles(x86)%\WeGame\WeGame.exe` 文件版本（6.7.5.11133）。
- 引导器会弹向导并在线下载客户端，`silentArgs=""`、`autoUpdate=false`。Winget 未收录 WeGame。

```json
{
  "id": "wegame",
  "name": "WeGame",
  "homepage": "https://www.wegame.com.cn/home/",
  "pageUrl": "https://pc.qq.com/detail/1/detail_23761.html",
  "versionRegex": "sys-info-value[^>]*>\\s*([\\d.]+)\\s*</div>\\s*<div class=\"sys-info-desc\">\\s*版本",
  "downloadRegex": "",
  "downloadUrl": "https://dldir1.qq.com/tgc/wegame/miniloader/WeGameMiniLoader.std.7.06.27.1446.exe",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "^WeGame$",
  "detectPublisher": "WeGame",
  "detectFile": "%ProgramFiles(x86)%\\WeGame\\WeGame.exe",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": false,
  "enabled": true,
  "notes": "版本号取自腾讯软件中心（pc.qq.com）的 WeGame 页面；下载地址固定为官网配置里的在线引导安装器 WeGameMiniLoader（它会在线拉取最新客户端，自身版本号与客户端不同，所以版本对比只看 pc.qq.com）。注册表没有 DisplayVersion，改用 WeGame.exe 的文件版本识别。安装器会弹出向导并在线下载客户端，所以不参与自动更新。"
}
```

## 4g. DirectX Repair 增强版（蓝奏云单文件分享 + 7z 绿色包 + `portable`）

- 蓝奏云分享 `https://zhangyue667.lanzouh.com/DirectXRepairEnhanced`（无需登录、无提取码）；`probe_site.py <链接>` 会列出唯一文件 `DirectX_Repair(Enhanced_Edition).7z`（约 139 MB）。
- 文件名没有版本号 → `versionRegex` 留空；首次检查下载压缩包、用内置 `7zr.exe` 解出 `DirectX Repair.exe` 读版本（当前 4.5.0.39329，签名有效），按文件指纹缓存（文件 ID + 名称 + 大小），文件没变不重复下载。
- `installerType: portable` + `installDir: {portableDir}\DirectXRepair`：更新时解压、挑层级最浅的 exe、验签，不写注册表；可以自动更新。
- 已装检测避开注册表里 mefcl 安装版「DirectX Repair」：`detectNameRegex` 写 `^DirectX_Repair\(Enhanced_Edition\)$`（不会命中注册表名字）+ `detectFile` 指向解压目录下的主程序。注意 1.5.0 起单个外层文件夹会自动展开，所以 `detectFile` 是 `{portableDir}\DirectXRepair\DirectX Repair.exe`，不再带 `DirectX_Repair(Enhanced_Edition)\` 这层。

```json
{
  "id": "directxrepair",
  "name": "DirectX Repair（增强版绿色包）",
  "homepage": "https://zhangyue667.lanzouh.com/DirectXRepairEnhanced",
  "pageUrl": "https://zhangyue667.lanzouh.com/DirectXRepairEnhanced",
  "versionRegex": "",
  "downloadRegex": "",
  "downloadUrl": "",
  "installerType": "portable",
  "silentArgs": "",
  "detectNameRegex": "^DirectX_Repair\\(Enhanced_Edition\\)$",
  "detectPublisher": "",
  "detectFile": "{portableDir}\\DirectXRepair\\DirectX Repair.exe",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "DirectX_Repair\\(Enhanced_Edition\\)\\.7z$",
  "installDir": "{portableDir}\\DirectXRepair",
  "elevate": false,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "蓝奏云分享（无需登录）：这是作者原版的绿色增强包。分享里是 DirectX_Repair(Enhanced_Edition).7z；文件名没有版本号，首次检查会下载一次（约 139 MB）并在临时目录解出主程序读取版本（当前 4.5.0.39329），文件不变时不再重复下载。更新时解压到 {portableDir}\\DirectXRepair，外层文件夹「DirectX_Repair(Enhanced_Edition)」会展开，主程序直接是 DirectX Repair.exe（校验数字签名有效）。显示名正则故意写成带下划线的形式，避免和注册表里 mefcl 安装的旧版「DirectX Repair」混淆。"
}
```

## 4h. GRLPackage（123 云盘文件夹分享 + 文件名取版本 + 登录 Token）

- 123 云盘分享 `https://1847923186.share.123pan.cn/123pan/K4u3vd-7cc0A?notoken=1`：`probe_site.py` 列出 `GRLPackage` 文件夹里的 9 个历史版本（`GRLPackage_7.2.26.0623_mefcl.exe` … `7.12.26.1209`，约 1.93 GB 最新）。
- `netdiskFile: ^GRLPackage_[\d.]+_mefcl\.exe$` 挑出目标文件（多个匹配时按名字里的数字版本号选最大）；`versionRegex: GRLPackage_([\d.]+)_mefcl\.exe$` 从文件名取版本，所以检查只是匿名列目录（很快、不需要登录）。
- **下载**需要 123 云盘登录 Token：在 WingetMate「设置 → 网盘账号」登录（`user.123pan.cn/api/user/sign_in`，只保存返回的 JWT）或粘贴 `authorToken`；引擎用 `auth-key`/`auth-value` 签名头调 `www.123865.com/b/api/share/download/info`，解码 `download-v2?params=` 的 base64 地址并跟随 `redirect_url`，下载带 `Referer: https://yun.123pan.cn/`。未登录时 `add_rule.py --download-check` 会明确报“需要登录”。
- 这是网友 mefcl 打包的运行库合集（非微软官方），不支持静默参数、不写注册表 → `autoUpdate=false`，状态一直是 `not_installed`；签名未核实 → `requireSignature=false`。

```json
{
  "id": "grlpackage",
  "name": "GRLPackage（微软运行库合集）",
  "homepage": "https://1847923186.share.123pan.cn/123pan/K4u3vd-7cc0A?notoken=1",
  "pageUrl": "https://1847923186.share.123pan.cn/123pan/K4u3vd-7cc0A?notoken=1",
  "versionRegex": "GRLPackage_([\\d.]+)_mefcl\\.exe$",
  "downloadRegex": "",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "^GRLPackage$",
  "detectPublisher": "",
  "detectFile": "",
  "netdisk": "pan123",
  "netdiskPwd": "",
  "netdiskFile": "^GRLPackage_[\\d.]+_mefcl\\.exe$",
  "installDir": "",
  "elevate": true,
  "requireSignature": false,
  "autoUpdate": false,
  "enabled": true,
  "notes": "123 云盘分享（网友 mefcl 打包的微软运行库合集，非微软官方）：文件夹里有 9 个历史版本，按文件名正则挑出版本号最大的 GRLPackage_<版本>_mefcl.exe（当前 7.12.26.1209，约 1.93 GB）。下载前需要在「设置 → 网盘账号」登录 123 云盘；安装程序不支持静默参数、也不会在注册表登记，所以未开启自动更新、状态会一直显示“可安装”。安装文件未做签名校验（未取得样本核实签名）。"
}
```

## 4i. HEU KMS Activator（GitHub Releases + RAR 绿色包 + 标记文件检测）

- GitHub 仓库 `zbezj/HEU_KMS_Activator`，`pageUrl` 用 Releases API：`tag_name` 取版本（当前 `65.0.1`），`browser_download_url` 精确取 `.rar` 资产（同页还有 `.iso`，别抓错）。
- 资产 `HEU_KMS_Activator_v65.0.1.rar`（4.9 MB）由 `archive_kind` 识别为 rar，用系统自带 `%SystemRoot%\System32\tar.exe`（bsdtar）解压；内层 `HEU_KMS_Activator_v65.0.1.exe`（UPX、无 Authenticode 签名；SHA-256 `b5888345…` 与发布说明一致）→ `requireSignature=false`。
- `installerType: portable` + `installDir: {portableDir}\HEUKMSActivator`；exe 文件名带版本号、也不写注册表 → **`detectNameRegex` / `detectFile` 都留空**，装完后按解压目录的 `.wingetmate-portable.json` 标记判断已装版本（`portable` 规则允许留空检测字段）。
- GitHub 下载在该网络环境较慢（5 MB 约 2–4 分钟），`--download-check` 要耐心等；`check` 只读 API，很快。

```json
{
  "id": "heukms",
  "name": "HEU KMS Activator（Windows 激活工具）",
  "homepage": "https://github.com/zbezj/HEU_KMS_Activator",
  "pageUrl": "https://api.github.com/repos/zbezj/HEU_KMS_Activator/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/zbezj/HEU_KMS_Activator/releases/download/[^\"]+?\\.rar)\"",
  "downloadUrl": "",
  "installerType": "portable",
  "silentArgs": "",
  "detectNameRegex": "",
  "detectPublisher": "",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "{portableDir}\\HEUKMSActivator",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub 官方仓库 zbezj/HEU_KMS_Activator 的 Releases API：tag_name 取版本（当前 65.0.1），资产里的 .rar 绿色包（约 5 MB）用系统自带 tar.exe 解压到 {portableDir}\\HEUKMSActivator。作者不签数字签名（exe 还是 UPX 压缩的），故关闭签名校验；解压出的 HEU_KMS_Activator_v65.0.1.exe 的 SHA-256 与发布说明一致（B5888345…）。exe 文件名带版本号、也不写注册表，已装版本靠 WingetMate 解压时写的 .wingetmate-portable.json 标记判断。运行后点“开始”即可激活（属于第三方 KMS 激活工具，仅限个人测试，请支持正版）。"
}
```

## 4j. Windows11轻松设置（蓝奏云文件夹新样式 + 文件名版本≠文件版本 + 外层文件夹展开）

- 蓝奏云文件夹分享 `https://www.lanzouk.com/b0czova5i`（无需提取码）：页面是 1.5.0 新支持的 `/filemoreajax.php?file=<fid>` 样式，POST 也会先返回 `acw_sc__v2` 校验页；`probe_site.py <链接>` 现在能正常列出 15 个历史 zip。
- `netdiskFile: windows11\s*轻松设置_[\d.]+.*\.zip$` 挑出版本号最大的 `windows11轻松设置_1.14(20261205).zip`（约 0.37 MB）；文件名里的 `1.14` 与 exe 文件版本 `1.1.4.0` 写法不一致 → **不填 `versionRegex`**，首次检查下载 zip、解出 exe 读 PE 版本（1.1.4.0），之后按文件指纹缓存。
- zip 根目录有广告 `J搜索….url`、`爱纯净官网.url`、`爱纯净微信公众号.jpg`，真正内容在 `windows11轻松设置_1.14(20261205)/` 里：外层文件夹展开后装进 `{portableDir}\Win11EasySet` 的只有 `Windows11轻松设置.exe`、`data\`、`更新日志.txt`；`detectFile` 写展开后的路径。
- .NET Framework 4.8.1 WinForms、无数字签名 → `requireSignature=false`，`elevate=false`（由程序自己请求 UAC）。

```json
{
  "id": "win11easyset",
  "name": "Windows11轻松设置",
  "homepage": "https://www.lanzouk.com/b0czova5i",
  "pageUrl": "https://www.lanzouk.com/b0czova5i",
  "versionRegex": "",
  "downloadRegex": "",
  "downloadUrl": "",
  "installerType": "portable",
  "silentArgs": "",
  "detectNameRegex": "",
  "detectPublisher": "",
  "detectFile": "{portableDir}\\Win11EasySet\\Windows11轻松设置.exe",
  "netdisk": "lanzou",
  "netdiskPwd": "",
  "netdiskFile": "windows11\\s*轻松设置_[\\d.]+.*\\.zip$",
  "installDir": "{portableDir}\\Win11EasySet",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "蓝奏云文件夹分享（无需提取码）：里面有 15 个历史版本 zip，按文件名正则挑版本号最大的 windows11轻松设置_1.14(20261205).zip（约 0.37 MB）。这是 .NET Framework 4.8.1 绿色小工具（作者不签数字签名），首次检查会下载 zip 并在临时目录解出 exe 读文件版本（1.1.4.0，与文件名里的 1.14 写法不同，所以不填版本号正则，按文件版本比较），文件没变不会重复下载。zip 根目录夹带的广告 .url / .jpg 不会被安装；外层带版本号的文件夹会展开，直接解压到 {portableDir}\\Win11EasySet，主程序 Windows11轻松设置.exe（需要管理员权限的操作由它自己弹 UAC）。"
}
```

## 4k. 右键小守卫 RightClickGuardian（GitHub Releases + 单 exe zip + `detectFile`）

- GitHub 仓库 `linzifeng07/RightClickGuardian`（MIT），Releases API 取 `tag_name`（`v1.1.0` → `1.1.0`）与资产 `RightClickGuardian-v1.1-win-x64.zip`（82 KB）。
- zip 顶层就是 `右键小守卫.exe`（文件版本 `1.1.0.0`）+ `使用说明.txt`，不会触发外层文件夹展开；`installerType: portable` + `installDir: {portableDir}\RightClickGuardian`，`detectFile` 读 exe 文件版本。
- .NET（mscoree）程序、无数字签名 → `requireSignature=false`；winget 未收录（注意 msstore 里的 `RightClickMate` 是另一个软件）。

```json
{
  "id": "rightclickguardian",
  "name": "右键小守卫（右键菜单管理）",
  "homepage": "https://github.com/linzifeng07/RightClickGuardian",
  "pageUrl": "https://api.github.com/repos/linzifeng07/RightClickGuardian/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/linzifeng07/RightClickGuardian/releases/download/[^\"]+?\\.zip)\"",
  "downloadUrl": "",
  "installerType": "portable",
  "silentArgs": "",
  "detectNameRegex": "",
  "detectPublisher": "",
  "detectFile": "{portableDir}\\RightClickGuardian\\右键小守卫.exe",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "{portableDir}\\RightClickGuardian",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub 官方仓库 linzifeng07/RightClickGuardian（MIT 协议）的 Releases API：tag_name 取版本（当前 v1.1.0），资产 RightClickGuardian-v1.1-win-x64.zip（约 80 KB）解压到 {portableDir}\\RightClickGuardian，主程序“右键小守卫.exe”（.NET Framework 程序，作者不签数字签名，故关闭签名校验）。zip 里只有 exe 和“使用说明.txt”；已装版本读取 exe 文件版本（1.1.0.0）。"
}
```

## 4l. BatteryHub 无线设备电量监控（GitHub Releases + 自制向导 /S 静默 + 按用户安装）

- GitHub 仓库 `ferloom/Wireless-Device-Battery-Monitor`（程序名 BatteryHub，Rust 重写版，GPL-3.0），Releases API：`tag_name` 取版本（当前 `2.9`），资产 `BatteryHub-Taskbar-Setup-v2.9.exe`（x64，约 5 MB）+ `SHA256SUMS.txt`；下载正则写成 `…/BatteryHub-Taskbar-Setup-v[\d.]+\.exe`，以后同时挂 `-arm64.exe` 资产也不会选错。
- 自制 Win11 风格安装向导（不是 NSIS/Inno）：CLI 见官方 README 与 `installer/src/setup.rs` 的 `parse_opts` / `run_silent` —— `/S` 静默并自动判断安装/更新/重装（**不要**加 `/install` 或 `/update`，否则未安装/已安装的另一种情况会报 “Nothing to update: not installed.”），`/nolaunch` 装完不启动、`/nonotify` 不弹提示 → `silentArgs: /S /nolaunch /nonotify`。
- 按用户安装：程序在 `%LOCALAPPDATA%\Programs\BatteryHub\Taskbar\batteryhub-taskbar.exe`，卸载项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\BatteryHub Taskbar`（显示名 `BatteryHub Taskbar`、发布者 `ferloom`，本机旧版 2.3.1 → 可更新 2.9）→ `elevate=false`，`detectPublisher: ferloom`。
- 安装包没有 Authenticode 签名 → `requireSignature=false`；官方 Release 附 `SHA256SUMS.txt`，实测 2.9 安装包 SHA-256 `4d7fee280aea7473…` 与之一致。程序自带“自动检查更新/静默更新”开关，与本规则不冲突。winget 未收录。

```json
{
  "id": "batteryhub",
  "name": "BatteryHub（无线设备电量监控）",
  "homepage": "https://github.com/ferloom/Wireless-Device-Battery-Monitor",
  "pageUrl": "https://api.github.com/repos/ferloom/Wireless-Device-Battery-Monitor/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/ferloom/Wireless-Device-Battery-Monitor/releases/download/[^\"]+/BatteryHub-Taskbar-Setup-v[\\d.]+\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/S /nolaunch /nonotify",
  "detectNameRegex": "^BatteryHub Taskbar$",
  "detectPublisher": "ferloom",
  "detectFile": "%LOCALAPPDATA%\\Programs\\BatteryHub\\Taskbar\\batteryhub-taskbar.exe",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub 官方仓库 ferloom/Wireless-Device-Battery-Monitor（BatteryHub，GPL-3.0，Rust 重写版）的 Releases API：tag_name 取版本（当前 2.9），下载 x64 安装器 BatteryHub-Taskbar-Setup-v2.9.exe（约 5 MB；正则排除了 -arm64 资产）。安装器是作者自制的 Win11 风格向导，支持命令行 /S（静默，自动判断安装/更新/重装）、/nolaunch（装完不启动）、/nonotify（不弹“更新完成”通知），按用户安装（%LOCALAPPDATA%\\Programs\\BatteryHub\\Taskbar），不需要管理员权限，所以关闭提权。安装包没有 Authenticode 签名（关闭验签），但 Release 里附有 SHA256SUMS.txt，下载的 2.9 安装包 SHA-256 4d7fee28… 与之一致。注册表 HKCU 卸载项名为 BatteryHub Taskbar、发布者 ferloom（本机装的是旧版 2.3.1 → 可更新到 2.9）；程序另有内置的“自动检查更新/静默更新”开关，两者不冲突。"
}
```

## 4l. 捷传（GitCode Releases API + 自制 WPF 向导 + CloudWAF UA 坑）

- 官网下载页 `biandangroup.com/#/jiechuan` 是 SPA 外壳，真正数据在官方接口：页面脚本优先 `update.biandangroup.com/v1/apps/jiechuan/releases/latest`（响应带 `app_id` 校验），回退 GitCode `api.gitcode.com/api/v5/repos/biandangroup/JCTP/releases/latest`（JSON 结构与 GitHub Releases 几乎一致，多一个 `release_status`）。规则选官方更新接口 `update.biandangroup.com/v1/apps/jiechuan/releases/latest`（下载页脚本首选的接口，响应带 `app_id` 校验）——**不要选 GitCode API**：它对同 IP 限流很紧，一小时内十几次调用就 429（2026-12-22 实测连续 8 分钟 429）。
- `versionRegex` 取 `tag_name`（`v2.5.1` → `2.5.1`）；`downloadRegex` 要求 `browser_download_url` 是 `gitcode.com/.../download/<tag>/Jie[Cc]huan-<版本>.<构建号>-win-x64.exe`，同页的 Android APK（`JieChuan-...-android-...apk`）与 source 压缩包都被排除。
- 安装器是自制 WPF「Installer-Motion」向导（`current\jiechuan.exe` + `Uninstall.exe` 布局，旧版自动识别升级并保留配置），README 只写「双击按窗口提示安装」→ 无静默参数：`silentArgs` 留空、`autoUpdate=false`。
- 按用户安装（`%LOCALAPPDATA%\Programs\Jiechuan`，HKCU 卸载项「捷传」/「南京扁担软件有限公司」，本机旧版 2.3.2 → 可更新 2.5.1）→ `elevate=false`；无 Authenticode 签名 → `requireSignature=false`；官方 README 与 Release API 都给 SHA-256，实测 `597b384d…` 一致。
- **大坑：GitCode 文件 CDN（CloudWAF）对浏览器 UA 返回 HTTP 418**（HTML 拦截页）。程序 1.7.0 起 `net.UA` 用朴素 `WingetMate/1.7 (Windows NT 10.0; Win64; x64)` 才能下载；GitCode API 的 JSON 读取不受 UA 影响。

```json
{
  "id": "jiechuan",
  "name": "捷传（Jevylo Drop）",
  "homepage": "https://www.biandangroup.com/#/jiechuan",
  "pageUrl": "https://api.gitcode.com/api/v5/repos/biandangroup/JCTP/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://gitcode\\.com/biandangroup/JCTP/releases/download/[^\"]+/Jie[Cc]huan-[\\d.]+\\.\\d+-win-x64\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "^捷传$",
  "detectPublisher": "扁担",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": false,
  "enabled": true,
  "notes": "官网下载页（biandangroup.com/#/jiechuan）的 Windows 客户端，正式发布仓在 GitCode biandangroup/JCTP（README 说同时作为应用内更新源）。规则读 GitCode Releases API：tag_name 取版本（当前 v2.5.1），browser_download_url 只挑 Windows x64 安装包 Jiechuan-<版本>.<构建号>-win-x64.exe（约 28 MB；同页还有 Android APK 和源码包，正则排除了）。安装器是作者自制的 WPF「Installer-Motion」向导（可选择安装位置、旧版自动识别升级并保留配置），README 只说明双击按向导安装，没有静默参数，所以更新时弹出向导、不参与自动更新。按用户安装到 %LOCALAPPDATA%\\Programs\\Jiechuan（HKCU 卸载项，不需要管理员，elevate=false）。安装包没有 Authenticode 签名（requireSignature=false），官方 README 和 Release API 都给了 SHA-256，实测一致（597b384d…）。程序自身也内置了检查更新/应用内更新。"
}
```

## 4m. 赫思CAD工具（官网固定地址在线安装器 + 假版本号注册表 + detectFile）

- 官网首页「CAD通用工具（赫思CAD工具商店）」区块挂的就是固定地址 `https://hesicad.dwg.cn/HST/Install2025/setup/HesiCAD_Setup.exe`（HTML 里写成 `https:///hesicad.dwg.cn/...` 三斜杠，`urljoin` 能修好，但直接填固定地址更稳）。1.8 MB 的 .NET/WPF 在线安装器，Authenticode 签名有效 → `requireSignature=true`。
- 页面不显示版本号 → `versionRegex` / `downloadRegex` 都留空，`downloadUrl` 固定；引擎每次检查下载安装器读文件版本（当前 26.2.26.0）。
- 注册表 HKCU 卸载项「赫思CAD工具」的 `DisplayVersion` 恒为 `2.0`（写死的假版本）→ **`detectNameRegex` / `detectPublisher` 都留空**，只用 `detectFile`：`%LOCALAPPDATA%\HesiSoft\HesiCAD Tools\HesiCAD_Setup.exe`（安装器装完会把自己复制进安装目录作 ModifyPath，实测 SHA-256 与官网下载一致 `fc25d3c0…`）。
- 自制 WPF 向导（无公开静默参数）→ `silentArgs` 留空、`autoUpdate=false`；按用户安装 → `elevate=false`。

```json
{
  "id": "hesicad",
  "name": "赫思CAD工具（CAD通用工具商店）",
  "homepage": "https://www.hesicad.com/",
  "pageUrl": "https://www.hesicad.com/",
  "versionRegex": "",
  "downloadRegex": "",
  "downloadUrl": "https://hesicad.dwg.cn/HST/Install2025/setup/HesiCAD_Setup.exe",
  "installerType": "exe",
  "silentArgs": "",
  "detectNameRegex": "",
  "detectPublisher": "",
  "detectFile": "%LOCALAPPDATA%\\HesiSoft\\HesiCAD Tools\\HesiCAD_Setup.exe",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "elevate": false,
  "requireSignature": true,
  "autoUpdate": false,
  "enabled": true,
  "notes": "官网首页「CAD通用工具（赫思CAD工具商店）」里的赫思CAD安装程序（在线安装器，1.8 MB，固定地址 https://hesicad.dwg.cn/HST/Install2025/setup/HesiCAD_Setup.exe）。页面不显示版本号，规则不填版本号正则：每次检查下载这个 1.8 MB 安装器并读文件版本（当前 26.2.26.0，数字签名有效）。安装器是作者自制的 WPF 向导（可选择室内设计版等），没有公开的静默参数，所以更新时弹出向导（不参与自动更新）。按用户安装到 %LOCALAPPDATA%\\HesiSoft\\HesiCAD Tools（注册表 HKCU 的「赫思CAD工具」显示版本固定写 2.0，不能用来比版本）；已装版本改读安装目录里那份 HesiCAD_Setup.exe 的文件版本（装完安装器会把自己复制进去，当前 26.2.26.0）。"
}
```

## 4n. 云析 YunX-Desktop（GitHub Releases + Inno Setup .iss 源码定参数）

- GitHub 仓库 `tidain/YunX-Desktop`（AGPL-3.0，就是 1.4.0 网盘支持参考的项目）：Releases API 取 `tag_name`（当前 `v1.3.4`）与 `YunX-Desktop-setup-<版本>.exe`（约 205 MB）；同页还有 `YunX-Desktop-v<版本>-win64-portable.zip`，下载正则只挑 setup exe。
- 安装器参数从仓库源码确认（`installer/YunX-Desktop.iss`）：Inno Setup 6、`PrivilegesRequired=lowest` → 按用户装到 `%LOCALAPPDATA%\Programs\YunX-Desktop`（`elevate=false`）、HKCU 卸载项显示名「云析」/ 发布者「YunX-Desktop」、Inno 标准静默参数 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`（`autoUpdate=true`）。
- 构建脚本（`installer-package.ps1`）里没有签名步骤 → 无 Authenticode 签名，`requireSignature=false`。GitHub API 资产带 `digest`（sha256），可以在不下载的情况下留档。
- GitHub 直连在部分网络很慢（约 30 KB/s），205 MB 的 `--download-check` 没跑完整包——`check` 与参数照常可用，如实说明即可。

```json
{
  "id": "yunxdesktop",
  "name": "云析（YunX-Desktop 网盘下载器）",
  "homepage": "https://github.com/tidain/YunX-Desktop",
  "pageUrl": "https://api.github.com/repos/tidain/YunX-Desktop/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/tidain/YunX-Desktop/releases/download/[^\"]+/YunX-Desktop-setup-[\\d.]+\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART",
  "detectNameRegex": "^云析$",
  "detectPublisher": "YunX-Desktop",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub 官方仓库 tidain/YunX-Desktop（AGPL-3.0）的 Releases API：tag_name 取版本（当前 1.3.4），只选 Inno Setup 安装包 YunX-Desktop-setup-1.3.4.exe（约 205 MB；同页还有 portable zip，正则排除了）。安装器用仓库里的 installer/YunX-Desktop.iss 通过 Inno Setup 6 编译：PrivilegesRequired=lowest（按用户安装到 %LOCALAPPDATA%\\Programs\\YunX-Desktop，不需要管理员，elevate=false），注册表 HKCU 卸载项显示名「云析」、发布者「YunX-Desktop」，支持 Inno 标准静默参数 /VERYSILENT /SUPPRESSMSGBOXES /NORESTART（可参与自动更新）。构建脚本里没有签名步骤，安装包没有 Authenticode 签名（requireSignature=false）。"
}
```

## 4m. 海克斯大乱斗助手（GitHub Releases：latest 缺资产时锚定带资产的 release）

- 官网 aramhex.com 在本网络 TLS 握手持续失败（疑似被墙）——数据源改用 GitHub 官方仓库 `czgreat/aramhex`（MIT，130 星）的 releases 列表 API，不依赖官网。
- **版本号与下载地址都锚定「最新一个真的带 AramHex-Setup 资产」的 release**：作者 latest release 有时忘传资产（1.3.2/1.3.1 资产为空，只有 1.3.0 有）；`versionRegex` 直接从资产 URL 里提版本（`releases/download/v?([\\d.]+)/AramHex-Setup-…`），保证「版本号=下载包版本」不串位。pageUrl 用 `releases?per_page=10` 而不是 `releases/latest`。
- 安装方式照抄仓库 `packaging/LolHex.iss`：Inno Setup、`PrivilegesRequired=lowest`（按用户装 `%LOCALAPPDATA%\\Programs\\AramHex`、HKCU 卸载项）、无签名 → `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` + `elevate=false` + `requireSignature=false`；`CloseApplications=force` 会先关运行中的程序。
- 本机已装 1.3.2（官网下载）> 带资产的 1.3.0 → 显示「已是最新」；等 1.3.3+ 传了资产即可正常更新。同页 Portable zip（135 MB）被正则排除。

```json
{
  "id": "aramhex",
  "name": "海克斯大乱斗助手",
  "homepage": "https://aramhex.com",
  "pageUrl": "https://api.github.com/repos/czgreat/aramhex/releases?per_page=10",
  "versionRegex": "\"browser_download_url\"\\s*:\\s*\"https://github\\.com/czgreat/aramhex/releases/download/v?([\\d.]+)/AramHex-Setup-[\\d.]+\\.exe\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/czgreat/aramhex/releases/download/[^\"]+?/AramHex-Setup-[\\d.]+\\.exe)\"",
  "downloadUrl": "",
  "installerType": "exe",
  "silentArgs": "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART",
  "detectNameRegex": "^海克斯大乱斗助手$",
  "detectPublisher": "czgreat",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub 官方仓库 czgreat/aramhex（MIT，130 星）的 Releases：安装器是 Inno Setup（仓库 packaging/LolHex.iss，AppId 与注册表一致）。**版本号取「最新一个带 AramHex-Setup 安装包资产」的 release**（pageUrl 用 releases 列表 API，versionRegex 从资产 URL 里提版本）——因为作者的 latest release 可能没传资产（1.3.2/1.3.1 的资产是空的，只有 1.3.0 传了），如果取 latest 的 tag 会出现「版本显示 1.3.2 但下载的是 1.3.0 安装包」的错位。官网 aramhex.com 在本网络环境 TLS 握手持续失败（疑似被墙），规则的数据源用 GitHub API，不依赖官网。安装器 Inno 标准静默参数 /VERYSILENT /SUPPRESSMSGBOXES /NORESTART；PrivilegesRequired=lowest 按用户安装到 %LOCALAPPDATA%\\Programs\\AramHex（HKCU 卸载项「海克斯大乱斗助手」发布者 czgreat，不需要管理员，elevate=false）；安装器/主程序无 Authenticode 签名（requireSignature=false）；CloseApplications=force 会先关闭运行中的程序。本机已装 1.3.2（官网下载的安装版），比 GitHub 上带资产的 1.3.0 新，会显示「已是最新」，等 1.3.3+ 传了资产即可正常更新。"
}
```

## 4n. WorkMami（Tauri 绿色单文件：portable 规则装单个 .exe）

- 官网 workmami.majiabin.com 持续握手失败（疑似被墙/服务器在国外）——数据源用 GitHub 发布仓 `majiabin2020/WorkMami-Release`（作者自己的 installer binaries 仓）的 `releases/latest` API：`tag_name` 取版本（当前 0.1.6），正则只挑 `WorkMami_<版本>_win_x64.exe`（约 10.5 MB；同页 dmg×2/deb 排除）。
- 发布的是 **Tauri 绿色单文件应用**：文件里没有 `Nullsoft`/`Inno` 标记，不是安装器（源码仓 ForgetiExistence/WorkMami 的 tauri.conf.json `targets: all`，但发布仓只有这个改名过的单 exe）→ `installerType=portable` + `installDir`，**1.8.3 起 portable 支持下载产物就是单个 .exe 绿色程序**（校验 MZ 魔数/可选验签后直接放进目录并写 `.wingetmate-portable.json`，更新时自动替换旧版本号 exe）。
- exe 文件名带版本号 → `detectNameRegex`/`detectFile` 都留空（portable 允许），按标记判断已装版本。
- 无 Authenticode 签名 → `requireSignature=false`；GitHub API 资产自带官方 `sha256` digest，实测下载一致（`b1b706ae…`）。
- GitHub 限速（~18 KB/s）时 10 MB 也要几分钟；下载中途断线会被 1.8.3 的「Content-Length 校验」拦下（报 `下载不完整`），不会再把半截文件当有效安装包。

```json
{
  "id": "workmami",
  "name": "WorkMami",
  "homepage": "https://workmami.majiabin.com",
  "pageUrl": "https://api.github.com/repos/majiabin2020/WorkMami-Release/releases/latest",
  "versionRegex": "\"tag_name\"\\s*:\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\"\\s*:\\s*\"(https://github\\.com/majiabin2020/WorkMami-Release/releases/download/[^\"]+?/WorkMami_[\\d.]+_win_x64\\.exe)\"",
  "downloadUrl": "",
  "installerType": "portable",
  "silentArgs": "",
  "detectNameRegex": "",
  "detectPublisher": "",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "{portableDir}\\WorkMami",
  "elevate": false,
  "requireSignature": false,
  "autoUpdate": true,
  "enabled": true,
  "notes": "官网 workmami.majiabin.com 在本网络环境持续握手失败（疑似被墙或服务器在国外），规则的数据源用 GitHub 发布仓 majiabin2020/WorkMami-Release（作者自己的 installer binaries 仓）：Releases API 的 tag_name 取版本（当前 v0.1.6），browser_download_url 只挑 Windows x64 的 WorkMami_<版本>_win_x64.exe（约 10.5 MB；同页还有 macOS dmg 和 Linux deb，正则排除了）。发布的是 **Tauri 绿色单文件应用**（无 NSIS/Inno 安装器标记，双击即用；源码仓 ForgetiExistence/WorkMami 的 tauri.conf.json targets=all，但发布仓只有这个改名过的单 exe），所以 installerType=portable + installDir={portableDir}\\WorkMami——1.8.3 起 portable 规则支持「下载产物就是单个 .exe 绿色程序」，会校验后直接放进目录并写标记文件。exe 文件名带版本号 → 两个检测字段都留空，按解压目录标记判断已装版本。无 Authenticode 签名（requireSignature=false），但 GitHub API 资产自带官方 sha256 digest，实测下载的 0.1.6（b1b706ae…）与之一致。"
}
```

## 4o. 绝区零（`external` 外部启动器管理：只跟踪版本，更新时打开米哈游启动器）

- 官网 `https://zzz.mihoyo.com/` 是活动页（puzzle）生成的新版首页，`/main/` 是旧 Nuxt 页；两者都没有游戏本体直链。截图里的「PC下载」按钮走官方 `download_porter` 接口：`https://api-takumi.mihoyo.com/event/download_porter/link/nap_cn/official/pc_gw` → 302 到 `https://autopatchcn.juequling.com/.../zzz_default_ldy_pc/ZenlessZoneZero_setup_202610281415.exe`（约 215 MB，Authenticode 有效）。
- **坑：这个 setup 是米哈游启动器（HoYoPlay）安装器**，文件版本 `1.20.1.392` 正好等于本机已装的「米哈游启动器 1.20.1.392」；它装完只会给你启动器，绝区零本体约 80 GB（10 个分卷 zip，`*.zip.001…`）由启动器自己下载与增量更新。所以**不要**写成 `exe` 规则（会出现“版本显示 3.5 却只重装了启动器、游戏版本没变”的假更新）。
- 版本号来源：米哈游启动器官方的 `getGameBranches` 接口（`launcher_id=jGHBHlcOq1` 是国服启动器 ID，取自注册表 `nap_cn_1_1_jGHBHlcOq1_production`）：`https://hyp-api.mihoyo.com/hyp/hyp-connect/api/getGameBranches?launcher_id=jGHBHlcOq1&game_id=nap_cn&language=zh-cn`，`nap_cn` 的 `main.tag` = `3.4.0`。**别用 `getGamePackages`**（实测返回的是旧数据 3.2.0 / predownload 3.3.0）。
- 规则：`installerType=external`、`launcherPath=%ProgramFiles%\miHoYo Launcher\launcher.exe`、`autoUpdate=false`；`downloadRegex`/`downloadUrl` 留空（校验要求 external 必须填 `versionRegex`）；已装检测 `^绝区零$` + 发布者 `miHoYo`（本机 3.4.0 → 已是最新）。点「更新」只打开启动器（找不到就开官网），列表行状态「已打开启动器」，不会假装已更新。

```json
{
  "id": "zzz",
  "name": "绝区零",
  "homepage": "https://zzz.mihoyo.com/",
  "pageUrl": "https://hyp-api.mihoyo.com/hyp/hyp-connect/api/getGameBranches?launcher_id=jGHBHlcOq1&game_id=nap_cn&language=zh-cn",
  "versionRegex": "\"biz\"\\s*:\\s*\"nap_cn\"\\s*\\}\\s*,\\s*\"main\"\\s*:\\s*\\{[^}]*?\"tag\"\\s*:\\s*\"([^\"]+)\"",
  "downloadRegex": "",
  "downloadUrl": "",
  "installerType": "external",
  "silentArgs": "",
  "detectNameRegex": "^绝区零$",
  "detectPublisher": "miHoYo",
  "detectFile": "",
  "netdisk": "",
  "netdiskPwd": "",
  "netdiskFile": "",
  "installDir": "",
  "launcherPath": "%ProgramFiles%\\miHoYo Launcher\\launcher.exe",
  "elevate": false,
  "requireSignature": true,
  "autoUpdate": false,
  "enabled": true,
  "notes": "PC 端由米哈游启动器（HoYoPlay）下载和更新：官网「PC下载」走官方 download_porter 接口（302 到 ZenlessZoneZero_setup_*.exe，约 215 MB，数字签名有效，文件版本 1.20.1.392 其实是启动器版本），装的是启动器而不是游戏本体（本体约 80 GB 分卷）。所以本规则用 external 类型：版本号取官方 getGameBranches 接口（nap_cn 的 main.tag，当前 3.4.0），只跟踪版本；更新时打开 %ProgramFiles%\\miHoYo Launcher\\launcher.exe（找不到就打开官网），在启动器里完成更新后回到 WingetMate 点「检查全部」。"
}
```

## 5. GitHub Releases API（JSON + MSI，PowerShell 7 示例）

- 接口 `https://api.github.com/repos/PowerShell/PowerShell/releases/latest`，JSON 字段 `"tag_name": "v7.7.1"` 与 `"browser_download_url": "https://github.com/PowerShell/PowerShell/releases/download/v7.7.1/PowerShell-7.7.1-win-x64.msi"`。
- MSI 走 `msiexec /i … /qn /norestart`，`silentArgs` 留空即可自动更新；GitHub API 未登录限制 60 次/小时，够个人用。
- 与 winget 的 `Microsoft.PowerShell` 条目重叠，二选一即可。

```json
{
  "id": "powershell7",
  "name": "PowerShell 7（官网规则）",
  "homepage": "https://github.com/PowerShell/PowerShell",
  "pageUrl": "https://api.github.com/repos/PowerShell/PowerShell/releases/latest",
  "versionRegex": "\"tag_name\":\\s*\"v?([\\d.]+)\"",
  "downloadRegex": "\"browser_download_url\":\\s*\"(https://github\\.com/PowerShell/PowerShell/releases/download/[^\"]*?PowerShell-[\\d.]+-win-x64\\.msi)\"",
  "downloadUrl": "",
  "installerType": "msi",
  "silentArgs": "",
  "detectNameRegex": "^PowerShell$",
  "detectPublisher": "Microsoft",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": "GitHub Releases API 示例：正则直接读 JSON；MSI 静默升级。与 winget 的 PowerShell 条目重叠，可停用。"
}
```

## 6. 用固定地址 `{version}` 的模板（下载链接只随版本号变）

```json
{
  "id": "example-app",
  "name": "示例软件",
  "homepage": "https://example.com/",
  "pageUrl": "https://example.com/download",
  "versionRegex": "Latest version\\s*[:：]?\\s*v?([\\d.]+)",
  "downloadRegex": "",
  "downloadUrl": "https://example.com/files/Setup-{version}-x64.exe",
  "installerType": "exe",
  "silentArgs": "/S",
  "detectNameRegex": "^Example App$",
  "detectPublisher": "Example Inc",
  "detectFile": "",
  "elevate": true,
  "requireSignature": true,
  "autoUpdate": true,
  "enabled": true,
  "notes": ""
}
```

（文件名里还有日期、构建号等变化时，`{version}` 不够用，要回到 JSON 接口/下载正则。）
