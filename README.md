# Stella 资源更新工具

非官方 Windows 命令行工具，提供版本发现、Catalog 快照和差分、按类别下载、音乐提取和旧下载状态迁移。源码发行包不包含游戏资源、登录信息、代理设置或下载记录。

## Windows 快速开始

1. 安装 [Python 3.12（64 位）](https://www.python.org/downloads/)，勾选 **Add python.exe to PATH** 或安装 Python Launcher。无需预装项目依赖或浏览器。
2. 解压源码或克隆仓库后，双击 `setup.bat`。首次安装需要联网，脚本会创建项目专用的 `.venv`，安装 Python 依赖和 Playwright Chromium，并生成 `private/settings.json`。
3. 双击 `start.bat` 打开中文菜单。在线发现需要使用自己有效的 DMM 登录 Cookie。将只包含 DMM 和 `siprj.com` 相关站点的浏览器 JSON 或 Netscape Cookie 文件放在 `private/`，在 `private/settings.json` 中设置路径。
4. 配置后双击 `update.bat`，或在菜单中分别扫描和下载。

设置示例（`private/settings.json`）

```json
{
  "cookies_file": "private/cookies.json",
  "proxy": null,
  "download_dir": "downloads",
  "categories": ["music", "cards"]
}
```

`proxy` 可选，例如 `http://127.0.0.1:7890`。如果网络需要代理，请自行配置可访问目标站点的节点。Cookie 和带认证的代理地址只保存在本机。自定义下载路径建议设在仓库外，以免误提交。

## 命令行

在项目目录打开 PowerShell。

```powershell
.\.venv\Scripts\stella.exe --help
.\.venv\Scripts\stella.exe list
.\.venv\Scripts\stella.exe scan --visible --category music --category cards
.\.venv\Scripts\stella.exe download
.\.venv\Scripts\stella.exe update
.\.venv\Scripts\stella.exe download --category music --full
```

- `scan` 保存当前 Catalog 和差分报告。首次没有历史基线时生成所选类别的全量报告。
- `download` 默认使用最近报告，下载所选变化资源及依赖。`--full` 补齐当前版本所选资源，仍会跳过校验成功的文件。
- `music` 包含歌曲和 BGM。其他类别为 `bgm`、`cards`、`dynamic`、`other`、`all`。使用 `--pattern` 可继续按路径筛选。
- `list` 列出本地快照。用 `diff OLD_ID NEW_ID` 比较同平台快照，或在扫描时用 `--baseline OLD_ID` 指定基线。
- `history` 列出内置历史版本索引。`history --fetch` 尝试联网获取对应 Catalog。历史索引不保证远端文件持续可用。
- `import-legacy MANIFEST DIRECTORY SNAPSHOT_ID` 按包名、版本哈希和大小检查旧文件并迁移状态。

已有合法取得的配置和匹配的 Catalog 时，可以离线扫描，无需 Cookie。

```powershell
.\.venv\Scripts\stella.exe scan --config 'C:\path\to\Config.json' --catalog 'C:\path\to\catalog.bin'
```

`--root` 可指定独立工作目录，放在子命令前。`private/` 保存本机设置，`.stella/` 保存快照、报告和下载状态，`downloads/` 保存资源及提取后的音频。同一工作目录同时只运行一个下载进程。

## 开发与测试

执行安装脚本后，在 PowerShell 中运行。

```powershell
.\.venv\Scripts\python.exe -m pip install '.[test]'
.\.venv\Scripts\python.exe -m pytest -q
```

测试使用本地 HTTP 服务、合成样本和受控 Chromium 请求，不需要真实游戏账号。GitHub Actions 在 Windows 和 Python 3.12 上执行安装与测试。

## 第三方依赖

Unity Addressables Catalog 解析使用 PyPI 上的 [addressablestools 0.1.7](https://pypi.org/project/addressablestools/0.1.7/)，由安装脚本通过依赖声明安装。游戏资源的权利归各自权利方所有，请仅处理你有权访问和使用的内容。
