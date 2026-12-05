from types import SimpleNamespace as NS

import pytest

from self_dl.index import build_index, select_bundles


def bundle(name, digest="h"):
    return NS(
        PrimaryKey=name,
        InternalId=name,
        Dependencies=[],
        Data=NS(Object=NS(Hash=digest, BundleSize=10)),
    )


def test_dependency_closure_and_cycle_keep_shared_bundles():
    a, shared = bundle("music.bundle"), bundle("shared.bundle")
    a.Dependencies = [shared]
    shared.Dependencies = [a]
    asset = NS(
        PrimaryKey="Sound/Song/song_0001.ogg",
        InternalId="x",
        Dependencies=[a],
        Data=None,
    )
    card = NS(
        PrimaryKey="UnitIllust/unit_full/unit_001.png",
        InternalId="y",
        Dependencies=[shared],
        Data=None,
    )
    index = build_index(
        NS(
            Resources={
                "music.bundle": [a],
                "shared.bundle": [shared],
                asset.PrimaryKey: [asset],
                card.PrimaryKey: [card],
            }
        )
    )
    assert select_bundles(index, ["music"]) == {"music.bundle", "shared.bundle"}
    assert index["assets"]["Sound/Song/song_0001.ogg"] == [
        "music.bundle",
        "shared.bundle",
    ]


def test_unresolved_asset_is_an_explicit_selection_error():
    asset = NS(
        PrimaryKey="Sound/Song/song_0001.ogg",
        InternalId="x",
        Dependencies=[],
        Data=None,
    )
    index = build_index(NS(Resources={asset.PrimaryKey: [asset]}))
    with pytest.raises(ValueError, match="Sound/Song"):
        select_bundles(index, ["music"])


def test_unknown_bundle_options_cannot_silently_disappear():
    with pytest.raises(ValueError):
        build_index(NS(Resources={"bad.bundle": [NS(Data=None)]}))


def test_music_selection_includes_bgm_but_not_character_voice():
    index = {
        "bundles": {"song": {}, "bgm": {}, "voice": {}},
        "assets": {
            "Sound/Song/a.ogg": ["song"],
            "Sound/BGM/b.ogg": ["bgm"],
            "Sound/Voice/c.ogg": ["voice"],
        },
    }
    assert select_bundles(index, ["music"]) == {"song", "bgm"}
    assert select_bundles(index, ["bgm"]) == {"bgm"}
