from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
import wave

import pytest

from self_dl import audio
from self_dl.transfers import TransferStore, download_items

FAKE_HEADER = b"UnityFS\x00synthetic-prefix"
UNITY_PAYLOAD = b"UnityFS\x00synthetic-payload"
BUNDLE = FAKE_HEADER + UNITY_PAYLOAD
ASSET = "Sound/BGM/example.ogg"


@pytest.fixture
def sample_audio(monkeypatch):
    stream = BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 8)
    sample = stream.getvalue()
    clip = SimpleNamespace(m_Name="example", m_Length=0.001, samples={"example": sample})
    obj = SimpleNamespace(type=SimpleNamespace(name="AudioClip"), read=lambda: clip)

    def load(data):
        assert data == UNITY_PAYLOAD
        return SimpleNamespace(objects=[obj])

    monkeypatch.setattr(audio.UnityPy, "load", load)
    return sample


def audio_item(url):
    return {
        "name": "example.bundle",
        "hash": "example-hash",
        "size": len(BUNDLE),
        "platform": "WebGL",
        "url": url,
        "audio_assets": [ASSET],
    }


def test_prefixed_bundle_exports_native_audio_and_readable_filename(tmp_path, sample_audio):
    source = tmp_path / "source.bundle"
    source.write_bytes(BUNDLE)
    outputs = audio.export_audio(source, audio_item("unused"), tmp_path, "a" * 64)
    assert len(outputs) == 1
    output = outputs[0]
    file = tmp_path / output["path"]
    assert file.name == "example__aaaaaaaaaaaaaaaa.wav"
    assert "BGM" in file.parts
    assert file.read_bytes() == sample_audio
    assert output["size"] == len(sample_audio)
    assert output["sha256"] == sha256(sample_audio).hexdigest()
    assert output["seconds"] == 0.001
    assert output["asset_paths"] == [ASSET]


def test_existing_verified_bundle_is_extracted_without_network_and_then_removed(
    tmp_path, monkeypatch, sample_audio
):
    import requests

    state = TransferStore(tmp_path / "state", tmp_path / "downloads")
    item = audio_item("https://cdn.app.siprj.com/unused")
    state.destination.mkdir()
    raw = BUNDLE
    state.path(item).write_bytes(raw)
    state.record(item, "complete", sha256(raw).hexdigest())

    def unexpected_network(*args, **kwargs):
        raise AssertionError("A verified existing bundle must be reused")

    monkeypatch.setattr(requests.Session, "get", unexpected_network)
    result = download_items([item], state, workers=1, retries=0)
    assert result["failed"] == []
    assert result["downloaded"] == 0
    assert result["extracted"] == 1
    assert result["audio_files"] == 1
    assert not state.path(item).exists()
    assert state.verified(item)
    assert download_items([item], state, workers=1, retries=0)["cached"] == 1


def test_download_extracts_audio_and_repairs_corrupted_audio_without_retaining_bundle(
    server, tmp_path, sample_audio
):
    base, payloads = server
    payloads["/music"] = BUNDLE
    item = audio_item(base + "/music")
    state = TransferStore(tmp_path / "state", tmp_path / "downloads")
    result = download_items([item], state, workers=1, retries=0)
    assert result["downloaded"] == 1 and result["audio_files"] == 1
    assert not state.path(item).exists()
    record = state.records[state.identity(item)]
    target = state.destination / record["outputs"][0]["path"]
    target.write_bytes(b"corrupt")
    result = download_items([item], state, workers=1, retries=0)
    assert result["downloaded"] == 1 and result["failed"] == []
    assert target.read_bytes() == sample_audio
    assert not list(state.destination.glob("*.part"))


def test_missing_audio_clip_is_failed_and_never_committed_as_success(server, tmp_path):
    base, payloads = server
    payloads["/badmusic"] = b"not a Unity asset bundle"
    item = audio_item(base + "/badmusic")
    item["size"] = len(payloads["/badmusic"])
    state = TransferStore(tmp_path / "state", tmp_path / "downloads")
    result = download_items([item], state, workers=1, retries=0)
    assert len(result["failed"]) == 1
    assert not state.verified(item)
    assert not state.path(item).exists()


def test_interrupted_local_extraction_keeps_verified_source_for_offline_retry(
    tmp_path, monkeypatch, sample_audio
):
    import requests
    import self_dl.transfers as transfers

    item = audio_item("https://cdn.app.siprj.com/unused")
    state = TransferStore(tmp_path / "state", tmp_path / "downloads")
    state.destination.mkdir()
    raw = BUNDLE
    state.path(item).write_bytes(raw)
    state.record(item, "complete", sha256(raw).hexdigest())
    real_export = transfers.export_audio

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(transfers, "export_audio", interrupt)
    with pytest.raises(KeyboardInterrupt):
        download_items([item], state, workers=1, retries=0)
    restored = TransferStore(tmp_path / "state", tmp_path / "downloads")
    assert restored.bundle_verified(item)
    monkeypatch.setattr(transfers, "export_audio", real_export)

    def network_not_available(*args, **kwargs):
        raise AssertionError("Offline extraction must reuse its verified source")

    monkeypatch.setattr(requests.Session, "get", network_not_available)
    result = download_items([item], restored, workers=1, retries=0)
    assert result["extracted"] == 1 and result["failed"] == []
