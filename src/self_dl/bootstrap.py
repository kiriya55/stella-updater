"""Validated public resource configuration and the game's response envelope."""

import base64
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import urlsplit

import msgpack
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

CDN = "https://cdn.app.siprj.com"


@dataclass(frozen=True)
class ResourceSettings:
    resource_version: str
    catalog_name: str
    asset_bundle_hash_key: str
    platform: str = "WebGL"

    def __post_init__(self):
        if (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,160}", self.resource_version)
            or ".." in self.resource_version
        ):
            raise ValueError("无效资源版本目录")
        if (
            not re.fullmatch(r"catalog_[A-Za-z0-9_.-]+\.bin", self.catalog_name)
            or ".." in self.catalog_name
        ):
            raise ValueError("无效 Catalog 文件名")
        if not self.asset_bundle_hash_key or self.platform not in {
            "WebGL",
            "Windows",
            "Android",
        }:
            raise ValueError("缺少 hash key 或平台无效")

    @classmethod
    def from_mapping(cls, value, platform=None):
        return cls(
            str(value["res_version"]),
            str(value["catalog_name"]),
            str(value["ab_hash_key"]),
            platform or value.get("platform", "WebGL"),
        )

    @property
    def base_url(self):
        return f"{CDN}/{self.resource_version}/Addressables/{self.platform}/"

    @property
    def catalog_url(self):
        return self.base_url + self.catalog_name

    def validate_catalog_url(self, url):
        if url.split("?", 1)[0] != self.catalog_url:
            raise ValueError("捕获的 Catalog URL 与配置不一致")

    def bundle_url(self, name, content_hash, legacy=False):
        key = (
            f"{name}+{content_hash}+{self.asset_bundle_hash_key}"
            if legacy
            else f"{name}+{self.asset_bundle_hash_key}"
        )
        return self.base_url + sha256(key.encode()).hexdigest()

    def public_mapping(self):
        return {
            "res_version": self.resource_version,
            "catalog_name": self.catalog_name,
            "ab_hash_key": self.asset_bundle_hash_key,
            "platform": self.platform,
        }


def _unpack(raw):
    value = msgpack.unpackb(raw, raw=False, strict_map_key=False)
    if not isinstance(value, dict):
        raise ValueError("配置响应不是字典")
    if "p" in value:
        encrypted = base64.b64decode(value["p"], validate=True)
        decryptor = Cipher(
            algorithms.AES(base64.b64decode("dxVAV9m1wG2YY/GUiPmSHA==")),
            modes.CBC(base64.b64decode("A1C3PyrC3EqOFDie97WijQ==")),
        ).decryptor()
        padded = decryptor.update(encrypted) + decryptor.finalize()
        unpadder = PKCS7(128).unpadder()
        value = msgpack.unpackb(
            unpadder.update(padded) + unpadder.finalize(),
            raw=False,
            strict_map_key=False,
        )
    if not isinstance(value, dict) or value.get("result_code", 0) != 0:
        raise ValueError("配置接口返回错误，登录状态或启动参数无效")
    return ResourceSettings.from_mapping(value)


def decode_response(raw: bytes) -> ResourceSettings:
    """Accept a direct msgpack response, config JSON or exact i.php wrapper entry."""
    text = raw.lstrip()
    if text.startswith((b"throw", b"{")):
        try:
            value = json.loads(text[text.index(b"{") :])
            if "res_version" in value:
                return ResourceSettings.from_mapping(value)
            candidates = [
                v
                for k, v in value.items()
                if urlsplit(k).hostname == "prod.app.siprj.com"
                and urlsplit(k).path == "/i.php"
            ]
            if len(candidates) != 1 or candidates[0].get("rc") != 200:
                raise ValueError("未找到成功的 i.php 配置响应")
            return _unpack(base64.b64decode(candidates[0]["body"], validate=True))
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise ValueError("无法识别配置响应结构") from error
    try:
        return _unpack(raw)
    except (KeyError, TypeError, msgpack.UnpackException) as error:
        raise ValueError("无法解码配置响应") from error
