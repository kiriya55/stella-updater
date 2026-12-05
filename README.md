# Stella 资源更新工具

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows-0078D4)
![License](https://img.shields.io/badge/License-MIT-green)

非官方 Windows 命令行工具。用于观测 Stella 客户端启动时下发的资源配置，把 Catalog 归档成不可变快照，按类别做版本差分，并只下载变化的部分；音乐类资源可直接从 Unity 包中提取原生音频。

仓库只包含源码、脚本和测试，不含游戏资源、登录信息、代理设置或下载记录。

> 本项目与游戏发行方无关，未获授权或背书。请仅处理你有权访问和使用的内容，游戏资源权利归各自权利方所有。因使用本工具产生的任何后果由使用者自行承担。

## 功能

- **版本发现**：用 Playwright 启动真实浏览器加载游戏入口，捕获配置响应与 Catalog，不重放有时效的启动 token。
- **不可变快照**：Catalog 按内容哈希归档，同版本号但内容变化也不会覆盖旧快照；快照损坏会被检测并拒绝加载。
- **分类差分**：按 `music` / `bgm` / `cards` / `dynamic` / `other` 选择资源，输出新增、删除、变更清单与字节数。
- **依赖闭包下载**：只下变化的包，同时补齐本地缺失的共享依赖；按内容身份命名，SHA256 逐文件校验。
- **音乐提取**：从带伪头的 Unity 包里导出 OGG / M4A / WAV / FLAC / MP3，按 `平台/歌曲或BGM` 分目录，文件名带内容标识前缀。
- **可恢复**：下载批次先落盘为 pending，进程被杀后下次运行自动重试失败与未完成项，已校验文件不会重复下载。
- **离线可用**：已有合法的 `Config.json` 和匹配的 `catalog.bin` 时，完全不需要 Cookie 和网络。
- **旧数据迁移**：`import-legacy` 按包名、版本哈希与大小校验旧清单和旧文件，只迁移状态不改动原文件。

## 环境要求

- Windows 10/11
- Python 3.12（64 位），安装时勾选 **Add python.exe to PATH** 或保留 Python Launcher
- 首次安装需要联网：装依赖与 Playwright Chromium

## 安装

```text
setup.bat        # 创建 .venv、安装依赖、安装 Chromium、生成 private/settings.json
```

`setup.bat` 只是调用 `setup.ps1`。手动执行等价于：

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

脚本会挑选可用的 Python 3.12 建虚拟环境，重复运行会复用已有的 `.venv`；`.venv` 版本不对或已损坏时会直接报错而不是静默降级。

## 配置

安装后编辑 `private/settings.json`（该目录与文件已在 `.gitignore` 中排除）：

```json
{
  "cookies_file": "private/cookies.json",
  "proxy": null,
  "game_url": "https://play.games.dmm.com/game/siprj_652934/",
  "download_dir": "downloads",
  "categories": ["music", "bgm", "cards"]
}
```

- `cookies_file`：浏览器导出的 JSON 或 Netscape 格式 Cookie 文件。工具只接受 DMM 与游戏相关域名，出现其他域名会直接报错，避免误传整站 Cookie。
- `proxy`：可留 `null`，或填 `http://127.0.0.1:7890`、`socks5://127.0.0.1:1080` 等。带用户名密码的代理只从环境变量式配置读取，不会写入日志或异常信息。
- `download_dir`：建议指向仓库外的目录，避免误提交大文件。
- `categories`：默认类别，CLI 的 `--category` 优先。

在线发现用你自己的账号 Cookie，不做登录自动化，也不要求账号密码。

## 使用

双击 `start.bat` 打开中文菜单：

```text
1. 自动发现并扫描更新
2. 下载最近扫描的卡牌和音乐
3. 查看版本快照
4. 获取已知历史 Catalog
5. 初始化/查看设置路径
0. 退出
```

或直接用命令行（`update.bat` 等价于 `stella update`）：

```powershell
.\.venv\Scripts\stella.exe --help
.\.venv\Scripts\stella.exe scan --visible --category music --category cards
.\.venv\Scripts\stella.exe download
.\.venv\Scripts\stella.exe update
.\.venv\Scripts\stella.exe list
.\.venv\Scripts\stella.exe diff OLD_ID NEW_ID
```

### 子命令

| 命令 | 作用 |
| --- | --- |
| `init` | 生成本地设置模板并打印路径 |
| `menu` | 中文交互菜单（无子命令时默认进入） |
| `discover` | 只做配置发现，打印当前 Catalog 地址，不落快照 |
| `scan` | 发现或导入配置与 Catalog，保存快照并生成差分报告 |
| `update` | `scan` + `download` 一步完成 |
| `download [SNAPSHOT]` | 下载所选资源，自动补齐缺失依赖；省略 ID 时用最近一次报告 |
| `diff OLD NEW` | 比较两个同平台快照 |
| `list` | 列出本地快照 |
| `history [--fetch]` | 列出内置历史版本索引，加 `--fetch` 尝试联网抓取对应 Catalog |
| `import-legacy MANIFEST DIR SNAPSHOT` | 校验并迁移旧清单与旧文件的状态 |

### 常用参数

| 参数 | 说明 |
| --- | --- |
| `--root PATH` | 指定独立工作目录，**放在子命令之前** |
| `--visible` | 显示浏览器，便于处理需要人操作的登录页 |
| `--config PATH` | 直接读配置 JSON 或抓包响应文件，跳过联网发现 |
| `--catalog PATH` | 导入已有 Catalog，离线扫描 |
| `--cookies PATH` | 临时覆盖 Cookie 文件路径 |
| `--proxy URL` | 临时覆盖代理 |
| `--platform WebGL\|Windows\|Android` | 覆盖平台，跨平台快照不能互相差分 |
| `--category X` | 可重复，取值 `all music bgm cards dynamic other` |
| `--pattern GLOB` | 可重复，按资源路径继续筛选 |
| `--baseline ID` | 指定基线快照，不指定则自动对比同平台上一份 |
| `--full` | 下载所选类别全量，仍跳过已校验的文件 |
| `--workers N` | 并发数，`1–32`，默认 8 |
| `--legacy-hash` | 使用旧版 `name+hash+key` 的 URL 公式 |

离线扫描（不需要 Cookie 和网络）：

```powershell
.\.venv\Scripts\stella.exe scan --config 'C:\path\to\Config.json' --catalog 'C:\path\to\catalog.bin'
```

## 工作目录

```text
private/                     本机设置、Cookie、当前配置（已忽略）
.stella/snapshots/           不可变快照：catalog.bin + snapshot.json
.stella/reports/             每次扫描的差分报告
.stella/latest-report.json   最近一次报告
.stella/transfers.json       逐文件下载状态与输出音频校验值
downloads/                   原始包（需要保留时）与 audio/ 提取结果
```

同一工作目录同时只允许一个下载进程。

## 开发与测试

```powershell
.\.venv\Scripts\python.exe -m pip install '.[test]'
.\.venv\Scripts\python.exe -m pytest -q
```

测试完全自包含：本地 HTTP 服务、合成 Catalog 与合成音频样本、受控的 Chromium 请求，不需要真实账号或真实游戏资源，也不发起外网访问。仓库**不含 CI 配置**，请在本地执行上述命令。

代码结构：

```text
src/self_dl/
├── cli.py          命令行与中文菜单
├── discovery.py    浏览器观测、Cookie 与代理校验
├── bootstrap.py    配置响应解码（msgpack + AES-CBC）
├── index.py        Catalog 解析、资产到包的反向索引与依赖闭包
├── snapshots.py    快照存储与差分
├── workflow.py     scan / report / 下载计划组装
├── transfers.py    并发下载、SHA256 校验、断点状态
├── audio.py        Unity 包音频提取
└── history.json    内置历史版本索引
```

## 常见问题

**提示“请在 private/settings.json 填写有效 Cookie 文件路径”**
Cookie 文件不存在或路径不在工作目录内。相对路径按工作目录解析，或改用 `--cookies` 直接给绝对路径。

**启动超时，未收到有效配置**
先用 `--visible` 看到浏览器页面，确认登录状态与代理是否正常；必要时在 `private/settings.json` 里配置 `proxy`。

**Cookie 文件被拒绝**
导出时只勾选 DMM 与游戏站点。工具会校验域名白名单，混入其他站点会整份拒绝。

**下载失败但包显示“pending”**
进程被杀或网络中断时状态会停在 pending，下次 `download` / `update` 会自动重试，无需手动清理。

**换机器后想复用旧资源**
用 `import-legacy` 指向旧清单与旧文件目录：只有包名、版本哈希、大小三者都匹配的才迁移状态，原文件不会被移动。

## 第三方依赖

| 依赖 | 用途 |
| --- | --- |
| [addressablestools 0.1.7](https://pypi.org/project/addressablestools/0.1.7/) | Unity Addressables Catalog 解析 |
| [UnityPy 1.25.4](https://pypi.org/project/UnityPy/) | 从 Unity 包提取 AudioClip |
| [playwright](https://pypi.org/project/playwright/) | 真实浏览器观测启动流程 |
| [cryptography](https://pypi.org/project/cryptography/) | 配置响应 AES 解密 |
| [msgpack](https://pypi.org/project/msgpack/) | 配置响应反序列化 |
| [requests](https://pypi.org/project/requests/) | 下载与 Catalog 抓取 |

## 许可证

[MIT](LICENSE)
