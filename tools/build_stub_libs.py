# -*- coding: utf-8 -*-
"""Generate tiny ARM stub shared libraries for the private Android libs that
AIR 15's libCore.so links against (libstagefright / libutils / libui).

Modern Android only lets apps targeting API 24+ load public NDK libraries.
These stubs export the few android:: C++ symbols libCore.so imports; media
playback code paths get error/empty results instead of crashing the loader.
"""
import os
import struct

# symbol -> return value (None = void / no-op).  -1 = error, 0 = false/ok/null
STUB_FUNCS = {
    "libutils.so": {
        "_ZN7android7RefBaseC2Ev": None,
        "_ZN7android7RefBaseD2Ev": None,
        "_ZNK7android7RefBase9incStrongEPKv": None,
        "_ZNK7android7RefBase9decStrongEPKv": None,
        "_ZN7android7RefBase20onIncStrongAttemptedEjPKv": 0,
        "_ZN7android7RefBase13onLastWeakRefEPKv": None,
        "_ZN7android7RefBase10onFirstRefEv": None,
        "_ZN7android7RefBase15onLastStrongRefEPKv": None,
    },
    "libstagefright.so": {
        "_ZN7android8MetaDataC1Ev": None,
        "_ZN7android8MetaData7setDataEjjPKvj": 0,
        "_ZN7android8MetaData8setInt32Eji": 0,
        "_ZN7android8MetaData8setInt64Ejx": 0,
        "_ZN7android8MetaData10setCStringEjPKc": 0,
        "_ZN7android8MetaData9findInt32EjPi": 0,
        "_ZN7android8MetaData9findInt64EjPx": 0,
        "_ZN7android8MetaData11findCStringEjPPKc": 0,
        "_ZN7android11MediaSourceC2Ev": None,
        "_ZN7android11MediaSourceD2Ev": None,
        "_ZN7android11MediaBufferC1Ej": None,
        "_ZNK7android11MediaBuffer12range_offsetEv": 0,
        "_ZNK7android11MediaBuffer12range_lengthEv": 0,
        "_ZNK7android11MediaBuffer4dataEv": 0,
        "_ZNK7android11MediaBuffer4sizeEv": 0,
        "_ZN7android11MediaBuffer7releaseEv": None,
        "_ZN7android11MediaBuffer9set_rangeEjj": None,
        "_ZN7android11MediaBuffer9meta_dataEv": 0,
        "_ZN7android9OMXClientC1Ev": None,
        "_ZN7android9OMXClient7connectEv": -1,
    },
    "libui.so": {
        "_ZN7android13GraphicBufferC1Ejjij": None,
        "_ZN7android13GraphicBuffer6unlockEv": 0,
        "_ZN7android13GraphicBuffer4lockEP10GGLSurfacej": -1,
        "_ZNK7android13GraphicBuffer9initCheckEv": -1,
        "_ZNK7android13GraphicBuffer15getNativeBufferEv": 0,
        "_ZN7android12bitsPerPixelEi": 16,
    },
}
# data symbols: name -> bytes (size padded to 16)
STUB_DATA = {
    "libstagefright.so": {
        "_ZN7android24MEDIA_MIMETYPE_AUDIO_AACE": b"audio/mp4a-latm\x00\x00",
    },
}

# ARM instructions
BX_LR = 0xE12FFF1E
MOV_R0_0 = 0xE3A00000
MVN_R0_0 = 0xE3E00000  # return -1


def arm_mov_r0(imm):
    return 0xE3A00000 | (imm & 0xFF)


def elf_hash(name):
    h = 0
    for c in name.encode("utf-8"):
        h = (h << 4) + c
        g = h & 0xF0000000
        if g:
            h ^= g >> 24
        h &= ~g & 0xFFFFFFFF
    return h & 0xFFFFFFFF


def align(x, a):
    return (x + a - 1) & ~(a - 1)


def build_stub(soname, funcs, data):
    n_funcs = len(funcs)
    n_data = len(data)
    # --- dynstr ---
    strtab = bytearray(b"\x00")
    name_off = {}
    for nm in list(funcs) + list(data) + [soname]:
        if nm not in name_off:
            name_off[nm] = len(strtab)
            strtab += nm.encode("utf-8") + b"\x00"
    # --- text / rodata ---
    text = bytearray()
    func_off = {}
    for nm in sorted(funcs):
        func_off[nm] = len(text)
        rv = funcs[nm]
        if rv is None:
            text += struct.pack("<I", BX_LR)
        elif rv == -1:
            text += struct.pack("<II", MVN_R0_0, BX_LR)
        else:
            text += struct.pack("<II", arm_mov_r0(rv), BX_LR)
    rodata = bytearray()
    data_off = {}
    for nm in sorted(data):
        data_off[nm] = len(rodata)
        rodata += data[nm]
    # --- layout ---
    ehdr_size = 52
    phnum = 3
    phoff = ehdr_size
    off = align(ehdr_size + phnum * 32, 4)
    hash_off = off
    syms = [(soname, 0)]
    # section indices: 1 null, 2 .hash, 3 .dynsym, 4 .dynstr, 5 .text, 6 .rodata, 7 .dynamic, 8 .shstrtab
    S_HASH, S_DYNSYM, S_DYNSTR, S_TEXT, S_RODATA, S_DYN = 1, 2, 3, 4, 5, 6
    classes = {}
    for nm in sorted(func_off):
        classes[nm] = "func"
    for nm in sorted(data_off):
        classes[nm] = "data"
    names = sorted(classes)
    nsym = 1 + len(names)
    nbucket = 1
    while nbucket < nsym:
        nbucket = nbucket * 2 + 1
    # placeholder sizes: compute addresses by fixed layout order
    # 1) .hash: 8 + 4*nbucket + 4*nsym
    hash_size = 8 + 4 * nbucket + 4 * nsym
    dynsym_off = off + align(hash_size, 4)
    dynsym_size = 16 * nsym
    dynstr_off = dynsym_off + dynsym_size
    dynstr_size = len(strtab)
    text_off = align(dynstr_off + dynstr_size, 4)
    text_size = len(text)
    rodata_off = align(text_off + text_size, 4)
    rodata_size = len(rodata)
    dyn_off = align(rodata_off + rodata_size, 4)
    dyn_entries = 7
    dyn_size = dyn_entries * 8
    shstr_off = dyn_off + dyn_size
    shstr = b"\x00.hash\x00.dynsym\x00.dynstr\x00.text\x00.rodata\x00.dynamic\x00.shstrtab\x00"
    shstr_name_off = {n: shstr.index(n.encode()) for n in (".hash", ".dynsym", ".dynstr", ".text", ".rodata", ".dynamic", ".shstrtab")}
    shoff = align(shstr_off + len(shstr), 4)
    shnum = 8  # null + 6 sections + shstrtab(index 7)
    shsize = shnum * 40
    total_file = shoff + shsize
    total_mem = shstr_off + len(shstr)  # mapped region

    buf = bytearray(total_file)
    # --- elf header ---
    e_ident = b"\x7fELF" + bytes([1, 1, 1, 0]) + b"\x00" * 8
    struct.pack_into("<16sHHIIIIIHHHHHH", buf, 0, e_ident, 3, 40, 1, 0, phoff, shoff,
                     0x05000000, ehdr_size, 32, phnum, 40, shnum, 7)
    # --- program headers ---
    struct.pack_into("<8I", buf, phoff + 0, 1, 0, 0, 0, total_mem, total_mem, 5, 0x1000)  # PT_LOAD RX
    struct.pack_into("<8I", buf, phoff + 32, 2, dyn_off, dyn_off, dyn_off, dyn_size, dyn_size, 6, 4)  # PT_DYNAMIC
    struct.pack_into("<8I", buf, phoff + 64, 0x6474E551, 0, 0, 0, 0, 0, 6, 4)  # PT_GNU_STACK
    # --- dynsym ---
    sym_off = dynsym_off + 16
    sym_index = {}
    for i, nm in enumerate(names):
        is_func = classes[nm] == "func"
        if is_func:
            val = text_off + func_off[nm]
            size = 4 if funcs[nm] is None else 8
            info = (1 << 4) | 2
            shndx = S_TEXT
        else:
            val = rodata_off + data_off[nm]
            size = len(data[nm])
            info = (1 << 4) | 1
            shndx = S_RODATA
        struct.pack_into("<IIIBBH", buf, sym_off, name_off[nm], val, size, info, 0, shndx)
        sym_index[nm] = i + 1
        sym_off += 16
    # --- hash ---
    buckets = [0] * nbucket
    chains = [0] * nsym
    for nm in names:
        h = elf_hash(nm)
        b = h % nbucket
        idx = sym_index[nm]
        chains[idx] = buckets[b]
        buckets[b] = idx
    struct.pack_into("<II", buf, hash_off, nbucket, nsym)
    struct.pack_into("<%dI" % nbucket, buf, hash_off + 8, *buckets)
    struct.pack_into("<%dI" % nsym, buf, hash_off + 8 + 4 * nbucket, *chains)
    # --- dynstr ---
    buf[dynstr_off:dynstr_off + dynstr_size] = strtab
    # --- text / rodata ---
    buf[text_off:text_off + text_size] = text
    buf[rodata_off:rodata_off + rodata_size] = rodata
    # --- dynamic ---
    dyn = [
        (4, hash_off), (5, dynstr_off), (6, dynsym_off), (10, dynstr_size), (11, 16),
        (14, name_off[soname]), (0, 0),
    ]
    for i, (tag, val) in enumerate(dyn):
        struct.pack_into("<II", buf, dyn_off + i * 8, tag, val)
    # --- shstrtab ---
    buf[shstr_off:shstr_off + len(shstr)] = shstr
    # --- section headers ---
    def sh(i, name, typ, flags, addr, off_, size, link, info, align_, entsize):
        struct.pack_into("<10I", buf, shoff + i * 40, shstr_name_off[name] if name else 0,
                         typ, flags, addr, off_, size, link, info, align_, entsize)
    sh(1, ".hash", 5, 2, hash_off, hash_off, hash_size, 0, 0, 4, 4)
    sh(2, ".dynsym", 11, 2, dynsym_off, dynsym_off, dynsym_size, 3, 0, 4, 16)
    sh(3, ".dynstr", 3, 2, dynstr_off, dynstr_off, dynstr_size, 0, 0, 1, 0)
    sh(4, ".text", 1, 6, text_off, text_off, text_size, 0, 0, 4, 0)
    sh(5, ".rodata", 1, 2, rodata_off, rodata_off, rodata_size, 0, 0, 4, 0)
    sh(6, ".dynamic", 6, 3, dyn_off, dyn_off, dyn_size, 3, 0, 4, 8)
    sh(7, ".shstrtab", 3, 0, shstr_off, shstr_off, len(shstr), 0, 0, 1, 0)
    return bytes(buf)


def main(out_dir):
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    for soname in STUB_FUNCS:
        blob = build_stub(soname, STUB_FUNCS[soname], STUB_DATA.get(soname, {}))
        path = os.path.join(out_dir, soname)
        open(path, "wb").write(blob)
        print("wrote", path, len(blob), "bytes,", len(STUB_FUNCS[soname]), "funcs")


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else r"D:\tmp\mengjianghu\work\stub_libs")
