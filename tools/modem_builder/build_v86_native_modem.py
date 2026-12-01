#!/usr/bin/env python3
"""
Static Native V86.P56 Modem Builder for SoftBank Air Terminal 6 (MT6990 / MD800 / RG620T).

Embeds the complete rf_fullband + CA-237 + n78/n79 SRS 2T4R/1T4R + n41/B41 2496-2690 MHz
modifications directly into DRDI Set 8 (Groups 5, 6, 7) and md1rom TPC tables, updates T1/T2
DRDI load descriptors and CHECK_HEADER v6 md_img_size, and signs with the official MTK
default RSA-2048 test key chain (exact stock Air6 cert1md + fresh RSA-2048-PSS cert2).
"""

import argparse
import os
import re
import struct
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SIGNING_DIR = SCRIPT_DIR.parent / "signing"
sys.path.insert(0, str(SIGNING_DIR))

import sign_modem as sm
import verify_modem as vm

RF_FULLBAND_DIR = SCRIPT_DIR / "tables"
DEFAULT_STOCK_IMG = SCRIPT_DIR.parent / "stock_reference/md1img_b-v86p56-stock.orig.img.gz"
DEFAULT_OUT_IMG = SCRIPT_DIR / "out/md1img_b-v86p56-native-fullband.img"

# Verified V86.P56 (MOLY.NR16.R2.MD800.MP.V86.P56, 2026/07/07 19:29) md1rom offsets
ROM_VERNO_OFF = 0x4C0
ROM_T1_OFF = 0x2630E78          # 10 groups x 64 sets x 12B (src=0x50000000+off, dst_va, size)
ROM_T2_OFF = 0x2632C78          # 10 groups x 64 sets x 8B  (dst_va, size)
ROM_T3_OFF = 0x2634078          # 10 groups x 64 sets x 4B  (32-bit word XOR checksum verified by dmmgr_amms_drdi_v2.c!)
ROM_CHK_HDR_OFF = 0x270D254     # CHECK_HEADER v6 (512B); +0x0b0 = len(rom)+len(drdi)-0x2e4
CHK_MD_IMG_SIZE_DIFF = 0x2E4

# Verified V86.P56 Set 8 md1rom pointer / count table offsets (14-set tables, index 8)
ROM_LTE_SB_PTR = 0x263F0A8      # -> G5@0x6b25bb34
ROM_CA_GRP_CNT = 0x224F760      # u16: 11 -> 14
ROM_CA_PTRS_PTR = 0x224F7FC     # -> G6@0x6b279954
ROM_NR_SB_PTR = 0x224F86C       # -> G6@0x6b27c48c
ROM_CA_REMAP_PTR = 0x26BB12C    # -> G6@0x6b279828
ROM_CA_GROUPS_PTR = 0x26BB164   # -> G6@0x6b2798c8
ROM_PART_BAND_PTR = 0x26BB470   # -> G6@0x6b2a2650 (patched in-place)
ROM_CA_FPOWER_PTR = 0x26BB4E0   # -> G6@0x6b2ad290
ROM_CA_HPUE_HDR_PTR = 0x26BB518 # -> G6@0x6b2ad330 (u32 flag=1, followed by ptrs[N])
ROM_CA_HPUE_ARR_PTR = 0x249C1A4 # -> G6@0x6b2ad334 (direct ptr to ptrs[0..N-1]!)
ROM_CA_SRS_PTR = 0x2253E44      # -> G6@0x6b2acf40

# Verified V86.P56 Set 8 in-place VAs in Groups 5, 6, 7
VA_G5_LTE_BAND_TBL = 0x6B251FB0 # stride=13B per LTE band (slots 0..3 = B1,B8,B41,B42; slots 4..5 = B3,B28)
VA_G5_LTE_SB = 0x6B25BB34
VA_G5_LTE_B41_CAP = 0x6B25BB54
VA_G6_CA_REMAP = 0x6B279828
VA_G6_CA_GROUPS = 0x6B2798C8
VA_G6_CA_PTRS = 0x6B279954
VA_G6_NR_SB = 0x6B27C48C
VA_G6_BW_V1590 = 0x6B27C4C0
VA_G6_BW_REP = 0x6B27C540
VA_G6_NR_BAND_TBL = 0x6B27CFEC  # stride=14B per NR band (slots 0..5 = n3,n28,n41,n77,n78,n79; slots 6..7 = n1,n8)
VA_G6_PART_BAND = 0x6B2A2650
VA_G6_CA_SRS = 0x6B2ACF40
VA_G6_SRS_META = 0x6B2AD250
VA_G6_CA_FPOWER = 0x6B2AD290
VA_G6_CA_HPUE_HDR = 0x6B2AD330

VA_G7_ANT_ROOT = 0x6B325780
VA_G7_CAL_ROOT = 0x6B32DFC8
VA_G7_CDF_ETM = 0x6B32E3EC
VA_G7_CDF_PA = 0x6B3303DC
VA_G7_CDF_COMMON = 0x6B331360
VA_G7_DPD_CAPA_ROOT = 0x6B332E90
VA_G7_ET_CAPA_ROOT = 0x6B33398C
VA_G7_SKU = 0x6B334484
VA_G7_FE_ROOT = 0x6B33448C

# Verified V86.P56 Set 8 EL1D/NL1D RF band lists & LTE MPR tables in md1rom
ROM_LTE_BAND_LIST_U16 = 0x1F6FA60  # 40 x u16 per set (0xfffd terminated)
ROM_LTE_BAND_LIST_U8 = 0x1EA6FC8   # 40 x u8 per set (0 terminated)
ROM_LTE_MPR_SET8 = [
    # (set8_off, stride, slots_per_set) — copy Set 2 B3 (slot 1) & B28 (slot 6) into Set 8 slots 4,5
    (0x1F9F9D8, 26, 40),
    (0x1FA3A38, 32, 40),
    (0x1FA78B8, 26, 40),
    (0x1FAB698, 30, 40),
]
ROM_NR_BAND_LIST_U16 = 0x249BEE8   # 51 x u16 per set (0xfffd terminated)

# Verified V86.P56 Set 8 TPC tables in md1rom (slots 4,5 = LTE B3,B28; slots 6,7 = NR n1,n8)
ROM_LTE_TPC_SET8 = {
    0: 0x1F6E700,
    1: 0x1F683A0,
    2: 0x1F5CC80,
    3: 0x1F53D60,
    4: 0x1F3F860,
    5: 0x1F215E0,
    6: 0x1F0E9E0,
    7: 0x1F01E20,
    8: 0x1EF6E80,
    9: 0x1EE6EE0,   # max_trans_power (50 x 24B per set, no band header)
    10: 0x1EE2D40,  # max_trans_power_golden (50 x 24B per set, no band header)
    # 11..14 are all-zero for B3/B28 in tpc_policy_tables.inc and already zero in Set 8
}

ROM_NR_TPC_SET8 = {
    0: 0x249A16C,
    1: 0x2494034,
    2: 0x2483ED0,
    3: 0x246182C,
    4: 0x2442D4C,
    5: 0x240E09C,
    6: 0x23C0BDC,
    7: 0x23A4A6C,
    8: 0x2398664,
    9: 0x22E62A0,
}

# n41 full-band target parameters (2496-2690 MHz)
N41_MIN_ARFCN = 499200
N41_MAX_ARFCN = 538000
N41_MIN_KHZ = 2496000
N41_MAX_KHZ = 2690000


def align_up(n: int, align: int) -> int:
    return (n + align - 1) // align * align


def drdi_xor32(data: bytes) -> int:
    assert len(data) % 4 == 0
    acc = 0
    for (w,) in struct.iter_unpack("<I", data):
        acc ^= w
    return acc & 0xFFFFFFFF


class GroupArena:
    """Mutable copy of one DRDI Set 8 group with bump-allocator in the group's RAM window."""

    def __init__(self, group_id: int, base_va: int, orig_bytes: bytes, max_window: int):
        self.group_id = group_id
        self.base_va = base_va
        self.orig_size = len(orig_bytes)
        self.max_window = max_window
        self.buf = bytearray(orig_bytes)
        self.ro_dedup: dict[bytes, int] = {}

    def va_to_off(self, va: int, size: int = 0) -> int:
        off = va - self.base_va
        if off < 0 or off + size > len(self.buf):
            raise ValueError(
                f"G{self.group_id}: VA {va:#x}+{size} out of bounds [{self.base_va:#x}..{self.base_va+len(self.buf):#x}]"
            )
        return off

    def read(self, va: int, size: int) -> bytes:
        off = self.va_to_off(va, size)
        return bytes(self.buf[off : off + size])

    def read_u16(self, va: int) -> int:
        return struct.unpack_from("<H", self.buf, self.va_to_off(va, 2))[0]

    def read_u32(self, va: int) -> int:
        return struct.unpack_from("<I", self.buf, self.va_to_off(va, 4))[0]

    def write(self, va: int, data: bytes) -> None:
        off = self.va_to_off(va, len(data))
        self.buf[off : off + len(data)] = data

    def write_u16(self, va: int, val: int) -> None:
        self.write(va, struct.pack("<H", val))

    def write_u32(self, va: int, val: int) -> None:
        self.write(va, struct.pack("<I", val))

    def alloc(self, data: bytes, align: int = 4, dedup: bool = False) -> int:
        if dedup and data in self.ro_dedup:
            return self.ro_dedup[data]
        pad = align_up(len(self.buf), align) - len(self.buf)
        if pad:
            self.buf.extend(b"\x00" * pad)
        va = self.base_va + len(self.buf)
        self.buf.extend(data)
        if len(self.buf) > self.max_window:
            raise RuntimeError(
                f"G{self.group_id} overflow: {len(self.buf):#x} > max_window {self.max_window:#x}"
            )
        if dedup:
            self.ro_dedup[data] = va
        return va

    def finalize(self, align: int = 32) -> bytes:
        pad = align_up(len(self.buf), align) - len(self.buf)
        if pad:
            self.buf.extend(b"\x00" * pad)
        if len(self.buf) > self.max_window:
            raise RuntimeError(
                f"G{self.group_id} aligned overflow: {len(self.buf):#x} > max_window {self.max_window:#x}"
            )
        return bytes(self.buf)


def parse_ca_tables(inc_path: Path):
    txt = re.sub(r"/\*.*?\*/", "", inc_path.read_text(encoding="utf-8"), flags=re.S)

    def parse_bytes(arr_name: str, expected_len: int) -> bytes:
        m = re.search(rf"{arr_name}\[\d+\]\s*=\s*\{{([^}}]+)\}}", txt)
        assert m, f"Missing {arr_name}"
        b = bytes(int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", m.group(1)))
        assert len(b) == expected_len, f"{arr_name} len {len(b)} != {expected_len}"
        return b

    specs = []
    m_sp = re.search(r"ca_new_specs\[157\]\s*=\s*\{(.*?)\n\};", txt, re.S)
    assert m_sp, "Missing ca_new_specs"
    for row in re.findall(
        r"\{\s*(\d+)U,\s*(\d+)U,\s*(\d+)U,\s*(\d+)U,\s*(0x[0-9a-fA-F]+)U,\s*(\d+)U,\s*(\d+)U,\s*(0x[0-9a-fA-F]+)U\s*\}",
        m_sp.group(1),
    ):
        specs.append(
            {
                "cnt": int(row[0]),
                "nd_donor": int(row[1]),
                "hp_donor": int(row[2]),
                "srs_donor": int(row[3]),
                "h2": int(row[4], 16),
                "w8": int(row[5]),
                "bp_off": int(row[6]),
                "cc_off": int(row[7], 16),
            }
        )
    assert len(specs) == 157, f"Expected 157 ca_new_specs, got {len(specs)}"

    bp_pool = parse_bytes("ca_bp_pool", 1584)
    cc_pool = parse_bytes("ca_cc_pool", 649)

    m_rm = re.search(r"ca_full_remap\[237\]\s*=\s*\{([^}]+)\}", txt)
    assert m_rm, "Missing ca_full_remap"
    remap = [int(x) for x in re.findall(r"(\d+)U", m_rm.group(1))]
    assert len(remap) == 237 and sorted(remap) == list(range(237)), "Invalid ca_full_remap"

    m_gr = re.search(r"ca_full_groups\[42\]\s*=\s*\{([^}]+)\}", txt)
    assert m_gr, "Missing ca_full_groups"
    groups = [int(x, 0) for x in re.findall(r"(0x[0-9a-fA-F]+|\d+)U", m_gr.group(1))]
    assert len(groups) == 42, f"Expected 42 u32s in ca_full_groups, got {len(groups)}"

    return specs, bp_pool, cc_pool, remap, groups


def parse_tpc_tables(inc_path: Path):
    txt = re.sub(r"/\*.*?\*/", "", inc_path.read_text(encoding="utf-8"), flags=re.S)
    lte_part, nr_part = txt.split("nr_tpc_specs")

    def parse_specs(part: str, expected: int):
        out = [
            (int(a), int(b), int(c))
            for a, b, c in re.findall(r"\{\s*(\d+)U,\s*(\d+)U,\s*(\d+)U\s*\}", part)
        ]
        assert len(out) == expected, f"Expected {expected} TPC specs, got {len(out)}"
        return out

    def parse_bytes(part: str, arr_name: str) -> bytes:
        m = re.search(rf"{arr_name}\[\d+\]\s*=\s*\{{([^}}]+)\}}", part)
        assert m, f"Missing {arr_name}"
        return bytes(int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", m.group(1)))

    return (
        parse_specs(lte_part, 15),
        parse_bytes(lte_part, "lte_tpc_pool"),
        parse_specs(nr_part, 10),
        parse_bytes(nr_part, "nr_tpc_pool"),
    )


def synth_ca_srs_entry(g6: GroupArena, srs_meta_va: int, bps: bytes, cnt: int) -> int:
    """
    Hardware-safe 8-byte p_NR_RFD_CA_SRS_INFO synthesizer (identical to n41_core.inc):
      - ONLY n77/n78/n79 receive SRS TX switching (0x02 = 2T4R, 0x01 = 1T4R when coexisting with n41 or >=2 UHB UL).
      - n41 (single-TX woSRS PAMiD) and FDD bands (n1/n3/n8/n28) ALWAYS receive 0x07 (notSupported).
    """
    assert 1 <= cnt <= 4
    ul_mask = 0
    n_uhb_ul = 0
    has_n41 = False
    for k in range(cnt):
        b = struct.unpack_from("<H", bps, k * 4)[0]
        ul = bps[k * 4 + 2]
        if b == 41:
            has_n41 = True
        if ul != 0x11:
            ul_mask |= 1 << k
            if b in (77, 78, 79):
                n_uhb_ul += 1
    if n_uhb_ul == 0:
        return 0
    uhb_mode = 0x01 if (has_n41 or n_uhb_ul >= 2) else 0x02
    modes = [0x07, 0x07, 0x07]
    mpos = 0
    for k in range(cnt):
        if ul_mask & (1 << k):
            b = struct.unpack_from("<H", bps, k * 4)[0]
            assert mpos < 3
            modes[mpos] = uhb_mode if b in (77, 78, 79) else 0x07
            mpos += 1
    ent = struct.pack("<IBBBB", srs_meta_va, ul_mask, modes[0], modes[1], modes[2])
    return g6.alloc(ent, align=4, dedup=True)


def verify_srs_safety(g6: GroupArena, ca_ptrs: list[int], ca_srs: list[int], srs_meta_va: int) -> tuple[int, int]:
    """Audit all 237 CA SRS entries: verify non_uhb_err == 0!"""
    total_srs = 0
    non_uhb_err = 0
    for idx, (nd_va, srs_va) in enumerate(zip(ca_ptrs, ca_srs)):
        if srs_va == 0:
            continue
        total_srs += 1
        ent = g6.read(srs_va, 8)
        meta, ul_mask, m0, m1, m2 = struct.unpack("<IBBBB", ent)
        assert meta == srs_meta_va, f"CA[{idx}] bad SRS meta {meta:#x}"
        modes = [m0, m1, m2]
        dt_va = g6.read_u32(nd_va + 12)
        cnt, bp_va = struct.unpack("<II", g6.read(dt_va, 8))
        bps = g6.read(bp_va, cnt * 4)
        mpos = 0
        for k in range(cnt):
            b = struct.unpack_from("<H", bps, k * 4)[0]
            ul = bps[k * 4 + 2]
            if ul != 0x11:
                assert ul_mask & (1 << k), f"CA[{idx}] ul_mask mismatch"
                if b not in (77, 78, 79) and modes[mpos] != 0x07:
                    non_uhb_err += 1
                mpos += 1
    return total_srs, non_uhb_err


def sort_fe_ant(fe_rows: list[bytes], ant_rows: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    s_fe, s_ant = [], []
    for bkt in range(29):
        for fe, ant in zip(fe_rows, ant_rows):
            band = struct.unpack_from("<H", fe, 0)[0]
            if (band % 29) == bkt:
                s_fe.append(fe)
                s_ant.append(ant)
    assert len(s_fe) == len(fe_rows)
    return s_fe, s_ant


def build_fe_hash(fe_rows: list[bytes]) -> bytes:
    n = len(fe_rows)
    out = bytearray()
    for bkt in range(29):
        idx = n - 1
        for i, fe in enumerate(fe_rows):
            band = struct.unpack_from("<H", fe, 0)[0]
            if (band % 29) >= bkt:
                idx = i
                break
        out.extend(struct.pack("<I", idx))
    return bytes(out)


def patch_g5(g5: GroupArena, rom: bytearray, include_fullband: bool) -> dict:
    info = {}
    # 1. Unlock LTE B41 full-band EARFCN cap (40040..41240 -> 0..0 = full 2496-2690 MHz)
    b41_orig = g5.read(VA_G5_LTE_B41_CAP, 12)
    assert b41_orig == bytes.fromhex("29030300689c000018a10000"), f"Unexpected LTE B41 cap: {b41_orig.hex()}"
    g5.write(VA_G5_LTE_B41_CAP, bytes.fromhex("290303000000000000000000"))
    info["lte_b41_fullband"] = True

    if not include_fullband:
        info["lte_sb_cnt"] = 4
        return info

    # 2. Patch G5 per-band 13B LTE table (0x6b251fb0): add B3 (slot 4) & B28 (slot 5)
    g5_bands = [g5.read(VA_G5_LTE_BAND_TBL + k * 13, 1)[0] for k in range(6)]
    assert g5_bands == [1, 8, 41, 42, 0, 0], f"Unexpected G5 band tbl: {g5_bands}"
    g5.write(VA_G5_LTE_BAND_TBL + 4 * 13, bytes([3]) + b"\x00" * 12)
    g5.write(VA_G5_LTE_BAND_TBL + 5 * 13, bytes([28]) + b"\x00" * 12)

    # 3. Expand LTE_SB 4 -> 6: [B1, B3, B8, B28, B41, B42, NULL]
    assert struct.unpack_from("<I", rom, ROM_LTE_SB_PTR)[0] == VA_G5_LTE_SB
    old_ptrs = list(struct.unpack("<5I", g5.read(VA_G5_LTE_SB, 20)))
    assert old_ptrs[4] == 0
    old_bands = [g5.read(p, 1)[0] for p in old_ptrs[:4]]
    assert old_bands == [1, 8, 41, 42], f"Unexpected stock LTE_SB bands: {old_bands}"

    b3_va = g5.alloc(bytes([3, 3, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0]), align=4)
    b28_va = g5.alloc(bytes([28, 3, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0]), align=4)
    new_lte_sb_ptrs = [old_ptrs[0], b3_va, old_ptrs[1], b28_va, old_ptrs[2], old_ptrs[3], 0]
    new_lte_sb_va = g5.alloc(struct.pack("<7I", *new_lte_sb_ptrs), align=4)
    struct.pack_into("<I", rom, ROM_LTE_SB_PTR, new_lte_sb_va)
    info["lte_sb_va"] = hex(new_lte_sb_va)
    info["lte_sb_cnt"] = 6
    return info


def collapse_ncca_dl(dl: tuple[int, ...]) -> tuple[int, ...]:
    """Collapse repeated intra-band CC entries to <=2 NCCA regions per band (matches stock Set 8 G7 mapping)."""
    out: list[int] = []
    for b in dl:
        if out.count(b) < 2:
            out.append(b)
    return tuple(out)


def extract_g7_valid_routes(g7: GroupArena) -> dict:
    """Extract all valid NR single-band and CA2/CA3/CA4 (DL, UL) route groups present in G7 FE_ROOT."""
    nr_fe_cnt = g7.read_u32(VA_G7_FE_ROOT + 48)
    nr_fe_base = g7.read_u32(VA_G7_FE_ROOT + 52)
    nr_sb = {g7.read_u16(nr_fe_base + i * 12) for i in range(nr_fe_cnt)}

    ca_groups: dict[int, set[tuple[tuple[int, ...], tuple[int, ...]]]] = {}
    for n_rgn, fe_cnt_o, fe_ptr_o in ((2, 56, 60), (3, 64, 68), (4, 72, 76)):
        cnt = g7.read_u32(VA_G7_FE_ROOT + fe_cnt_o)
        base = g7.read_u32(VA_G7_FE_ROOT + fe_ptr_o)
        ul_slots = 2 if n_rgn == 2 else 3
        gs: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
        for i in range(cnt):
            ptrs = struct.unpack("<10I", g7.read(base + i * 40, 40))
            dl = tuple(struct.unpack("<HH", g7.read(ptrs[0] + k * 4, 4))[1] for k in range(n_rgn))
            ul_all = [struct.unpack("<HH", g7.read(ptrs[2] + k * 4, 4)) for k in range(ul_slots)]
            ul = tuple(bnd for _rat, bnd in ul_all if bnd != 0xFFFD)
            gs.add((dl, ul))
        ca_groups[n_rgn] = gs
    return {"nr_sb": nr_sb, "ca": ca_groups}


def combo_has_g7_route(bp: list[tuple[int, int, int]], g7_routes: dict) -> bool:
    cnt = len(bp)
    dl = tuple(x[0] for x in bp)
    if cnt == 1:
        return dl[0] in g7_routes["nr_sb"]
    ul = tuple(x[0] for x in bp if x[1] != 0x11)
    if (dl, ul) in g7_routes["ca"].get(cnt, set()):
        return True
    cdl = collapse_ncca_dl(dl)
    return (cdl, ul) in g7_routes["ca"].get(len(cdl), set())


def patch_g6(g6: GroupArena, rom: bytearray, include_fullband: bool, g7_routes: dict) -> dict:
    info = {}

    # 1. PART_BAND (n41 2535-2655 -> 2496-2690 MHz) — 100% IN-PLACE!
    assert struct.unpack_from("<I", rom, ROM_PART_BAND_PTR)[0] == VA_G6_PART_BAND
    desc_va = g6.read_u32(VA_G6_PART_BAND)
    w0, w1, w2, ptrs_va, captrs_va = struct.unpack("<5I", g6.read(desc_va, 20))
    assert (w0, w1, w2) == (2, 8, 0), f"Unexpected PART_BAND desc: {(w0, w1, w2)}"
    row_ptrs = struct.unpack("<3I", g6.read(ptrs_va, 12))
    assert row_ptrs[2] == 0
    for i in range(2):
        row = bytearray(g6.read(row_ptrs[i], 20))
        assert struct.unpack_from("<H", row, 0)[0] == 41
        struct.pack_into("<4I", row, 4, N41_MIN_ARFCN, N41_MAX_ARFCN, N41_MIN_KHZ, N41_MAX_KHZ)
        g6.write(row_ptrs[i], bytes(row))

    ca_pb_ptrs = struct.unpack("<9I", g6.read(captrs_va, 36))
    assert ca_pb_ptrs[8] == 0
    pb_ca_patched = 0
    for i in range(8):
        ca_n, bands_va, _cc_va = struct.unpack("<3I", g6.read(ca_pb_ptrs[i], 12))
        assert ca_n == 2
        bands = bytearray(g6.read(bands_va, 48))
        for j in range(2):
            off = j * 24
            band = struct.unpack_from("<H", bands, off + 2)[0]
            if band == 41:
                struct.pack_into("<4I", bands, off + 4, N41_MIN_ARFCN, N41_MAX_ARFCN, N41_MIN_KHZ, N41_MAX_KHZ)
                pb_ca_patched += 1
            else:
                assert band == 79, f"Unexpected PART_BAND CA band {band}"
        g6.write(bands_va, bytes(bands))
    info["part_band_n41_rows"] = 2
    info["part_band_ca_entries"] = pb_ca_patched

    # 2. NR_SB (6 -> 8: + n1, n8) + n1/n8 <= 20 MHz reported BW restriction
    assert struct.unpack_from("<I", rom, ROM_NR_SB_PTR)[0] == VA_G6_NR_SB
    if include_fullband:
        old_nr_sb = list(struct.unpack("<7I", g6.read(VA_G6_NR_SB, 28)))
        assert old_nr_sb[6] == 0
        old_nr_bands = [g6.read(p, 1)[0] for p in old_nr_sb[:6]]
        assert old_nr_bands == [3, 28, 41, 77, 78, 79], f"Unexpected stock NR_SB: {old_nr_bands}"

        n1_va = g6.alloc(bytes([1, 0, 0, 1]), align=4)
        n8_va = g6.alloc(bytes([8, 0, 0, 0]), align=4)
        new_nr_sb_va = g6.alloc(struct.pack("<9I", *(old_nr_sb[:6] + [n1_va, n8_va, 0])), align=4)
        struct.pack_into("<I", rom, ROM_NR_SB_PTR, new_nr_sb_va)
        info["nr_sb_va"] = hex(new_nr_sb_va)
        info["nr_sb_cnt"] = 8

        # Restrict n1 & n8 to <= 20 MHz in nl1_cap_bw_v1590_rep (0x6b27c4c0) & nl1_cap_bw_rep (0x6b27c540)
        bw_patched = []
        for idx in range(16):
            va = VA_G6_BW_V1590 + idx * 8
            b = g6.read_u16(va)
            if b in (1, 8):
                g6.write(va + 2, b"\x00" * 6)
                bw_patched.append(("v1590", b))
        for idx in range(44):
            va = VA_G6_BW_REP + idx * 8
            b = g6.read_u16(va)
            if b == 0:
                break
            if b in (1, 8):
                h1, h2, h3 = struct.unpack("<3H", g6.read(va + 2, 6))
                g6.write(va + 2, struct.pack("<3H", h1 & 0xF000, h2 & 0xF000, h3 & 0xF000))
                bw_patched.append(("rep", b))
        assert len(bw_patched) == 4, f"Expected 4 BW cap patches, got {bw_patched}"
        info["bw_cap_patched"] = bw_patched

        # Patch G6 per-band 14B NR table (0x6b27cfec): add n1 (slot 6) & n8 (slot 7)
        g6_bands = [g6.read_u16(VA_G6_NR_BAND_TBL + k * 14) for k in range(8)]
        assert g6_bands == [3, 28, 41, 77, 78, 79, 0xFFFD, 0xFFFD], f"Unexpected G6 NR band tbl: {g6_bands}"
        g6.write(VA_G6_NR_BAND_TBL + 6 * 14, struct.pack("<H", 1) + b"\x00" * 12)
        g6.write(VA_G6_NR_BAND_TBL + 7 * 14, struct.pack("<H", 8) + b"\x00" * 12)
    else:
        info["nr_sb_cnt"] = 6

    # 3. CA-80 -> CA-237 + n78/n79 SRS 2T4R/1T4R
    assert struct.unpack_from("<I", rom, ROM_CA_PTRS_PTR)[0] == VA_G6_CA_PTRS
    assert struct.unpack_from("<I", rom, ROM_CA_REMAP_PTR)[0] == VA_G6_CA_REMAP
    assert struct.unpack_from("<I", rom, ROM_CA_GROUPS_PTR)[0] == VA_G6_CA_GROUPS
    assert struct.unpack_from("<H", rom, ROM_CA_GRP_CNT)[0] == 11
    assert struct.unpack_from("<I", rom, ROM_CA_SRS_PTR)[0] == VA_G6_CA_SRS
    assert struct.unpack_from("<I", rom, ROM_CA_FPOWER_PTR)[0] == VA_G6_CA_FPOWER
    assert struct.unpack_from("<I", rom, ROM_CA_HPUE_HDR_PTR)[0] == VA_G6_CA_HPUE_HDR
    assert struct.unpack_from("<I", rom, ROM_CA_HPUE_ARR_PTR)[0] == VA_G6_CA_HPUE_HDR + 4

    specs, bp_pool, cc_pool, remap, groups = parse_ca_tables(RF_FULLBAND_DIR / "ca_mml1_tables.inc")

    orig_ptrs = list(struct.unpack("<81I", g6.read(VA_G6_CA_PTRS, 81 * 4)))
    assert orig_ptrs[80] == 0
    ca_ptrs = orig_ptrs[:80]

    hpue_flag = g6.read_u32(VA_G6_CA_HPUE_HDR)
    assert hpue_flag == 1
    ca_hpue = list(struct.unpack("<80I", g6.read(VA_G6_CA_HPUE_HDR + 4, 80 * 4)))
    ca_srs = list(struct.unpack("<80I", g6.read(VA_G6_CA_SRS, 80 * 4)))
    ca_fpower = bytearray(g6.read(VA_G6_CA_FPOWER, 80))

    # Validate SRS_META signature from stock ca[3] (n77 2T4R)
    srs3_ent = g6.read(ca_srs[3], 8)
    srs_meta_va = struct.unpack_from("<I", srs3_ent, 0)[0]
    assert srs_meta_va == VA_G6_SRS_META and srs3_ent[4] == 0x01 and srs3_ent[5] == 0x02
    assert g6.read(srs_meta_va, 6) == bytes([0x80, 0x80, 0x00, 0x80, 0x80, 0x00])

    # Enable 2T4R SRS on stock orig[0..79] n78 entries where srs == 0
    srs_orig_n78 = 0
    for i in range(80):
        if ca_srs[i] != 0:
            continue
        dt_va = g6.read_u32(ca_ptrs[i] + 12)
        ocnt, obp_va = struct.unpack("<II", g6.read(dt_va, 8))
        obp = g6.read(obp_va, ocnt * 4)
        if any(struct.unpack_from("<H", obp, k * 4)[0] == 78 for k in range(ocnt)):
            srs_va = synth_ca_srs_entry(g6, srs_meta_va, obp, ocnt)
            if srs_va:
                ca_srs[i] = srs_va
                srs_orig_n78 += 1

    # Allocate bp_pool & cc_pool in G6 tail
    bp_base_va = g6.alloc(bp_pool, align=4)
    cc_base_va = g6.alloc(cc_pool, align=4)

    # Every G6 CA_PTRS entry MUST have a matching G7 FE_ROOT / MML1 route (otherwise nr_rfd_configdatabase ->
    # MML1 route query leaves TX route pointer NULL and nr_rfcc_utas -> nr_rfd_ant crashes at 0x9147FF5E).
    old_to_new: dict[int, int] = {i: i for i in range(80)}
    skipped_unrouted: list[tuple[int, tuple[int, ...], tuple[int, ...]]] = []

    # Verify all 80 stock entries have G7 routes
    for i in range(80):
        dt_va = g6.read_u32(ca_ptrs[i] + 12)
        ocnt, obp_va = struct.unpack("<II", g6.read(dt_va, 8))
        obp = [struct.unpack("<HBB", g6.read(obp_va + k * 4, 4)) for k in range(ocnt)]
        assert combo_has_g7_route(obp, g7_routes), f"Stock CA[{i}] missing G7 route: {obp}"

    srs_new_cnt = 0
    for sp_i, sp in enumerate(specs):
        orig_idx = 80 + sp_i
        bp_raw = bp_pool[sp["bp_off"] : sp["bp_off"] + sp["cnt"] * 4]
        bp_list = [struct.unpack_from("<HBB", bp_raw, k * 4) for k in range(sp["cnt"])]
        if not combo_has_g7_route(bp_list, g7_routes):
            dl = tuple(x[0] for x in bp_list)
            ul = tuple(x[0] for x in bp_list if x[1] != 0x11)
            skipped_unrouted.append((orig_idx, dl, ul))
            continue

        nd = bytearray(g6.read(ca_ptrs[sp["nd_donor"]], 16))
        if sp["cc_off"] == 0xFFFF:
            d_dt = g6.read(struct.unpack_from("<I", nd, 12)[0], 16)
            w8, ccp = struct.unpack_from("<II", d_dt, 8)
        else:
            w8 = sp["w8"]
            ccp = cc_base_va + sp["cc_off"]
        dt = struct.pack("<IIII", sp["cnt"], bp_base_va + sp["bp_off"], w8, ccp)
        dt_va = g6.alloc(dt, align=4)
        struct.pack_into("<HH", nd, 0, 0, sp["h2"])
        struct.pack_into("<I", nd, 12, dt_va)
        nd_va = g6.alloc(bytes(nd), align=4)

        new_idx = len(ca_ptrs)
        old_to_new[orig_idx] = new_idx
        ca_ptrs.append(nd_va)
        ca_hpue.append(ca_hpue[sp["hp_donor"]])
        srs_va = synth_ca_srs_entry(g6, srs_meta_va, bp_raw, sp["cnt"])
        ca_srs.append(srs_va)
        if srs_va:
            srs_new_cnt += 1
        ca_fpower.append(ca_fpower[sp["hp_donor"]])

    ca_total = len(ca_ptrs)
    assert len(ca_hpue) == ca_total
    assert len(ca_srs) == ca_total
    assert len(ca_fpower) == ca_total

    # Rebuild ca_remap & ca_groups preserving exact group tags and relative order for all kept combos
    new_remap: list[int] = []
    new_groups: list[int] = []
    for g_idx in range(14):
        g_dl = groups[g_idx * 3 + 0]
        g_ul = groups[g_idx * 3 + 1]
        g_start = groups[g_idx * 3 + 2]
        g_end = groups[(g_idx + 1) * 3 + 2] if g_idx + 1 < 14 else 237
        g_items = [old_to_new[x] for x in remap[g_start:g_end] if x in old_to_new]
        if not g_items:
            continue
        new_groups.extend([g_dl, g_ul, len(new_remap)])
        new_remap.extend(g_items)

    ca_grp_cnt = len(new_groups) // 3
    assert len(new_remap) == ca_total, f"remap len mismatch: {len(new_remap)} != {ca_total}"
    assert set(new_remap) == set(range(ca_total)), "remap is not a permutation of 0..ca_total-1"

    total_srs, non_uhb_err = verify_srs_safety(g6, ca_ptrs, ca_srs, srs_meta_va)
    assert non_uhb_err == 0, f"CRITICAL SAFETY ABORT: non_uhb_err={non_uhb_err}"

    # Allocate expanded arrays in G6 tail (CA_PTRS NULL-terminated!)
    new_ca_ptrs_va = g6.alloc(struct.pack(f"<{ca_total + 1}I", *(ca_ptrs + [0])), align=4)
    remap_bytes = struct.pack(f"<{ca_total}H", *new_remap)
    if len(remap_bytes) % 4:
        remap_bytes += b"\x00" * (4 - (len(remap_bytes) % 4))
    new_ca_remap_va = g6.alloc(remap_bytes, align=4)
    new_ca_groups_va = g6.alloc(struct.pack(f"<{len(new_groups)}I", *new_groups), align=4)
    new_ca_srs_va = g6.alloc(struct.pack(f"<{ca_total}I", *ca_srs), align=4)
    fpwr_bytes = bytes(ca_fpower)
    if len(fpwr_bytes) % 4:
        fpwr_bytes += b"\x00" * (4 - (len(fpwr_bytes) % 4))
    new_ca_fpower_va = g6.alloc(fpwr_bytes, align=4)
    new_ca_hpue_hdr_va = g6.alloc(struct.pack("<I", 1) + struct.pack(f"<{ca_total}I", *ca_hpue), align=4)

    # Update md1rom Set 8 pointers & group count
    struct.pack_into("<I", rom, ROM_CA_PTRS_PTR, new_ca_ptrs_va)
    struct.pack_into("<I", rom, ROM_CA_REMAP_PTR, new_ca_remap_va)
    struct.pack_into("<I", rom, ROM_CA_GROUPS_PTR, new_ca_groups_va)
    struct.pack_into("<H", rom, ROM_CA_GRP_CNT, ca_grp_cnt)
    struct.pack_into("<I", rom, ROM_CA_SRS_PTR, new_ca_srs_va)
    struct.pack_into("<I", rom, ROM_CA_FPOWER_PTR, new_ca_fpower_va)
    struct.pack_into("<I", rom, ROM_CA_HPUE_HDR_PTR, new_ca_hpue_hdr_va)
    struct.pack_into("<I", rom, ROM_CA_HPUE_ARR_PTR, new_ca_hpue_hdr_va + 4)

    info.update(
        {
            "ca_total": ca_total,
            "ca_groups": ca_grp_cnt,
            "ca_skipped_unrouted": len(skipped_unrouted),
            "srs_orig_n78": srs_orig_n78,
            "srs_new": srs_new_cnt,
            "srs_total": total_srs,
            "srs_non_uhb_err": non_uhb_err,
            "ca_ptrs_va": hex(new_ca_ptrs_va),
            "ca_srs_va": hex(new_ca_srs_va),
            "ca_hpue_va": hex(new_ca_hpue_hdr_va),
            "ca_fpower_va": hex(new_ca_fpower_va),
        }
    )
    return info


def patch_g7(g7: GroupArena, rom: bytearray, include_fullband: bool) -> dict:
    info = {}

    # 1. CDF_PA (n41 PA band edges 2535-2655 -> 2496-2690 + 100 MHz entry) — IN-PLACE!
    paptrs_va, pa_cnt, _ = struct.unpack("<3I", g7.read(VA_G7_CDF_PA, 12))
    assert pa_cnt == 18
    pa6_va = g7.read_u32(paptrs_va + 24)
    pa6 = bytearray(g7.read(pa6_va, 48))
    w0, w1, w2, p12, w4, p20 = struct.unpack_from("<6I", pa6, 0)
    assert w0 == 0 and w1 == 0x202 and w2 == 20000 and w4 == 60000 and p12 == p20
    padb = g7.read(p12, 16)
    assert struct.unpack("<4I", padb) == (2535000, 5, 2655000, 5)
    g7.write(p12, struct.pack("<4I", N41_MIN_KHZ, 5, N41_MAX_KHZ, 5))
    struct.pack_into("<I", pa6, 4, 0x203)
    struct.pack_into("<I", pa6, 24, 100000)
    struct.pack_into("<I", pa6, 28, p12)
    g7.write(pa6_va, bytes(pa6))
    # Also expand PA[15] (native NR n41 PA descriptor: w1=0x203 20/60/100MHz, PA_MIPI7[2] 420/420B identical to EU Set 2 n41!)
    pa15_va = g7.read_u32(paptrs_va + 15 * 4)
    pa15 = struct.unpack("<8I", g7.read(pa15_va, 32))
    assert pa15[0] == 0 and pa15[1] == 0x203 and (pa15[2], pa15[4], pa15[6]) == (20000, 60000, 100000), (
        f"Unexpected PA[15]: {pa15}"
    )
    pa15_p12 = pa15[3]
    assert pa15[5] == pa15_p12 and pa15[7] == pa15_p12
    assert struct.unpack("<4I", g7.read(pa15_p12, 16)) == (2535000, 2, 2655000, 2)
    g7.write(pa15_p12, struct.pack("<4I", N41_MIN_KHZ, 2, N41_MAX_KHZ, 2))

    # Verify CDF_ETM[9] (native NR n41 ETM: 0x300 20/60/100MHz -> (0,0,1), 44/44B identical to EU Set 2 ETM[9]!)
    etmptrs_va, etm_cnt, _ = struct.unpack("<3I", g7.read(VA_G7_CDF_ETM, 12))
    assert etm_cnt == 10
    etm9 = struct.unpack("<11I", g7.read(g7.read_u32(etmptrs_va + 9 * 4), 44))
    assert etm9 == (0x300, 20000, 0, 60000, 0, 100000, 1, 0, 0, 0, 0), f"Unexpected ETM[9]: {etm9}"
    info["cdf_pa_patched"] = True
    info["n41_native_pa15_etm9"] = True

    # 2. CDF_COMMON (expand B41/n41 RX/TX freq 2535-2655 -> 2496-2690; KEEP native txunit[15]=(15,15,9,0)!)
    #    IMPORTANT: Remapping txunit[15] -> (15,6,3,0) broke 100 MHz n41 UL because ETM[3] lacks a 100000 kHz entry
    #    (only 20/60 MHz) and PA[6] uses LTE B41 bias (PA_MIPI7[5]), whereas stock txunit[15]=(15,15,9,0) uses
    #    PA[15] (PA_MIPI7[2], 420/420B identical to EU Set 2 NR n41) + ETM[9] (44/44B identical to EU Set 2 ETM[9])!
    _cw0, _cp1, db_va, cnts_va = struct.unpack("<4I", g7.read(VA_G7_CDF_COMMON, 16))
    cnts = struct.unpack("<8H", g7.read(cnts_va, 16))
    assert cnts[:5] == (18, 18, 4, 19, 20), f"Unexpected CDF_COMMON counts: {cnts}"
    db = struct.unpack("<8I", g7.read(db_va, 32))
    tx_hdrs_va, tx_units_va, _, rx_hdrs_va, rx_units_va = db[:5]

    # Patch LTE B41 RX headers 6, 7 and NR n41 RX headers 15, 16 (2535-2655 -> 2496-2690 MHz)
    for idx in (6, 7, 15, 16):
        hc, hp = struct.unpack("<II", g7.read(rx_hdrs_va + idx * 8, 8))
        assert hc == 1
        f0, f1 = struct.unpack("<II", g7.read(hp, 8))
        assert (f0, f1) == (2535000, 2655000), f"RX_HDR[{idx}] unexpected {(f0, f1)}"
        g7.write(hp, struct.pack("<II", N41_MIN_KHZ, N41_MAX_KHZ))
    for i in range(2):
        u_va = g7.read_u32(rx_units_va + (16 + i) * 4)
        assert g7.read_u16(u_va) == 15 + i

    # Verify txunit[6]=(6,6,3,0) (LTE B41) & KEEP native txunit[15]=(15,15,9,0) (NR n41 PA[15] + ETM[9])
    donor_u_va = g7.read_u32(tx_units_va + 24)
    target_u_va = g7.read_u32(tx_units_va + 60)
    assert struct.unpack("<4H", g7.read(donor_u_va, 8)) == (6, 6, 3, 0)
    assert struct.unpack("<4H", g7.read(target_u_va, 8)) == (15, 15, 9, 0)

    for idx in (6, 15):
        hc, hp = struct.unpack("<II", g7.read(tx_hdrs_va + idx * 8, 8))
        assert hc == 1
        f0, f1 = struct.unpack("<II", g7.read(hp, 8))
        assert (f0, f1) == (2535000, 2655000)
        g7.write(hp, struct.pack("<II", N41_MIN_KHZ, N41_MAX_KHZ))
    info["cdf_common_patched"] = True

    if not include_fullband:
        return info

    # 3. FE_ROOT (0x6b33448c) + ANT_ROOT (0x6b325780) expansion (LTE 7->10, NR 19->22)
    assert g7.read_u32(VA_G7_SKU) == VA_G7_FE_ROOT
    assert g7.read_u32(VA_G7_FE_ROOT + 40) == 7 and g7.read_u32(VA_G7_FE_ROOT + 48) == 19
    assert g7.read_u32(VA_G7_ANT_ROOT + 32) == 7 and g7.read_u32(VA_G7_ANT_ROOT + 40) == 19

    lte_fe_orig = [g7.read(g7.read_u32(VA_G7_FE_ROOT + 44) + i * 12, 12) for i in range(7)]
    lte_ant_orig = [g7.read(g7.read_u32(VA_G7_ANT_ROOT + 36) + i * 2, 2) for i in range(7)]
    nr_fe_orig = [g7.read(g7.read_u32(VA_G7_FE_ROOT + 52) + i * 12, 12) for i in range(19)]
    nr_ant_orig = [g7.read(g7.read_u32(VA_G7_ANT_ROOT + 44) + i * 2, 2) for i in range(19)]

    # Expand LTE FE + ANT: 7 -> 10 (+2 B3 from NR n3 tx_fe==5 -> tx_fe=3, +1 B28 from NR n28)
    lte_fe = list(lte_fe_orig)
    lte_ant = list(lte_ant_orig)
    b3_added, b28_added = 0, 0
    for fe, ant in zip(nr_fe_orig, nr_ant_orig):
        b, _rx, tx = struct.unpack_from("<3H", fe, 0)
        if b == 3 and tx == 5:
            row = bytearray(fe)
            struct.pack_into("<H", row, 4, 3)
            lte_fe.append(bytes(row))
            lte_ant.append(ant)
            b3_added += 1
        elif b == 28:
            lte_fe.append(fe)
            lte_ant.append(ant)
            b28_added += 1
    assert b3_added == 2 and b28_added == 1 and len(lte_fe) == 10
    lte_fe, lte_ant = sort_fe_ant(lte_fe, lte_ant)

    # Expand NR FE + ANT: 19 -> 22 (+2 n1 from LTE B1, +1 n8 from LTE B8)
    nr_fe = list(nr_fe_orig)
    nr_ant = list(nr_ant_orig)
    n1_added, n8_added = 0, 0
    for fe, ant in zip(lte_fe_orig, lte_ant_orig):
        b = struct.unpack_from("<H", fe, 0)[0]
        if b == 1:
            nr_fe.append(fe)
            nr_ant.append(ant)
            n1_added += 1
        elif b == 8:
            nr_fe.append(fe)
            nr_ant.append(ant)
            n8_added += 1
    assert n1_added == 2 and n8_added == 1 and len(nr_fe) == 22
    nr_fe, nr_ant = sort_fe_ant(nr_fe, nr_ant)

    lte_fe_va = g7.alloc(b"".join(lte_fe), align=4)
    lte_ant_va = g7.alloc(b"".join(lte_ant), align=4)
    lte_hash_va = g7.alloc(build_fe_hash(lte_fe), align=4)
    nr_fe_va = g7.alloc(b"".join(nr_fe), align=4)
    nr_ant_va = g7.alloc(b"".join(nr_ant), align=4)
    nr_hash_va = g7.alloc(build_fe_hash(nr_fe), align=4)

    g7.write_u32(VA_G7_FE_ROOT + 40, 10)
    g7.write_u32(VA_G7_FE_ROOT + 44, lte_fe_va)
    g7.write_u32(VA_G7_FE_ROOT + 148, lte_hash_va)
    g7.write_u32(VA_G7_FE_ROOT + 48, 22)
    g7.write_u32(VA_G7_FE_ROOT + 52, nr_fe_va)
    g7.write_u32(VA_G7_FE_ROOT + 156, nr_hash_va)

    g7.write_u32(VA_G7_ANT_ROOT + 32, 10)
    g7.write_u32(VA_G7_ANT_ROOT + 36, lte_ant_va)
    g7.write_u32(VA_G7_ANT_ROOT + 40, 22)
    g7.write_u32(VA_G7_ANT_ROOT + 44, nr_ant_va)

    # 3b. Expand FE_ROOT +56/+64/+72 (CA2/CA3/CA4) & ANT_ROOT +48/+56/+64 + hashes +164/+172/+180
    #     so MML1 natively constructs ALL MT6190-valid CA-237 usage_head[6/7/8] & ncca2/ncca4 at boot!
    ca_info = expand_g7_ca_and_capa(g7, rom, lte_sb_cnt=10, nr_sb_cnt=22, include_fullband=include_fullband)

    # 4. CAL_ROOT (0x6b32dfc8) expansion (LTE rx 7->10, tx 4->6; NR rx 11->14, tx 12->14)
    assert g7.read_u16(VA_G7_CAL_ROOT + 0) == 7 and g7.read_u16(VA_G7_CAL_ROOT + 4) == 4
    assert g7.read_u16(VA_G7_CAL_ROOT + 20) == 11 and g7.read_u16(VA_G7_CAL_ROOT + 24) == 12

    lte_rx_p = list(struct.unpack("<7I", g7.read(g7.read_u32(VA_G7_CAL_ROOT + 8), 28)))
    lte_tx_p = list(struct.unpack("<4I", g7.read(g7.read_u32(VA_G7_CAL_ROOT + 16), 16)))
    nr_rx_p = list(struct.unpack("<11I", g7.read(g7.read_u32(VA_G7_CAL_ROOT + 28), 44)))
    nr_tx_p = list(struct.unpack("<12I", g7.read(g7.read_u32(VA_G7_CAL_ROOT + 36), 48)))

    d_b1_rx0 = struct.unpack("<4H", g7.read(lte_rx_p[0], 8))
    d_b1_rx1 = struct.unpack("<4H", g7.read(lte_rx_p[1], 8))
    d_b8_rx0 = struct.unpack("<4H", g7.read(lte_rx_p[2], 8))
    d_b1_tx = struct.unpack("<4H", g7.read(lte_tx_p[0], 8))
    d_b8_tx = struct.unpack("<4H", g7.read(lte_tx_p[1], 8))
    assert (d_b1_rx0[0], d_b1_rx1[0], d_b8_rx0[0], d_b1_tx[0], d_b8_tx[0]) == (1, 1, 8, 1, 8)

    def add_cal(b: int, idx: int, fe_key: int) -> int:
        return g7.alloc(struct.pack("<4H", b, 0, idx, fe_key), align=4)

    # Reorder NR TX cal slots [7..11] to align 1-to-1 with Air6 factory NL04_002[0..8]:
    #   Factory NL04_002[7]=n77 (fe_key=28) & NL04_002[8]=n3 (fe_key=6) previously collided with
    #   stock V86.P56 slots [7]=n41 & [8]=n78 (feeding 3.5 GHz n77 cal into n41 TX and 1.7 GHz n3
    #   cal into n78 TX!). Putting n77/n3 at [7,8] preserves 100% of factory TX cal while giving
    #   n41[9], n78[10,11], n1[12], n8[13] clean MTK default calibration on empty NL04 slots!
    assert struct.unpack("<4H", g7.read(nr_tx_p[7], 8)) == (41, 0, 7, 30)
    assert struct.unpack("<4H", g7.read(nr_tx_p[8], 8)) == (78, 0, 8, 32)
    assert struct.unpack("<4H", g7.read(nr_tx_p[9], 8)) == (78, 0, 9, 34)
    assert struct.unpack("<4H", g7.read(nr_tx_p[10], 8)) == (77, 0, 10, 28)
    assert struct.unpack("<4H", g7.read(nr_tx_p[11], 8)) == (3, 0, 11, 6)

    lte_rx_p.extend([add_cal(3, 7, 8), add_cal(3, 8, 11), add_cal(28, 9, 2)])
    lte_tx_p.extend([add_cal(3, 4, 10), add_cal(28, 5, 2)])
    nr_rx_p.extend([add_cal(1, 11, d_b1_rx0[3]), add_cal(1, 12, d_b1_rx1[3]), add_cal(8, 13, d_b8_rx0[3])])
    nr_tx_p = nr_tx_p[:7] + [
        add_cal(77, 7, 28),
        add_cal(3, 8, 6),
        add_cal(41, 9, 30),
        add_cal(78, 10, 32),
        add_cal(78, 11, 34),
        add_cal(1, 12, d_b1_tx[3]),
        add_cal(8, 13, d_b8_tx[3]),
    ]

    g7.write_u16(VA_G7_CAL_ROOT + 0, 10)
    g7.write_u16(VA_G7_CAL_ROOT + 4, 6)
    g7.write_u32(VA_G7_CAL_ROOT + 8, g7.alloc(struct.pack("<10I", *lte_rx_p), align=4))
    g7.write_u32(VA_G7_CAL_ROOT + 16, g7.alloc(struct.pack("<6I", *lte_tx_p), align=4))
    g7.write_u16(VA_G7_CAL_ROOT + 20, 14)
    g7.write_u16(VA_G7_CAL_ROOT + 24, 14)
    g7.write_u32(VA_G7_CAL_ROOT + 28, g7.alloc(struct.pack("<14I", *nr_rx_p), align=4))
    g7.write_u32(VA_G7_CAL_ROOT + 36, g7.alloc(struct.pack("<14I", *nr_tx_p), align=4))

    info.update(
        {
            "lte_fe_cnt": 10,
            "nr_fe_cnt": 22,
            "cal_lte": (10, 6),
            "cal_nr": (14, 14),
            **ca_info,
        }
    )
    return info


# Verified Set 8 NR band FE/ANT route rules (bijection verified 620/620 against stock V86.P56 G7)
NR_CA_RX_FE = {
    1: [2, 512],
    3: [4, 515],
    8: [0],
    28: [1],
    41: [16, 518],
    77: [10, 516],
    78: [18, 519],
    79: [12, 517],
}
NR_CA_TX_1UL = {
    1: [2],
    3: [5, 512],
    8: [0],
    28: [1],
    41: [15],
    77: [8, 513],
    78: [16, 515],
    79: [9, 514],
}
NR_CA_TX_2UL = {
    1: [2],
    3: [3],
    8: [0],
    28: [1],
    41: [15],
    77: [8, 513],
    78: [16, 515],
    79: [9, 514],
}
NR_ANT_TX_ID = {1: 0, 3: 1, 8: 2, 28: 3, 41: 4, 77: 6, 79: 7, 78: 8}


def nr_ant_rx_id(band: int, rx: int, tx: int | None) -> int:
    if band == 1:
        return 2 if rx == 2 else 1
    if band == 3:
        if rx == 4:
            return 4 if tx == 512 else 6
        return 5 if tx in (3, 5) else 3
    if band == 8:
        return 0
    if band == 28:
        return 0
    if band == 41:
        return 8 if rx == 16 else 7
    if band == 77:
        if rx == 10:
            return 10 if tx == 513 else (20 if tx == 14 else 12)
        return 11 if tx == 8 else (19 if tx == 14 else 9)
    if band == 78:
        if rx == 18:
            return 10 if tx == 515 else 12
        return 11 if tx == 16 else 9
    if band == 79:
        if rx == 12:
            return 14 if tx == 514 else (18 if tx == 11 else 16)
        return 15 if tx == 9 else (17 if tx == 11 else 13)
    raise ValueError(f"Unsupported NR band {band} rx={rx} tx={tx}")


def build_mt6190_valid_combos(rom: bytearray) -> dict[tuple[int, int], set[tuple[tuple[int, ...], tuple[int, ...]]]]:
    """Parse MT6190 hardcoded RFIC combo tables from md1rom (0x210033c..0x21003fc, 0x21bb24c, 0x21bb018).
    Any G7 CA2/CA3/CA4 (DL, UL) group absent from these tables causes mml1_cdf_error_check.c:165 assert at boot."""
    ROM_DL_TBLS = 0x21003FC - 0x200
    ROM_UL_TBLS = 0x21003F0 - 0x200
    ROM_CAND_TBLS = 0x210033C - 0x200
    ROM_CAND_CNTS = 0x2100384 - 0x200
    ROM_RX_PORTS = 0x21BB24C - 0x200
    ROM_TX_PORTS = 0x21BB018 - 0x200

    valid: dict[tuple[int, int], set[tuple[tuple[int, ...], tuple[int, ...]]]] = {}
    for n_dl in (2, 3, 4):
        dl_tbl = struct.unpack_from("<I", rom, ROM_DL_TBLS + (n_dl - 1) * 4)[0] - 0x90000000
        for n_ul in (1, 2):
            ul_tbl = struct.unpack_from("<I", rom, ROM_UL_TBLS + (n_ul - 1) * 4)[0] - 0x90000000
            idx = (n_dl - 1) * 3 + (n_ul - 1)
            cand_tbl = struct.unpack_from("<I", rom, ROM_CAND_TBLS + idx * 4)[0] - 0x90000000
            cand_cnt = struct.unpack_from("<H", rom, ROM_CAND_CNTS + idx * 2)[0]
            s: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
            for c in range(cand_cnt):
                dl_i, ul_i, _tx_i = struct.unpack_from("<3H", rom, cand_tbl + c * 6)
                dls = struct.unpack_from(f"<{n_dl}H", rom, dl_tbl + dl_i * (n_dl * 2))
                dl_b = tuple(struct.unpack_from("<H", rom, ROM_RX_PORTS + x * 8)[0] for x in dls)
                uls = struct.unpack_from(f"<{n_ul}H", rom, ul_tbl + ul_i * (n_ul * 2))
                ul_b = tuple(struct.unpack_from("<H", rom, ROM_TX_PORTS + x * 6)[0] for x in uls)
                s.add((dl_b, ul_b))
            valid[(n_dl, n_ul)] = s
    return valid


def expand_g7_ca_and_capa(
    g7: GroupArena, rom: bytearray, lte_sb_cnt: int, nr_sb_cnt: int, include_fullband: bool
) -> dict:
    """Expand FE_ROOT CA2/CA3/CA4 + ANT_ROOT CA2/CA3/CA4 + DPD_CAPA_DB + ET_CAPA_DB natively in G7."""
    mt6190_valid = build_mt6190_valid_combos(rom)
    skipped_mt6190: list[tuple[int, tuple[int, ...], tuple[int, ...]]] = []
    # Verify stock DPD/ET capability table headers before replacing pointer arrays
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT - 4) == VA_G7_DPD_CAPA_ROOT
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT + 0x14) == 0x6B333964
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT + 0x18) == 0x6B33390C
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT + 0x1C) == 0x6B3336E8
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT + 0x20) == 0x6B333304
    assert g7.read_u32(VA_G7_DPD_CAPA_ROOT + 0x24) == 0x6B332ED0

    assert g7.read_u32(VA_G7_ET_CAPA_ROOT - 4) == VA_G7_ET_CAPA_ROOT
    assert g7.read_u32(VA_G7_ET_CAPA_ROOT + 0x14) == 0x6B334460
    assert g7.read_u32(VA_G7_ET_CAPA_ROOT + 0x18) == 0x6B334408
    assert g7.read_u32(VA_G7_ET_CAPA_ROOT + 0x1C) == 0x6B3341E4
    assert g7.read_u32(VA_G7_ET_CAPA_ROOT + 0x20) == 0x6B333E00
    assert g7.read_u32(VA_G7_ET_CAPA_ROOT + 0x24) == 0x6B3339CC

    # Shared constant VAs from stock Set 8 G7 (verified across all 620 stock CA records)
    CA_CONSTS = {
        2: dict(p4=0x6B33ABD4, p5=0x6B33ABD4, p6_1=0x6B33AF28, p6_2=0x6B33AF20, p7=0x6B33ABC0, p8=0x6B33ABC0),
        3: dict(p4=0x6B33ABCC, p5=0x6B33ABCC, p6_1=0x6B33AF10, p6_2=0x6B33AF08, p7=0x6B33ABBC, p8=0x6B33ABBC),
        4: dict(p4=0x6B33ABC4, p5=0x6B33ABCC, p6_1=0x6B33AF00, p6_2=0x6B33AEF8, p7=0x6B33ABB8, p8=0x6B33ABBC),
    }
    blob_cache: dict[bytes, int] = {}

    def intern(b: bytes) -> int:
        va = blob_cache.get(b)
        if va is None:
            va = g7.alloc(b, align=4)
            blob_cache[b] = va
        return va

    def build_ca_record(
        n_rgn: int,
        dl_rat_bands: tuple[tuple[int, int], ...],
        rx_ids: tuple[int, ...],
        ul_rat_bands: tuple[tuple[int, int], ...],
        tx_ids: tuple[int, ...],
        p6_override: int | None = None,
    ) -> tuple[bytes, bytes]:
        ul_slots = 2 if n_rgn == 2 else 3
        ul_real = [(r, b) for r, b in ul_rat_bands if b != 0xFFFD]
        c = CA_CONSTS[n_rgn]
        p0 = intern(b"".join(struct.pack("<HH", r, b) for r, b in dl_rat_bands))
        p1 = intern(struct.pack(f"<{n_rgn}H", *rx_ids))
        ul_pad = list(ul_rat_bands) + [(0, 0xFFFD)] * (ul_slots - len(ul_rat_bands))
        tx_pad = list(tx_ids) + [0xFFFE] * (ul_slots - len(tx_ids))
        p2 = intern(b"".join(struct.pack("<HH", r, b) for r, b in ul_pad[:ul_slots]))
        p3 = intern(struct.pack(f"<{ul_slots}H", *tx_pad[:ul_slots]))
        p6 = p6_override if p6_override is not None else (c["p6_2"] if len(ul_real) >= 2 else c["p6_1"])
        fe_rec = struct.pack("<10I", p0, p1, p2, p3, c["p4"], c["p5"], p6, c["p7"], c["p8"], 0)

        # Compute exact ANT bytes [ant_rx_0 .. ant_rx_{n-1}, ant_tx]
        ul_map: dict[int, int] = {}
        for (ur, ub), ut in zip(ul_pad[:ul_slots], tx_pad[:ul_slots]):
            if ub != 0xFFFD:
                for k in range(n_rgn):
                    if dl_rat_bands[k] == (ur, ub) and k not in ul_map:
                        ul_map[k] = ut
                        break
        ant_bytes = bytearray()
        for k, (dr, db) in enumerate(dl_rat_bands):
            assert dr == 32, f"Synthetic builder only expects NR bands, got {(dr, db)}"
            ant_bytes.append(nr_ant_rx_id(db, rx_ids[k], ul_map.get(k)))
        assert ul_pad[0][0] == 32
        ant_bytes.append(NR_ANT_TX_ID[ul_pad[0][1]])
        return fe_rec, bytes(ant_bytes)

    def synth_group(n_rgn: int, dl_bands: tuple[int, ...], ul_bands: tuple[int, ...]) -> list[tuple[bytes, bytes]]:
        """Generate all valid hardware RX/TX route combinations for a non-NCCA or n41-NCCA NR group."""
        from itertools import product

        dl_rb = tuple((32, b) for b in dl_bands)
        ul_rb = tuple((32, b) for b in ul_bands)
        rx_lists = [NR_CA_RX_FE[b] for b in dl_bands]
        if len(ul_bands) == 1:
            tx_combos = [(t,) for t in NR_CA_TX_1UL[ul_bands[0]]]
        else:
            # For 2UL: match hardware TX rules (n41+n79 uses n79 TX0=9 like stock; other UHB uses all 2UL TXs)
            t_lists = []
            for b in ul_bands:
                if b == 79 and 41 in ul_bands:
                    t_lists.append([9])
                else:
                    t_lists.append(NR_CA_TX_2UL[b])
            tx_combos = list(product(*t_lists))
        out = []
        for rx_t in product(*rx_lists):
            for tx_t in tx_combos:
                out.append(build_ca_record(n_rgn, dl_rb, rx_t, ul_rb, tx_t))
        return out

    # Stock FE/ANT table coordinates for CA2 (2-rgn), CA3 (3-rgn), CA4 (4-rgn)
    CA_SPECS = [
        (2, 128, 56, 60, 164, 48, 52),
        (3, 236, 64, 68, 172, 56, 60),
        (4, 256, 72, 76, 180, 64, 68),
    ]
    ca_counts: dict[int, int] = {}
    ca_group_counts: dict[int, int] = {}

    for n_rgn, orig_cnt, fe_cnt_o, fe_ptr_o, hash_o, ant_cnt_o, ant_ptr_o in CA_SPECS:
        assert g7.read_u32(VA_G7_FE_ROOT + fe_cnt_o) == orig_cnt
        assert g7.read_u32(VA_G7_ANT_ROOT + ant_cnt_o) == orig_cnt
        fe_base = g7.read_u32(VA_G7_FE_ROOT + fe_ptr_o)
        ant_base = g7.read_u32(VA_G7_ANT_ROOT + ant_ptr_o)
        abytes = n_rgn + 1
        ul_slots = 2 if n_rgn == 2 else 3

        # Parse all stock records grouped by (dl_rb, ul_rb_real)
        groups: dict[tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]], list[tuple[bytes, bytes]]] = {}
        stock_parsed = []
        for i in range(orig_cnt):
            fe_raw = g7.read(fe_base + i * 40, 40)
            ant_raw = g7.read(ant_base + i * abytes, abytes)
            ptrs = struct.unpack("<10I", fe_raw)
            dl_rb = tuple(struct.unpack("<HH", g7.read(ptrs[0] + k * 4, 4)) for k in range(n_rgn))
            rx_ids = struct.unpack(f"<{n_rgn}H", g7.read(ptrs[1], n_rgn * 2))
            ul_rb_all = tuple(struct.unpack("<HH", g7.read(ptrs[2] + k * 4, 4)) for k in range(ul_slots))
            tx_ids_all = struct.unpack(f"<{ul_slots}H", g7.read(ptrs[3], ul_slots * 2))
            ul_real = tuple((r, b) for r, b in ul_rb_all if b != 0xFFFD)
            tx_real = tuple(t for (_, b), t in zip(ul_rb_all, tx_ids_all) if b != 0xFFFD)
            gkey = (dl_rb, ul_real)
            groups.setdefault(gkey, []).append((fe_raw, ant_raw))
            stock_parsed.append((dl_rb, rx_ids, ul_real, tx_real, ptrs[6], ant_raw))

            # Self-verify nr_ant_rx_id on EVERY stock NR record!
            if all(r == 32 for r, _ in dl_rb):
                ul_map: dict[int, int] = {}
                for (ur, ub), ut in zip(ul_real, tx_real):
                    for k in range(n_rgn):
                        if dl_rb[k] == (ur, ub) and k not in ul_map:
                            ul_map[k] = ut
                            break
                calc_ant = bytes(
                    [nr_ant_rx_id(db, rx_ids[k], ul_map.get(k)) for k, (_, db) in enumerate(dl_rb)]
                    + [NR_ANT_TX_ID[ul_real[0][1]]]
                )
                assert calc_ant == ant_raw, f"ANT rule mismatch on stock CA{n_rgn}[{i}]: {list(calc_ant)} != {list(ant_raw)}"

        # 1. Clone stock n77 -> n78 sibling groups (mode 0) + (3,77,77)->(41,78,78) (mode 1)
        #    + (3,77[,77])->(1,78[,78]) (mode 2) + (28,77[,77])->(8,78[,78]) (mode 3)
        def remap_rx(b: int, rx: int, donor: int, dst: int) -> int:
            if b == 77:
                return 18 if rx == 10 else 519
            if donor == 3 and b == 3:
                if dst == 41:
                    return 16 if rx == 4 else 518
                if dst == 1:
                    return 2 if rx == 4 else 512
            if donor == 28 and b == 28 and dst == 8:
                return 0
            return rx

        def remap_tx(b: int, tx: int, donor: int, dst: int) -> int:
            if b == 77:
                return 16 if tx == 8 else 515
            if donor == 3 and b == 3:
                return 15 if dst == 41 else 2
            if donor == 28 and b == 28 and dst == 8:
                return 0
            return tx

        remap_modes = [(0, 0)]  # mode 0: n77 -> n78
        if n_rgn == 3:
            remap_modes.append((3, 41))  # mode 1: (3,77,77) -> (41,78,78)
        if include_fullband and n_rgn in (2, 3):
            remap_modes.extend([(3, 1), (28, 8)])  # modes 2, 3

        for donor_b, dst_b in remap_modes:
            cloned_groups: dict[tuple, list[tuple[bytes, bytes]]] = {}
            for dl_rb, rx_ids, ul_real, tx_real, _p6, _ant in stock_parsed:
                if not all(r == 32 for r, _ in dl_rb):
                    continue
                dl_bs = [b for _, b in dl_rb]
                ul_bs = [b for _, b in ul_real]
                if 77 not in dl_bs:
                    continue
                if 77 in ul_bs and 79 in ul_bs:
                    continue  # n78 has no dedicated 2UL-with-n79 TX route
                if donor_b:
                    if donor_b not in dl_bs or any(b not in (77, donor_b) for b in dl_bs):
                        continue
                    # Skip n3 secondary TX=512 when remapping to single-TX n41/n1
                    if donor_b == 3 and ul_bs[0] == 3 and tx_real[0] == 512:
                        continue
                ndl = tuple((32, 78 if b == 77 else (dst_b if donor_b and b == donor_b else b)) for _, b in dl_rb)
                nul = tuple((32, 78 if b == 77 else (dst_b if donor_b and b == donor_b else b)) for _, b in ul_real)
                nrx = tuple(remap_rx(b, rx, donor_b, dst_b) for (_, b), rx in zip(dl_rb, rx_ids))
                ntx = tuple(remap_tx(b, tx, donor_b, dst_b) for (_, b), tx in zip(ul_real, tx_real))
                gkey = (ndl, nul)
                if gkey in groups:
                    continue
                ndl_bs = tuple(b for _, b in ndl)
                nul_bs = tuple(b for _, b in nul)
                if (ndl_bs, nul_bs) not in mt6190_valid[(n_rgn, len(nul_bs))]:
                    if (n_rgn, ndl_bs, nul_bs) not in skipped_mt6190:
                        skipped_mt6190.append((n_rgn, ndl_bs, nul_bs))
                    continue
                cloned_groups.setdefault(gkey, []).append(build_ca_record(n_rgn, ndl, nrx, nul, ntx))
            groups.update(cloned_groups)

        # 2. Synthesize domestic non-NCCA & n41-NCCA groups (deduplicated against existing/cloned groups)
        #    Note: MT6190 columbus_p_e1 NR RX_IIP2 table @ 0x920FDADC has c1=0 for n3 (VA 0x920FDB00) and
        #    all-zero for n8/n28. Inter-band FDD+FDD CA groups ((1,3), (3,28), (3,28,78), (3,28,79)) trigger
        #    boot-time inter-band RX_IIP2 calibration (columbus_p_e1.c:12998) on n3/n28. Matching stock
        #    V86.P56's <=1 FDD band per CA group invariant preserves ALL domestic FDD+TDD & TDD+TDD 2CC-4CC CA!
        syn_specs: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
        if n_rgn == 2:
            syn_specs.extend(
                [
                    ((28, 41), (28,)),
                    ((28, 41), (41,)),
                    ((41, 78), (41,)),
                    ((41, 78), (78,)),
                    ((41, 78), (41, 78)),
                ]
            )
            if include_fullband:
                syn_specs.extend(
                    [
                        ((1, 78), (1,)),
                        ((1, 78), (78,)),
                        ((1, 78), (1, 78)),
                        ((8, 78), (8,)),
                        ((8, 78), (78,)),
                        ((8, 78), (8, 78)),
                        ((8, 41), (8,)),
                        ((8, 41), (41,)),
                    ]
                )
        elif n_rgn == 3:
            syn_specs.extend(
                [
                    ((28, 41, 79), (28,)),
                    ((28, 41, 79), (41,)),
                    ((28, 41, 79), (79,)),
                    ((28, 41, 79), (28, 79)),
                    ((28, 41, 79), (41, 79)),
                    ((28, 41, 78), (28,)),
                    ((28, 41, 78), (41,)),
                    ((28, 41, 78), (78,)),
                    ((28, 41, 78), (28, 78)),
                    ((28, 41, 78), (41, 78)),
                    # n41 NCCA 3-region groups
                    ((28, 41, 41), (28,)),
                    ((28, 41, 41), (41,)),
                    ((41, 41, 79), (41,)),
                    ((41, 41, 79), (79,)),
                    ((41, 41, 79), (41, 79)),
                ]
            )

        for dl_bs, ul_bs in syn_specs:
            gkey = (tuple((32, b) for b in dl_bs), tuple((32, b) for b in ul_bs))
            if gkey not in groups:
                assert (dl_bs, ul_bs) in mt6190_valid[(n_rgn, len(ul_bs))], (
                    f"Synth CA{n_rgn} DL={dl_bs} UL={ul_bs} missing in MT6190 ROM!"
                )
                groups[gkey] = synth_group(n_rgn, dl_bs, ul_bs)

        # Final guards:
        # 1) EVERY group in CA2/CA3/CA4 must exist in MT6190 ROM (prevents mml1_cdf_error_check.c:165).
        # 2) AT MOST ONE FDD band per CA group (prevents columbus_p_e1.c:12998 inter-band FDD+FDD RX_IIP2).
        FDD_BANDS = {1, 3, 8, 28}
        for dl_rb, ul_rb in groups:
            dl_bs = tuple(b for _, b in dl_rb)
            ul_bs = tuple(b for _, b in ul_rb)
            assert (dl_bs, ul_bs) in mt6190_valid[(n_rgn, len(ul_bs))], (
                f"Final CA{n_rgn} DL={dl_bs} UL={ul_bs} missing in MT6190 ROM!"
            )
            assert sum(1 for b in dl_bs if b in FDD_BANDS) <= 1, (
                f"Final CA{n_rgn} DL={dl_bs} has >=2 FDD bands (triggers columbus_p_e1.c:12998 RX_IIP2)!"
            )

        # Sort groups stably by hash bucket (sum(DL bands) % 29) keeping every (DL, UL) group contiguous
        sorted_items = sorted(groups.items(), key=lambda kv: sum(b for _, b in kv[0][0]) % 29)
        all_fe = []
        all_ant = []
        keys = []
        for (dl_rb, _ul_rb), recs in sorted_items:
            hk = sum(b for _, b in dl_rb) % 29
            for fe_rec, ant_rec in recs:
                all_fe.append(fe_rec)
                all_ant.append(ant_rec)
                keys.append(hk)

        new_cnt = len(all_fe)
        new_fe_va = g7.alloc(b"".join(all_fe), align=4)
        new_ant_va = g7.alloc(b"".join(all_ant), align=4)
        new_hash = struct.pack("<29I", *[next((i for i, k in enumerate(keys) if k >= b), new_cnt - 1) for b in range(29)])
        new_hash_va = g7.alloc(new_hash, align=4)

        g7.write_u32(VA_G7_FE_ROOT + fe_cnt_o, new_cnt)
        g7.write_u32(VA_G7_FE_ROOT + fe_ptr_o, new_fe_va)
        g7.write_u32(VA_G7_FE_ROOT + hash_o, new_hash_va)
        g7.write_u32(VA_G7_ANT_ROOT + ant_cnt_o, new_cnt)
        g7.write_u32(VA_G7_ANT_ROOT + ant_ptr_o, new_ant_va)

        ca_counts[n_rgn] = new_cnt
        ca_group_counts[n_rgn] = len(sorted_items)

    # Expand BOTH DPD_CAPA_DB (TBL_A) and ET_CAPA_DB (TBL_B) pointer arrays for ALL 5 tables
    # (LTE_SB, NR_SB, CA2, CA3, CA4) with valid all-zero capability blocks + trailing NULL sentinel!
    total_routes = lte_sb_cnt + nr_sb_cnt + ca_counts[2] + ca_counts[3] + ca_counts[4]
    assert total_routes < 3500, f"Total FE routes {total_routes} too close to MML1 3901 pool limit!"

    z4_va = g7.alloc(b"\x00" * 4, align=4)
    z8_va = g7.alloc(b"\x00" * 8, align=4)
    z12_va = g7.alloc(b"\x00" * 12, align=4)

    capa_layout = [
        (0x14, lte_sb_cnt, z4_va),
        (0x18, nr_sb_cnt, z4_va),
        (0x1C, ca_counts[2], z8_va),
        (0x20, ca_counts[3], z12_va),
        (0x24, ca_counts[4], z12_va),
    ]
    for root_va in (VA_G7_DPD_CAPA_ROOT, VA_G7_ET_CAPA_ROOT):
        for off, cnt, item_va in capa_layout:
            arr_va = g7.alloc(struct.pack(f"<{cnt + 1}I", *([item_va] * cnt + [0])), align=4)
            g7.write_u32(root_va + off, arr_va)

    return {
        "ca2_routes": (ca_counts[2], ca_group_counts[2]),
        "ca3_routes": (ca_counts[3], ca_group_counts[3]),
        "ca4_routes": (ca_counts[4], ca_group_counts[4]),
        "total_fe_routes": total_routes,
        "mt6190_skipped": len(skipped_mt6190),
        "dpd_et_capa_expanded": True,
    }


def patch_rom_tpc(rom: bytearray) -> dict:
    lte_specs, lte_pool, nr_specs, nr_pool = parse_tpc_tables(RF_FULLBAND_DIR / "tpc_policy_tables.inc")

    # Patch LTE TPC 0..10 Set 8 slots 4 (B3) & 5 (B28)
    lte_patched = 0
    for idx, st, poff in lte_specs:
        if idx not in ROM_LTE_TPC_SET8:
            # Verify specs 11..14 are indeed all zero
            assert not any(lte_pool[poff : poff + 2 * st]), f"Non-zero LTE TPC[{idx}] missing offset!"
            continue
        base = ROM_LTE_TPC_SET8[idx]
        if idx <= 8:
            # Verify Set 8 band headers before patching
            bands = [struct.unpack_from("<H", rom, base + k * st)[0] for k in range(6)]
            assert bands == [1, 8, 41, 42, 0xFFFD, 0xFFFD], f"LTE_TPC[{idx}] unexpected bands {bands}"
        else:
            # max_trans_power[9..10]: verify stock Set 8 slots 4,5 are 0x0060
            assert struct.unpack_from("<H", rom, base + 4 * st)[0] == 0x0060
        patch_bytes = lte_pool[poff : poff + 2 * st]
        rom[base + 4 * st : base + 6 * st] = patch_bytes
        lte_patched += 1

    # Patch NR TPC 0..9 Set 8 slots 6 (n1) & 7 (n8)
    nr_patched = 0
    for idx, st, poff in nr_specs:
        base = ROM_NR_TPC_SET8[idx]
        bands = [struct.unpack_from("<H", rom, base + k * st)[0] for k in range(8)]
        assert bands == [3, 28, 41, 77, 78, 79, 0xFFFD, 0xFFFD], f"NR_TPC[{idx}] unexpected bands {bands}"
        patch_bytes = nr_pool[poff : poff + 2 * st]
        rom[base + 6 * st : base + 8 * st] = patch_bytes
        nr_patched += 1

    # Patch EL1D LTE RF band lists (u16 @0x1f6fa60 & u8 @0x1ea6fc8) -> append B3 (slot 4), B28 (slot 5)
    lte_u16 = [struct.unpack_from("<H", rom, ROM_LTE_BAND_LIST_U16 + k * 2)[0] for k in range(6)]
    assert lte_u16 == [1, 8, 41, 42, 0xFFFD, 0xFFFD], f"Unexpected EL1D LTE u16 band list: {lte_u16}"
    struct.pack_into("<HH", rom, ROM_LTE_BAND_LIST_U16 + 4 * 2, 3, 28)

    lte_u8 = list(rom[ROM_LTE_BAND_LIST_U8 : ROM_LTE_BAND_LIST_U8 + 6])
    assert lte_u8 == [1, 8, 41, 42, 0, 0], f"Unexpected EL1D LTE u8 band list: {lte_u8}"
    rom[ROM_LTE_BAND_LIST_U8 + 4] = 3
    rom[ROM_LTE_BAND_LIST_U8 + 5] = 28

    # Patch 4 EL1D LTE MPR/A-MPR tables (copy exact Set 2 B3 slot 1 & B28 slot 6 -> Set 8 slots 4, 5)
    lte_mpr_patched = 0
    for off8, st, slots_per_set in ROM_LTE_MPR_SET8:
        b8 = [struct.unpack_from("<H", rom, off8 + k * st)[0] for k in range(6)]
        assert b8 == [1, 8, 41, 42, 0, 0], f"LTE_MPR@{off8:#x} unexpected Set8 bands: {b8}"
        off2 = off8 - 6 * slots_per_set * st
        b3_row = bytes(rom[off2 + 1 * st : off2 + 2 * st])
        b28_row = bytes(rom[off2 + 6 * st : off2 + 7 * st])
        assert struct.unpack_from("<H", b3_row, 0)[0] == 3 and struct.unpack_from("<H", b28_row, 0)[0] == 28
        rom[off8 + 4 * st : off8 + 5 * st] = b3_row
        rom[off8 + 5 * st : off8 + 6 * st] = b28_row
        lte_mpr_patched += 1

    # Patch NL1D NR RF band list (u16 @0x249bee8) -> append n1 (slot 6), n8 (slot 7)
    nr_u16 = [struct.unpack_from("<H", rom, ROM_NR_BAND_LIST_U16 + k * 2)[0] for k in range(8)]
    assert nr_u16 == [3, 28, 41, 77, 78, 79, 0xFFFD, 0xFFFD], f"Unexpected NL1D NR u16 band list: {nr_u16}"
    struct.pack_into("<HH", rom, ROM_NR_BAND_LIST_U16 + 6 * 2, 1, 8)

    return {
        "lte_tpc_patched": lte_patched,
        "nr_tpc_patched": nr_patched,
        "lte_mpr_patched": lte_mpr_patched,
        "rf_band_lists_patched": True,
    }


def build_native_v86(stock_img: Path, out_img: Path, profile: str, key_path: Path | None = None) -> None:
    include_fullband = profile == "full"
    raw = vm.load_maybe_gz(stock_img)
    segs, _ = vm.parse_mkimg_chain(raw)
    by_name = {s["name"]: s for s in segs}
    rom = bytearray(by_name["md1rom"]["body"])
    drdi = bytearray(by_name["md1drdi"]["body"])

    # Strict V86.P56 identity check
    verno = rom[ROM_VERNO_OFF : ROM_VERNO_OFF + 30].decode("ascii", "replace")
    assert verno == "MOLY.NR16.R2.MD800.MP.V86.P56\x00" or verno.startswith("MOLY.NR16.R2.MD800.MP.V86.P56"), (
        f"Unsupported modem verno: {verno!r}"
    )
    assert rom.find(b"2026/07/07 19:29") >= 0, "Build date mismatch for V86.P56"

    # Verify CHECK_HEADER v6 md_img_size formula on stock before editing
    orig_chk_sz = struct.unpack_from("<I", rom, ROM_CHK_HDR_OFF + 0x0B0)[0]
    assert orig_chk_sz == (len(rom) + len(drdi) - CHK_MD_IMG_SIZE_DIFF), (
        f"CHECK_HEADER +0xb0 mismatch: {orig_chk_sz:#x} != {len(rom)+len(drdi)-CHK_MD_IMG_SIZE_DIFF:#x}"
    )

    # Read T1/T2 Set 8 groups & compute max allocated RAM windows across all 64 sets
    arenas: dict[int, GroupArena] = {}
    for g in (5, 6, 7):
        max_sz = 0
        for st in range(64):
            _s, _d, sz = struct.unpack_from("<III", rom, ROM_T1_OFF + (g * 64 + st) * 12)
            d2, sz2 = struct.unpack_from("<II", rom, ROM_T2_OFF + (g * 64 + st) * 8)
            assert (_d, sz) == (d2, sz2)
            if sz > max_sz:
                max_sz = sz
        src8, dst8, sz8 = struct.unpack_from("<III", rom, ROM_T1_OFF + (g * 64 + 8) * 12)
        off8 = src8 - 0x50000000
        orig_g_bytes = bytes(drdi[off8 : off8 + sz8])
        orig_xor = struct.unpack_from("<I", rom, ROM_T3_OFF + (g * 64 + 8) * 4)[0]
        assert drdi_xor32(orig_g_bytes) == orig_xor, (
            f"Stock G{g}/Set8 T3 XOR mismatch: {drdi_xor32(orig_g_bytes):#x} != {orig_xor:#x}"
        )
        arenas[g] = GroupArena(g, dst8, orig_g_bytes, max_sz)

    print(f"=== Building Native V86.P56 Modem (profile={profile}) ===")
    g5_info = patch_g5(arenas[5], rom, include_fullband)
    g7_info = patch_g7(arenas[7], rom, include_fullband)
    g7_routes = extract_g7_valid_routes(arenas[7])
    g6_info = patch_g6(arenas[6], rom, include_fullband, g7_routes)
    tpc_info = patch_rom_tpc(rom) if include_fullband else {"lte_tpc_patched": 0, "nr_tpc_patched": 0}

    print(f"  G5: {g5_info}")
    print(f"  G6: {g6_info}")
    print(f"  G7: {g7_info}")
    print(f"  TPC: {tpc_info}")

    # Append modified Set 8 G5, G6, G7 cleanly to the end of md1drdi (32B aligned), leaving all other sets untouched!
    orig_drdi_len = len(drdi)
    for g in (5, 6, 7):
        pad = align_up(len(drdi), 32) - len(drdi)
        if pad:
            drdi.extend(b"\x00" * pad)
        new_off = len(drdi)
        new_bytes = arenas[g].finalize(align=32)
        drdi.extend(new_bytes)
        new_src = 0x50000000 + new_off
        new_sz = len(new_bytes)
        dst_va = arenas[g].base_va
        new_xor = drdi_xor32(new_bytes)

        struct.pack_into("<III", rom, ROM_T1_OFF + (g * 64 + 8) * 12, new_src, dst_va, new_sz)
        struct.pack_into("<II", rom, ROM_T2_OFF + (g * 64 + 8) * 8, dst_va, new_sz)
        struct.pack_into("<I", rom, ROM_T3_OFF + (g * 64 + 8) * 4, new_xor)
        print(
            f"  Relocated G{g}/Set8 -> drdi+{new_off:#x} (VA {dst_va:#x}, "
            f"size {arenas[g].orig_size:#x} -> {new_sz:#x}, +{new_sz - arenas[g].orig_size}B, "
            f"xor32={new_xor:#010x}, window_free={arenas[g].max_window - new_sz:#x})"
        )

    # Update CHECK_HEADER v6 +0x0b0 (md_img_size)
    new_chk_sz = len(rom) + len(drdi) - CHK_MD_IMG_SIZE_DIFF
    struct.pack_into("<I", rom, ROM_CHK_HDR_OFF + 0x0B0, new_chk_sz)
    print(
        f"  md1drdi: {orig_drdi_len:#x} -> {len(drdi):#x} (+{len(drdi)-orig_drdi_len}B) | "
        f"CHECK_HEADER +0xb0: {orig_chk_sz:#x} -> {new_chk_sz:#x}"
    )

    # Write temporary unsigned md1rom/md1drdi blobs & sign with official MTK RSA-2048 chain via sign_modem
    out_img.parent.mkdir(parents=True, exist_ok=True)
    tmp_rom = out_img.with_suffix(".md1rom.tmp")
    tmp_drdi = out_img.with_suffix(".md1drdi.tmp")
    try:
        tmp_rom.write_bytes(rom)
        tmp_drdi.write_bytes(drdi)
        rep = sm.sign_modem(
            reference_path=stock_img,
            output_path=out_img,
            key_path=key_path or sm.DEFAULT_KEY,
            md1rom_path=tmp_rom,
            md1drdi_path=tmp_drdi,
            pad_to=80 * 1024 * 1024,
        )
    finally:
        tmp_rom.unlink(missing_ok=True)
        tmp_drdi.unlink(missing_ok=True)

    assert rep.get("all_valid"), f"verify_modem FAILED: {rep}"
    print(f"=== SUCCESS: {out_img} ({out_img.stat().st_size}B) ===")
    print(f"  SHA-256 : {rep['image_sha256']}")
    print(f"  Payload : {rep['signed_unpadded_bytes']:#x} ({rep['signed_unpadded_bytes'] / 1048576:.2f} MiB <= 80.00 MiB)")
    print(
        f"  Verify  : all_valid={rep['all_valid']} "
        f"cert1_exact={[s['cert1_reference_exact'] for s in rep['sections'].values()]}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Build natively signed V86.P56 full-band + CA-218/237 SoftBank Air 6 modem image")
    ap.add_argument("--stock", type=Path, default=DEFAULT_STOCK_IMG, help="Unmodified stock V86.P56 md1img (.img or .img.gz)")
    ap.add_argument("--out", "-o", type=Path, default=DEFAULT_OUT_IMG, help="Output natively signed 80 MiB md1img_b.img")
    ap.add_argument("--key", type=Path, default=sm.DEFAULT_KEY, help="IMAGE RSA-2048 private key PEM")
    ap.add_argument("--profile", choices=["full", "ca237_n41"], default="full")
    args = ap.parse_args()
    build_native_v86(args.stock, args.out, args.profile, key_path=args.key)


if __name__ == "__main__":
    main()
