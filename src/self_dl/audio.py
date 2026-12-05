"""Export native audio from Stella's fake-header Unity bundles."""

from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import threading
import uuid
import warnings

import UnityPy
from UnityPy.exceptions import UnityVersionFallbackWarning

# UnityPy's version fallback and the optional FMOD decoder have process-global state.
_EXTRACTION_LOCK = threading.Lock()


class AudioExportError(ValueError):
    pass


def _extension(data):
    if data[:4] == b"OggS":
        return ".ogg"
    if data[4:8] == b"ftyp":
        return ".m4a"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return ".wav"
    if data[:4] == b"fLaC":
        return ".flac"
    if data[:3] == b"ID3" or (
        len(data) > 1 and data[0] == 255 and data[1] & 224 == 224
    ):
        return ".mp3"
    raise AudioExportError("音频格式无法识别")


def _samples(raw, expected):
    offsets = [m.start() for m in re.finditer(b"UnityFS\x00", raw[:65536])]
    if not offsets:
        raise AudioExportError("未找到 UnityFS 音乐包")
    # Stella prepends a fake UnityFS header. Try the second header first, while
    # retaining support for ordinary, single-header Unity bundles.
    offsets = offsets[1:] + offsets[:1]
    with _EXTRACTION_LOCK, warnings.catch_warnings():
        warnings.simplefilter("ignore", UnityVersionFallbackWarning)
        UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.44f1"
        for offset in offsets:
            try:
                environment = UnityPy.load(raw[offset:])
                clips = {}
                for obj in environment.objects:
                    if obj.type.name != "AudioClip":
                        continue
                    clip = obj.read()
                    if clip.m_Name in expected:
                        samples = clip.samples
                        if len(samples) != 1:
                            raise AudioExportError(
                                "暂不支持一个 AudioClip 中包含多个音轨"
                            )
                        clips[clip.m_Name] = (
                            next(iter(samples.values())),
                            clip.m_Length,
                        )
                if set(clips) == expected:
                    return clips
            except AudioExportError:
                raise
            except Exception:
                # Try the genuine header; never surface an external parser's raw data.
                continue
    raise AudioExportError("音乐包中缺少预期的 AudioClip，未标记为下载成功")


def export_audio(source, item, destination, identity):
    paths = item["audio_assets"]
    expected = {PurePosixPath(path).stem for path in paths}
    if not expected or any(
        not re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in expected
    ):
        raise AudioExportError("无效音频名称")
    if item["platform"] not in {"WebGL", "Windows", "Android"} or not re.fullmatch(
        r"[0-9a-f]{64}", identity
    ):
        raise AudioExportError("无效音频输出标识")
    samples = _samples(Path(source).read_bytes(), expected)
    outputs = []
    for name, (data, seconds) in sorted(samples.items()):
        asset_paths = sorted(path for path in paths if PurePosixPath(path).stem == name)
        kind = (
            "BGM"
            if all(path.startswith("Sound/BGM/") for path in asset_paths)
            else "Song"
        )
        relative = (
            Path("audio")
            / item["platform"]
            / kind
            / f"{name}__{identity[:16]}{_extension(data)}"
        )
        target = Path(destination) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + f".{uuid.uuid4().hex}.part")
        try:
            temporary.write_bytes(data)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        outputs.append(
            {
                "path": relative.as_posix(),
                "size": len(data),
                "sha256": sha256(data).hexdigest(),
                "seconds": seconds,
                "asset_paths": asset_paths,
            }
        )
    return outputs
