#!/usr/bin/env python3
"""Pure-Python + OpenSSL offline signer for SoftBank Air 6 (MT6990 / T830)
Android Boot v2 images (`boot_a.img` / `boot_b.img`).

Zero proprietary MediaTek SDK binaries or Python 3.10 lock-in required — runs
on any macOS / Linux / Windows host with Python 3.8+ and standard `openssl`.

Supports two input modes:
  1. `--unsigned <boot.unsigned.img>`  : signs an existing Android Boot v2 image byte-for-byte.
  2. `--kernel <Image> --dtb <air6.dtb>`: wraps ARM64 Linux Image + Air 6 DTB into Android Boot v2
     with the exact one-entry Android DT table and signs it for Slot A or Slot B.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

import verify_boot as vb

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parent.parent
DEFAULT_KEY = Path(os.environ.get("AIR6_IMAGE_PRVK", str(SCRIPT_DIR / "keys/RSA2048/IMAGE_prvk.pem")))
DEFAULT_REF_A = REPO_DIR / "images/boot_a.img.gz"
DEFAULT_REF_B = REPO_DIR / "images/boot_b.img.gz"


def build_unsigned(ref_data: bytes, kernel_path: Path, dtb_path: Path, slot: str) -> tuple[bytes, dict]:
    page, _ = vb.boot_span(ref_data)
    raw_kernel = kernel_path.read_bytes()
    dtb = dtb_path.read_bytes()
    if raw_kernel[0x38:0x3C] != b"ARM\x64":
        raise ValueError("Expected uncompressed ARM64 Linux Image")
    if dtb[:4] != b"\xd0\x0d\xfe\xed" or struct.unpack_from(">I", dtb, 4)[0] != len(dtb):
        raise ValueError("Expected complete standalone FDT (.dtb)")
    if b"softbank,air6\0" not in dtb:
        raise ValueError("DTB does not identify softbank,air6")
    if slot == "a" and b"root=/dev/mmcblk0p26" not in dtb:
        raise ValueError("Slot A DTB must specify root=/dev/mmcblk0p26")
    if slot == "b" and b"root=/dev/mmcblk0p39" not in dtb:
        raise ValueError("Slot B DTB must specify root=/dev/mmcblk0p39")

    kernel = gzip.compress(raw_kernel, compresslevel=9, mtime=0)
    kernel = kernel[:9] + b"\x03" + kernel[10:]  # Canonical Unix gzip OS byte
    dt_table = struct.pack(">8I", 0xD7B7AB1E, 64 + len(dtb), 32, 32, 1, 32, page, 0)
    dt_table += struct.pack(">8I", len(dtb), 64, 0, 0, 0, 0, 0, 0) + dtb
    sizes = [kernel, b"", b"", b"", dt_table]

    hdr = bytearray(ref_data[:1660])
    for offset, blob in zip((8, 16, 24, 1632, 1648), sizes):
        struct.pack_into("<I", hdr, offset, len(blob))
    struct.pack_into("<Q", hdr, 1636, 0)  # no recovery DTBO
    struct.pack_into("<I", hdr, 1644, 1660)
    digest = hashlib.sha1()
    for blob in sizes:
        digest.update(blob)
        digest.update(struct.pack("<I", len(blob)))
    hdr[576:608] = digest.digest().ljust(32, b"\0")

    def pad(blob: bytes) -> bytes:
        return blob + b"\0" * ((-len(blob)) % page)

    unsigned = pad(bytes(hdr)) + b"".join(pad(blob) for blob in sizes)
    return unsigned, {
        "mode": "kernel+dtb",
        "slot": slot,
        "kernel_bytes": len(raw_kernel),
        "kernel_sha256": vb.sha(raw_kernel),
        "compressed_kernel_bytes": len(kernel),
        "dtb_bytes": len(dtb),
        "dtb_sha256": vb.sha(dtb),
    }


def sign_boot_cert2(ref_c2_wrapped: bytes, unsigned_boot: bytes, image_prvk_pem: Path) -> bytes:
    """Update cert2 header/body SHA-256 in-place and sign with RSA-2048-PSS SHA-256/salt32."""
    page, end = vb.boot_span(unsigned_boot)
    assert end == len(unsigned_boot), "Unsigned boot image has trailing bytes"

    c2_hdr = ref_c2_wrapped[:512]
    dsize = struct.unpack_from("<I", c2_hdr, 4)[0]
    raw_der = bytearray(ref_c2_wrapped[512 : 512 + dsize])

    cert = vb.item(bytes(raw_der))
    tbs, _alg, sig_node = vb.children(cert)
    tbs_abs_start = cert["body"] + tbs["start"]
    tbs_abs_body = cert["body"] + tbs["body"]
    tbs_abs_end = cert["body"] + tbs["end"]
    _nodes, attrs = vb.fields(tbs)

    body_node = attrs["2.16.886.2454.2.1"]
    hdr_node = attrs["2.16.886.2454.2.4"]
    if body_node["tag"] != 0x03 or len(body_node["value"]) != 33 or body_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 body hash BIT STRING format")
    if hdr_node["tag"] != 0x03 or len(hdr_node["value"]) != 33 or hdr_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 header hash BIT STRING format")
    if sig_node["tag"] != 0x03 or len(sig_node["value"]) != 257 or sig_node["value"][0] != 0:
        raise ValueError("Unexpected cert2 RSA-2048 signature BIT STRING format")

    body_digest = hashlib.sha256(unsigned_boot[page:end]).digest()
    hdr_digest = hashlib.sha256(unsigned_boot[:page]).digest()

    b_pos = tbs_abs_body + body_node["body"] + 1
    h_pos = tbs_abs_body + hdr_node["body"] + 1
    raw_der[b_pos : b_pos + 32] = body_digest
    raw_der[h_pos : h_pos + 32] = hdr_digest

    new_tbs = bytes(raw_der[tbs_abs_start:tbs_abs_end])
    with tempfile.TemporaryDirectory(prefix="air6-sign-boot-") as td:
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

    pad_len = (-len(raw_der)) % 16
    return c2_hdr + bytes(raw_der) + (b"\x00" * pad_len)


def sign_boot(
    reference_path: Path,
    output_path: Path,
    key_path: Path,
    slot: str = "b",
    unsigned_path: Path | None = None,
    kernel_path: Path | None = None,
    dtb_path: Path | None = None,
    pad_to: int = 0,
) -> dict:
    if not key_path.is_file():
        raise FileNotFoundError(f"Missing IMAGE signing key: {key_path}")
    ref_data = vb.load_maybe_gz(reference_path)
    _, ref_end = vb.boot_span(ref_data)
    _, ref_c1_wrapped, ref_off2 = vb.mkcert(ref_data, ref_end, "cert1")
    _, ref_c2_wrapped, _ = vb.mkcert(ref_data, ref_off2, "cert2")

    if unsigned_path is not None:
        unsigned = vb.load_maybe_gz(unsigned_path)
        _, u_end = vb.boot_span(unsigned)
        if u_end != len(unsigned):
            raise ValueError("Unsigned boot image contains trailing bytes or is truncated")
        inputs = {"mode": "existing-unsigned-preserved", "unsigned_sha256": vb.sha(unsigned)}
    elif kernel_path is not None and dtb_path is not None:
        unsigned, inputs = build_unsigned(ref_data, kernel_path, dtb_path, slot)
    else:
        raise ValueError("Must specify either --unsigned or (--kernel and --dtb)")

    new_c2_wrapped = sign_boot_cert2(ref_c2_wrapped, unsigned, key_path)
    out_bytes = unsigned + ref_c1_wrapped + new_c2_wrapped

    if len(out_bytes) > vb.BOOT_MAX_BYTES:
        raise ValueError(f"Signed boot ({len(out_bytes)} B) exceeds 32 MiB partition limit")
    if pad_to:
        if pad_to > vb.BOOT_MAX_BYTES:
            raise ValueError(f"--pad-to ({pad_to}) exceeds 32 MiB partition limit")
        if len(out_bytes) > pad_to:
            raise ValueError(f"Signed boot ({len(out_bytes)} B) exceeds --pad-to ({pad_to} B)")
        out_bytes += b"\x00" * (pad_to - len(out_bytes))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=output_path.name + ".", dir=output_path.parent)
    staged = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(out_bytes)
        report = vb.verify(staged, reference_path=reference_path)
        staged.replace(output_path)
    except Exception:
        staged.unlink(missing_ok=True)
        raise

    report["inputs"] = inputs
    manifest_path = output_path.with_suffix(output_path.suffix + ".verify.json")
    manifest_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--slot", choices=["a", "b"], default="b", help="Target boot slot (default: b)")
    ap.add_argument("--reference", type=Path, help="Signed reference boot image (.img or .img.gz)")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--unsigned", type=Path, help="Existing unsigned Android v2 boot image")
    grp.add_argument("--kernel", type=Path, help="Raw uncompressed ARM64 Linux Image (requires --dtb)")
    ap.add_argument("--dtb", type=Path, help="SoftBank Air 6 compiled DTB (.dtb)")
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY, help="IMAGE RSA-2048 private key PEM")
    ap.add_argument("--pad-to", type=int, default=33554432, help="Pad to exact boot partition size (default: 33554432 = 32 MiB; 0 = unpadded)")
    ap.add_argument("--output", "-o", type=Path, required=True, help="Output signed boot image path")
    args = ap.parse_args()

    if args.kernel and not args.dtb:
        ap.error("--kernel requires --dtb")
    ref = args.reference or (DEFAULT_REF_A if args.slot == "a" else DEFAULT_REF_B)
    report = sign_boot(
        reference_path=ref,
        output_path=args.output,
        key_path=args.key,
        slot=args.slot,
        unsigned_path=args.unsigned,
        kernel_path=args.kernel,
        dtb_path=args.dtb,
        pad_to=args.pad_to,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
