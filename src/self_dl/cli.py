"""Command line and Chinese menu for the resource updater."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from self_dl.bootstrap import ResourceSettings, decode_response
from self_dl.discovery import GAME_URL, discover
from self_dl.snapshots import SnapshotStore, atomic_json
from self_dl.transfers import TransferStore, download_items
from self_dl.workflow import build_download_items, make_report, previous_snapshot, scan

DEFAULT_CATEGORIES = ["music", "bgm", "cards"]


def parser():
    cli = argparse.ArgumentParser(description="Stella 资源版本发现、历史差分与分类下载")
    cli.add_argument("--root", type=Path, default=Path.cwd(), help="工作目录")
    sub = cli.add_subparsers(dest="command")
    sub.add_parser("init", help="创建本地设置模板")
    sub.add_parser("list", help="列出已归档版本")
    sub.add_parser("menu", help="中文交互菜单")
    history = sub.add_parser("history", help="查看/获取已知历史 Catalog")
    history.add_argument("--fetch", action="store_true")
    history.add_argument("--version", help="仅获取指定版本目录")
    history.add_argument("--proxy")
    for command in ("discover", "scan", "update"):
        cmd = sub.add_parser(command)
        cmd.add_argument("--config", type=Path, help="配置 JSON 或抓包响应文件")
        cmd.add_argument("--catalog", type=Path, help="导入已有 Catalog，无需联网")
        cmd.add_argument("--cookies", type=Path)
        cmd.add_argument("--proxy", help="默认使用 private/settings.json 中的代理")
        cmd.add_argument(
            "--visible", action="store_true", help="显示浏览器以处理正常登录交互"
        )
        cmd.add_argument("--timeout", type=int, default=120)
        cmd.add_argument("--game-url")
        cmd.add_argument("--platform", choices=["WebGL", "Windows", "Android"])
        cmd.add_argument("--baseline", help="对比用快照 ID")
        cmd.add_argument(
            "--category",
            action="append",
            choices=["all", "music", "bgm", "cards", "dynamic", "other"],
        )
        cmd.add_argument(
            "--pattern", action="append", default=[], help="资源路径 glob，可重复"
        )
        cmd.add_argument(
            "--legacy-hash", action="store_true", help="使用旧版 name+hash+key 公式"
        )
        if command == "update":
            cmd.add_argument("--workers", type=int, default=8)
            cmd.add_argument(
                "--full", action="store_true", help="下载所选类别全量，仍跳过已验证缓存"
            )
    diff = sub.add_parser("diff")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.add_argument("--category", action="append")
    diff.add_argument("--pattern", action="append", default=[])
    download = sub.add_parser("download", help="下载所选快照资源，自动补齐本地缺失依赖")
    download.add_argument("snapshot", nargs="?", help="默认使用最近扫描快照")
    download.add_argument("--category", action="append")
    download.add_argument("--pattern", action="append", default=[])
    download.add_argument("--baseline")
    download.add_argument("--workers", type=int, default=8)
    download.add_argument("--proxy")
    download.add_argument("--legacy-hash", action="store_true")
    download.add_argument(
        "--full", action="store_true", help="下载所选类别全量，仍跳过已验证缓存"
    )
    imp = sub.add_parser("import-legacy", help="校验并导入旧下载文件状态，不移动原件")
    imp.add_argument("manifest", type=Path)
    imp.add_argument("directory", type=Path)
    imp.add_argument("snapshot")
    return cli


def settings(root):
    path = root / "private/settings.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def local_path(root, path):
    path = Path(path)
    return path if path.is_absolute() else root / path


def get_config(args, root, preferences):
    proxy = args.proxy if args.proxy is not None else preferences.get("proxy")
    if args.config:
        config = decode_response(local_path(root, args.config).read_bytes())
        raw = None
    else:
        cookies = args.cookies or preferences.get("cookies_file")
        if not cookies or not local_path(root, cookies).is_file():
            raise ValueError(
                "请在 private/settings.json 填写有效 Cookie 文件路径，或使用 --cookies"
            )
        config, raw = discover(
            local_path(root, cookies),
            proxy,
            game_url=args.game_url or preferences.get("game_url", GAME_URL),
            timeout=args.timeout,
            headless=not args.visible,
        )
    if args.platform:
        if config.platform != args.platform:
            raw = None
        config = replace(config, platform=args.platform)
    if args.catalog:
        raw = local_path(root, args.catalog).read_bytes()
    return config, raw, proxy


def report_for(args, store, snapshot, preferences):
    old = (
        store.load(args.baseline)
        if args.baseline
        else previous_snapshot(store, snapshot)
    )
    return make_report(
        old,
        snapshot,
        args.category or preferences.get("categories", DEFAULT_CATEGORIES),
        args.pattern,
    )


def save_report(root, report):
    atomic_json(root / ".stella/reports" / (report["new"] + ".json"), report)
    atomic_json(root / ".stella/latest-report.json", report)
    print(f"快照：{report['new']}")
    if report["baseline_missing"]:
        print("没有历史基线：本次报告为所选类别全量。")
    print(
        f"选中 {len(report['selected'])} 个包，新增/变更 {len(report['selected_changed'])} 个；本次含依赖 {len(report['download_candidates'])} 个包，共 {report['download_bytes']:,} 字节。"
    )
    print("报告：" + str(root / ".stella/latest-report.json"))


def execute_download(args, root, snapshot, report, preferences):
    destination = local_path(root, preferences.get("download_dir", "downloads"))
    state = TransferStore(root / ".stella", destination)
    items = build_download_items(
        snapshot,
        report,
        args.legacy_hash or preferences.get("legacy_hash", False),
        full=args.full,
        retry_records=state.records.values(),
    )
    atomic_json(
        root / ".stella/latest-download-plan.json",
        {"snapshot": snapshot["id"], "items": items},
    )
    proxy = args.proxy if args.proxy is not None else preferences.get("proxy")
    result = download_items(
        items,
        state,
        workers=args.workers,
        proxy=proxy,
        progress=lambda status, item: print(
            f"{status}: {', '.join(item.get('audio_assets') or [item['name']])}"
        ),
    )
    atomic_json(root / ".stella/last-download-result.json", result)
    print(
        f"下载 {result['downloaded']}，本地包提取 {result['extracted']}，输出音频 {result['audio_files']}，已校验缓存 {result['cached']}，失败 {len(result['failed'])}。"
    )
    if result["audio_files"]:
        print("音频目录：" + str(destination / "audio"))
    print("文件映射：" + str(root / ".stella/latest-download-plan.json"))
    return 1 if result["failed"] else 0


def import_legacy(args, root, store, preferences):
    import shutil

    from self_dl.transfers import file_sha

    snapshot = store.load(args.snapshot)
    raw = json.loads(local_path(root, args.manifest).read_text("utf-8"))
    if "resources" in raw:
        entries = raw["resources"]
    else:
        entries = [
            {
                "name": key,
                "hash": value.get("abhash"),
                "size": value.get("size"),
                "remote_name": value.get("reshash"),
            }
            for key, value in raw.items()
        ]
    state = TransferStore(
        root / ".stella", local_path(root, preferences.get("download_dir", "downloads"))
    )
    state.destination.mkdir(parents=True, exist_ok=True)
    imported = 0
    for entry in entries:
        metadata = snapshot["index"]["bundles"].get(entry["name"])
        if not metadata or metadata != {"hash": entry["hash"], "size": entry["size"]}:
            continue
        remote_name = entry["remote_name"]
        if (
            not remote_name
            or Path(remote_name).name != remote_name
            or "/" in remote_name
            or "\\" in remote_name
        ):
            raise ValueError("旧清单包含无效文件名")
        source = local_path(root, args.directory) / remote_name
        if not source.is_file() or source.stat().st_size != entry["size"]:
            continue
        item = {
            "name": entry["name"],
            **metadata,
            "platform": snapshot["config"]["platform"],
        }
        target = state.path(item)
        temporary = target.with_suffix(".import.part")
        shutil.copyfile(source, temporary)
        digest = file_sha(temporary)
        temporary.replace(target)
        state.record(item, "complete", digest)
        imported += 1
    print(
        f"导入 {imported} 个文件（与指定版本的清单哈希和大小匹配；未独立验证 Unity 内容哈希）。"
    )
    return 0


def menu(root):
    while True:
        print(
            "\nStella 资源工具\n1. 自动发现并扫描更新\n2. 下载最近扫描的卡牌和音乐\n3. 查看版本快照\n4. 获取已知历史 Catalog\n5. 初始化/查看设置路径\n0. 退出"
        )
        choice = input("序号：").strip()
        if choice == "0":
            return 0
        commands = {
            "1": ["scan", "--visible"],
            "2": ["download"],
            "3": ["list"],
            "4": ["history", "--fetch"],
            "5": ["init"],
        }
        if choice in commands:
            main(["--root", str(root), *commands[choice]])


def main(argv=None):
    args = parser().parse_args(argv)
    root = args.root.resolve()
    try:
        preferences = settings(root)
        store = SnapshotStore(root / ".stella")
        if args.command is None or args.command == "menu":
            return menu(root)
        if args.command == "init":
            path = root / "private/settings.json"
            if not path.exists():
                atomic_json(
                    path,
                    {
                        "cookies_file": "private/cookies.json",
                        "proxy": None,
                        "game_url": GAME_URL,
                        "download_dir": "downloads",
                        "categories": DEFAULT_CATEGORIES,
                    },
                )
            print("请填写 Cookie 与代理：" + str(path))
            return 0
        if args.command == "list":
            for snapshot in store.list():
                print(snapshot["id"], len(snapshot["index"]["bundles"]), "bundles")
            return 0
        if args.command in {"discover", "scan", "update"}:
            config, raw, proxy = get_config(args, root, preferences)
            atomic_json(root / "private/current-config.json", config.public_mapping())
            print("资源配置：" + config.catalog_url)
            if args.command == "discover":
                return 0
            snapshot = store.load(scan(store, config, raw, proxy))
            report = report_for(args, store, snapshot, preferences)
            save_report(root, report)
            if args.command == "update":
                return execute_download(args, root, snapshot, report, preferences)
            return 0
        if args.command == "diff":
            report = make_report(
                store.load(args.old),
                store.load(args.new),
                args.category or DEFAULT_CATEGORIES,
                args.pattern,
            )
            save_report(root, report)
            return 0
        if args.command == "download":
            key = args.snapshot
            if key is None:
                report = json.loads(
                    (root / ".stella/latest-report.json").read_text("utf-8")
                )
                key = report["new"]
                if not args.category and not args.pattern and not args.baseline:
                    snapshot = store.load(key)
                    report = make_report(
                        store.load(report["old"]) if report.get("old") else None,
                        snapshot,
                        report.get("categories")
                        or preferences.get("categories", DEFAULT_CATEGORIES),
                        report.get("patterns", []),
                    )
                    save_report(root, report)
                    return execute_download(args, root, snapshot, report, preferences)
            snapshot = store.load(key)
            report = report_for(args, store, snapshot, preferences)
            save_report(root, report)
            return execute_download(args, root, snapshot, report, preferences)
        if args.command == "import-legacy":
            return import_legacy(args, root, store, preferences)
        if args.command == "history":
            records = json.loads(
                (Path(__file__).parent / "history.json").read_text("utf-8")
            )
            failed = 0
            for record in records:
                config = ResourceSettings.from_mapping(record)
                if args.version and args.version != config.resource_version:
                    continue
                print(config.catalog_url)
                if args.fetch:
                    try:
                        key = scan(
                            store,
                            config,
                            proxy=args.proxy
                            if args.proxy is not None
                            else preferences.get("proxy"),
                        )
                        print("已保存：" + key)
                    except Exception as error:
                        failed += 1
                        print("获取失败：" + type(error).__name__)
            return 1 if failed else 0
        return 0
    except KeyboardInterrupt:
        print("已中断；成功下载的文件状态已保留。")
        return 130
    except Exception as error:
        # Avoid exception strings from networking/browser libraries: they can contain cookies,
        # signed URLs, proxy credentials or captured response bodies.
        if isinstance(error, ValueError):
            print("错误：" + str(error))
        elif isinstance(error, FileNotFoundError):
            print("错误：输入文件/快照不存在，请检查路径或先执行 init、scan。")
        else:
            print(
                "操作失败：" + type(error).__name__ + "。请检查输入、网络和浏览器安装。"
            )
        return 1
