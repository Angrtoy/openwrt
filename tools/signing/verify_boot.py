#!/usr/bin/env python3
"""Independent offline cryptographic verifier for SoftBank Air 6 (MT6990 / T830)
Android Boot v2 images (`boot_a.img` / `boot_b.img`) signed with MTK `cert1` + `cert2`.

Requires NO private keys. Supports both raw `.img` and `.img.gz` inputs.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT_SHA = "edf343d880317d38c6cd9ba2ab77505156045024cd6cfdb0a7addda997bebe68"
IMAGE_SHA = "051e3c5a1d927b9c756a339e62ed04124d9e3f54246c66fb3202ecffeae26a87"
BOOT_MAX_BYTES = 32 * 1024 * 1024  # 33,554,432 B


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_maybe_gz(path: Path) -> bytes:
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def item(data: bytes, pos: int = 0) -> dict:
    start = pos
    tag = data[pos]
    size = data[pos + 1]
    pos += 2
    if size & 128:
        n = size & 127
        assert 0 < n <= 4
        size = int.from_bytes(data[pos : pos + n], "big")
        pos += n
    assert pos + size <= len(data)
    return {
        "tag": tag,
        "start": start,
        "body": pos,
        "end": pos + size,
        "der": data[start : pos + size],
        "value": data[pos : pos + size],
    }


def children(node: dict) -> list[dict]:
    data = node["value"]
    pos = 0
    out = []
    while pos < len(data):
        n = item(data, pos)
        out.append(n)
        pos = n["end"]
    return out


def oid(raw: bytes) -> str:
    out = [raw[0] // 40, raw[0] % 40]
    current = 0
    for b in raw[1:]:
        current = current * 128 + (b & 127)
        if not (b & 128):
            out.append(current)
            current = 0
    return ".".join(map(str, out))


def fields(tbs: dict) -> tuple[list[dict], dict[str, dict]]:
    nodes = children(tbs)
    out = {}
    for i, n in enumerate(nodes[:-1]):
        if n["tag"] == 6:
            out[oid(n["value"])] = nodes[i + 1]
    return nodes, out


def boot_span(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"ANDROID!", "Expected Android boot image magic"
    page, version = struct.unpack_from("<II", data, 36)
    assert version == 2 and page >= 1660 and (page & (page - 1)) == 0
    sizes = [struct.unpack_from("<I", data, off)[0] for off in (8, 16, 24, 1632, 1648)]
    end = page + sum((size + page - 1) // page * page for size in sizes)
    assert end <= len(data)
    return page, end


def mkcert(data: bytes, off: int, name: str) -> tuple[dict, bytes, int]:
    magic, size = struct.unpack_from("<II", data, off)
    assert magic == 0x58881688, f"Expected MKIMG magic at {hex(off)}"
    assert data[off + 8 : off + 40].split(b"\0", 1)[0] == name.encode()
    end = off + ((512 + size + 15) // 16 * 16)
    assert end <= len(data)
    cert = item(data[off + 512 : off + 512 + size])
    assert cert["tag"] == 0x30 and len(cert["der"]) == size
    return cert, data[off:end], end


def verify_signature(cert: dict, public_der: bytes, directory: Path, name: str) -> dict:
    tbs, algorithm, signature = children(cert)
    assert signature["tag"] == 3 and signature["value"][0] == 0
    alg = children(algorithm)
    assert oid(alg[0]["value"]) == "1.2.840.113549.1.1.10"
    params = {n["tag"]: n for n in children(alg[1])}
    hash_alg = children(children(params[0xA0])[0])
    assert oid(hash_alg[0]["value"]) == "2.16.840.1.101.3.4.2.1"
    mgf = children(children(params[0xA1])[0])
    assert oid(mgf[0]["value"]) == "1.2.840.113549.1.1.8"
    assert oid(children(mgf[1])[0]["value"]) == "2.16.840.1.101.3.4.2.1"
    assert int.from_bytes(children(params[0xA2])[0]["value"], "big") == 32
    pub, body, sig = [directory / (name + suffix) for suffix in (".pub.der", ".tbs.der", ".sig")]
    pub.write_bytes(public_der)
    body.write_bytes(tbs["der"])
    sig.write_bytes(signature["value"][1:])
    r = subprocess.run(
        [
            "openssl", "dgst", "-sha256",
            "-verify", str(pub), "-keyform", "DER",
            "-signature", str(sig),
            "-sigopt", "rsa_padding_mode:pss",
            "-sigopt", "rsa_pss_saltlen:32",
            str(body),
        ],
        capture_output=True,
    )
    if r.returncode:
        raise ValueError(name + " RSA-PSS signature invalid")
    return tbs


def verify(signed_path: Path, reference_path: Path | None = None, unsigned_path: Path | None = None) -> dict:
    data = load_maybe_gz(signed_path)
    if len(data) > BOOT_MAX_BYTES:
        raise ValueError(f"boot image ({len(data)} B) exceeds 32 MiB Air 6 partition limit")
    page, end = boot_span(data)
    cert1, wrapped1, off2 = mkcert(data, end, "cert1")

    cert1_ref_exact = None
    if reference_path is not None:
        ref = load_maybe_gz(reference_path)
        _, ref_end = boot_span(ref)
        _, wrapped_ref1, _ = mkcert(ref, ref_end, "cert1")
        cert1_ref_exact = wrapped1 == wrapped_ref1
        assert cert1_ref_exact, "Trust certificate cert1 differs from accepted Air 6 reference"

    nodes, attrs = fields(children(cert1)[0])
    root_der = nodes[6]["der"]
    image_der = attrs["2.16.886.2454.1.2"]["der"]
    assert sha(root_der) == ROOT_SHA, f"ROOT pubkey SHA-256 mismatch: {sha(root_der)}"
    assert sha(image_der) == IMAGE_SHA, f"IMAGE pubkey SHA-256 mismatch: {sha(image_der)}"

    cert2, wrapped2, final_end = mkcert(data, off2, "cert2")
    with tempfile.TemporaryDirectory(prefix="air6-boot-verify-") as tmp:
        directory = Path(tmp)
        verify_signature(cert1, root_der, directory, "cert1")
        tbs2 = verify_signature(cert2, image_der, directory, "cert2")

    nodes2, attrs2 = fields(tbs2)
    assert nodes2[6]["der"] == image_der, "cert2 signer public key mismatch"
    expected_body = attrs2["2.16.886.2454.2.1"]["value"]
    expected_header = attrs2["2.16.886.2454.2.4"]["value"]
    assert expected_body == b"\0" + hashlib.sha256(data[page:end]).digest(), "Payload digest mismatch"
    assert expected_header == b"\0" + hashlib.sha256(data[:page]).digest(), "Header digest mismatch"
    assert not any(data[final_end:]), "Unexpected non-zero trailing bytes after certificates"

    if unsigned_path is not None:
        assert data[:end] == load_maybe_gz(unsigned_path), "Signer changed unsigned payload"

    return {
        "image_sha256": sha(data),
        "image_bytes": len(data),
        "signed_unpadded_bytes": final_end,
        "unsigned_sha256": sha(data[:end]),
        "unsigned_bytes": end,
        "cert1_offset": end,
        "cert2_offset": off2,
        "cert1_sha256": sha(wrapped1),
        "cert2_sha256": sha(wrapped2),
        "root_public_der_sha256": sha(root_der),
        "image_public_der_sha256": sha(image_der),
        "cert1_reference_exact": cert1_ref_exact,
        "cert1_rsa_pss_valid": True,
        "cert2_rsa_pss_valid": True,
        "payload_hash_valid": True,
        "header_hash_valid": True,
        "all_valid": True,
        "scope": "Offline OpenSSL RSA-PSS & header/payload SHA-256 verification; no device access.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path, help="Signed boot_a.img or boot_b.img (.img or .img.gz)")
    p.add_argument("--reference", type=Path, help="Optional reference signed boot image to enforce exact cert1 match")
    p.add_argument("--unsigned", type=Path, help="Optional unsigned Android v2 boot image to confirm unchanged payload")
    p.add_argument("--out", type=Path, help="Optional JSON report output path")
    a = p.parse_args()
    result = verify(a.image, a.reference, a.unsigned)
    text = json.dumps(result, indent=2) + "\n"
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
