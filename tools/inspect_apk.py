import sys, zipfile, math, collections

def strings(data, minlen=4):
    out, cur = [], bytearray()
    for b in data:
        if 32 <= b < 127:
            cur.append(b)
        else:
            if len(cur) >= minlen:
                out.append(cur.decode('ascii', 'replace'))
            cur = bytearray()
    if len(cur) >= minlen:
        out.append(cur.decode('ascii', 'replace'))
    return out

apk = sys.argv[1]
with zipfile.ZipFile(apk) as z:
    for name in z.namelist():
        info = z.getinfo(name)
        if name in ('AndroidManifest.xml', 'resources.arsc'):
            continue
        data = z.read(name)
        print('### %s  size=%d  head=%s' % (name, len(data), data[:16].hex()))
        if len(data) < 200000:
            ss = strings(data, 4)
            print('\n'.join(ss[:80]))
            print('---')
