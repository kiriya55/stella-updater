"""Index asset paths and transitive bundle dependencies, without guessing URLs."""

from AddressablesTools import parse_binary
from AddressablesTools.Catalog.SerializedObjectDecoder import SerializedObjectDecoder

CUSTOM = "GeePlus.GPUL.AddressablesManager; GeePlus.GPUL.AddressablesManager.ResourceProviders.EncryptedAssetBundleRequestOptions"


def parse_catalog(data):
    return build_index(
        parse_binary(
            data,
            patcher=lambda s: (
                SerializedObjectDecoder.ABRO_MATCHNAME if s == CUSTOM else s
            ),
        )
    )


def category(path):
    if path.startswith("Sound/Song/"):
        return "music"
    if path.startswith("Sound/BGM/"):
        return "bgm"
    if path.startswith(
        (
            "UnitIllust/",
            "Thumbnail/Unit/",
            "Thumbnail/Memory/",
            "Icon/memory/",
            "MemorySeries/",
        )
    ):
        return "cards"
    if any(s in path.lower() for s in ("live2d", "spine")):
        return "dynamic"
    return "other"


def matches_category(path, categories):
    kind = category(path)
    return (
        "all" in categories
        or kind in categories
        or ("music" in categories and kind == "bgm")
    )


def build_index(catalog):
    bundles, by_location = {}, {}
    for key, locations in catalog.Resources.items():
        if not isinstance(key, str) or not key.endswith(".bundle"):
            continue
        if not locations:
            raise ValueError(f"空 bundle 定义：{key}")
        info = getattr(getattr(locations[0], "Data", None), "Object", None)
        digest, size = getattr(info, "Hash", None), getattr(info, "BundleSize", None)
        if (
            not isinstance(digest, str)
            or not digest
            or not isinstance(size, int)
            or size <= 0
        ):
            raise ValueError(f"无法解析 bundle 元数据：{key}")
        bundles[key] = {"hash": digest, "size": size}
        for location in locations:
            by_location.setdefault(id(location), set()).add(key)

    def closure(locations):
        found, visited = set(), set()
        pending = list(locations)
        while pending:
            location = pending.pop()
            if id(location) in visited:
                continue
            visited.add(id(location))
            found.update(by_location.get(id(location), ()))
            pending.extend(getattr(location, "Dependencies", None) or ())
        return sorted(found)

    assets = {}
    for key, locations in catalog.Resources.items():
        if isinstance(key, str) and not key.endswith(".bundle") and "/" in key:
            assets[key] = closure(locations)
    dependencies = {
        key: closure(locations)
        for key, locations in catalog.Resources.items()
        if key in bundles
    }
    return {"bundles": bundles, "assets": assets, "dependencies": dependencies}


def select_bundles(index, categories, patterns=()):
    from fnmatch import fnmatchcase

    if "all" in categories and not patterns:
        return set(index["bundles"])
    selected, unresolved = set(), []
    for path, dependencies in index["assets"].items():
        if matches_category(path, categories) and (
            not patterns or any(fnmatchcase(path, p) for p in patterns)
        ):
            if not dependencies:
                unresolved.append(path)
            selected.update(dependencies)
    if unresolved:
        raise ValueError("以下资源无法解析所属 bundle：" + ", ".join(unresolved[:10]))
    return selected
