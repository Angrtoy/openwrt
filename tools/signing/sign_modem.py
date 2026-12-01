#!/usr/bin/env python3
"""Native offline signer for SoftBank Air 6 (MT6990 / T830) MediaTek `md1img`
(md1rom + md1drdi with cert1md + cert2) and `md1dsp` (cert1 + cert2).

Pure Python 3 + OpenSSL — zero proprietary SDK binaries required.
Preserves the accepted Air 6 `cert1md`/`cert1` trust blocks byte-for-byte,
rebuilds 512-byte MKIMG headers + 16-byte alignment, updates the ASN.1 `cert2`
header/payload SHA-256 fields, signs `cert2` TBS with RSA-2048-PSS (SHA-256 /
MGF1-SHA256 / saltlen=32) using IMAGE_prvk.pem, and independently verifies the
result via `verify_modem.py`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

import verify_modem as vm

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parent.parent
DEFAULT_KEY = Path(os.environ.get("AIR6_IMAGE_PRVK", str(SCRIPT_DIR / "keys/RSA2048/IMAGE_prvk.pem")))
DEFAULT_REF_MD1IMG = REPO_DIR / "images/md1img_b.img.gz"
DEFAULT_REF_MD1DSP = REPO_DIR / "images/md1dsp_b.img.gz"


def build_mkimg_block(template_hdr: bytes, body: bytes, img_list_end: int) -> tuple[bytes, bytes]:
    """Update dsize and img_list_end in a 512-byte MTK MKIMG header and pad body to align."""
    if len(template_hdr) != 512:
        raise ValueError(f"Expected 512-byte MKIMG header, got {len(template_hdr)}")
    hdr = bytearray(template_hdr)
    dsize = len(body)
    align = struct.unpack_from("<I", hdr, 68)[0] or 16
    struct.pack_into("<I", hdr, 4, dsize & 0xFFFFFFFF)
    struct.pack_into("<I", hdr, 64, img_list_end)
    struct.pack_into("<I", hdr, 72, (dsize >> 32) & 0xFFFFFFFF)
    pad_len = (-dsize) % align
    padded_body = body + (b"\x00" * pad_len)
    return bytes(hdr), padded_body


def sign_cert2_from_template(
    template_c2_blk: dict,
    payload_hdr: bytes,
    payload_padded_body: bytes,
    image_prvk_pem: Path,
    img_list_end: int,
) -> bytes:
    """Update body/header SHA-256 in cert2 TBS DER, sign with RSA-2048-PSS, wrap in MKIMG."""
    raw_der = bytearray(template_c2_blk["body"])
    cert = vm.asn1_item(bytes(raw_der))
    tbs, _alg, sig_node = vm.asn1_children(cert)

    tbs_abs_start = cert["body"] + tbs["start"]
    tbs_abs_body = cert["body"] + tbs["body"]
    tbs_abs_end = cert["body"] + tbs["end"]
    _nodes, attrs = vm.asn1_oid_map(tbs)
    body_node = attrs["2.16.886.2454.2.1"]
    hdr_node = attrs["2.16.886.2454.2.4"]

    if body_node["tag"] != 0x03 or len(body_node["value"]) != 33 or body_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 body hash BIT STRING format")
    if hdr_node["tag"] != 0x03 or len(hdr_node["value"]) != 33 or hdr_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 header hash BIT STRING format")
    if sig_node["tag"] != 0x03 or len(sig_node["value"]) != 257 or sig_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 RSA-2048 signature BIT STRING format")

    body_digest = hashlib.sha256(payload_padded_body).digest()
    hdr_digest = hashlib.sha256(payload_hdr).digest()

    b_pos = tbs_abs_body + body_node["body"] + 1
    h_pos = tbs_abs_body + hdr_node["body"] + 1
    raw_der[b_pos : b_pos + 32] = body_digest
    raw_der[h_pos : h_pos + 32] = hdr_digest

    new_tbs = bytes(raw_der[tbs_abs_start:tbs_abs_end])
    with tempfile.TemporaryDirectory(prefix="air6-sign-modem-") as td:
        tmp = Path(td)
        tbs_p = tmp / "tbs.der"
        sig_p = tmp / "sig.bin"
        tbs_p.write_bytes(new_tbs)
        subprocess.run(
            [
                "openssl", "dgst", "-sha256",
                "-sign", str(image_prvk_pem),
                "-sigopt", "rsa_padding_mode:pss",
                "-sigopt", "rsa_pss_saltlen:32",
                "-out", str(sig_p),
                str(tbs_p),
            ],
            check=True,
            capture_output=True,
        )
        new_sig = sig_p.read_bytes()
    if len(new_sig) != 256:
        raise ValueError(f"Expected 256-byte RSA-2048 signature, got {len(new_sig)}")

    s_pos = cert["body"] + sig_node["body"] + 1
    raw_der[s_pos : s_pos + 256] = new_sig

    c2_hdr, c2_padded = build_mkimg_block(template_c2_blk["hdr"], bytes(raw_der), img_list_end=img_list_end)
    return c2_hdr + c2_padded


def sign_modem(
    reference_path: Path,
    output_path: Path,
    key_path: Path,
    md1rom_path: Path | None = None,
    md1drdi_path: Path | None = None,
    md1dsp_path: Path | None = None,
    pad_to: int = 0,
) -> dict:
    if not key_path.is_file():
        raise FileNotFoundError(f"Missing IMAGE signing key: {key_path}")

    ref_data = vm.load_maybe_gz(reference_path)
    ref_blocks, _ = vm.parse_mkimg_chain(ref_data)
    names = [b["name"] for b in ref_blocks]

    if names == ["md1rom", "cert1md", "cert2", "md1drdi", "cert1md", "cert2"]:
        max_bytes = vm.MD1IMG_MAX_BYTES
        rom_body = md1rom_path.read_bytes() if md1rom_path else ref_blocks[0]["body"]
        drdi_body = md1drdi_path.read_bytes() if md1drdi_path else ref_blocks[3]["body"]

        rom_hdr, rom_padded = build_mkimg_block(ref_blocks[0]["hdr"], rom_body, img_list_end=0)
        rom_c1 = ref_blocks[1]["wrapped"]
        rom_c2 = sign_cert2_from_template(ref_blocks[2], rom_hdr, rom_padded, key_path, img_list_end=0)

        drdi_hdr, drdi_padded = build_mkimg_block(ref_blocks[3]["hdr"], drdi_body, img_list_end=0)
        drdi_c1 = ref_blocks[4]["wrapped"]
        drdi_c2 = sign_cert2_from_template(ref_blocks[5], drdi_hdr, drdi_padded, key_path, img_list_end=1)

        out_bytes = rom_hdr + rom_padded + rom_c1 + rom_c2 + drdi_hdr + drdi_padded + drdi_c1 + drdi_c2
    elif names == ["md1dsp", "cert1", "cert2"]:
        max_bytes = vm.MD1DSP_MAX_BYTES
        dsp_body = md1dsp_path.read_bytes() if md1dsp_path else ref_blocks[0]["body"]
        dsp_hdr, dsp_padded = build_mkimg_block(ref_blocks[0]["hdr"], dsp_body, img_list_end=0)
        dsp_c1 = ref_blocks[1]["wrapped"]
        dsp_c2 = sign_cert2_from_template(ref_blocks[2], dsp_hdr, dsp_padded, key_path, img_list_end=1)
        out_bytes = dsp_hdr + dsp_padded + dsp_c1 + dsp_c2
    else:
        raise ValueError(f"Unsupported reference MKIMG layout: {names}")

    if len(out_bytes) > max_bytes:
        raise ValueError(f"Signed output ({len(out_bytes)} B) exceeds Air 6 partition limit ({max_bytes} B)")

    if pad_to:
        if pad_to > max_bytes:
            raise ValueError(f"--pad-to ({pad_to}) exceeds partition limit ({max_bytes})")
        if len(out_bytes) > pad_to:
            raise ValueError(f"Signed output ({len(out_bytes)} B) exceeds --pad-to ({pad_to} B)")
        out_bytes += b"\x00" * (pad_to - len(out_bytes))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=output_path.name + ".", dir=output_path.parent)
    staged = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(out_bytes)
        report = vm.verify_image(staged, reference_path=reference_path)
        staged.replace(output_path)
    except Exception:
        staged.unlink(missing_ok=True)
        raise

    manifest_path = output_path.with_suffix(output_path.suffix + ".verify.json")
    manifest_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dsp", action="store_true", help="Sign md1dsp image instead of md1img")
    ap.add_argument("--reference", type=Path, help="Signed reference image (.img or .img.gz)")
    ap.add_argument("--md1rom", type=Path, help="Optional replacement raw md1rom binary (without MKIMG header)")
    ap.add_argument("--md1drdi", type=Path, help="Optional replacement raw md1drdi binary (without MKIMG header)")
    ap.add_argument("--md1dsp", type=Path, help="Optional replacement raw md1dsp binary (without MKIMG header)")
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY, help="IMAGE RSA-2048 private key PEM")
    ap.add_argument("--pad-to", type=int, default=0, help="Pad output to exact partition size (e.g. 83886080 for 80 MiB)")
    ap.add_argument("--output", "-o", type=Path, required=True, help="Output signed image path")
    args = ap.parse_args()

    ref = args.reference or (DEFAULT_REF_MD1DSP if args.dsp else DEFAULT_REF_MD1IMG)
    report = sign_modem(
        reference_path=ref,
        output_path=args.output,
        key_path=args.key,
        md1rom_path=args.md1rom,
        md1drdi_path=args.md1drdi,
        md1dsp_path=args.md1dsp,
        pad_to=args.pad_to,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
