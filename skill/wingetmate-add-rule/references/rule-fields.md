# 规则字段参考（界面名 ↔ JSON 键 ↔ 真实语义）

源码位置：`<project>/wingetmate/core/models.py`（字段）、`core/rules.py`（解析/检查/安装）、`core/registry.py`（已装检测）。

## 字段表

| 界面名 | JSON 键 | 默认值 | 大白话 | 真实语义（实现细节） |
|---|---|---|---|---|
| 软件名称 | `name` | 空 | 列表里显示的名字 | 必填 |
| 官网地址 | `homepage` | 空 | 给人看的官网首页 | 当 `pageUrl` 为空时，`homepage` 就是监控页面；也是更新页副标题里显示的域名 |
| 监控页面 URL | `pageUrl` | 空 | 程序真正去读的页面/接口 | 生效值 = `pageUrl or homepage`；必须 `http(s)://` 开头。GET 到的文本（HTML/JSON 都行）交给两个正则。**如果它看起来是蓝奏云 / 123 云盘的分享链接（或 `netdisk` 显式指定了平台），就改为网盘解析流程**：调用 `core/netdisk.py` 列目录 / 取直链，不再抓网页 |
| 版本号正则 | `versionRegex` | 空 | 按规律把版本号抠出来 | 在页面文本上 `re.search`，`re.I \| re.S`，取**第一个非空捕获组**；没捕获组则取整个匹配。**网盘规则**下匹配对象是分享里的**文件名**。**留空**则进入“下载安装包读文件版本”模式：普通规则每次检查都会下载安装包并 `get_file_version`（慢）；网盘规则会把版本按文件指纹（`netdisk_state.json`）缓存，文件没变不重复下载，压缩包会先解压出主程序再读版本 |
| 下载链接正则 | `downloadRegex` | 空 | 按规律把下载地址抠出来 | 在页面文本上 `re.search`（同上 flags），取第一个非空捕获组；做 `html.unescape`、去首尾引号、把 JSON 转义 `\/` 还原成 `/`，再 `urljoin(页面最终地址, 捕获值)`。只对**源码**匹配，不执行 JS |
| 固定下载地址 | `downloadUrl` | 空 | 下载链接永远不变时直接填 | 与 `downloadRegex` 同时填写时**优先用它**；`{version}` 会替换成版本号（此时必须有 `versionRegex`，否则校验不通过）；同样相对地址按页面地址补全 |
| 网盘类型 | `netdisk` | 空 | 这条规则的下载来源是不是网盘 | `""` 自动按分享链接识别；可显式填 `lanzou` / `pan123`。只支持蓝奏云（`lanzou*` / `lanz*` 域名，匿名）与 123 云盘（`123pan.com/s/…`、`123865.com/s/…`、`share.123pan.cn/123pan/…`，下载需登录 Token） |
| 提取码 | `netdiskPwd` | 空 | 分享的提取码 | 蓝奏云文件夹 / 带密码的分享需要；没有就留空。不能包含空格 |
| 网盘文件名正则 | `netdiskFile` | 空 | 从分享里挑出要装的文件 | 对文件列表的 `name` 或 `文件夹/文件名` 做 `re.search(..., re.I)`；不填时只有「分享里仅一个可安装文件（.exe/.msi/.zip/.7z/.rar）」才会自动选中；多个匹配时选名字里数字版本号最大的那个 |
| 安装包类型 | `installerType` | `exe` | 安装包是 exe、msi、绿色压缩包，还是交给厂商启动器管理 | 接受 `exe` / `msi` / `portable` / `external`。msi 实际执行 `msiexec /i "<文件>" /qn /norestart [silentArgs]`；exe 直接执行文件并附带 `silentArgs`；下载到 zip / 7z / rar 时，exe / msi 规则自动解压并运行其中最大的 exe（如华为家庭存储）；`portable` 见下一行；`external`（1.9.0 起）见「启动器路径」 |
| 解压目录 | `installDir` | 空 | 绿色版解压到哪 | `portable` 必填；支持 `{portableDir}`（1.9.3 起：便携版根目录，默认「下载文件夹\便携版」，可在设置页修改）和 `%LOCALAPPDATA%` 等环境变量，必须是绝对路径；推荐写 `{portableDir}\软件名`。下载产物也可以是**单个 .exe 绿色程序**（Tauri/Electron 应用常见，1.8.3 起）：校验 MZ 魔数与可选验签后直接放进 installDir 并写标记，更新时替换旧版本号 exe；解压后挑层级最浅的 exe 当主程序（`_pick_exe(..., portable=True)`），按 `requireSignature` 校验主程序；**外层文件夹展开**（1.5.0）：压缩包只有一个顶层文件夹、且其余顶层条目只是文档/快捷方式类（`.url/.txt/.md/.jpg/.png/.pdf` 等）时，只把这个文件夹里的内容装进 `installDir`（`bin/` 这种带同级兄弟目录的布局不展开）；复制完在目录里写 `.wingetmate-portable.json`（`version` / `mainExe` / `name`）。已存在且非空、又没有该标记的目录会拒绝覆盖；不能是磁盘根 / 系统目录 / 用户主目录本身。不写注册表、不需要静默参数，可以参与自动更新 |
| 启动器路径 | `launcherPath` | 空 | `external` 用：更新时打开哪个启动器 | `external` 规则只跟踪版本（必须有 `versionRegex`，**不需要** `downloadRegex` / `downloadUrl` / `silentArgs` / `installDir`，也不能用网盘分享）。检查时只抓 `pageUrl` 取版本 + 检测已装版本；`apply` 不下载任何东西：`launcherPath` 指向的 exe 存在就用 `os.startfile` 打开它（支持 `%ProgramFiles%` 等环境变量），找不到或留空就用浏览器打开 `homepage`；返回消息提示“在启动器里完成更新，完成后回到 WingetMate 点检查全部”。**`autoUpdate` 必须为 `false`**（校验报错、自动更新队列也会跳过、`apply(auto=True)` 直接跳过）；更新页行状态显示「已打开启动器」，不会假装已更新 |
| 静默安装参数 | `silentArgs` | 空 | 让安装包不弹窗口的参数 | exe 留空 = 弹出安装向导（程序会 `runas` 提权并等到安装程序退出，然后核对注册表版本）；**留空时引擎拒绝自动更新**（`auto=True` 直接返回“规则没有填写静默安装参数”）。msi 可留空（默认已经静默）。`portable` / `external` 不使用 |
| 管理员权限安装 | `elevate` | `true` | 是否需要 UAC 提权 | true 走 `ShellExecuteExW(runas)`；用户在 UAC 点取消 → 返回“已取消管理员授权（UAC）”。false 用 `subprocess` 以当前用户运行（隐藏窗口） |
| 校验数字签名 | `requireSignature` | `true` | 安装前验“身份证” | `WinVerifyTrust`（离线吊销检查）。无效/缺失则中止安装并报原因。厂商确实不签名（7-Zip）时才关 |
| 自动更新 | `autoUpdate` | `true` | 定时检查后要不要自动装它 | 只有设置里开了「自动更新官网规则」且 `autoUpdate=true` 的规则才会被自动处理；只处理已装且状态为 `update` 的规则；**没填静默参数的规则不要设 true**；`external` 必须为 `false` |
| 启用 | `enabled` | `true` | 是否参与检查和列表 | 停用的规则不检查、不显示在更新页 |
| 已装显示名正则 | `detectNameRegex` | 空 | 在“应用和功能”里认名字 | 在注册表卸载项的 `DisplayName` 上 `re.search(..., re.I)`。扫描 HKLM/HKCU 的 32/64 位卸载项，跳过 `SystemComponent`、`ParentKeyName` 和空名字；命中多个取版本最高。**`portable` 规则允许留空**（连同 `detectFile` 一起留空时按解压目录标记检测）；`exe`/`msi`/`external` 规则 `detectNameRegex` 与 `detectFile` 至少要填一个 |
| 发布者包含 | `detectPublisher` | 空 | 进一步按发布者过滤 | 大小写不敏感的**子串**匹配（`Publisher` 字段） |
| 文件版本兜底路径 | `detectFile` | 空 | 注册表认不出、或认出但没写版本号时读某个 exe 的版本 | 支持 `%ProgramFiles%` 等环境变量与 `{portableDir}` 占位符（1.9.3 起）；读 `ProductVersion`/`FileVersion` 资源，取第一个 `\d+(\.\d+)+`，读不到再退回固定文件版本。**先确认它等于软件版本**；`portable` 规则的路径要写外层文件夹**展开后**的 exe（如 `{portableDir}\Win11EasySet\Windows11轻松设置.exe`），exe 名带版本号就别填、交给标记文件 |
| 备注 | `notes` | 空 | 给未来的自己看的说明 | 规则页副标题里显示 |
| — | `id` | 自动 | 规则唯一标识 | 小写字母/数字/横线；保存时若为空会由名字自动生成（中文名会变成 `rule-xxxxxx`）。内置规则用短横线小写 id（`huorong`） |

其他运行时行为：

- 状态：`update`（官网更新）、`current`（已最新/已装比官网还新）、`not_installed`、`installed_unknown`（认出软件但读不到版本）、`error`。
- 版本比较按数字段逐段比，支持字母后缀（`1.5.0.1424b`）和不等长（`4.2.1` == `4.2.1.0`）。
- 下载位置（1.9.3 起）：规则下载的安装包放在「安装包保存目录」下的 `<id>\<文件名>`——默认 `下载文件夹\安装包\<id>\`，可在设置页修改（settings 的 `installerDir`，留空 = 默认）；`netdisk_state.json` 等状态文件仍留在数据目录 `cache\rules\<id>\`。每次下载前清掉该规则安装包目录里的旧安装包（状态文件在数据目录不受影响）；检查阶段若已下载过（无版本正则模式）会直接复用。
- 网盘规则：状态里额外记录 `file_name` / `file_size` / `platform`；`download_url` 是分享链接（不是会过期的直链）。`apply` 时现场调 `netdisk.resolve_download` 换直链再下载；`netdisk_state.json` 记录 `fingerprint/latest/cached_file/cached_fp`，安装成功后清理网盘安装包与缓存标记。
- 归档（`core/archive.py`）：按文件魔数识别 zip / 7z / rar——zip 用 `zipfile`，7z 用内置 `wingetmate/resources/bin/7zr.exe`，rar 用 Windows 自带的 `%SystemRoot%\System32\tar.exe`（bsdtar / libarchive，Win10 1803+ 都有；没有时回退已安装的完整版 `7z.exe`，`7zr`/`7za` 不支持 rar）；`portable` 解压目录里会放 `.wingetmate-portable.json` 标记。
- `external` 规则（1.9.0）：`status.download_url` 填的是 `homepage`（仅提示用）；更新页/规则页显示「外部启动器」标签；点更新/安装 → `apply` 只打开 `launcherPath`（`_launch_external`，测试可 monkeypatch）或官网（`_open_external_url`），不下载、不装；`_update_keys` 对这类规则不会把状态改成「已是最新」，而是重新 `RuleEngine.check` 一次（真实已装版本），行状态显示「已打开启动器」；`auto_update_sync` 跳过它们。
- 已装检测顺序：注册表（显示名+发布者，多条取最高）→ 注册表命中但无版本号时读 `detectFile` → 直接读 `detectFile` 文件版本 → `portable` 规则读解压目录里的 `.wingetmate-portable.json`（要求记录的主程序文件仍在）→ 都没有则视为未安装。
- 下载后记录 SHA-256 到日志（输出里显示前 16 位 + 完整值在安装输出/历史记录里）。
- 规则存储：`%LOCALAPPDATA%\WingetMate\rules.json`（数组，camelCase 键）；`--save` 会按 `id` upsert，并把本次检查状态写进 `cache.json` 的 `ruleStatuses[id]`。

## 正则规矩

- flags 固定 `re.I | re.S`：忽略大小写、`.` 能匹配换行。
- 取**第一个非空捕获组**；写 `( … )` 时确认里面只包住你要的结果。
- 页面是**原始 HTML 源码**（含标签、换行、多余空格、`&amp;` 等实体）。空格可能换行 → 用 `\s+`；引号属性用 `["']` 或 `["]`。
- JSON 接口里常见 `\/` 转义：`"x64UrlAll":"https:\/\/down-tencent.huorong.cn\/sysdiag-all-x64-6.0.13.5-2026.12.22.1.exe"`，对应 Python 规则 `"x64UrlAll"\s*:\s*"(https:\\/\\/[^"]+?\.exe)"`；引擎捕获后自动把 `\/` 还原成 `/`。
- JSON 写进 `rule.json` 文件时还要再做一层 JSON 字符串转义（反斜杠翻倍、引号 `\"`）。用脚本生成最保险：
  ```python
  import json
  rule = {"id": "...", "versionRegex": r'"version"\s*:\s*"([\d.]+)"'}
  open("rule.json", "w", encoding="utf-8").write(json.dumps(rule, ensure_ascii=False, indent=2))
  ```
- 版本号模式兼容未来变化：`[\d.]+`、`\d+(?:\.\d+)+`、`[\d.]+b?`。不要写死当前版本号。
- 下载正则兼容架构与目录变化：`[^"]*?`、`[\d.]+`。只选一个架构（一般 x64；ARM 机器再换 arm64）。
- 不要用“页面里第一个版本号”这种写法——日期、库版本、旧更新日志都会混进来；锚定版本号旁边的文字（`Download 7-Zip\s+`、`下载\s+(\d+…)\s*\(64位\)`）或 JSON 键名（`"version"\s*:`）。
- 只要官方/官方 CDN 的地址。
- 下载地址可以不以 `.exe` 结尾（例如接口 `/release-files/269/download`）：只要返回的是 exe 字节，引擎会把缓存文件命名为 `<id>.exe` 后再执行（果核看图）。

## 选择检测方式的顺序

1. `detectNameRegex` + `detectPublisher`（首选；来自 `probe_site.py --keyword` 的输出）
2. 名字易变时加 `detectFile` 兜底（先验证文件版本等于软件版本）；名字对上了但注册表缺 `DisplayVersion`（如 WeGame）也会自动回退到 `detectFile`
3. 只写 `detectFile`（注册表里名字实在认不出时）

## 自动更新的判定（`ui/state.py::auto_update_sync`）

- 设置「自动更新官网规则」开启 **且** 规则 `autoUpdate=true` **且** 规则已启用 **且** 状态为 `update`（已装且有新版）→ 才会加入自动更新队列。
- 未安装的规则不会被自动安装。
- 没填静默参数的 exe 规则：即便被选中，引擎也会拒绝（`auto=True` 检查 `silent_args`），所以直接 `autoUpdate=false`，避免日志里出现无意义的失败。
- `external`（外部启动器）规则：`autoUpdate` 必须为 `false`，队列里也会显式跳过；`apply(auto=True)` 返回 skipped。

## 缓存/数据文件速查

| 文件 | 内容 |
|---|---|
| `rules.json` | 规则数组（`add_rule.py --save` 或程序里保存） |
| `cache.json` | `upgrades`、`ruleStatuses`（每规则最新检查状态）、`checkedWingetAt`、`lastCheckAt` |
| `settings.json` | 定时检查、自动更新开关、托盘、自启、计划任务时间、`pan123Token` / `pan123Account` / `pan123Uuid`（123 云盘凭据与设备 ID）等 |
| `history.json` | 最近 300 条操作记录（含安装器输出） |
| `cache\rules\<id>\` | `netdisk_state.json`（网盘文件指纹与缓存的版本号）等状态文件；下载的安装包默认放在 `下载文件夹\安装包\<id>\`（1.9.3 起，`installerDir` 可改） |
| `logs\auto.log` | `--auto-check` 后台日志 |
