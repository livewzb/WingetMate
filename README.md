# WingetMate

**winget 批量安装 + 官网规则自动更新** —— 一个本地运行的 Windows 桌面小工具，把「勾选批量安装」「winget 软件更新」「按官网正则跟踪任意软件」「蓝奏云 / 123 云盘分享解析」「绿色版解压」「外部启动器跟踪」放进同一个界面。

![platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6?logo=windows&logoColor=white)
![python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![version](https://img.shields.io/badge/version-1.9.3-4D8DFF)
![license](https://img.shields.io/badge/license-MIT-green)

![软件更新页](screenshots/updates_bottom.png)

> 界面与文档为简体中文。所有处理都在本机完成，不连接任何自有服务器。

---

## 目录

- [为什么做这个（制作初衷）](#为什么做这个制作初衷)
- [它能做什么](#它能做什么)
- [界面速览](#界面速览)
- [快速开始](#快速开始)
- [使用方式](#使用方式)
- [官网规则怎么写](#官网规则怎么写)
- [内置的二十条已验证示例](#内置的二十条已验证示例)
- [安全与边界](#安全与边界)
- [已知限制](#已知限制)
- [给 AI Agent 用的「添加软件」技能](#给-ai-agent-用的添加软件技能)
- [开发、测试与重新打包](#开发测试与重新打包)
- [引用、参考与致谢](#引用参考与致谢)
- [许可证与免责声明](#许可证与免责声明)

---

## 为什么做这个（制作初衷）

起因很小：我用 [UniGetUI](https://github.com/marticliment/UniGetUI) 时想「能不能把微信官网也加成一个软件源」，结果发现它只接它支持的那些源，官网得自己写包定义；而微信其实早就收录在 winget 社区清单里了。

但顺着这个问题往下想，会发现一个空档：

- **winget 很全、很可信**（微软维护、清单带 SHA-256、一条命令批量升级、能自动关联不是它安装的软件），但它只覆盖清单里有的软件，而且版本 / 渠道未必跟官网一致——官网的绿色版、网盘分享版、几十 GB 的启动器游戏，它都管不了。
- **别的工具各有一招**：[Ninite](https://ninite.com/) 能勾选批量装；[Ketarin](https://ketarin.org/) 能按网站 / 正则盯版本；UniGetUI 能把 winget / Scoop / Chocolatey 等源放进一个列表；[云析 YunX-Desktop](https://github.com/tidain/YunX-Desktop) 能解析蓝奏云 / 123 云盘的分享直链。但没有一个把这些凑在一起的。

于是就有了 **WingetMate**（winget 的「搭档」）：

- **对 winget 有的软件**：直接用 winget 搜索、安装、升级，享受官方清单与校验；版本不对或渠道不对时，把那条 winget 更新「隐藏」，改由自己的官网规则接管。
- **对 winget 没有、或官网才有正确版本的软件**：为每个站写一条规则（版本号正则 + 下载链接正则 / 固定地址 + 已装显示名正则），检查最新版、下载、验签、安装 / 更新；下载源可以是官网页面、JSON 接口（如 GitHub Releases API）、**蓝奏云 / 123 云盘分享**，也可以是绿色压缩包 / 单个绿色 exe。
- **对由厂商启动器自己下载、更新的游戏**：只跟踪版本号；有新版时打开厂商启动器，不在 WingetMate 里搬运几十 GB 的包。
- **把「装什么、用哪个渠道、怎么更新」规划清楚**：一个「软件目录」页把官网规则、winget 包和手动记录拉到同一张表，逐条指定计划（保持更新 / 待安装 / 仅记录 / 忽略），支持批量执行与导出。

设计上尽量克制：本地运行、规则由你掌控、下载后先校验数字签名与 SHA-256 再执行、自动更新默认关闭（只会自动更新**已安装**的软件，不会偷偷装新东西）。

---

## 它能做什么

| 需求 | WingetMate 的做法 |
|---|---|
| 勾选批量安装 | 「发现软件」搜索 winget 源，勾选多个结果一次装完 |
| 勾选批量更新 | 「软件更新」把 winget 可升级项与官网规则发现的新版合成一个列表，勾选后逐项静默更新；底部操作栏可一键全选 |
| 更新已装软件，包括不是它装的 | winget 侧：winget 自动关联注册表里已装软件；官网规则侧：直接读注册表「应用和功能」的显示名与版本号（HKCU / HKLM、32 / 64 位），任何方式装的旧版都能识别，注册表没写版本时还能读 exe 的文件版本 |
| 跟踪任意官网 / 网盘 | 「官网规则」：版本号正则 + 下载链接正则（或固定地址）+ 已装显示名正则；监控页面可直接填**蓝奏云 / 123 云盘分享链接**，按文件名正则挑文件（蓝奏云匿名可用，123 云盘下载需登录 Token） |
| 绿色版软件 | `portable` 类型：zip / 7z / rar 解压到指定目录并自动挑主程序；下载产物是单个 `.exe` 绿色程序（Tauri / Electron 应用常见）时直接放进去并写标记；不写注册表、不需要静默参数，可自动更新 |
| 启动器管理的游戏 / 软件 | `external` 类型：只跟踪版本号；点「更新」打开厂商启动器（找不到就用浏览器打开官网），不下载大包、不参与自动更新、不假装已更新 |
| 下载位置分开 | 安装包默认放 **下载文件夹\安装包\\<规则id>\\**，绿色版软件默认放 **下载文件夹\便携版\\<软件名>\\**；两处都能在「设置 → 下载与保存位置」里改 |
| 定时检查 / 自动更新 | 应用内定时器（运行或最小化到托盘时生效）+ 可选 Windows 计划任务（关闭应用也运行）；可分别开启 winget 与官网规则的自动更新 |
| 安全 | 规则安装包只从 `http(s)` 下载，校验 SHA-256 与 Authenticode（`WinVerifyTrust`）后才运行；winget 侧复用 winget 的协议与哈希校验；123 云盘只保存登录返回的 Token，不保存账号密码 |
| 界面 | PySide6 深色界面，6 个页面 + 规则编辑 / 添加目录 / 隐藏名单 / 网盘登录等对话框，1200px 上下宽度自适应；有离屏界面自检脚本 |

---

## 界面速览

| 页面 | 说明 |
|---|---|
| **软件更新** | 顶部三张统计卡（winget 可更新 / 官网规则可更新 / 自动检查状态）；统一列表显示「已装版本 → 可更新版本」，来源用 `winget` 蓝标、`官网规则` 紫标区分；底部操作栏批量更新 |
| **发现软件** | 搜索 winget 源，结果可勾选批量安装，附热门搜索词 |
| **官网规则** | 规则的增删改、启用 / 停用、导入 / 导出、单条或批量「检查」「安装 / 更新」；每行显示官网最新版本、本机已装版本、状态与标签（自动更新 / 仅手动 / 绿色版 / 网盘 / 外部启动器） |
| **软件目录** | 把官网规则、winget 包、手动记录放进同一张清单，逐条选计划，行内「安装 / 更新」，表头全选 + 底栏「执行所选」，导出 Markdown / JSON |
| **运行日志** | 最近 300 条检查 / 安装 / 更新 / 自动任务记录，可按分类筛选，查看安装器原始输出 |
| **设置** | 定时检查间隔、自动更新开关、开机自启、Windows 计划任务、静默安装、下载与保存位置、123 云盘账号、数据目录 |

<p>
  <img src="screenshots/discover_results.png" width="49%" alt="发现软件" />
  <img src="screenshots/rules.png" width="49%" alt="官网规则" />
</p>
<p>
  <img src="screenshots/catalog.png" width="49%" alt="软件目录" />
  <img src="screenshots/catalog_add.png" width="49%" alt="添加到软件目录" />
</p>
<p>
  <img src="screenshots/rule_dialog_external_tested.png" width="49%" alt="规则编辑与测试（外部启动器）" />
  <img src="screenshots/rule_dialog_netdisk_tested.png" width="49%" alt="规则编辑与测试（网盘）" />
</p>
<p>
  <img src="screenshots/settings_netdisk.png" width="49%" alt="设置：下载与保存位置" />
  <img src="screenshots/logs.png" width="49%" alt="运行日志" />
</p>

<details>
<summary>更多截图</summary>

<p>
  <img src="screenshots/updates_selected.png" width="49%" alt="软件更新（已选）" />
  <img src="screenshots/updates_busy.png" width="49%" alt="软件更新（进行中）" />
</p>
<p>
  <img src="screenshots/rules_bottom.png" width="49%" alt="官网规则列表底部" />
  <img src="screenshots/discover.png" width="49%" alt="发现软件（空状态）" />
</p>

</details>

> 截图中的软件列表、路径与版本号来自开发时的演示环境，仅作展示。

---

## 快速开始

### 方式一：直接下载可执行文件（推荐给普通用户）

1. 到本仓库的 **[Releases](../../releases)** 页面下载最新的 `WingetMate.exe`（单文件，约 39 MB，免安装）。也可以下载 `WingetMate-x.y.z-portable.zip`（含 exe、文档、截图与技能）。
2. 双击运行。首次打开会自动检查一次：读取 winget 可升级清单 + 检查全部启用的官网规则。
3. Windows 10 1809+ / Windows 11；系统需要自带 **winget**（App Installer，Win11 默认有；Win10 可在应用商店更新「应用安装程序」）。
4. 本程序没有购买代码签名证书，Windows SmartScreen 可能提示「未知发布者」——选择「更多信息 → 仍要运行」即可。**建议只从本仓库的 Releases 下载**。

首次运行会在 `%LOCALAPPDATA%\WingetMate` 创建数据目录（`rules.json`、`settings.json`、`cache.json`、`history.json`、`catalog.json`、`cache/`、`logs/`）。可以用环境变量 `WINGETMATE_DATA_DIR` 指到别的路径（例如放到 D 盘）。

### 方式二：从源码运行

环境：Windows 10 1809+ / Windows 11，Python 3.11+（开发用 3.13），`winget`。

```powershell
python -m pip install -r requirements.txt
python run.py
```

`requirements.txt`：`PySide6-Essentials>=6.6`、`pyinstaller>=6.10`（Pillow 只在重新生成图标时需要，`tests/make_icon.py`）。

### 方式三：自己打包单文件 exe

```powershell
pip install pillow
python tests\make_icon.py        # 可选：重新生成图标
build.bat                        # 等价于下面的 PyInstaller 命令，产物在 dist\WingetMate.exe
```

或者直接执行：

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name WingetMate `
  --icon wingetmate\resources\app.ico `
  --add-data "wingetmate\resources;wingetmate\resources" `
  --version-file wingetmate\resources\version_info.txt run.py
```

---

## 使用方式

### 0. 第一次打开

- 左侧是 6 个页面：**软件更新 / 发现软件 / 官网规则 / 软件目录 / 运行日志 / 设置**。
- 默认在后台自动检查一次（设置里可关）。检查时不会安装任何东西；**自动安装 / 自动更新默认是关闭的**，只在你手动勾选并点击时才动手。
- 消息提示会浮在窗口右下角；关闭窗口默认最小化到托盘（设置里可改）。

### 1. 软件更新：勾选、批量更新

- 列表 = winget 可升级项 + 官网规则发现的新版。每行显示「已装版本 → 可更新版本」与来源标签。
- 勾选（或点底部「全选」）→ 点底部「更新所选」逐项执行；也可以点行内的「更新」只更一个。
- 右键任意一行：**隐藏该 winget 更新**（加入忽略名单，自动更新也会跳过它）或 **加入软件目录**。
- 页头的「已隐藏 N」可查看 / 恢复被隐藏的 winget 条目。
- 某些官网规则没填静默参数（例如火绒、WeGame、捷传等安装器只提供图形向导），行内会标「需点向导」：更新时会弹安装向导，需要你点下一步。
- `external` 规则（如绝区零）点更新后会打开厂商启动器，行状态变成「已打开启动器」；你在启动器里更新完，回来点「立即检查」才会变成「已是最新」。

### 2. 发现软件：搜索 winget 并批量安装

- 输入关键词（或点热门标签）→ 搜索 winget 源 → 勾选多个结果 → 「安装所选」一次装完。
- 安装前显示要安装的软件与来源；安装过程中把 winget 的原始输出记录下来，可在「运行日志 → 查看输出」里回看。

### 3. 官网规则：为任意网站写一条规则

一条规则告诉程序三件事：**最新版本是多少、安装包在哪、本机装的是哪个版本**。

打开「官网规则 → 新建规则」，可以边填边点左下角 **测试规则**：只会抓取页面、解析版本与下载地址、读取本机已装版本，不会下载或安装。也可以点 **从已装软件选择…** 自动填入显示名正则和发布者。

#### 规则字段表

| 字段 | 作用 | 示例 |
|---|---|---|
| 软件名称 | 显示名 | `7-Zip` |
| 官网地址 | 软件主页 | `https://www.7-zip.org/` |
| 监控页面 URL | 要抓取的页面源码（通常是下载页、更新日志页或 JSON 接口；留空时用官网地址） | `https://www.7-zip.org/` |
| 版本号正则 | 对页面源码做正则（忽略大小写，`.` 可匹配换行），取**第一个捕获组**作为版本号；**留空**则改为下载安装包读取 PE 文件版本 | `Download 7-Zip\s+([\d.]+)` |
| 下载链接正则 | 从页面提取安装包直链（取第一个捕获组）；相对地址按页面地址自动补全，HTML 实体如 `&amp;` 会自动还原 | `href="(https://github\.com/ip7z/7zip/releases/download/[^"]*?-x64\.exe)"` |
| 固定下载地址 | 与「下载链接正则」二选一（同时填写时优先用它）；支持 `{version}` 占位符 | `https://example.com/Setup-{version}.exe` |
| 网盘类型 / 提取码 | 监控页面填蓝奏云或 123 云盘分享链接时生效；可留「自动识别」，没有提取码就留空 | 自动识别 + 留空 |
| 网盘文件名正则 | 在分享的文件列表里挑出要安装的文件（匹配文件名或 `文件夹/文件名`）；不填时只有分享里仅一个可安装文件才自动选中 | `^GRLPackage_[\d.]+_mefcl\.exe$` |
| 安装包类型 | `exe` / `msi` / `portable`（绿色压缩包或单个绿色 exe）/ `external`（外部启动器管理） | `exe` |
| 静默安装参数 | 让 exe 不弹窗口的参数；留空 = 弹安装向导，且**不参与自动更新**（msi 默认已静默，可留空；`portable` / `external` 不用） | `/S`、`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` |
| 解压目录（仅 `portable`） | 绿色版放哪；支持 `{portableDir}` 占位符（1.9.3+，默认 `下载文件夹\便携版`）与 `%LOCALAPPDATA%` 等环境变量 | `{portableDir}\DirectXRepair` |
| 启动器路径（仅 `external`） | 更新 / 安装时如果这个 exe 存在就直接打开它，由厂商启动器自己下载和更新；找不到就改用浏览器打开官网；留空则总是打开官网；不支持自动更新 | `%ProgramFiles%\miHoYo Launcher\launcher.exe` |
| 管理员权限安装 | 通过 UAC（`runas`）运行安装程序；适合装到 Program Files 的软件 | 默认开启 |
| 校验数字签名 | 安装前用 `WinVerifyTrust` 验证 Authenticode 签名与文件完整性 | 默认开启 |
| 纳入定时自动更新 | 开启「自动更新官网规则」后是否处理这一条 | 默认开启 |
| 已装显示名正则 | 在注册表卸载项（HKLM / HKCU，32 / 64 位）的 `DisplayName` 上 `re.search`，命中后读取 `DisplayVersion`（多个命中取版本最高） | `^7-Zip\b` |
| 发布者包含 | 可选，进一步限定 `Publisher` 包含的文本 | `Igor Pavlov` |
| 文件版本兜底路径 | 可选，注册表匹配不到、或注册表没写版本号时，读取该 exe 的 `ProductVersion` / `FileVersion`；支持 `%ProgramFiles%` 等环境变量 | `%ProgramFiles%\7-Zip\7zFM.exe` |
| 备注 | 给自己看的说明（也会显示在提示里） | |

> 下载到的是 zip / 7z / rar 时无需额外设置：`exe` / `msi` 规则会自动解压并校验、运行其中最大的 `.exe`（例如华为家庭存储的官方包）。7z 用内置 `7zr.exe` 解压，rar 用 Windows 自带的 `tar.exe`。

#### 两种版本获取模式

1. **页面正则模式**（推荐）：`版本号正则` 非空，只需抓 HTML / JSON，检查很快。网盘规则下，这个正则匹配的是**分享里的文件名**（例如 `GRLPackage_([\d.]+)_mefcl\.exe$`）。
2. **安装包读取模式**：`版本号正则` 留空，检查时会下载安装包（或网盘文件）并读取 PE 文件版本（适合下载链接固定、页面不写版本号的官网，如赫思CAD；检查较慢，但不用猜页面结构）。此时 `固定下载地址` 里不能使用 `{version}`。网盘规则会按文件指纹（文件 ID / 大小 / Etag 等）缓存版本号，文件没变就不重复下载；压缩包会先解压出主程序再读版本。

#### 网盘分享规则怎么工作

- 把**蓝奏云**或 **123 云盘**的分享链接填进「监控页面 URL」，程序不再抓网页，而是调用各平台的分享接口读取文件列表，再按「网盘文件名正则」选中文件；每次下载时现场换取临时直链（网盘直链会过期）。
- **蓝奏云**：完全匿名，支持单文件分享、文件夹分享（含提取码）、`lanzou*` / `lanz*` 各种镜像域名轮换，并自动处理 `acw_sc__v2` 校验 Cookie（本地按公开算法计算，不执行页面 JS）。
- **123 云盘**：列目录匿名可用；**取下载直链需要登录**——到「设置 → 网盘账号」登录 123 云盘（密码不保存，只存返回的 Token），或粘贴浏览器 / 云析 YunX 里的 `authorToken`。请求会带 `auth-key` / `auth-value` 签名头。
- 目前只支持蓝奏云与 123 云盘。夸克 / UC / 百度 / 迅雷 / 115 / 139 等需要各自账号 Cookie 且有风控，暂未实现；蓝奏云优享版（ilanzou）需要登录，也没实现。
- 网盘分享里如果是网友打包的第三方文件，请自行判断来源是否可信；程序仍会按要求校验数字签名、可关闭自动更新。

#### 写正则的小经验

- 优先锚定下载按钮附近的文字（如 `下载 4.2.1 (64位)`、`Download 7-Zip 26.06`），不要用页面里第一个出现的数字，避免匹配到日期或旧版日志。
- 只捕获一个地址时要选对架构（`x64` / `-win-x64.msi`），并用 `[\d.]+` 这类模式兼容后续版本号变化。
- 页面源码和安装包 URL 必须来自官网 / 官方 CDN。规则由你掌控，不要把不可信来源的规则导入进来。
- 很多官网是 JS 动态渲染的，页面源码里没有版本号和直链。此时找它的静态下载页、更新日志页、JSON 接口，或换用 `固定下载地址`（不少官网下载链接固定、原地覆盖更新）。
- 若厂商安装包确实没有数字签名（例如 7-Zip 官方安装包），需要取消勾选「校验数字签名」才能安装；这是厂商侧的现状，不是误报。

#### 绿色版（`portable`）与外部启动器（`external`）

- **`portable` 绿色压缩包**：`installDir` 必填（支持 `{portableDir}` 与环境变量，不能是磁盘根目录 / 系统目录 / 用户主目录）。下载后自动解压（zip 用标准库、7z 用内置 `7zr.exe`、rar 用系统 `tar.exe`），挑层级最浅的 exe 当主程序并按 `requireSignature` 验签，再复制到 `installDir`。若压缩包只有一个顶层文件夹、旁边只是文档 / 快捷方式类文件，会自动展开这个「外壳文件夹」；`bin/` 这类真实子目录布局不会被拆。装完在目录里写 `.wingetmate-portable.json`（版本、主程序相对路径），以后就靠这个标记判断已装版本，检测字段可以留空。已存在且不是 WingetMate 解压的目录会拒绝覆盖。
- **单 exe 绿色版**：下载产物本身是一个绿色程序（如 WorkMami、Tauri / Electron 应用）时，校验 MZ 魔数（按需验签）后直接放进 `installDir` 并写标记；更新时替换旧版本号 exe，不写注册表、不需要管理员。
- **`external` 外部启动器**：只跟踪版本号（版本号正则必填），更新时打开 `launcherPath` 或官网，不下载安装包、不参与自动更新；`autoUpdate` 会被强制关掉。

### 4. 软件目录：规划你的软件清单

- 侧边栏「软件目录」把**官网规则、winget 包和手动记录**放进同一张表。添加入口有三个：目录页「添加软件」（官网规则 / winget 搜索 / 本机已装三选一，支持「加入并继续」连续添加多批）、「软件更新」页右键任意一行「加入软件目录」、「规则」或本机列表。
- 每个软件单独标注 **计划**：保持更新 / 待安装 / 仅记录 / 忽略，可以写备注。
- 列顺序：已装 / 最新 / 状态 / 计划 / 操作。每行有「安装 / 更新」按钮（官网规则未安装显示安装、可更新显示更新；winget 包未安装走 winget 安装、可更新走 winget 升级）；表头复选框可全选，底部「执行所选」按顺序批量执行（winget 未装的先安装；先装后更会自动排队，同一进程里完成）。
- 页头的「刷新状态」重新检查官网规则、winget 更新列表与本机已装版本；「导出」菜单可选 Markdown（贴进重装指北正合适）或 JSON；「已隐藏 N」管理忽略名单。
- **同名提示**：一条官网规则和一个 winget 包指向同一个名字时，两行都会打上琥珀色「同名」提示，提醒你二选一。
- **winget 版本不是你要的版本怎么办？** 用忽略名单：在「软件更新」页右键那行 winget 更新 →「隐藏该 winget 更新」；从此它不出现在更新列表、也不参与自动更新，同款软件改由你的官网规则接管。想恢复就点页头「已隐藏 N」。口诀：**一款软件只留一个更新来源**——winget 对就交给 winget；winget 不对就隐藏它 + 写官网规则；都没有才手动记录。

### 5. 定时检查与自动更新

- **应用内定时检查**：设置 → 定时检查更新（每 1 / 3 / 6 / 12 / 24 小时）。被忽略名单隐藏的 winget 条目不会出现在更新页，也不参与自动更新。应用运行或最小化到托盘时生效。
- **自动安装**：两个独立开关——「发现更新后自动安装 winget 更新」与「发现更新后自动更新官网规则」。**只对定时检查生效**；手动点「立即检查」不会自动安装。官网规则自动更新只处理**已安装且可更新**的规则，不会自动安装尚未安装的软件；没有填静默参数的规则也不会被自动更新，仍可手动勾选更新。
- **Windows 计划任务**：设置 → 填 `HH:MM` → 保存并启用（用 `schtasks` 创建名为 `WingetMate Auto Update` 的每日任务，执行 `WingetMate.exe --auto-check --auto-install`，沿用自动更新开关）。关闭应用也能后台运行，日志写入 `数据目录\logs\auto.log`。如果系统安全策略禁止创建计划任务，界面会给出错误提示，不影响应用内定时检查。
- **开机自启**：写入当前用户 `HKCU\...\Run`，启动参数 `--minimized`。

命令行参数：

```text
WingetMate.exe                 启动图形界面
WingetMate.exe --minimized     启动并最小化到托盘
WingetMate.exe --auto-check    后台检查更新后退出（可加 --auto-install）
WingetMate.exe --version       显示版本
```

### 6. 下载与保存位置

「设置 → 下载与保存位置」有两项，留空即用默认：

| 设置 | 默认位置 | 说明 |
|---|---|---|
| 安装包保存目录 | `下载文件夹\安装包\<规则id>\` | 官网规则检查 / 安装 / 更新下载的安装包（exe、msi、zip、7z 等）；保存后只保留该规则最新的一个安装包 |
| 便携版根目录 | `下载文件夹\便携版\<软件名>\` | `portable` 规则解压 / 放置的位置；规则里写 `{portableDir}\软件名` 即可跟随这个设置 |

下载文件夹按系统「下载」Known Folder 解析（支持重定向）。网盘指纹等小状态文件仍保存在数据目录 `cache\rules\<规则id>\` 下。改目录不会自动搬动已经装好的便携版软件。

---

## 内置的二十条已验证示例

内置规则在 `wingetmate/core/seed.py`，完整 JSON / 正则说明可对照「[官网规则怎么写](#官网规则怎么写)」。以下规则都经过真实联网检查与测试脚本验证（个别站点会因网络环境偶发超时，重试即可）。

| # | 软件 | 更新来源 | 安装方式 |
|---|---|---|---|
| 1 | **7-Zip** | 官网首页正则 + ip7z/7zip GitHub Releases 直链 | 静默 exe `/S`（安装包无签名，关闭验签） |
| 2 | **Everything** | voidtools 下载页 | 静默 exe `/S` |
| 3 | **火绒安全软件** | 官网版本接口 | 仅手动（个人版安装包只提供向导） |
| 4 | **FlClash** | GitHub Releases API | Inno 静默 exe |
| 5 | **奥维互动地图** | 官网下载页 | 仅手动（无静默参数） |
| 6 | **果核看图** | 官网 JSON 接口 | 静默 exe `/S` |
| 7 | **华为家庭存储** | 官网页面；下载到 zip 后自动解压内层 exe | 静默 exe `/S` |
| 8 | **WeGame** | pc.qq.com 静态详情页 | 仅手动（无静默参数） |
| 9 | **DirectX Repair（增强版绿色包）** | 蓝奏云分享（匿名） | 绿色版 `portable`（7z） |
| 10 | **GRLPackage（微软运行库合集）** | 123 云盘分享（下载需登录 Token） | 仅手动（无静默参数） |
| 11 | **HEU KMS Activator** | GitHub Releases API | 绿色版 `portable`（zip） |
| 12 | **Windows11轻松设置** | 蓝奏云分享（含提取码） | 绿色版 `portable` |
| 13 | **右键小守卫** | GitHub Releases API | 绿色版 `portable` |
| 14 | **BatteryHub（无线设备电量监控）** | GitHub Releases API | 静默 exe `/S /nolaunch /nonotify` |
| 15 | **捷传（Jevylo Drop）** | 官方更新接口 | 仅手动（向导模式） |
| 16 | **赫思CAD工具（CAD通用工具商店）** | 官网固定下载地址（无版本号正则，读安装包文件版本） | 仅手动（在线安装器） |
| 17 | **云析（YunX-Desktop）** | GitHub Releases API | Inno 静默 exe |
| 18 | **海克斯大乱斗助手** | GitHub Releases API（锚定带安装包资产的 release，避免 latest 缺资产时串版本） | Inno 静默 exe（按用户安装 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`） |
| 19 | **绝区零** | 米哈游 HoYoPlay `getGameBranches` 接口 | `external` 外部启动器（更新时打开米哈游启动器，找不到打开官网） |
| 20 | **WorkMami** | GitHub Releases API | 绿色版 `portable`（单个绿色 exe） |

说明：

- **微信** 已收录在 winget 社区清单里（`Tencent.WeChat.Universal`），默认就会出现在「软件更新」里，不需要写官网规则。如果哪天想绕开清单直接盯官网，README 历史版本里有示例字段（`https://windows.weixin.qq.com/`）。
- 很多 GitHub 项目的 API 匿名配额只有 60 次/小时；如果检查时遇到 403，等一会儿或看日志里的提示即可。
- 内置规则是「示例 + 可长期使用」的起点，网站改版后正则可能需要调整——用「测试规则」一测就知道。

---

## 安全与边界

- 官网规则的安装包只从规则解析出的 `http(s)` 地址下载，默认保存在「安装包保存目录」下的 `<规则ID>\<文件名>`；记录并展示 SHA-256 前缀，保存后只保留该规则最新的一个安装包。
- 默认要求 Authenticode 签名有效（`WinVerifyTrust`，缓存 / 离线撤销检查）才会执行安装；签名无效、证书不受信任或文件被改都会中止并在日志中说明原因。规则可单独关闭验签（例如 7-Zip 官方无签名安装包、个人开发者项目）。
- 普通规则不执行 JavaScript、不模拟点击：只对 `GET` 到的页面源码做正则匹配，因此适合静态下载页 / 更新日志页 / JSON API（如 GitHub Releases API）。
- 网盘规则走各平台公开的分享接口：蓝奏云的人机校验 Cookie 在本地按公开的固定算法计算（不运行页面脚本、不破解验证码或提取码）；123 云盘使用你自己登录后保存的 Token，程序不保存账号密码。
- 不建议全局关闭 UAC 或杀毒软件；规则安装包与 winget 安装均在当前用户会话中运行，需要管理员权限时会正常弹出 UAC。
- 所有规则、设置、缓存、日志都在本机数据目录，不向任何自有服务器上报；唯一的对外网络请求就是你去检查 / 下载的那些页面、接口与 winget。

---

## 已知限制

- 规则安装方式支持 `exe`（含 NSIS / Inno 等静默参数）、`msi`、`portable`（绿色 zip / 7z / rar 或单 exe）与 `external`（外部启动器管理）。RAR 用系统自带的 `tar.exe`（Windows 10 1803+ / 11 的 bsdtar）解压，不额外打包解压工具。需要交互或特殊参数的安装器请在规则里填对应静默参数，或保持留空（仅手动）。
- 网盘规则目前只支持蓝奏云（匿名）与 123 云盘（下载需登录）；直链有效期短，安装 / 更新时会现场重新解析一次；蓝奏云对短时间大量请求可能限流，程序会自动重试，仍失败请稍后再试。
- RSS / 动态渲染页面 / 需要登录的页面不在普通规则能力内；部分有反爬的站点可能返回 403 或超时（重试即可）。
- 版本比较按数字段逐段对比（`4.2.1 == 4.2.1.0`），不理解 `beta` / `rc` 后缀语义；日期型版本号（如 `2026.12.22`）同样按数字比较。
- winget 清单由社区维护，可能比官网慢一两天；少数固定 URL 原地覆盖的安装包在清单更新 SHA-256 的窗口期可能出现哈希不匹配，重试或等清单同步即可。
- 应用内定时检查依赖程序运行（可最小化到托盘）；完全关闭后请用 Windows 计划任务。
- 只支持 Windows（依赖 winget、注册表、WinVerifyTrust、UAC 等）。没有自动更新 WingetMate 自身的功能，请回 Release 页看新版本。

---

## 给 AI Agent 用的「添加软件」技能

仓库的 `skill/wingetmate-add-rule/` 是一个给 AI 编程助手用的技能（SKILL.md + 脚本 + 参考文档），把「官网链接 / `.url` 文件 / 网盘分享链接」丢给 Agent，说一句「添加这个软件」，它会：

1. 用 `scripts/probe_site.py` 探测官网：解析 `.url`、抓页面与 JS 线索、找安装包直链 / 接口 / 版本候选、扫本机已装软件、查 winget 是否收录；
2. 写 `rule.json`，用 `scripts/add_rule.py --rule rule.json --download-check` 实测版本解析、直链、注册表检测、签名，必要时 `--save` 写入规则库并刷新缓存、`--print-seed` 生成可粘进 `seed.py` 的代码块。

`references/` 里有字段语义、20 个真实案例的可抄 JSON 与排错清单。把 `skill/wingetmate-add-rule/` 放到你的 Agent 技能目录（不同工具目录不同，例如 `~/.workbuddy/skills/`）即可使用。这不是运行 WingetMate 所必需的，只是加速「加新软件」的流程。

---

## 开发、测试与重新打包

### 目录结构

```text
wingetmate/
  app.py               入口（参数解析 / GUI 启动 / 后台模式）
  core/                无 Qt 依赖的引擎
    winget.py          winget CLI 封装（宽表解析、流式输出、错误归类）
    rules.py           规则存储 + 校验 + 检查 / 下载 / 验签 / 静默安装 / 绿色版解压 / 外部启动器
    netdisk.py         网盘分享解析（蓝奏云匿名、123 云盘带 Token），含蓝奏 acw_sc__v2 处理
    archive.py         zip / 7z / rar 解压（7z 用内置 7zr.exe，rar 用系统 tar.exe）
    registry.py        注册表已装软件扫描、规则命中检测、PE 文件版本读取
    security.py        WinVerifyTrust、SHA-256、普通 / UAC 安装执行
    catalog.py         软件目录（规则 / winget / 手动记录、计划、合并视图、同名提示）
    versions.py        版本号解析与比较
    settings.py / paths.py / history.py / net.py / models.py / seed.py / autocheck.py / integrations.py
  ui/
    state.py           AppState：任务调度、批量操作、缓存与信号
    main_window.py     主窗口、侧栏、托盘、定时器
    updates_page.py / discover_page.py / rules_page.py / rule_dialog.py
    my_catalog_page.py / catalog_dialogs.py / logs_page.py / settings_page.py / netdisk_dialog.py
    theme.py / widgets.py / common.py
  resources/           图标、版本信息、bin/7zr.exe（7-Zip 官方独立解压器）
tests/                 测试与开发脚本
  bin/WingetMateDummy.exe  测试替身安装器（只写 HKCU 测试卸载项，结束即删）
skill/wingetmate-add-rule/  给 AI Agent 的加规则技能
screenshots/           界面截图
run.py                 源码入口
build.bat              PyInstaller 打包脚本
```

### 测试脚本

测试均使用独立的 `WINGETMATE_DATA_DIR`（以及隔离的下载目录环境变量），不会动真实数据目录，也不会往你的下载文件夹写东西。部分测试需要联网。

| 脚本 | 验证内容 |
|---|---|
| `tests/test_rule_apply.py` | 用本地 HTTP 服务 + 无害的假安装程序走通：检查 → 未安装 → 手动安装 → 官网版本升级 → 自动更新 → 已装版本核对；另验证未签名安装包被拦截、非法正则校验 |
| `tests/test_ui_layout.py` | 离屏界面自检：图标齐全、1270 与 1140 两种窗口宽度下按钮 / 下拉 / 固定列宽文本不裁切、表头与行各列对齐、对话框控件不溢出 |
| `tests/test_download_dirs.py` | 下载位置：默认 `下载\安装包` 与 `下载\便携版`、设置覆盖、`{portableDir}` 展开、桩端到端下载 → 装进便携版目录 → 标记检测 |
| `tests/test_single_exe_portable.py` | 单 exe 绿色版：安装 / 替换旧版本 / 拒绝非 exe / 非托管目录保护 / 下载不完整保护（Content-Length 不足即报错） |
| `tests/test_core.py` | 版本比较、注册表检测、二十条内置规则真实联网检查、winget 搜索 / 升级列表解析、签名校验、安装包下载与文件版本读取 |
| `tests/test_netdisk.py` | 网盘：平台识别、蓝奏云单文件 / 带提取码文件夹、123 云盘列目录与无 Token 提示、签名头、绿色版解压辅助 |
| `tests/test_huorong_rule.py` 等 | 各站点规则的配置断言 + 本地桩 + 真实联网检查（火绒、FlClash、BatteryHub、捷传、赫思CAD、云析、海克斯大乱斗助手、WorkMami、绝区零、DirectX Repair、HEU KMS、Windows11轻松设置、右键小守卫、奥维 / 果核看图 / 华为家庭存储 / WeGame 等） |
| `tests/test_catalog.py` | 软件目录合并视图、计划、忽略名单、同名提示 |
| `tests/shot.py` | 开发用截图脚本（`--check` 会先联网检查；`--test` 会点开对话框测试） |
| `tests/smoke_exe.py` | 对打包后的 `WingetMate.exe` 做 `--auto-check` 与 GUI 启动冒烟 |

运行方式（在仓库根目录）：

```powershell
python tests\test_core.py
python tests\test_rule_apply.py
python tests\test_download_dirs.py
python tests\test_ui_layout.py
```

> 界面自检需要 Qt 的 `offscreen` 平台：`set QT_QPA_PLATFORM=offscreen`。
> 各站点规则测试与 `test_core.py` 需要网络；GitHub API 有匿名限流，遇到 403 等一会儿再跑。

---

## 引用、参考与致谢

这个项目是一个「把别人做过的几件好事凑到一起」的小工具。下面把**参考了谁的想法、谁的协议、谁的库、谁的接口**都列清楚；除特别注明外，未复制这些项目的源代码或资源。

### 1. 同类软件 / 理念启发

| 来源 | 许可 | 与本项目的关系 |
|---|---|---|
| [**UniGetUI**](https://github.com/marticliment/UniGetUI) | GPL-3.0 | 起点：最初的问题就是「能不能在 UniGetUI 里把微信官网加为源」。它的「多来源聚合 + 更新列表 + 分类标签」界面组织方式给了本项目启发；未使用其代码或素材 |
| [**YunX-Desktop（云析）**](https://github.com/tidain/YunX-Desktop) | AGPL-3.0 | 网盘支持参考了它对**蓝奏云 / 123 云盘**分享协议的实现流程（蓝奏 `acw_sc__v2` 校验、`ajaxfiles` / `ajaxfolder` / `filemoreajax` 流程、123 云盘签名头与 `download-v2` 流程）。本项目的 `wingetmate/core/netdisk.py` 是用 Python 独立重写的实现，不是复制其源码；同时「云析」本身也作为一条内置更新规则存在 |
| [**Ketarin**](https://ketarin.org/) | — | 「为每个官网写一条正则规则来跟踪版本与下载地址」这一想法的来源（与 winget 互补） |
| [**Ninite**](https://ninite.com/) | — | 「勾选一批软件、一次装完」的交互灵感 |
| [**winget（Windows Package Manager）**](https://github.com/microsoft/winget-cli) | MIT | 安装 / 升级 / 搜索引擎；复用其 `upgrade` / `install` / `search` 命令与社区清单（[winget-pkgs](https://github.com/microsoft/winget-pkgs)，MIT）；静默参数 `--silent` 也来自 winget |

### 2. 依赖的开源库与二进制

| 组件 | 许可 | 用途 |
|---|---|---|
| [**PySide6-Essentials（Qt for Python）**](https://doc.qt.io/qtforpython-6/) | LGPL-3.0 | 桌面界面（Qt 6 Widgets / Svg） |
| [**PyInstaller**](https://pyinstaller.org/) | GPL-2.0（含 bootloader 打包例外条款，允许打包非 GPL 程序） | 把项目打包成单文件 exe |
| [**Pillow**](https://python-pillow.org/) | MIT-CMU（HPND） | 开发期用 `tests/make_icon.py` 生成应用图标（不随程序分发） |
| [**7-Zip 的 `7zr.exe`**](https://www.7-zip.org/download.html) | GNU LGPL（7-Zip 整体另含 unRAR 限制；7zr 为独立精简版） | 解压 7z 安装包 / 绿色包；随包内置于 `wingetmate/resources/bin/7zr.exe` |
| Windows 自带 `tar.exe`（bsdtar / libarchive） | BSD-2-Clause（系统组件） | 解压 rar（仅运行时调用系统程序，不随包附带） |
| Python 标准库 | PSF-2.0 | `urllib`、`zipfile`、`winreg`、`ctypes`、`json`、`re` 等 |
| 界面字体 | 系统自带 | `Segoe UI` / `Microsoft YaHei UI`；不随包分发字体文件 |

### 3. 数据源与协议参考

内置规则的数据源都是**各软件官网 / 官方发布页**（详见上文「内置的二十条已验证示例」表格）；这里列出规则依赖的第三方接口与文档：

- **GitHub Releases API**（`api.github.com`）—— FlClash、HEU KMS、右键小守卫、BatteryHub、云析、海克斯大乱斗助手、WorkMami 等规则的版本与资产来源；[GitHub REST API 文档](https://docs.github.com/rest)。
- **米哈游 HoYoPlay / 启动器接口**（`hyp-api.mihoyo.com` 的 `getGameBranches`、`api-takumi.mihoyo.com` 的 `download_porter` 等）—— 绝区零规则的版本来源；接口所有权归米哈游，本项目只读调用。
- **蓝奏云** 匿名分享接口与 `acw_sc__v2` 反爬校验算法 —— 公开资料整理，本项目在本地计算 Cookie、不运行页面脚本。
- **123 云盘** 分享列表 / 登录 / 下载签名接口 —— 通过用户自己的账号登录换取 Token。
- **各软件官网 / 官方更新接口**：7-Zip（7-zip.org、ip7z/7zip）、voidtools、火绒（huorong.cn）、奥维（ovital.com）、果核看图（ghxi.com / lovestu.com）、华为消费者官网、腾讯 WeGame（pc.qq.com）、捷传（biandangroup.com）、赫思CAD（hesicad.com）等。
- **安装器静默参数**：NSIS 安装包的 `/S`、Inno Setup 的 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`（[Inno Setup 官方文档](https://jrsoftware.org/ishelp/)）、`msiexec` 的标准静默参数；个别项目的参数以其源码 / 打包脚本为准（例如 BatteryHub 的 `/S /nolaunch /nonotify` 来自其仓库 `setup.rs`，海克斯大乱斗助手来自其仓库 `packaging/LolHex.iss`）。
- **未内置但文档中出现过的示例**：微信官网（`windows.weixin.qq.com`）——仅作示范，微信本体已由 winget 清单覆盖。

### 4. 关于「设置」与交互

- 本项目的全部设置项（定时检查间隔、自动更新开关、忽略名单、下载与保存位置、开机自启 / 计划任务、123 云盘 Token 等）均由本项目**自行设计**，保存在自己数据目录的 `settings.json` 里；不读取、也不修改其他软件的配置文件。命令行参数沿用 winget 的公开约定（`winget install / upgrade / search`、`--silent`、`--accept-source-agreements`）。
- 「隐藏 winget 更新 / 忽略名单」对应 winget 自身的 pin / skip 习惯与 UniGetUI 的隐藏更新功能，但存储与实现在本项目内独立完成（`hiddenWingetIds` / `hiddenWingetNames`）。
- 界面布局（侧栏 6 页、三张统计卡、来源标签、底部操作栏）参考了 UniGetUI 等现代软件的常见组织方式；图标与配色为本项目自制（见下）。

### 5. 界面素材

- 应用图标：由 `tests/make_icon.py`（Pillow）生成，为项目自制。
- 界面里的线性 SVG 图标：采用 24×24 线性图标风格（与 [Feather Icons](https://feathericons.com/)（MIT）/ [Lucide](https://lucide.dev/)（ISC）等开源线性图标风格一致），路径由本项目手写维护在 `wingetmate/ui/theme.py`，未直接打包其图标文件。
- 截图：`tests/shot.py` 与开发脚本渲染生成，仅作展示。

### 6. 开发方式

本项目由使用者在 **[WorkBuddy](https://www.workbuddy.cn/)（CodeBuddy）** 里与 AI 编程助手协作完成：需求、选型、验收与真机测试由使用者负责，大部分代码、规则与文档由 AI 助手编写；不同阶段用过不同的模型，界面与代码风格曾出现不统一（1.9.1 起做过一轮统一整理）。因此如果你读代码时觉得「这样写也行但另一种写法更好」，很正常——欢迎提 Issue / PR。

以及测试过程中被检查、被更新的每一位**软件作者**：感谢你们把软件放到官网、GitHub 与网盘分享里，让规则有东西可盯。（规则里的版本号与颜色，最终都属于他们。）

### 7. 不想被收录？

内置规则只是对公开页面的只读抓取，不包含任何软件的安装包本体。如果你是某个软件的作者 / 站点管理员，不希望自己的页面被检查或不想出现在内置示例里，欢迎提 Issue，我会移除对应规则。

---

## 许可证与免责声明

- 本项目**源代码**采用 [MIT License](LICENSE) 发布；`wingetmate/resources/bin/7zr.exe` 遵循其上游许可（见上文），不适用 MIT。
- 本项目与微软、米哈游、蓝奏云、123 云盘、UniGetUI、云析等没有任何隶属或官方关联；所有第三方名称、商标、接口属于各自权利人。
- 规则只做公开页面的只读抓取与安装包下载，**不提供任何破解、绕过授权或激活机制**；内置的「HEU KMS Activator」等规则只是跟踪对应公开项目的版本，软件的使用与合规请自行判断。
- 本工具会下载并运行第三方安装程序：请只使用可信来源的规则，并自行承担使用风险。自动更新默认关闭；开启前请确认已填静默参数的规则都来自你信任的官方渠道。
- 软件按「现状」提供，不附带任何明示或暗示的担保；因使用本工具造成的任何数据丢失、软件异常或账号问题，作者不承担责任。

---

如果这个工具帮你省了事，给个 Star 就是最好的感谢 ⭐
