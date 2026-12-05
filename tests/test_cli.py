import json
from struct import calcsize, pack, pack_into

from self_dl.cli import main


def _synthetic_catalog():
    """Build a small Addressables binary catalog with three asset-to-bundle links."""
    null = 0xFFFFFFFF
    header = "<8I"
    data = bytearray(calcsize(header))

    def append(record):
        offset = len(data)
        data.extend(record)
        return offset

    def words(*values):
        return append(pack(f"<{len(values)}I", *values))

    def prefixed(payload):
        # Strings and arrays store their byte length immediately before the payload.
        words(len(payload))
        return append(payload)

    def string(text):
        return prefixed(text.encode("ascii"))

    def offsets(*values):
        return prefixed(pack(f"<{len(values)}I", *values))

    string_type = words(string("mscorlib, Version=4.0.0.0"), string("System.String"))
    options_type = words(
        string("GeePlus.GPUL.AddressablesManager, Version=0.0.0.0"),
        string("GeePlus.GPUL.AddressablesManager.ResourceProviders.EncryptedAssetBundleRequestOptions"),
    )
    provider_init = words(null, string_type, null)
    common_options = words(0, 0)
    keys = []

    def location(name, dependencies=null, options=null):
        name_offset = string(name)
        key = words(string_type, append(pack("<Ic", name_offset, b"\0")))
        # Primary key, internal ID, provider, dependencies, dependency hash, data, type.
        record = words(
            name_offset, name_offset, null, dependencies, 0, options, string_type
        )
        keys.extend((key, offsets(record)))
        return record

    for name, path, size in (
        ("song.bundle", "Sound/Song/example.ogg", 10),
        ("bgm.bundle", "Sound/BGM/example.ogg", 20),
        ("card.bundle", "UnitIllust/example.png", 40),
    ):
        digest = words(size, 0, 0, 0)  # Four words make a distinct synthetic Hash128.
        request = words(digest, string(name), 0, size, common_options)
        bundle = location(name, options=words(options_type, request))
        location(path, dependencies=offsets(bundle))

    # Version 2 header: unused magic, key table, catalog ID, providers, optional fields.
    pack_into(header, data, 0, 0, 2, offsets(*keys), null, provider_init, provider_init, null, null)
    return bytes(data)


def test_init_then_offline_scan_produces_a_report_and_lists_snapshot(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "init"]) == 0
    assert (tmp_path / "private/settings.json").exists()
    assert (
        "bgm"
        in json.loads((tmp_path / "private/settings.json").read_text("utf-8"))[
            "categories"
        ]
    )
    catalog = tmp_path / "catalog_example.bin"
    catalog.write_bytes(_synthetic_catalog())
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "res_version": "v1_example",
                "catalog_name": catalog.name,
                "ab_hash_key": "example-test-key",
            }
        ),
        encoding="utf-8",
    )
    assert (
        main(
            [
                "--root",
                str(tmp_path),
                "scan",
                "--config",
                str(config),
                "--catalog",
                str(catalog),
                "--category",
                "music",
            ]
        )
        == 0
    )
    report = json.loads((tmp_path / ".stella/latest-report.json").read_text("utf-8"))
    assert report["baseline_missing"] is True
    assert set(report["selected"]) == {"song.bundle", "bgm.bundle"}
    assert report["download_bytes"] == 30
    assert not (tmp_path / "downloads").exists()
    capsys.readouterr()  # Only check output from list, not from scan.
    assert main(["--root", str(tmp_path), "list"]) == 0
    assert f"{report['new']} 3 bundles" in capsys.readouterr().out


def test_missing_login_configuration_fails_without_printing_credentials(
    tmp_path, capsys
):
    main(["--root", str(tmp_path), "init"])
    assert main(["--root", str(tmp_path), "discover"]) == 1
    output = capsys.readouterr().out
    assert "Cookie" in output


def test_download_refreshes_legacy_report_with_wider_music_scope(tmp_path, monkeypatch):
    from self_dl.bootstrap import ResourceSettings
    from self_dl.snapshots import SnapshotStore, atomic_json
    from self_dl.workflow import make_report

    config = ResourceSettings("v1_hash", "catalog_1.bin", "key")
    index = {
        "bundles": {
            "song.bundle": {"hash": "s", "size": 1},
            "bgm.bundle": {"hash": "b", "size": 2},
        },
        "assets": {
            "Sound/Song/s.ogg": ["song.bundle"],
            "Sound/BGM/b.ogg": ["bgm.bundle"],
        },
        "dependencies": {},
    }
    store = SnapshotStore(tmp_path / ".stella")
    snap = store.load(store.save(config, b"catalog", index))
    report = make_report(None, snap, ["music", "cards"])
    report["selected"] = report["download_candidates"] = ["song.bundle"]
    atomic_json(tmp_path / ".stella/latest-report.json", report)
    # Isolate report migration from the network transfer, which has its own real-HTTP tests.
    monkeypatch.setattr("self_dl.cli.execute_download", lambda *args: 0)
    assert main(["--root", str(tmp_path), "download"]) == 0
    refreshed = json.loads((tmp_path / ".stella/latest-report.json").read_text("utf-8"))
    assert set(refreshed["download_candidates"]) == {"song.bundle", "bgm.bundle"}
