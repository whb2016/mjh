import sys, zipfile, struct

def read_string_pool(data, off):
    hdr_size, size = struct.unpack_from('<HI', data, off+2)
    string_count, style_count, flags, strings_start, styles_start = struct.unpack_from('<IIIII', data, off+8)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from('<%dI' % string_count, data, off+hdr_size)
    base = off + strings_start
    out = []
    for o in offsets:
        p = base + o
        if utf8:
            # two lengths (utf16 length, utf8 length)
            l = data[p]; p += 1
            if l & 0x80:
                p += 1
            l = data[p]; p += 1
            if l & 0x80:
                l = ((l & 0x7f) << 8) | data[p]; p += 1
            out.append(data[p:p+l].decode('utf-8', 'replace'))
        else:
            l = struct.unpack_from('<H', data, p)[0]; p += 2
            if l & 0x8000:
                l = ((l & 0x7fff) << 16) | struct.unpack_from('<H', data, p)[0]; p += 2
            out.append(data[p:p+l*2].decode('utf-16-le', 'replace'))
    return out

def fmt_val(dtype, d, raw, strings):
    if dtype == 0x03:
        return strings[d] if d < len(strings) else repr(d)
    if dtype == 0x01:
        return '@0x%08x' % d
    if dtype == 0x12:
        return 'true' if d else 'false'
    if dtype in (0x10, 0x11):
        return str(struct.unpack('<i', struct.pack('<I', d))[0])
    if raw != 0xffffffff and raw < len(strings):
        return strings[raw]
    return '0x%08x' % d

def parse(data):
    ctype, hdr, total = struct.unpack_from('<HHI', data, 0)
    strings = []
    off = hdr
    while off < len(data):
        ctype, hdr_size, size = struct.unpack_from('<HHI', data, off)
        if ctype == 0x0001:
            strings = read_string_pool(data, off)
        elif ctype == 0x0102:
            ns, name = struct.unpack_from('<II', data, off+16)
            attr_start, attr_size, attr_count = struct.unpack_from('<HHH', data, off+24)
            aoff = off + 16 + attr_start
            attrs = []
            for i in range(attr_count):
                p = aoff + i*attr_size
                ans, aname, raw = struct.unpack_from('<III', data, p)
                vsize, res0, dtype, d = struct.unpack_from('<HBBI', data, p+12)
                attrs.append((strings[aname] if aname < len(strings) else aname, fmt_val(dtype, d, raw, strings)))
            print('  <%s %s>' % (strings[name], ' '.join('%s=%s' % (k, v) for k, v in attrs)))
        elif ctype == 0x0103:
            pass
        if size == 0: break
        off += size

apk = sys.argv[1]
with zipfile.ZipFile(apk) as z:
    parse(z.read('AndroidManifest.xml'))
