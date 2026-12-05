"""Content-identified downloads with local SHA verification and per-file checkpoints."""

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path

import requests

from self_dl.audio import AudioExportError, export_audio
from self_dl.snapshots import atomic_json


def file_sha(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class TransferStore:
    def __init__(self, root, destination):
        self.root, self.destination = Path(root), Path(destination)
        self.file = self.root / "transfers.json"
        self.records = (
            json.loads(self.file.read_text("utf-8")) if self.file.exists() else {}
        )
        self.lock = threading.Lock()

    def identity(self, item):
        return sha256(
            json.dumps(
                [item["platform"], item["name"], item["hash"], item["size"]],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()

    def path(self, item):
        return self.destination / self.identity(item)

    def bundle_verified(self, item):
        record = self.records.get(self.identity(item))
        path = self.path(item)
        return bool(
            record
            and record.get("sha256")
            and path.is_file()
            and path.stat().st_size == item["size"]
            and file_sha(path) == record["sha256"]
        )

    def verified(self, item):
        record = self.records.get(self.identity(item))
        if not record or record.get("status") != "complete":
            return False
        if not item.get("audio_assets"):
            return self.bundle_verified(item)
        outputs = record.get("outputs", [])
        exported_paths = {
            path for output in outputs for path in output.get("asset_paths", [])
        }
        if not outputs or not set(item["audio_assets"]) <= exported_paths:
            return False
        for output in outputs:
            relative = Path(output["path"])
            if relative.is_absolute() or ".." in relative.parts:
                return False
            path = self.destination / relative
            if (
                not path.is_file()
                or path.stat().st_size != output["size"]
                or file_sha(path) != output["sha256"]
            ):
                return False
        return not item.get("retain_bundle") or self.bundle_verified(item)

    def record(self, item, status, digest=None, reason=None, outputs=None):
        with self.lock:
            self.records[self.identity(item)] = {
                "status": status,
                "name": item["name"],
                "hash": item["hash"],
                "size": item["size"],
                "platform": item["platform"],
                "sha256": digest,
                "reason": reason,
                "outputs": outputs or [],
            }
            atomic_json(self.file, self.records)

    def mark_pending(self, items):
        with self.lock:
            for item in items:
                self.records[self.identity(item)] = {
                    "status": "pending",
                    "name": item["name"],
                    "hash": item["hash"],
                    "size": item["size"],
                    "platform": item["platform"],
                    "sha256": self.records.get(self.identity(item), {}).get("sha256"),
                    "reason": None,
                }
            atomic_json(self.file, self.records)


def download_items(items, state, *, workers=8, retries=2, proxy=None, progress=None):
    if not 1 <= workers <= 32 or not 0 <= retries <= 10:
        raise ValueError("并发应为 1–32，重试次数应为 0–10")
    state.destination.mkdir(parents=True, exist_ok=True)

    def transfer(item):
        if item["size"] <= 0:
            raise ValueError("资源大小必须大于零")
        if state.identity(item) in cached:
            return "cached", item
        target = state.path(item)
        temporary = target.with_suffix(f".{uuid.uuid4().hex}.part")
        reason = "download failed"

        def complete(source, digest):
            outputs = []
            if item.get("audio_assets"):
                outputs = export_audio(
                    source, item, state.destination, state.identity(item)
                )
                if item.get("retain_bundle") and source != target:
                    source.replace(target)
            elif source != target:
                source.replace(target)
            state.record(item, "complete", digest, outputs=outputs)
            if item.get("audio_assets") and not item.get("retain_bundle"):
                source.unlink(missing_ok=True)
                target.unlink(missing_ok=True)

        if state.identity(item) in reusable:
            try:
                complete(target, reusable[state.identity(item)])
                return "extracted", item
            except (OSError, ValueError) as error:
                reason = type(error).__name__
                state.record(item, "failed", reusable[state.identity(item)], reason)
                return "failed", {"name": item["name"], "reason": reason}

        for attempt in range(retries + 1):
            try:
                with requests.Session() as session:
                    session.trust_env = proxy is None
                    if proxy:
                        session.proxies.update({"http": proxy, "https": proxy})
                    with session.get(
                        item["url"], stream=True, timeout=(15, 60)
                    ) as response:
                        response.raise_for_status()
                        size, digest = 0, sha256()
                        with temporary.open("wb") as stream:
                            for chunk in response.iter_content(128 * 1024):
                                if chunk:
                                    size += len(chunk)
                                    if size > item["size"]:
                                        raise ValueError("响应超出 Catalog 声明大小")
                                    stream.write(chunk)
                                    digest.update(chunk)
                        if size != item["size"]:
                            raise ValueError("响应大小与 Catalog 不一致")
                complete(temporary, digest.hexdigest())
                return "downloaded", item
            except (requests.RequestException, OSError, ValueError) as error:
                # Do not persist URLs or proxy credentials from exception strings.
                reason = type(error).__name__
                temporary.unlink(missing_ok=True)
                if isinstance(error, AudioExportError):
                    break
                if attempt < retries:
                    time.sleep(min(attempt + 1, 3))
        state.record(item, "failed", reason=reason)
        return "failed", {"name": item["name"], "reason": reason}

    # Avoid concurrent writers targeting the same content identity in this batch.
    unique = {state.identity(item): item for item in items}
    cached = {key for key, item in unique.items() if state.verified(item)}
    reusable = {
        key: state.records[key]["sha256"]
        for key, item in unique.items()
        if key not in cached
        and item.get("audio_assets")
        and state.bundle_verified(item)
    }
    # Persist the whole requested batch before starting workers. A killed process can
    # then retry pending resources even if the next catalog leaves them unchanged.
    pending = [item for key, item in unique.items() if key not in cached]
    if pending:
        state.mark_pending(pending)
    result = {
        "downloaded": 0,
        "extracted": 0,
        "audio_files": 0,
        "cached": 0,
        "failed": [],
    }
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(transfer, item) for item in unique.values()]
        for future in as_completed(futures):
            status, item = future.result()
            if status == "failed":
                result["failed"].append(item)
            else:
                result[status] += 1
                if status != "cached" and item.get("audio_assets"):
                    result["audio_files"] += len(
                        state.records[state.identity(item)].get("outputs", [])
                    )
            if progress:
                progress(status, item)
    return result
