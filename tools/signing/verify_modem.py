#!/usr/bin/env python3
"""Independent offline cryptographic verifier for SoftBank Air6 (MT6990 / T830)
MediaTek MKIMG modem images (`md1img`: md1rom + md1drdi) and DSP images (`md1dsp`).

Requires NO private keys. Uses OpenSSL to verify every RSA-2048-PSS (SHA-256,
MGF1-SHA256, saltlen=32) certificate signature and every MKIMG header/payload digest.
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
MKIMG_MAGIC = 0x58881688
MKIMG_EXT_MAGIC = 0x58891689
MD1IMG_MAX_BYTES = 80 * 1024 * 1024  # 83,886,080 B
MD1DSP_MAX_BYTES = 10 * 1024 * 1024  # 10,485,760 B


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_maybe_gz(path: Path) -> bytes:
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def asn1_item(data: bytes, pos: int = 0) -> dict:
    start = pos
    tag = data[pos]
    size = data[pos + 1]
    pos += 2
    if size & 0x80:
        n = size & 0x7F
        if not (0 < n <= 4):
            raise ValueError(f"Invalid ASN.1 length-of-length {n} at {start}")
        size = int.from_bytes(data[pos : pos + n], "big")
        pos += n
    if pos + size > len(data):
        raise ValueError(f"ASN.1 item truncated at {start} (need {pos+size}, have {len(data)})")
    return {
        "tag": tag,
        "start": start,
        "body": pos,
        "end": pos + size,
        "der": data[start : pos + size],
        "value": data[pos : pos + size],
    }


def asn1_children(node: dict) -> list[dict]:
    data = node["value"]
    pos = 0
    out = []
    while pos < len(data):
        n = asn1_item(data, pos)
        out.append(n)
        pos = n["end"]
    return out


def decode_oid(raw: bytes) -> str:
    out = [raw[0] // 40, raw[0] % 40]
    cur = 0
    for b in raw[1:]:
        cur = cur * 128 + (b & 0x7F)
        if not (b & 0x80):
            out.append(cur)
            cur = 0
    return ".".join(map(str, out))


def asn1_oid_map(tbs: dict) -> tuple[list[dict], dict[str, dict]]:
    nodes = asn1_children(tbs)
    attrs: dict[str, dict] = {}
    for i, n in enumerate(nodes[:-1]):
        if n["tag"] == 0x06:
            attrs[decode_oid(n["value"])] = nodes[i + 1]
    return nodes, attrs


def parse_mkimg_chain(data: bytes) -> tuple[list[dict], int]:
    """Parse sequential MTK MKIMG blocks until img_list_end == 1 or magic stops."""
    pos = 0
    blocks = []
    while pos + 512 <= len(data):
        magic = struct.unpack_from("<I", data, pos)[0]
        if magic != MKIMG_MAGIC:
            break
        dsize_lo = struct.unpack_from("<I", data, pos + 4)[0]
        name = data[pos + 8 : pos + 40].split(b"\x00", 1)[0].decode("ascii", "strict")
        (
            maddr,
            mode,
            ext_magic,
            hdr_size,
            hdr_ver,
            img_type,
            img_list_end,
            align_size,
            dsize_hi,
            maddr_hi,
        ) = struct.unpack_from("<10I", data, pos + 40)
        if ext_magic != MKIMG_EXT_MAGIC:
            raise ValueError(f"Block {name!r} @{hex(pos)}: unexpected ext_magic {hex(ext_magic)}")
        hsz = hdr_size if hdr_size else 512
        align = align_size if align_size else 16
        dsize = dsize_lo | (dsize_hi << 32)
        padded = ((dsize + align - 1) // align) * align
        end = pos + hsz + padded
        if end > len(data):
            raise ValueError(f"Block {name!r} @{hex(pos)} exceeds image bounds ({end} > {len(data)})")
        blocks.append(
            {
                "name": name,
                "offset": pos,
                "end": end,
                "hdr_size": hsz,
                "dsize": dsize,
                "padded_size": padded,
                "align": align,
                "maddr": maddr | (maddr_hi << 32),
                "mode": mode,
                "hdr_ver": hdr_ver,
                "img_type": img_type,
                "img_list_end": img_list_end,
                "hdr": data[pos : pos + hsz],
                "body": data[pos + hsz : pos + hsz + dsize],
                "padded_body": data[pos + hsz : end],
                "wrapped": data[pos:end],
            }
        )
        pos = end
        if img_list_end == 1:
            break
    return blocks, pos


def verify_rsa_pss_cert(cert: dict, public_der: bytes, workdir: Path, label: str) -> dict:
    tbs, algorithm, signature = asn1_children(cert)
    if signature["tag"] != 0x03 or signature["value"][0] != 0:
        raise ValueError(f"{label}: invalid BIT STRING signature")
    alg = asn1_children(algorithm)
    if decode_oid(alg[0]["value"]) != "1.2.840.113549.1.1.10":
        raise ValueError(f"{label}: expected RSASSA-PSS OID")
    params = {n["tag"]: n for n in asn1_children(alg[1])}
    hash_oid = decode_oid(asn1_children(asn1_children(params[0xA0])[0])[0]["value"])
    mgf = asn1_children(asn1_children(params[0xA1])[0])
    mgf_oid = decode_oid(mgf[0]["value"])
    mgf_hash_oid = decode_oid(asn1_children(mgf[1])[0]["value"])
    salt_len = int.from_bytes(asn1_children(params[0xA2])[0]["value"], "big")
    if (hash_oid, mgf_oid, mgf_hash_oid, salt_len) != (
        "2.16.840.1.101.3.4.2.1",
        "1.2.840.113549.1.1.8",
        "2.16.840.1.101.3.4.2.1",
        32,
    ):
        raise ValueError(f"{label}: unexpected PSS parameters {(hash_oid, mgf_oid, mgf_hash_oid, salt_len)}")

    pub_p = workdir / f"{label}.pub.der"
    tbs_p = workdir / f"{label}.tbs.der"
    sig_p = workdir / f"{label}.sig"
    pub_p.write_bytes(public_der)
    tbs_p.write_bytes(tbs["der"])
    sig_p.write_bytes(signature["value"][1:])

    res = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(pub_p),
            "-keyform",
            "DER",
            "-signature",
            str(sig_p),
            "-sigopt",
            "rsa_padding_mode:pss",
            "-sigopt",
            "rsa_pss_saltlen:32",
            str(tbs_p),
        ],
        capture_output=True,
    )
    if res.returncode != 0:
        raise ValueError(f"{label}: OpenSSL RSA-PSS signature verification FAILED")
    return tbs


def verify_image(image_path: Path, reference_path: Path | None = None) -> dict:
    data = load_maybe_gz(image_path)
    blocks, parsed_end = parse_mkimg_chain(data)
    if not blocks:
        raise ValueError(f"No valid MKIMG blocks found in {image_path}")
    if any(data[parsed_end:]):
        raise ValueError(f"Unexpected non-zero trailing bytes after offset {hex(parsed_end)}")

    names = [b["name"] for b in blocks]
    if names == ["md1rom", "cert1md", "cert2", "md1drdi", "cert1md", "cert2"]:
        kind = "md1img"
        max_bytes = MD1IMG_MAX_BYTES
        groups = [
            ("md1rom", blocks[0], blocks[1], blocks[2]),
            ("md1drdi", blocks[3], blocks[4], blocks[5]),
        ]
    elif names == ["md1dsp", "cert1", "cert2"]:
        kind = "md1dsp"
        max_bytes = MD1DSP_MAX_BYTES
        groups = [("md1dsp", blocks[0], blocks[1], blocks[2])]
    else:
        raise ValueError(f"Unexpected MKIMG sequence: {names}")

    if len(data) > max_bytes:
        raise ValueError(f"{kind} exceeds Air6 partition limit ({len(data)} > {max_bytes})")

    # Verify img_list_end flags strictly: 0 on all except last cert2 (1)
    for idx, blk in enumerate(blocks):
        want_end = 1 if idx == len(blocks) - 1 else 0
        if blk["img_list_end"] != want_end:
            raise ValueError(f"Block {idx} ({blk['name']}): img_list_end={blk['img_list_end']} != {want_end}")

    ref_cert1_map: dict[str, bytes] = {}
    if reference_path is not None:
        ref_data = load_maybe_gz(reference_path)
        ref_blocks, _ = parse_mkimg_chain(ref_data)
        for i in range(0, len(ref_blocks) - 2, 3):
            ref_cert1_map[ref_blocks[i]["name"]] = ref_blocks[i + 1]["wrapped"]

    section_reports = {}
    with tempfile.TemporaryDirectory(prefix="air6-modem-verify-") as td:
        work = Path(td)
        for sec_name, payload_blk, c1_blk, c2_blk in groups:
            c1 = asn1_item(c1_blk["body"])
            if c1["tag"] != 0x30 or len(c1["der"]) != c1_blk["dsize"]:
                raise ValueError(f"{sec_name}: malformed cert1 DER")
            c1_nodes, c1_attrs = asn1_oid_map(asn1_children(c1)[0])
            root_der = c1_nodes[6]["der"]
            image_der = c1_attrs["2.16.886.2454.1.2"]["der"]
            if sha256_hex(root_der) != ROOT_SHA:
                raise ValueError(f"{sec_name}: ROOT pubkey SHA-256 mismatch ({sha256_hex(root_der)})")
            if sha256_hex(image_der) != IMAGE_SHA:
                raise ValueError(f"{sec_name}: IMAGE pubkey SHA-256 mismatch ({sha256_hex(image_der)})")

            verify_rsa_pss_cert(c1, root_der, work, f"{sec_name}_cert1")

            c2 = asn1_item(c2_blk["body"])
            if c2["tag"] != 0x30 or len(c2["der"]) != c2_blk["dsize"]:
                raise ValueError(f"{sec_name}: malformed cert2 DER")
            tbs2 = verify_rsa_pss_cert(c2, image_der, work, f"{sec_name}_cert2")
            c2_nodes, c2_attrs = asn1_oid_map(tbs2)
            if c2_nodes[6]["der"] != image_der:
                raise ValueError(f"{sec_name}: cert2 signer pubkey != cert1 IMAGE pubkey")

            want_body_hash = b"\x00" + hashlib.sha256(payload_blk["padded_body"]).digest()
            want_hdr_hash = b"\x00" + hashlib.sha256(payload_blk["hdr"]).digest()
            got_body_hash = c2_attrs["2.16.886.2454.2.1"]["value"]
            got_hdr_hash = c2_attrs["2.16.886.2454.2.4"]["value"]
            if got_body_hash != want_body_hash:
                raise ValueError(f"{sec_name}: payload SHA-256 mismatch inside cert2")
            if got_hdr_hash != want_hdr_hash:
                raise ValueError(f"{sec_name}: MKIMG header SHA-256 mismatch inside cert2")

            ref_exact = None
            if sec_name in ref_cert1_map:
                ref_exact = c1_blk["wrapped"] == ref_cert1_map[sec_name]
                if not ref_exact:
                    raise ValueError(f"{sec_name}: cert1 differs from accepted Air6 reference")

            section_reports[sec_name] = {
                "offset": payload_blk["offset"],
                "dsize": payload_blk["dsize"],
                "padded_size": payload_blk["padded_size"],
                "payload_sha256": sha256_hex(payload_blk["padded_body"]),
                "header_sha256": sha256_hex(payload_blk["hdr"]),
                "cert1_name": c1_blk["name"],
                "cert1_offset": c1_blk["offset"],
                "cert1_sha256": sha256_hex(c1_blk["wrapped"]),
                "cert1_reference_exact": ref_exact,
                "cert2_offset": c2_blk["offset"],
                "cert2_sha256": sha256_hex(c2_blk["wrapped"]),
                "cert1_rsa_pss_valid": True,
                "cert2_rsa_pss_valid": True,
                "payload_hash_valid": True,
                "header_hash_valid": True,
            }

    return {
        "kind": kind,
        "image_bytes": len(data),
        "signed_unpadded_bytes": parsed_end,
        "image_sha256": sha256_hex(data),
        "root_public_der_sha256": ROOT_SHA,
        "image_public_der_sha256": IMAGE_SHA,
        "sections": section_reports,
        "all_valid": True,
        "scope": "Offline OpenSSL RSA-PSS & header/payload SHA-256 verification; no device access.",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image", type=Path, help="Signed md1img or md1dsp image (.img or .img.gz)")
    ap.add_argument("--reference", type=Path, help="Optional stock reference image to enforce exact cert1 match")
    ap.add_argument("--out", type=Path, help="Optional JSON report output path")
    args = ap.parse_args()
    report = verify_image(args.image, args.reference)
    txt = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(txt, encoding="utf-8")
    print(txt, end="")


if __name__ == "__main__":
    main()
