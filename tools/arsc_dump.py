import sys, zipfile, struct

def rsp(data, off):
    hdr_size, size = struct.unpack_from('<HI', data, off+2)
    sc, stc, flags, ss, sts = struct.unpack_from('<IIIII', data, off+8)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from('<%dI' % sc, data, off+hdr_size)
    out = []
    for o in offsets:
        p = off + ss + o
        if utf8:
            l = data[p]; p += 1
            if l & 0x80: l = ((l & 0x7f) << 8) | data[p]; p += 1
            l2 = data[p]; p += 1
            if l2 & 0x80: l2 = ((l2 & 0x7f) << 8) | data[p]; p += 1
            out.append(data[p:p+l2].decode('utf-8', 'replace'))
        else:
            l = struct.unpack_from('<H', data, p)[0]; p += 2
            if l & 0x8000:
                l = ((l & 0x7fff) << 16) | struct.unpack_from('<H', data, p)[0]; p += 2
            out.append(data[p:p+l*2].decode('utf-16-le', 'replace'))
    return out

apk, resids = sys.argv[1], [int(x, 16) for x in sys.argv[2:]]
with zipfile.ZipFile(apk) as z:
    data = z.read('resources.arsc')
ctype, hdr, size, pkgcount = struct.unpack_from('<HHII', data, 0)
gstrings = rsp(data, hdr)
off = hdr + struct.unpack_from('<I', data, hdr+4)[0]
while off < len(data):
    t, h, sz = struct.unpack_from('<HHI', data, off)
    if t == 0x0200:
        pkg_id = data[off+8]
        tstr_off, lst, kstr_off, lpk = struct.unpack_from('<IIII', data, off+268)
        # scan type chunks in this package
        p = off + h
        end = off + sz
        while p < end:
            ct, ch, cs = struct.unpack_from('<HHI', data, p)
            if ct == 0x0201:
                tid = data[p+8]
                flags = data[p+9]
                ec, es = struct.unpack_from('<II', data, p+12)
                for rid in resids:
                    if (rid >> 24) == pkg_id and ((rid >> 16) & 0xff) == tid:
                        idx = rid & 0xffff
                        if idx >= ec: continue
                        if flags & 0x01:  # sparse
                            # skip
                            continue
                        eo = struct.unpack_from('<I', data, p+ch+idx*4)[0]
                        if eo == 0xffffffff: continue
                        ep = p + es + eo
                        esize, eflags, key = struct.unpack_from('<HHI', data, ep)
                        if eflags & 1:
                            print('0x%08x -> complex' % rid)
                        else:
                            vsize, res0, dtype, d = struct.unpack_from('<HBBI', data, ep+8)
                            if dtype == 3:
                                print('0x%08x -> %r' % (rid, gstrings[d]))
                            else:
                                print('0x%08x -> type 0x%02x data 0x%08x' % (rid, dtype, d))
            if cs == 0: break
            p += cs
    if sz == 0: break
    off += sz
