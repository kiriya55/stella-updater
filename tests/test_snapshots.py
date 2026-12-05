import pytest

from self_dl.bootstrap import ResourceSettings
from self_dl.snapshots import SnapshotStore, compare


def config(platform="WebGL"):
    return ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key", platform)


def index(digest="one"):
    return {
        "bundles": {"a.bundle": {"hash": digest, "size": 3}},
        "assets": {"Sound/Song/a.ogg": ["a.bundle"]},
        "dependencies": {"a.bundle": ["a.bundle"]},
    }


def test_snapshot_same_version_changed_catalog_is_not_overwritten(tmp_path):
    store = SnapshotStore(tmp_path)
    a = store.save(config(), b"catalog-one", index())
    b = store.save(config(), b"catalog-two", index("two"))
    assert a != b
    assert store.load(a)["index"]["bundles"]["a.bundle"]["hash"] == "one"
    assert len(store.list()) == 2
    assert compare(store.load(a), store.load(b))["changed"] == ["a.bundle"]


def test_cross_platform_diff_rejected_and_removed_resources_reported(tmp_path):
    store = SnapshotStore(tmp_path)
    a = store.save(config(), b"one", index())
    other = store.save(config("Android"), b"two", index())
    with pytest.raises(ValueError, match="平台"):
        compare(store.load(a), store.load(other))
    empty = {"bundles": {}, "assets": {}, "dependencies": {}}
    b = store.save(config(), b"three", empty)
    assert compare(store.load(a), store.load(b))["removed"] == ["a.bundle"]
    assert compare(None, store.load(a))["baseline_missing"] is True


def test_snapshot_corruption_and_traversal_are_rejected(tmp_path):
    store = SnapshotStore(tmp_path)
    key = store.save(config(), b"one", index())
    (tmp_path / "snapshots" / key / "catalog.bin").write_bytes(b"bad")
    with pytest.raises(ValueError):
        store.load(key)
    with pytest.raises(ValueError):
        store.load("../private")
