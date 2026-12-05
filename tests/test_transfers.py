import pytest

from self_dl.transfers import TransferStore, download_items


def item(url, digest="h1", name="a.bundle"):
    return {"name": name, "hash": digest, "size": 3, "url": url, "platform": "WebGL"}


def test_same_name_same_size_updated_content_is_downloaded(server, tmp_path):
    base, payloads = server
    state = TransferStore(tmp_path / "state", tmp_path / "files")
    first = item(base + "/a")
    assert download_items([first], state, workers=1, retries=0)["failed"] == []
    payloads["/a"] = b"two"
    second = item(base + "/a", "h2")
    assert download_items([second], state, workers=1, retries=0)["downloaded"] == 1
    assert state.path(second).read_bytes() == b"two"
    assert state.path(first).read_bytes() == b"new"


def test_partial_failure_retains_success_and_retry_does_not_skip_corruption(
    server, tmp_path
):
    base, payloads = server
    state = TransferStore(tmp_path / "state", tmp_path / "files")
    a, b = item(base + "/a"), item(base + "/bad", name="b.bundle")
    result = download_items([a, b], state, workers=2, retries=0)
    assert result["downloaded"] == 1 and len(result["failed"]) == 1
    assert not state.path(b).exists()
    state = TransferStore(tmp_path / "state", tmp_path / "files")
    payloads["/bad"] = b"yes"
    result = download_items([a, b], state, workers=2, retries=0)
    assert result["downloaded"] == 1 and result["cached"] == 1
    state.path(a).write_bytes(b"BAD")
    assert download_items([a], state, workers=1, retries=0)["downloaded"] == 1
    assert state.path(a).read_bytes() == b"new"


def test_interrupted_request_remains_pending_for_next_version(tmp_path, monkeypatch):
    import requests

    state = TransferStore(tmp_path / "state", tmp_path / "files")
    resource = item("https://cdn.app.siprj.com/test")

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(requests.Session, "get", interrupt)
    with pytest.raises(KeyboardInterrupt):
        download_items([resource], state, workers=1, retries=0)
    restored = TransferStore(tmp_path / "state", tmp_path / "files")
    assert restored.records[restored.identity(resource)]["status"] == "pending"
