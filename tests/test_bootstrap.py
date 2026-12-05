import base64
import json

import msgpack
import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

from self_dl.bootstrap import ResourceSettings, decode_response

CONFIG = {
    "res_version": "v2.4.0_f7990084fd62c441af66e3c62b68e2ec",
    "catalog_name": "catalog_2.4.0.bin",
    "ab_hash_key": "key",
}


def encrypted_response(value):
    padder = PKCS7(128).padder()
    data = padder.update(msgpack.packb(value)) + padder.finalize()
    cipher = Cipher(
        algorithms.AES(base64.b64decode("dxVAV9m1wG2YY/GUiPmSHA==")),
        modes.CBC(base64.b64decode("A1C3PyrC3EqOFDie97WijQ==")),
    ).encryptor()
    return msgpack.packb(
        {"p": base64.b64encode(cipher.update(data) + cipher.finalize()).decode()}
    )


def test_direct_and_wrapped_configuration_ignore_unrelated_first_response():
    raw = encrypted_response(CONFIG)
    assert decode_response(raw).resource_version == CONFIG["res_version"]
    wrapper = {
        "https://prod.app.siprj.com/login.php": {
            "rc": 200,
            "body": base64.b64encode(encrypted_response({"token": "secret"})).decode(),
        },
        "https://prod.app.siprj.com/i.php": {
            "rc": 200,
            "body": base64.b64encode(raw).decode(),
        },
    }
    assert (
        decode_response(
            ("throw 1; < don't be evil' >" + json.dumps(wrapper)).encode()
        ).catalog_name
        == "catalog_2.4.0.bin"
    )


def test_error_response_and_unsafe_resource_directories_are_rejected():
    with pytest.raises(ValueError):
        decode_response(encrypted_response({"result_code": 1, "result_body": "error"}))
    with pytest.raises(ValueError):
        ResourceSettings.from_mapping({**CONFIG, "res_version": "../private"})


def test_historical_hash_formulas_and_observed_url_validation():
    config = ResourceSettings.from_mapping(CONFIG)
    assert config.bundle_url("abc.bundle", "123") != config.bundle_url(
        "abc.bundle", "123", legacy=True
    )
    assert config.catalog_url.endswith("/Addressables/WebGL/catalog_2.4.0.bin")
    with pytest.raises(ValueError):
        config.validate_catalog_url("https://example.com/catalog_2.4.0.bin")
