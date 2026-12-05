"""Scan/diff/download composition independent of the user interface."""

from collections import Counter
from fnmatch import fnmatchcase

import requests

from self_dl.bootstrap import ResourceSettings
from self_dl.index import category, matches_category, parse_catalog, select_bundles
from self_dl.snapshots import compare

CATEGORIES = {"all", "music", "bgm", "cards", "dynamic", "other"}


def scan(store, config, raw=None, proxy=None):
    if raw is None:
        with requests.Session() as session:
            session.trust_env = proxy is None
            if proxy:
                session.proxies.update({"http": proxy, "https": proxy})
            response = session.get(config.catalog_url, timeout=(15, 90))
            response.raise_for_status()
            raw = response.content
    index = parse_catalog(raw)
    return store.save(config, raw, index)


def make_report(old, new, categories, patterns=()):
    if not categories or not set(categories) <= CATEGORIES:
        raise ValueError("无效类别；可用：" + ", ".join(sorted(CATEGORIES)))
    report = compare(old, new)
    selected = select_bundles(new["index"], categories, patterns)
    changed = selected & (set(report["added"]) | set(report["changed"]))
    before_assets = old["index"]["assets"] if old else {}
    assets = {
        path: names
        for path, names in new["index"]["assets"].items()
        if matches_category(path, categories)
        and (not patterns or any(fnmatchcase(path, pattern) for pattern in patterns))
        and set(names) & changed
    }
    candidates = set(changed)
    for names in assets.values():
        candidates.update(names)
    for name in changed:
        candidates.update(new["index"].get("dependencies", {}).get(name, []))
    report.update(
        {
            "categories": list(categories),
            "patterns": list(patterns),
            "selected": sorted(selected),
            "selected_changed": sorted(changed),
            "download_candidates": sorted(candidates),
            "download_bytes": sum(
                new["index"]["bundles"][key]["size"] for key in candidates
            ),
            "selected_bytes": sum(
                new["index"]["bundles"][key]["size"] for key in selected
            ),
            "changed_bundle_assets": assets,
            "new_paths": sorted(path for path in assets if path not in before_assets),
            "asset_counts": dict(
                Counter(category(path) for path in new["index"]["assets"])
            ),
            "bundle_count": len(new["index"]["bundles"]),
            "notice": "包变化不代表每个资产内容都变化；首次无基线为全量所选类别。",
        }
    )
    return report


def build_download_items(snapshot, report, legacy=False, full=False, retry_records=()):
    config = ResourceSettings.from_mapping(snapshot["config"])
    # A changed asset can reference an unchanged shared bundle missing from local cache.
    # Include its closure, not unrelated unchanged assets in the same category.
    names = set(report["selected"] if full else report["download_candidates"])
    outstanding = {
        record["name"]
        for record in retry_records
        if record.get("status") in {"failed", "pending"}
        and record.get("platform") == config.platform
        and record.get("name") in report["selected"]
    }
    names.update(outstanding)
    for path, dependencies in snapshot["index"]["assets"].items():
        if set(dependencies) & outstanding:
            names.update(dependencies)
    audio_paths = {}
    keep_bundles = set()
    for path, dependencies in snapshot["index"]["assets"].items():
        if category(path) in {"music", "bgm"}:
            for name in dependencies:
                audio_paths.setdefault(name, []).append(path)
        elif matches_category(path, report["categories"]):
            keep_bundles.update(dependencies)
    return [
        {
            "name": name,
            **snapshot["index"]["bundles"][name],
            "platform": config.platform,
            "url": config.bundle_url(
                name, snapshot["index"]["bundles"][name]["hash"], legacy
            ),
            "audio_assets": sorted(audio_paths.get(name, [])),
            "retain_bundle": name in keep_bundles,
        }
        for name in sorted(names)
    ]


def previous_snapshot(store, current):
    snapshots = [
        s
        for s in store.list()
        if s["config"]["platform"] == current["config"]["platform"]
        and s["id"] != current["id"]
        and s["created_at"] <= current["created_at"]
    ]
    return snapshots[-1] if snapshots else None
