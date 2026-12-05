import json

import pytest

from self_dl.bootstrap import ResourceSettings
from self_dl.snapshots import SnapshotStore
from self_dl.workflow import build_download_items, make_report


def test_category_diff_reports_all_needed_bundles_without_unchanged_unrelated(tmp_path):
    config = ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key")
    store = SnapshotStore(tmp_path)
    index = {
        "bundles": {
            "song.bundle": {"hash": "1", "size": 3},
            "shared.bundle": {"hash": "1", "size": 4},
            "unrelated.bundle": {"hash": "1", "size": 8},
            "card.bundle": {"hash": "1", "size": 5},
        },
        "assets": {
            "Sound/Song/a.ogg": ["song.bundle", "shared.bundle"],
            "Sound/Song/unchanged.ogg": ["unrelated.bundle"],
            "UnitIllust/unit_full/a.png": ["card.bundle"],
        },
        "dependencies": {},
    }
    a = store.load(store.save(config, b"old", index))
    index = json.loads(json.dumps(index))
    index["bundles"]["song.bundle"]["hash"] = "2"
    b = store.load(store.save(config, b"new", index))
    report = make_report(a, b, ["music"])
    assert report["selected_changed"] == ["song.bundle"]
    # Unchanged dependencies must still be present in the plan: local cache determines skips.
    assert {x["name"] for x in build_download_items(b, report)} == {
        "song.bundle",
        "shared.bundle",
    }
    assert make_report(b, b, ["music"])["selected_changed"] == []
    assert build_download_items(b, make_report(b, b, ["music"])) == []


def test_full_selection_and_glob_report_do_not_include_unrelated_asset_paths(tmp_path):
    config = ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key")
    index = {
        "bundles": {"a.bundle": {"hash": "1", "size": 3}},
        "assets": {"Sound/Song/a.ogg": ["a.bundle"], "Sound/Song/b.ogg": ["a.bundle"]},
        "dependencies": {},
    }
    store = SnapshotStore(tmp_path)
    snap = store.load(store.save(config, b"catalog", index))
    report = make_report(None, snap, ["music"], ["Sound/Song/a.ogg"])
    assert set(report["changed_bundle_assets"]) == {"Sound/Song/a.ogg"}
    assert (
        len(build_download_items(snap, make_report(snap, snap, ["music"]), full=True))
        == 1
    )


def test_missing_baseline_means_full_selected_set_and_unknown_category_rejected(
    tmp_path,
):
    config = ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key")
    index = {
        "bundles": {"a.bundle": {"hash": "1", "size": 3}},
        "assets": {"Sound/Song/a.ogg": ["a.bundle"]},
        "dependencies": {},
    }
    store = SnapshotStore(tmp_path)
    snap = store.load(store.save(config, b"catalog", index))
    assert make_report(None, snap, ["music"])["baseline_missing"]
    with pytest.raises(ValueError):
        make_report(None, snap, ["typo"])


def test_outstanding_failure_survives_a_new_catalog_with_no_music_change(tmp_path):
    config = ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key")
    index = {
        "bundles": {
            "a.bundle": {"hash": "1", "size": 3},
            "dependency.bundle": {"hash": "1", "size": 4},
        },
        "assets": {"Sound/Song/a.ogg": ["a.bundle", "dependency.bundle"]},
        "dependencies": {},
    }
    store = SnapshotStore(tmp_path)
    a = store.load(store.save(config, b"old", index))
    b = store.load(store.save(config, b"new", index))
    report = make_report(a, b, ["music"])
    assert report["selected_changed"] == []
    records = [
        {
            "name": "a.bundle",
            "hash": "1",
            "size": 3,
            "platform": "WebGL",
            "status": "failed",
        }
    ]
    items = build_download_items(b, report, retry_records=records)
    assert {item["name"] for item in items} == {"a.bundle", "dependency.bundle"}
    records[0]["status"] = "pending"
    assert len(build_download_items(b, report, retry_records=records)) == 2


def test_music_plan_includes_bgm_and_marks_audio_for_extraction(tmp_path):
    config = ResourceSettings("v1.0_hash", "catalog_1.0.bin", "key")
    index = {
        "bundles": {
            "song.bundle": {"hash": "s", "size": 3},
            "bgm.bundle": {"hash": "b", "size": 4},
        },
        "assets": {
            "Sound/Song/a.ogg": ["song.bundle"],
            "Sound/BGM/b.ogg": ["bgm.bundle"],
        },
        "dependencies": {},
    }
    store = SnapshotStore(tmp_path)
    snap = store.load(store.save(config, b"catalog", index))
    report = make_report(None, snap, ["music"])
    assert set(report["new_paths"]) == {"Sound/Song/a.ogg", "Sound/BGM/b.ogg"}
    items = {item["name"]: item for item in build_download_items(snap, report)}
    assert items["bgm.bundle"]["audio_assets"] == ["Sound/BGM/b.ogg"]
    assert items["song.bundle"]["audio_assets"] == ["Sound/Song/a.ogg"]
