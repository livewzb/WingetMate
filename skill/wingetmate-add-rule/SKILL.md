---
name: wingetmate-add-rule
description: 给 WingetMate 添加新的官网更新规则或新软件时使用。触发场景：用户发来一个官网链接、下载页、蓝奏云 / 123 云盘分享链接或 Windows .url 快捷方式并说“添加这个软件 / 把这个网站加进去 / 让 WingetMate 跟踪它更新 / 加个新软件源 / 新建规则”，或者要填写版本号正则、下载链接正则、静默安装参数、已装显示名正则、网盘文件名正则、绿色版解压目录，或者排查“测试规则失败 / 为什么不能自动更新 / 为什么认不出已装版本 / 123 云盘为什么提示要登录”。只要任务涉及 WingetMate 的官网规则（包括网盘分享规则、绿色压缩包规则、做内置规则并重新打包），就先读并使用本技能。
---

# WingetMate 添加官网规则

用户丢来一个软件官网（URL、下载页或 `.url` 文件）或一个**网盘分享链接**（蓝奏云 / 123 云盘），你要在 WingetMate 里加一条**能长期用的规则**：知道最新版是多少、安装包在哪下、电脑里装的是哪个旧版；并让用户一眼看懂结果。下载到的是绿色压缩包（zip / 7z / rar，解压即用）时，用 `portable` 规则类型；软件由**厂商启动器**下载和更新（如米哈游启动器管绝区零、本体几十 GB）时，用 `external` 规则类型（1.9.0 起：只跟踪版本，更新时打开厂商启动器或官网）。

## 基本盘

- **说话方式：ELI5 默认。** 先结论、打比方、说人话、短；只有用户明确要求“深入 / 详细 / go deeper”时才展开字段、正则、命令和证据。汇报模板见最后一节。
- **源码目录（下称 `<project>`）**：`D:\WingetMate\source`（2026-12-22 起 C 盘工作区已清空，`_bootstrap.py` 自动查找时 D 盘优先）。脚本会自动查找，也可 `--project` 指定或设 `WINGETMATE_PROJECT`。
- **用户数据**：`D:\WingetMate\data\`（用户环境变量 `WINGETMATE_DATA_DIR` 已指向；未设变量时默认 `%LOCALAPPDATA%\WingetMate`，脚本遵守该变量）。
- **交付目录**：`D:\WingetMate\`（exe、README.md、AGENT.md、zip、source、skill 快照）。协作总则见 `<project>\AGENT.md`。
- **红线**：不运行真实安装包/升级（除非用户明确同意）；不绕过登录、验证码、JS 渲染；页面和下载地址只认官方或官方 CDN，网盘只走用户明确提供的蓝奏云 / 123 云盘分享（公开分享接口，123 下载用用户自己登录后的 Token，不保存密码）；`--save` 前确认 WingetMate.exe 没在运行。
- **细节手册（按需再读）**：`references/rule-fields.md`（字段语义与正则规矩，含网盘 / 绿色版字段）、`references/troubleshooting.md`（症状→原因→修法）、`references/examples.md`（火绒 / 7-Zip / Everything / 微信 / 蓝奏云 / 123 云盘 / 绿色版 / GitHub API 的完整可抄案例）。
- 脚本在技能的 `scripts/` 目录下：`probe_site.py`（探测官网）、`add_rule.py`（校验 / 实测 / 保存）。下面命令里的 `python scripts/...` 都指这个目录；Windows 下用 `python`，加 `PYTHONIOENCODING=utf-8` 更稳。

## 工作流

### 第 0 步：认清输入，先查 winget

- 输入可能是网址、`.url` 文件（文本里就一行 `URL=...`），或**蓝奏云 / 123 云盘分享链接**。都直接交给探测脚本。
- 先跑：

```
python scripts/probe_site.py "<网址或 .url 文件路径>" --keyword <中文名,英文名> --winget
```

- `--winget` 说“已收录” → 先告诉用户 winget 已经能管它，通常不用写规则；用户坚持“就想直接盯官网”再继续。
- “找不到” → 需要写一条官网规则，继续。
- **如果网址是蓝奏云 / 123 云盘分享链接**：`probe_site.py` 会直接列出分享里的文件（名称 / 大小 / 时间）、平台、123 云盘登录态，并提示规则怎么写；提取码用 `--pwd <提取码>` 传入（也会自动从 URL 的 `?pwd=` 读取）。然后跳到第 2～5 步按网盘 / 绿色版方式写规则（第 3 步的网盘分支）。

### 第 1 步：探测官网，找版本号和下载地址的出处

`probe_site.py` 会打印：页面标题、安装包直链候选、接口 / 跳转候选（含脚本里挖出的线索）、版本号候选（带上下文）、本机已装软件、winget 搜索结果。怎么看：

- **有直链**（`.exe/.msi`）：直接用。
- **没有直链，只有按钮/接口**（常见）：用 `--probe` 看它跳去哪，最终地址里的文件名往往就带版本号和 CDN 直链：
  ```
  python scripts/probe_site.py "<网址>" --probe "https://…/download.php?…"
  ```
- **页面没有版本号** → 依次找：下载页 / 更新日志页 / 官方论坛公告 / 页面引用的 JS 里出现的 JSON 接口（脚本会自动扫同站 JS）；JSON 接口最理想（版本准、体积小）。
- **页面上的版本号可能是假的**：PDF 标题、CSS/JS 的 `?v=`、库版本都会冒充。永远看上下文，必要时用 `--probe` 的落地文件名交叉验证。
- **第三方下载站、应用商店**：不作为规则数据源。网盘分享只认用户明确给的蓝奏云 / 123 云盘链接，并且必须走内置的 `netdisk` 解析（不要自己写爬虫或抓临时直链）；夸克 / UC / 百度 / 迅雷 / 115 / 139 / 蓝奏优享版暂不支持，遇到就如实告诉用户。

- **GitHub 之外的发布 API 也能当 pageUrl**：GitCode（`api.gitcode.com/api/v5/repos/<owner>/<repo>/releases/latest`，JSON 结构和 GitHub 几乎一样）等。GitCode 的**文件 CDN（CloudWAF）会拦截浏览器 UA**（HTTP 418）——WingetMate 1.7.0 起 `net.UA` 是朴素的 `WingetMate/1.7 (Windows NT 10.0; Win64; x64)`，改 UA 前先重测现有站点（火绒 / 7-Zip / Everything / 蓝奏页面 / 华为 / pc.qq.com 都已复测通过；蓝奏云 / 123 云盘用自己的 UA，不受影响）。
- **注册表版本号是写死的假版本**（如赫思CAD的 `DisplayVersion` 恒为 `2.0`）：别用注册表检测——把 `detectNameRegex` 留空（exe/msi 规则要求 detectNameRegex 与 detectFile 至少填一个），只用 `detectFile` 读一个能反映真实版本的 exe（安装器装完会把自己复制进安装目录时，就读那份）。
- **在线安装器（1～2 MB 小 exe）**：页面没有版本号时可以接受「每次检查下载安装器读文件版本」的代价；填固定 `downloadUrl`，`installerType=exe`。
- **GitHub 之外的发布 API 也能当 pageUrl**：GitCode（`api.gitcode.com/api/v5/repos/<owner>/<repo>/releases/latest`，JSON 结构和 GitHub 几乎一样）等。GitCode 的**文件 CDN（CloudWAF）会拦截浏览器 UA**（HTTP 418）——WingetMate 1.7.0 起 `net.UA` 是朴素的 `WingetMate/1.7 (Windows NT 10.0; Win64; x64)`，改 UA 前先重测现有站点（火绒 / 7-Zip / Everything / 蓝奏页面 / 华为 / pc.qq.com 都已复测通过；蓝奏云 / 123 云盘用自己的 UA，不受影响）。
- **注册表版本号是写死的假版本**（如赫思CAD的 `DisplayVersion` 恒为 `2.0`）：别用注册表检测——把 `detectNameRegex` 留空（exe/msi 规则要求 detectNameRegex 与 detectFile 至少填一个），只用 `detectFile` 读一个能反映真实版本的 exe（安装器装完会把自己复制进安装目录时，就读那份）。
- **在线安装器（1～2 MB 小 exe）**：页面没有版本号时可以接受「每次检查下载安装器读文件版本」的代价；填固定 `downloadUrl`，`installerType=exe`。
真实案例（细节见 examples.md）：

| 站点 | 版本号来源 | 直链来源 | 备注 |
|---|---|---|---|
| 火绒 | 官方 JSON 接口 `product/versionShow60.php` 的 `version`（在论坛 common.js 里发现） | 同一 JSON 的 `x64UrlAll`（json 里是 `https:\/\/…`） | 页面只挂着旧 PDF 标题 6.0.13.0；安装包不支持静默安装 |
| Everything | 中文下载页 Beta 区文字 | 同页相对链接 | 相对链接交给引擎补全 |
| 7-Zip | 首页 `Download 7-Zip x.y` | 首页 GitHub releases 链接 | 官方包无数字签名 |
| 微信 | 页面文字（但安装包构建号更细） | 页面直链；也有固定 URL 原地覆盖 | 已被 winget 收录 |

### 第 2 步：定版本号

- 页面/JSON 里有靠谱版本 → 写 `versionRegex`：**取第一个捕获组**，忽略大小写、`.` 匹配换行（`re.I | re.S`）。
- 版本号周围有换行/多个空格 → 用 `\s+`，别写死一个空格。JSON 里注意引号和反斜杠转义。
- 实在没有版本来源 → 不填 `versionRegex`：引擎会下载安装包读文件版本（每次检查都要下载整包，慢），必须在汇报里告诉用户这个代价。
- 版本号要“越新越大”：`2026.12.22.1` 这种日期版本也能比；带字母后缀也支持（如 `1.5.0.1424b`）。
- **网盘规则**：`versionRegex` 匹配的是分享里的**文件名**（如 `GRLPackage_([\d.]+)_mefcl\.exe$`）。文件名里没版本号（如 `DirectX_Repair(Enhanced_Edition).7z`）就不填：首次检查会下载一次文件（或解压后读主程序 PE 版本）并把版本号按文件指纹缓存，文件没变不会重复下载。
- **文件名版本和文件版本写法不一样时别填 `versionRegex`**：例如 zip `windows11轻松设置_1.14(20261205).zip` 里的 exe 文件版本是 `1.1.4.0`（1.14 ≠ 1.1.4），按文件名取版本会永远显示「可更新」。这种小文件（几百 KB）直接不填版本号正则，首次检查读 PE 版本即可（`add_rule.py` 输出里的「安装包文件版本资源」可确认）。

### 第 3 步：定下载直链

- `downloadRegex` 从页面/JSON 摘直链（相对路径会自动补全成绝对地址；`href="..."`、`data-url="..."` 都行）。
- **JSON 里的链接常写成 `https:\/\/host\/path.exe`**：正则要按转义后的原文写（`https:\\/\\/[^"]+?\.exe`），引擎捕获后会自动把 `\/` 还原成 `/`。
- 或填 `downloadUrl` 固定地址：链接永远不变、或只随版本号变时用（可写 `{version}` 占位，但那时必须有 `versionRegex`；文件名还带日期等变化时别用）。
- 解析结果应当是 `.exe` / `.msi` 直链；不是的话回到 `--probe` 找真正落地地址。
- **网盘规则的下载来源**（1.4.0+）：`pageUrl` 直接填分享链接；在规则里加 `netdisk`（`""` 自动 / `lanzou` / `pan123`）、`netdiskPwd`（提取码，没有留空）、`netdiskFile`（从分享文件列表里挑文件的正则，匹配文件名或 `文件夹/文件名`；例如 `^GRLPackage_[\d.]+_mefcl\.exe$`）。这时**不要**填 `downloadRegex` / `downloadUrl`（填了也会被忽略），直链由引擎在每次下载时现场换取。
- **启动器管理的软件（1.9.0+，`external`）**：**不要**填 `downloadRegex` / `downloadUrl`；`installerType` 设为 `external`，填 `launcherPath`（厂商启动器 exe 的路径，支持 `%ProgramFiles%`，如 `%ProgramFiles%\miHoYo Launcher\launcher.exe`），`autoUpdate=false`。更新/安装时引擎只打开启动器（找不到就打开 `homepage`），不下载任何安装包。版本号仍用 `versionRegex` 从官方接口/页面取（例：米哈游启动器 `getGameBranches` 接口里 `nap_cn` 的 `main.tag`）。

### 第 4 步：定已装检测

- 看 `probe_site.py --keyword` 输出的 `显示名 | 版本 | 发布者`（来自注册表「应用和功能」）。
- `detectNameRegex` 用锚定正则（`^火绒安全软件$`、`^Everything\b`、`^7-Zip\b`），`detectPublisher` 用发布者子串（`火绒`、`Igor Pavlov`、`voidtools`）。两者同时满足才算匹配；多条时取版本最高的。
- 注册表能对上名字、但卸载项里没有版本号（如 WeGame）时，引擎会自动回退到 `detectFile` 读文件版本。
- 名字对不上再考虑 `detectFile`（读文件版本兜底）。**先确认那个 exe 的文件版本真的等于软件版本**（火绒 `bin\HipsMain.exe` 是 6.0.0.0，不能用；7-Zip 的 `7zFM.exe` 可以用）。
- 本机没装也没关系：状态是 `not_installed`，用户之后可以顺手装。
- **绿色压缩包 / 网盘里是绿色版**：如果注册表里同名软件是另一个来源（例如 mefcl 安装版「DirectX Repair」），把 `detectNameRegex` 写成注册表里**不会命中**的形式（如 `^DirectX_Repair\(Enhanced_Edition\)$`），再用 `detectFile` 指向解压后的主程序 exe，这样已装版本只由文件版本决定。
- **绿色版（`portable`）的 `detectFile` 要注意 1.5.0 的「外层文件夹展开」**：压缩包只有一个顶层文件夹时（如 `windows11轻松设置_1.14(20261205)/…`、`DirectX_Repair(Enhanced_Edition)/…`），装进 `installDir` 的是文件夹**里面的内容**，所以 `detectFile` 写 `{portableDir}\<目录>\<主程序>.exe`，不要再带外层文件夹名；exe 名本身带版本号（如 `HEU_KMS_Activator_v65.0.1.exe`）就**两个检测字段都留空**——装完会在 `installDir` 写 `.wingetmate-portable.json` 标记，之后按标记判断已装版本（`portable` 规则允许留空；`exe`/`msi` 仍必须填一个）。

### 第 5 步：定安装方式与开关

- `installerType`：`exe`、`msi`（自动 `/i … /qn /norestart`，`silentArgs` 只写额外参数）、`portable`（绿色压缩包，见下）或 `external`（外部启动器管理，见下）。
- **`portable`（绿色 zip / 7z / rar）**：必填 `installDir`（解压目录；推荐写 `{portableDir}\软件名`——1.9.3 起 `{portableDir}` 是便携版根目录，默认「下载文件夹\便携版」，可在设置页修改；也支持 `%LOCALAPPDATA%` 等环境变量；不能是根目录 / 系统目录 / 用户主目录本身）。引擎下载后自动解压（zip 用标准库、7z 用内置 `7zr.exe`、rar 用 Windows 自带的 `%SystemRoot%\System32\tar.exe`，没有时回退完整版 7-Zip）、挑层级最浅的 exe 当主程序、按 `requireSignature` 校验这个 exe 的签名，再复制到解压目录。**外层文件夹展开**：若压缩包只有一个顶层文件夹、且其余顶层条目只是文档/快捷方式类（`.url/.txt/.md/.jpg/.png/.pdf` 等），只把这个文件夹的内容装进 `installDir`（广告 `.url` / 图片被丢掉，`bin/` 这种真正的子目录布局不会被拆）；装完在 `installDir` 写 `.wingetmate-portable.json`（版本、主程序相对路径），用于已装版本检测。已经存在且不是 WingetMate 解压的目录会拒绝覆盖。`silentArgs` 不适用（留空）。`portable` 规则可以纳入自动更新（不需要静默参数），结果里会给出主程序路径。
- **`external`（外部启动器管理，1.9.0+）**：只跟踪版本、不下载安装包。必填 `versionRegex`（`add_rule.py` 会检查），检测字段照常（`detectNameRegex` / `detectPublisher` / `detectFile`）；`launcherPath` 填厂商启动器 exe（如 `%ProgramFiles%\miHoYo Launcher\launcher.exe`），留空则更新时用浏览器打开 `homepage`。`silentArgs` / `installDir` / `elevate` / `requireSignature` 都不起作用；**`autoUpdate` 必须 `false`**，也不能配合网盘分享。适用场景：官网只有启动器安装包（如 `ZenlessZoneZero_setup_*.exe`，文件版本其实是启动器版本），游戏本体几十 GB、由启动器下载与增量更新——让 WingetMate 搬运不现实，只负责发现新版。
- `silentArgs`：查厂商安装包支持的静默参数（`/S`、`/VERYSILENT`、`/quiet`…）。常见判断：exe 里有 `NullsoftInst`/`Nullsoft` → NSIS 用 `/S`；有 `Inno Setup Setup Data` → Inno 用 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`；两者都没有（自制外壳，如奥维）→ 视为未知。**查不到、或官方明说不支持（火绒个人版就是）→ 留空**。
  - 留空（exe）= 更新时弹出安装向导：程序会 UAC 提权、等安装向导结束、再核对注册表版本；列表显示琥珀色「需点向导」；**引擎会拒绝自动更新它**，所以同时把 `autoUpdate` 设为 `false`。
- **自制安装向导（非 NSIS / Inno）/ 未知静默参数**：看官方 README 或安装器源码的命令行说明（如 BatteryHub 的 `/S` 自动判断安装/更新/重装 + `/nolaunch` + `/nonotify`，来自 `installer/src/setup.rs`）；按用户安装（写 `%LOCALAPPDATA%`、HKCU 卸载项）→ `elevate` 设 `false`。
- `elevate`：需要写 Program Files / 装服务的通常 `true`。
- `requireSignature`：默认 `true`。实测下载的安装包没有有效签名（7-Zip 官方包）→ 只有确认厂商不签名时才关，并在汇报里说明。
- `autoUpdate`：有静默参数（或 `portable` 绿色版）且用户希望自动更新才 `true`；`exe` 无静默参数一律 `false`；`external` 一律 `false`。
- `--download-check` 会真实下载并报 SHA-256、Authenticode、文件版本——别猜，测了再定。

### 第 6 步：写 rule.json → 实测 → 保存

1. 在临时目录写一个 `rule.json`（字段照 `references/rule-fields.md`，例子照抄 `references/examples.md` 再改）。字段名是驼峰英文：`id/name/homepage/pageUrl/versionRegex/downloadRegex/downloadUrl/installerType/silentArgs/detectNameRegex/detectPublisher/detectFile/netdisk/netdiskPwd/netdiskFile/installDir/launcherPath/elevate/requireSignature/autoUpdate/enabled/notes`。
2. 实测（只读，不写入用户数据）：
   ```
   python scripts/add_rule.py --rule <rule.json> --download-check
   ```
   核对输出：状态是 `update` / `current` / `not_installed` 之一且不是 `error`；`官网最新` 合理；`本机已装` 与注册表一致；下载地址是直链（网盘规则会显示 `网盘文件` 与分享链接）；签名结果符合预期；提示项都看一遍。`--download-check` 对网盘 / `portable` 规则同样有效：会现场换取直链下载，解压 zip / 7z / rar 并对内层 exe 验签、读版本；123 云盘规则没有登录 Token 时下载会明确报“需要登录”，此时要么先让用户在 WingetMate 里登录，要么如实说明“下载未实测”。`external` 规则没有下载步骤，`--download-check` 会提示跳过。
3. 写入用户正在用的 WingetMate：
   ```
   python scripts/add_rule.py --rule <rule.json> --save
   ```
   它按 `id` 新增/更新 `rules.json` 并刷新 `cache.json` 的 `ruleStatuses`，用户打开程序即可看到状态。检测到 WingetMate.exe 正在运行时会拒绝保存（程序退出时可能覆盖规则文件）——先让用户退出，或用户确认后加 `--force`。
4. 用户说“内置 / 随程序自带 / 换个电脑也要有”→ 继续下一节；否则跳到汇报。
5. 删掉自己的临时文件（调试稿、`.devdata*`）。

### 第 7 步：汇报（默认 ELI5）

```
一句话：给 WingetMate 加了「XX」的官网规则，现在能发现新版（xxx → yyy）。
- 官网最新：x.y.z
- 你电脑里：a.b.c（来源：注册表）
- 更新方式：静默自动更新 / 会弹出安装向导，点一下「极速安装」（不参与自动更新）/ 绿色包解压到 <目录>（主程序 …）/ 外部启动器管理：点「更新」会打开 <启动器>（找不到就打开官网），在启动器里更新完再点「检查全部」（不下载、不参与自动更新）
- 安装包签名：有效（SHA-256 前 16 位 …）
你只需要：重启 WingetMate（或点「检查全部」）→「软件更新」页勾选它 → 更新所选。
（我没有替你执行真正的安装。）
```

> `external` 规则没有安装包下载，签名那行可以省掉，改成说明“启动器路径 / 官网回退”与“为什么不让 WingetMate 直接下载”（如游戏本体 80 GB 分卷、官网下载按钮给的其实是启动器安装器）。

只有用户追问“深入/细节/go deeper”时再给：完整规则 JSON、正则解释、实测输出、文件路径。

## 内置为程序自带规则并重新打包（用户要求时）

1. **seed**：`python scripts/add_rule.py --rule <rule.json> --print-seed` 生成块，粘进 `<project>/wingetmate/core/seed.py` 的 `DEFAULT_RULES`（风格与现有一致）。
2. **README**：在「内置的已验证示例」小节补上该规则的小节、JSON 和注意点（标题里的条数按实际改）。
3. **测试**：新增 `tests/test_<id>_rule.py`（参考 `tests/test_huorong_rule.py`：`validate_rule` 无错 + 真实联网 `RuleEngine.check` + 直链断言 + 特殊机制断言）；跑：
   ```
   python tests/test_core.py
   python tests/test_netdisk.py
   python tests/test_huorong_rule.py
   python tests/test_flclash_rule.py
   python tests/test_extra_rules.py
   python tests/test_new_rules.py
   python tests/test_batteryhub_rule.py
   python tests/test_jiechuan_rule.py
   python tests/test_hesicad_rule.py
   python tests/test_yunx_rule.py
   python tests/test_aramhex_rule.py
   python tests/test_single_exe_portable.py
   python tests/test_zzz_rule.py
   python tests/test_workmami_rule.py
   python tests/test_download_dirs.py
   python tests/test_ui_layout.py
   python tests/test_rule_apply.py
   ```
4. **升版本**（有功能变化时）：`wingetmate/__init__.py` 的 `__version__` 与 `wingetmate/resources/version_info.txt`；`paths.APP_VERSION` 自动跟随。
5. **打包**（在 `<project>` 下）：
   ```
   python -m PyInstaller --noconfirm --clean --onefile --windowed --name WingetMate ^
     --icon wingetmate\resources\app.ico ^
     --add-data "wingetmate\resources;wingetmate\resources" ^
     --add-data "wingetmate\seed;wingetmate\seed" ^
     --version-file wingetmate\resources\version_info.txt ^
     --exclude-module tkinter --exclude-module unittest --exclude-module pydoc ^
     --distpath dist --workpath build\pyinstaller --specpath build\pyinstaller run.py
   python tests/smoke_exe.py
   ```
6. **同步 `D:\WingetMate\`**：`WingetMate.exe`、`README.md`、`AGENT.md`、`使用说明.txt`、`screenshots\`（用 `WINGETMATE_DATA_DIR=<临时目录> python tests/shot.py --check --test` 重新生成）、`source\`（源码+测试+`build.bat`+`requirements.txt`）、`skill\wingetmate-add-rule\`（本技能快照）；重建 `WingetMate-<版本>-portable.zip`、删旧 zip；再从 D 盘跑一次 `WINGETMATE_DATA_DIR=<临时目录> WingetMate.exe --auto-check` 确认 rc=0 且日志里有新规则。
7. **记日志**：`<project>\.workbuddy\memory\YYYY-MM-DD.md` 追加一条（需求、数据源、坑、验证结果、交付位置）；清理 `.devdata*`、`build`、验证用安装包。

## 常见坑速查

- **下载地址不以 `.exe` 结尾**（如 `…/release-files/269/download`）：直接返回安装包字节就是正常的，引擎会把缓存文件命名为 `<id>.exe`；只有拿到 HTML/跳转页才需要 `--probe`。
- **下载到的是 zip / 7z / rar 包**（如华为家庭存储、DirectX Repair、HEU KMS Activator）：`exe` / `msi` 规则会自动解压并运行其中最大的 exe，`installerType` 仍填 `exe`；绿色版（解压即用）改用 `installerType: portable` + `installDir`；三者都支持 zip / 7z / rar（7z 用内置 `7zr.exe`，rar 用系统自带 `tar.exe`/bsdtar，`add_rule.py --download-check` 也会解压并验证内层 exe 的签名）。
- **RAR 解压失败（`缺少 RAR 解压组件`）**：只有 Windows 10 1803+ / Windows 11 的 `%SystemRoot%\System32\tar.exe`（bsdtar）或已安装的完整版 7-Zip 能解 RAR；`7zr.exe` / `7za.exe` 不支持 RAR。
- **蓝奏云文件夹只列出 0 个文件 / 报 `文件夹页面结构异常`**：蓝奏文件夹页面样式会变（`apifile2.woozooo.com/ajaxfolder.php` ↔ `/filemoreajax.php?file=<fid>`，后者 POST 也要过 `acw_sc__v2` 校验）。1.5.0 起两种都支持；再遇到新写法，先用浏览器 F12 看 Network 里列文件的 POST 地址和表单字段，再改 `core/netdisk.py` 的 `_FOLDER_AJAX_RE` / `_parse_js_data`。
- **蓝奏云 / 123 云盘规则报错**：
  - `此蓝奏云分享需要提取码` → 把提取码写进 `netdiskPwd`；`提取码不正确` → 核对提取码。
  - `网盘文件名正则没有匹配到文件` / `分享里有多个可安装文件` → 看 `probe_site.py` 打出的文件列表，用 `netdiskFile` 精确挑一个（正则匹配文件名或 `文件夹/文件名`）。
  - `蓝奏云请求过于频繁` / `人机校验未通过` / `下载地址暂时不可用` → 蓝奏限流；引擎会自动重试 2 次，仍失败就稍等再试，不要把检查间隔设得太短。
  - `123 云盘需要登录后才能获取下载直链` → 让用户在 WingetMate「设置 → 网盘账号」登录或粘贴 Token；列目录与检查不需要登录。
  - `123 云盘：分享已失效` / `提取码` → 分享过期或需要 `netdiskPwd`。
- **注册表里有名字但没有版本号**（如 WeGame）：给规则填 `detectFile`（主程序 exe 路径），引擎会自动回退到文件版本。
- **页面是 SPA / 官网首页只有在线引导器**：顺着页面 JS 找它请求的 JSON 接口（果核看图），或换用同一厂商的静态版本页（WeGame 用 pc.qq.com）；注意把「引导器版本」和「客户端版本」分开。
- **官网下载按钮给的其实是启动器安装器 / 软件由厂商启动器更新**（米哈游启动器、WeGame 客户端、各种游戏启动器）：别硬当成 `exe` 规则——下载到的安装器版本（文件版本）往往只是启动器版本，跟软件版本对不上，更新动作也不会真的更新软件。改用 `installerType=external` + `launcherPath`：版本号从厂商官方接口取，更新时打开启动器；`--download-check` 对这类规则跳过下载。

- **`版本号正则没有在页面中匹配到内容`**：官网改版、版本号是 JS 动态渲染、或原文里有换行/转义。重新看原始文本（`probe_site.py` 的上下文），必要时换接口/换页面。
- **下载地址带 `\/` 或不是直链**：按转义原文写正则；打不开就 `--probe` 看 302 落地地址。
- **`installed_unknown`（认出了软件却读不到版本）**：显示名正则/发布者没对上，或注册表里的版本号格式异常。用规则对话框的「从已装软件选择…」核对。
- **自动更新报“规则没有填写静默安装参数”**：无静默参数的规则本来就不能自动更新；用 `autoUpdate=false` + 提醒用户手动点。
- **数字签名校验未通过**：下载不完整、CDN 返回了错误页（检查文件大小/是不是 exe），或厂商不签名（7-Zip）。重新 `--download-check`；确认厂商不签才关 `requireSignature`。
- **保存后程序里没变化**：已经打开的程序要重启或点「检查全部」；`--save` 在程序运行时会被拒绝。
- **`portable` 规则报 `解压目录已存在且不是 WingetMate 管理的目录`**：用户把 `installDir` 指到了已有文件夹；换一个新目录（或删掉/挪走原目录）再试。
- 更多见 `references/troubleshooting.md`。

## 参考文件

- `references/rule-fields.md` — 每个字段的界面名 / JSON 键 / 大白话 / 语义细节，正则规矩，检测与自动更新规则。
- `references/examples.md` — 火绒、7-Zip、Everything、微信官网、蓝奏云（DirectX Repair 绿色包）、123 云盘（GRLPackage）、GitHub Releases API、external 外部启动器（绝区零）的可抄 JSON。
- `references/troubleshooting.md` — 症状 → 原因 → 修法清单。
