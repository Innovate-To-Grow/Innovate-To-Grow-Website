"""Generate the cross-implementation HPKE interoperability vectors for the hybrid password transport.

Writes src/apps/authn/tests/services/security/hybrid/hpke_xwing_vectors.json, which two CI suites read:
- the backend suite (apps.authn.tests.services.security.hybrid.test_interop_vectors) opens every JS-sealed case
  with ``cryptography`` (the server's implementation);
- the frontend suite (pages/src/__tests__/lib/security/hybridCrypto.interop.test.ts) opens every Python-sealed case
  with the pinned @hpke libraries (the browser's implementation) and checks the library versions still match.

The key in the file is a TEST key derived from a fixed public label; it protects nothing. Regenerate after bumping
@hpke/core, @hpke/hybridkem-x-wing or cryptography:
    cd pages && npm ci && cd .. && .venv/bin/python scripts/pqc/generate_hpke_vectors.py
Requires node on PATH. Every case is verified in both directions before the file is written.
"""

import base64
import hashlib
import json
import subprocess  # nosec B404 - runs node on our own script only
import sys
from pathlib import Path

from cryptography import __version__ as cryptography_version
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "src/apps/authn/tests/services/security/hybrid/hpke_xwing_vectors.json"
SEAL_JS = ROOT / "scripts/pqc/seal_vectors.mjs"
# Must equal apps.authn.services.security.hybrid.decryption.INFO_LABEL (the backend test asserts it).
INFO_LABEL = b"i2g/authn/password-transport/v1\x00"
KEY_ID = "00000000-0000-4000-8000-00000000c0de"
SEED_LABEL = b"i2g interop test vector seed - TEST KEY, protects nothing"
SUITE = hpke.Suite(hpke.KEM.MLKEM768_X25519, hpke.KDF.HKDF_SHA384, hpke.AEAD.AES_256_GCM)
PLAINTEXTS = [
    "Correct-Horse-Battery-1",
    "pässwörd-ünïcødé-\U0001f510",
    "a" * 200,
    "密码" * 100 + "!",
]


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def node(*args: str) -> str:
    return subprocess.run(  # nosec B603 B607 - fixed argv: node + our script
        ["node", str(SEAL_JS), *args], capture_output=True, text=True, check=True
    ).stdout


def npm_version(package: str) -> str:
    return json.loads((ROOT / "pages/node_modules" / package / "package.json").read_text())["version"]


def main() -> int:
    # X-Wing (draft-06) key generation from a 32-byte seed: SHAKE256(seed, 96) = ML-KEM d||z (64) || X25519 key (32).
    xwing_seed = hashlib.sha256(SEED_LABEL).digest()
    expanded = hashlib.shake_256(xwing_seed).digest(96)
    mlkem_key = mlkem.MLKEM768PrivateKey.from_seed_bytes(expanded[:64])
    x25519_key = x25519.X25519PrivateKey.from_private_bytes(expanded[64:])
    private_key = hpke.MLKEM768X25519PrivateKey(mlkem_key, x25519_key)
    public_raw = mlkem_key.public_key().public_bytes_raw() + x25519_key.public_key().public_bytes_raw()
    server_private = mlkem_key.private_bytes_raw() + x25519_key.private_bytes_raw()
    info = INFO_LABEL + KEY_ID.encode("ascii")

    cases = []
    for plaintext in PLAINTEXTS:
        js_sealed = node("seal", b64(public_raw), b64(info), plaintext)
        assert SUITE.decrypt(base64.b64decode(js_sealed), private_key, info=info).decode() == plaintext
        cases.append({"sealed_by": "js", "plaintext": plaintext, "sealed": js_sealed})

        py_sealed = b64(SUITE.encrypt(plaintext.encode(), private_key.public_key(), info=info))
        assert node("open", b64(xwing_seed), b64(info), py_sealed) == plaintext
        cases.append({"sealed_by": "python", "plaintext": plaintext, "sealed": py_sealed})

    vectors = {
        "comment": "TEST vectors for the hybrid password transport; the key protects nothing. See scripts/pqc/.",
        "suite": "HPKE base mode, KEM X-Wing (0x647a), KDF HKDF-SHA384, AEAD AES-256-GCM",
        "versions": {
            "@hpke/core": npm_version("@hpke/core"),
            "@hpke/hybridkem-x-wing": npm_version("@hpke/hybridkem-x-wing"),
            "cryptography": cryptography_version,
        },
        "key_id": KEY_ID,
        "info": b64(info),
        "public_key": b64(public_raw),
        "server_private_key": b64(server_private),
        "xwing_seed": b64(xwing_seed),
        "cases": cases,
    }
    OUT.write_text(json.dumps(vectors, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(cases)} cases to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
