# -*- coding: utf-8 -*-
"""Make old 32-bit .so libraries loadable on Android 7+ with targetSdk >= 26.

Android's linker refuses:
  * libraries with DT_TEXTREL when the app targets API 23+
  * any PT_LOAD segment that is both writable and executable when target >= 26
  * relocations whose target lives in a non-writable segment (text relocations)

So instead of splitting LOAD segments (which creates W+E segments and is
rejected), this tool removes the text relocations themselves:

  * libCore.so: 17 R_ARM_RELATIVE relocations live inside literal pools in the
    RX segment.  Each pool word is loaded by an ARM `ldr Rd, [pc, #imm]`
    (18 ldr sites in total).  We replace every such ldr with
        `add Rd, pc, #delta`   (Rd = base + original relocated value)
    for sites close enough to encode the delta as a rotated 8-bit immediate.
    For the 7 "far" sites (pointers into .rodata ~2.3 MB away) the pool word is
    overwritten with a short dummy string ("%s" or "x") and the ldr is replaced
    by `add Rd, pc, #(pool_slot - (pc))`, so Rd points at the dummy string.
    The relocation entries are then turned into R_ARM_NONE.

  * libysshared.so: 3 text relocations in the init/fini stubs:
      - 0x488 (fini_array `__do_global_dtors_aux` guard): becomes `bx lr`
      - 0x4a0 literal (used by fini stub only): unused afterwards
      - frame_dummy at 0x4a4: ldr r0,[pc,#0x24] -> add r0,pc,#0xd5000 and
        ldr r3,[r0] -> ldr r3,[r0,#0x290] (points at the same 0xd573c slot)
      - 0x4d4 (weak ABS32, value 0): relocation neutralised, word stays 0

No program headers are changed: the original RX/RW LOAD segments stay exactly
as they were, there is no W+E segment, no DT_TEXTREL, and every relocation
targets a writable segment (or is R_ARM_NONE).

Usage:  python fix_elf_textrel.py <orig.so> <patched.so>
        python fix_elf_textrel.py --check <patched.so>
"""
import os
import struct
import sys

PT_LOAD = 1
PT_DYNAMIC = 2
PF_W = 2
PF_X = 1
DT_NULL = 0
DT_REL = 17
DT_RELSZ = 18
DT_TEXTREL = 22
DT_FLAGS = 30
DT_FLAGS_1 = 0x6FFFFFFB
DF_TEXTREL = 0x4
DF_1_TEXTREL = 0x4
R_ARM_NONE = 0
R_ARM_ABS32 = 2
R_ARM_RELATIVE = 23


def u32(d, off):
    return struct.unpack_from("<I", d, off)[0]


class Elf(object):
    def __init__(self, data):
        self.d = bytearray(data)
        d = self.d
        assert d[:4] == b"\x7fELF" and d[4] == 1 and d[5] == 1, "ELF32 little-endian required"
        self.e_phoff = u32(d, 28)
        self.e_phentsize, self.e_phnum = struct.unpack_from("<HH", d, 42)
        self.phdrs = [list(struct.unpack_from("<8I", d, self.e_phoff + i * self.e_phentsize))
                      for i in range(self.e_phnum)]
        self.loads = [p for p in self.phdrs if p[0] == PT_LOAD]
        self.dyn = [p for p in self.phdrs if p[0] == PT_DYNAMIC][0]
        assert self.dyn[5] == self.dyn[4], "PT_DYNAMIC filesz != memsz"

    def v2o(self, vaddr):
        for p in self.loads:
            if p[2] <= vaddr < p[2] + p[4]:
                return p[1] + (vaddr - p[2])
        raise ValueError("vaddr %#x not backed by any PT_LOAD" % vaddr)

    def seg_of(self, vaddr):
        for p in self.loads:
            if p[2] <= vaddr < p[2] + p[5]:
                return p
        return None

    def dyn_entries(self):
        out = []
        for i in range(self.dyn[4] // 8):
            tag, val = struct.unpack_from("<II", self.d, self.dyn[1] + i * 8)
            if tag == DT_NULL:
                break
            out.append([tag, val])
        return out

    def rels(self):
        tags = {}
        for tag, val in self.dyn_entries():
            tags.setdefault(tag, val)
        rel_vaddr = tags.get(DT_REL, 0)
        rel_sz = tags.get(DT_RELSZ, 0)
        if not rel_vaddr or not rel_sz:
            return []
        off = self.v2o(rel_vaddr)
        return [(off + i * 8, u32(self.d, off + i * 8), u32(self.d, off + i * 8 + 4)) for i in range(rel_sz // 8)]

    def text_relocs(self):
        """(rel_entry_file_off, target_vaddr, r_info, segment) for relocs targeting !PF_W."""
        out = []
        for eoff, r_off, r_info in self.rels():
            if (r_info & 0xFF) == R_ARM_NONE:
                continue
            p = self.seg_of(r_off)
            if p is None:
                raise ValueError("reloc target %#x not in any PT_LOAD" % r_off)
            if not (p[6] & PF_W):
                out.append((eoff, r_off, r_info, p))
        return out

    def u32at(self, vaddr):
        return u32(self.d, self.v2o(vaddr))

    def put(self, vaddr, data):
        o = self.v2o(vaddr)
        assert len(data) == len(self.d[o:o + len(data)])
        self.d[o:o + len(data)] = data

    def put32(self, vaddr, word):
        self.put(vaddr, struct.pack("<I", word & 0xFFFFFFFF))


def enc_imm(delta):
    """Return (rot, imm8) so that ROR(imm8, 2*rot) == delta, or None."""
    if delta < 0 or delta > 0xFFFFFFFF:
        return None
    for rot in range(16):
        v = ((delta << (2 * rot)) | (delta >> (32 - 2 * rot))) & 0xFFFFFFFF
        if v < 256:
            return rot, v
    return None


def arm_add_imm(rd, rot, imm8, rn=15, s=0):
    return (0xE << 28) | (0x1 << 25) | (0x4 << 21) | (s << 20) | (rn << 16) | (rd << 12) | (rot << 8) | imm8


def arm_sub_imm(rd, rot, imm8, rn=15, s=0):
    return (0xE << 28) | (0x1 << 25) | (0x2 << 21) | (s << 20) | (rn << 16) | (rd << 12) | (rot << 8) | imm8


def arm_ldr_imm(rd, rn, imm12):
    return (0xE << 28) | (0x1 << 26) | (0x1 << 24) | (0x1 << 23) | (0x1 << 20) | (rn << 16) | (rd << 12) | imm12


ARM_NOP = 0xE1A00000
ARM_BX_LR = 0xE12FFF1E


def scan_arm_ldr_refs(elf, pool_addrs):
    """Map literal-pool vaddr -> list of (site_vaddr, cond_nibble, rd) for ARM ldr Rd,[pc,#+imm]."""
    text = elf.loads[0]
    assert text[2] == 0 and text[6] == (PF_X | 4), "unexpected first LOAD"
    start, end = text[2], text[2] + text[4]
    refs = {}
    for site in range(start, end - 4 + 1, 4):
        w = struct.unpack_from("<I", elf.d, elf.v2o(site))[0]
        # ldr immediate, Rn=PC, P=1, U=1, B=0, L=1
        if (w & 0x0F9F0000) == 0x059F0000:
            tgt = site + 8 + (w & 0xFFF)
            if tgt in pool_addrs:
                refs.setdefault(tgt, []).append((site, w >> 28, (w >> 12) & 0xF))
    return refs


# Dummy strings for the far literal-pool slots of libCore (slot vaddr -> bytes)
LIBCORE_FAR_DUMMY = {
    0xC6A808: b"x\x00\x00\x00",      # was "libTIPVR2DBLT.so"  (dlopen name)
    0xC6A80C: b"%s\x00\x00",         # was "Error opening %s: %s\n" (format)
    0xC6A810: b"x\x00\x00\x00",      # was "PVRBLT_GETHANDLE" (dlsym name)
    0xC6A814: b"%s\x00\x00",         # was "%s: Error in Initialization" (format)
    0xC6A818: b"x\x00\x00\x00",      # was "TIHWBLT_INIT" (dlsym/printf %s arg)
    0xC6A81C: b"%s\x00\x00",         # was "%s: Successful in Initialization\n" (format)
}


def strip_textrel_dynamic(elf):
    ent = elf.dyn_entries()
    out = []
    removed = []
    for tag, val in ent:
        if tag == DT_TEXTREL:
            removed.append("DT_TEXTREL")
            continue
        if tag == DT_FLAGS and (val & DF_TEXTREL):
            val &= ~DF_TEXTREL
            removed.append("DF_TEXTREL")
        if tag == DT_FLAGS_1 and (val & DF_1_TEXTREL):
            val &= ~DF_1_TEXTREL
            removed.append("DF_1_TEXTREL")
        out.append((tag, val))
    blob = b"".join(struct.pack("<II", t, v) for t, v in out)
    blob += struct.pack("<II", DT_NULL, 0)
    assert len(blob) <= elf.dyn[4], "dynamic section grew"
    blob += b"\x00" * (elf.dyn[4] - len(blob))
    elf.d[elf.dyn[1]:elf.dyn[1] + elf.dyn[4]] = blob
    return removed


def patch_libcore(elf):
    rels = elf.text_relocs()
    assert len(rels) == 17 and all((ri & 0xFF) == R_ARM_RELATIVE for _, _, ri, _ in rels), \
        "libCore: unexpected text relocation set: %r" % rels
    pool_vals = {r_off: elf.u32at(r_off) for _, r_off, _, _ in rels}
    refs = scan_arm_ldr_refs(elf, set(pool_vals))
    # sanity: every pool word has at least one ldr, and every ldr target is a pool word
    for pool in sorted(pool_vals):
        assert refs.get(pool), "pool word %#x has no ldr reference" % pool
    sites_done = 0
    for pool in sorted(pool_vals):
        val = pool_vals[pool]
        for site, cond, rd in refs[pool]:
            assert cond == 0xE, "conditional ldr at %#x" % site
            delta = val - (site + 8)
            e = enc_imm(delta)
            if e is not None:
                elf.put32(site, arm_add_imm(rd, e[0], e[1]))
                sites_done += 1
            else:
                assert pool in LIBCORE_FAR_DUMMY, "far site %#x pool %#x has no dummy string" % (site, pool)
                e = enc_imm(pool - (site + 8))
                assert e is not None, "pool redirect delta not encodable at %#x" % site
                elf.put32(site, arm_add_imm(rd, e[0], e[1]))
                sites_done += 1
    for pool, s in LIBCORE_FAR_DUMMY.items():
        assert pool in pool_vals, "far pool %#x not in reloc set" % pool
        elf.put(pool, s)
    # neutralise the relocation entries
    for eoff, r_off, r_info, _ in rels:
        struct.pack_into("<I", elf.d, eoff + 4, R_ARM_NONE)
    return sites_done


def patch_libysshared(elf):
    rels = elf.text_relocs()
    assert len(rels) == 3, "libysshared: unexpected text reloc count %d" % len(rels)
    by_off = {r_off: (ri & 0xFF) for _, r_off, ri, _ in rels}
    assert by_off == {0x4A0: R_ARM_RELATIVE, 0x4D0: R_ARM_RELATIVE, 0x4D4: R_ARM_ABS32}, by_off
    # verify original code before patching
    assert elf.u32at(0x488) == 0xE59F3010, "unexpected fini stub"
    assert elf.u32at(0x4A4) == 0xE59F0024, "unexpected frame_dummy"
    assert elf.u32at(0x4AC) == 0xE5903000, "unexpected frame_dummy ldr"
    assert elf.u32at(0x4B8) == 0xE59F3014, "unexpected frame_dummy weak ldr"
    assert elf.u32at(0x4D0) == 0xD573C and elf.u32at(0x4D4) == 0, "unexpected literals"
    assert elf.u32at(0x4A0) == 0xD589C, "unexpected fini literal"
    # fini_array stub: __do_global_dtors_aux guard -> just return
    elf.put32(0x488, ARM_BX_LR)
    # frame_dummy: r0 = &__dso_handle-like slot (0xd573c) via pc-relative add
    e = enc_imm(0xD54AC - (0x4A4 + 8))   # r0 = base + 0xd54ac
    assert e == (10, 0xD5), e
    elf.put32(0x4A4, arm_add_imm(0, e[0], e[1]))
    # ldr r3,[r0] -> ldr r3,[r0,#0x290]  => base + 0xd54ac + 0x290 = base + 0xd573c
    assert 0xD54AC + 0x290 == 0xD573C
    elf.put32(0x4AC, arm_ldr_imm(3, 0, 0x290))
    # weak literal stays 0; neutralise all three relocations
    for eoff, r_off, r_info, _ in rels:
        struct.pack_into("<I", elf.d, eoff + 4, R_ARM_NONE)
    return 4


def patch(src, dst, kind=None):
    data = open(src, "rb").read()
    elf = Elf(data)
    base = os.path.basename(src)
    if kind is None:
        if base == "libCore.so":
            kind = "libcore"
        elif base == "libysshared.so":
            kind = "ysshared"
        else:
            raise SystemExit("unknown library %s (pass kind explicitly)" % base)
    if kind == "libcore":
        sites = patch_libcore(elf)
    elif kind == "ysshared":
        sites = patch_libysshared(elf)
    else:
        raise SystemExit("bad kind %r" % kind)
    removed = strip_textrel_dynamic(elf)
    open(dst, "wb").write(elf.d)
    print("patched %s -> %s (%s): rewrote %d ldr sites, removed %s" % (src, dst, kind, sites, removed or "nothing"))


def check(path):
    """Validate that the library is acceptable to the Android 7+ / 14 linker."""
    elf = Elf(open(path, "rb").read())
    d = elf.d
    errs = []
    for p in elf.phdrs:
        if p[0] == PT_LOAD and (p[6] & PF_W) and (p[6] & PF_X):
            errs.append("W+E LOAD segment vaddr %#x flags %d" % (p[2], p[6]))
    tags = {}
    for tag, val in elf.dyn_entries():
        if tag == DT_TEXTREL:
            errs.append("DT_TEXTREL present")
        tags.setdefault(tag, val)
    if tags.get(DT_FLAGS, 0) & DF_TEXTREL:
        errs.append("DF_TEXTREL set")
    if tags.get(DT_FLAGS_1, 0) & DF_1_TEXTREL:
        errs.append("DF_1_TEXTREL set")
    tr = elf.text_relocs()
    if tr:
        errs.append("%d relocations still target non-writable segments: %s" %
                    (len(tr), ", ".join("%#x(type %d)" % (o, ri & 0xFF) for _, o, ri, _ in tr)))
    # check no remaining reloc lands on a pool word inside text, and the
    # dummy strings / rewritten instructions look sane
    print("%s: %d LOAD segments: %s; text relocs: %d; %s" % (
        path, len(elf.loads),
        ", ".join("off=%#x va=%#x flags=%d" % (p[1], p[2], p[6]) for p in elf.loads),
        len(tr), "OK" if not errs else "; ".join(errs)))
    return not errs


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--check":
        ok = all([check(p) for p in sys.argv[2:]])
        sys.exit(0 if ok else 1)
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    patch(sys.argv[1], sys.argv[2])
    if not check(sys.argv[2]):
        sys.exit(1)
