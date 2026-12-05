"""Immutable version snapshots, separate from download completion state."""

import json
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class SnapshotStore:
    def __init__(self, root):
        self.root = Path(root) / "snapshots"

    def save(self, config, raw, index):
        digest = sha256(raw).hexdigest()
        # Config affects URL generation, so it participates in the snapshot identity.
        identity = sha256(
            json.dumps(config.public_mapping(), sort_keys=True).encode() + raw
        ).hexdigest()
        key = f"{config.platform}-{config.resource_version}-{identity[:24]}"
        target = self.root / key
        if target.exists():
            self.load(key)
            return key
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(dir=self.root, prefix=".building-"))
        try:
            (temporary / "catalog.bin").write_bytes(raw)
            metadata = {
                "id": key,
                "created_at": datetime.now(UTC).isoformat(),
                "catalog_sha256": digest,
                "config": config.public_mapping(),
                "index": index,
            }
            atomic_json(temporary / "snapshot.json", metadata)
            try:
                temporary.rename(target)
            except FileExistsError:
                self.load(key)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
        return key

    def load(self, key):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key) or ".." in key:
            raise ValueError("无效快照 ID")
        target = self.root / key
        metadata = json.loads((target / "snapshot.json").read_text("utf-8"))
        if (
            metadata["id"] != key
            or sha256((target / "catalog.bin").read_bytes()).hexdigest()
            != metadata["catalog_sha256"]
        ):
            raise ValueError("Catalog 快照损坏")
        return metadata

    def list(self):
        if not self.root.exists():
            return []
        result = [
            self.load(p.name)
            for p in self.root.iterdir()
            if p.is_dir() and not p.name.startswith(".")
        ]
        return sorted(result, key=lambda s: (s["created_at"], s["id"]))


def compare(old, new):
    if old and old["config"]["platform"] != new["config"]["platform"]:
        raise ValueError("不同平台不能进行资源差分")
    before = old["index"]["bundles"] if old else {}
    after = new["index"]["bundles"]
    return {
        "baseline_missing": old is None,
        "old": old["id"] if old else None,
        "new": new["id"],
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(
            k for k in before.keys() & after.keys() if before[k] != after[k]
        ),
        "unchanged": sorted(
            k for k in before.keys() & after.keys() if before[k] == after[k]
        ),
    }
