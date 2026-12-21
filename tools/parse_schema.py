import os, re, json, sys

ROOT = r"D:\tmp\mengjianghu\extracted\decompiled_main\scripts"
OUT = r"D:\tmp\mengjianghu\server\schema.json"

fd_re = re.compile(r'public\s+static\s+const\s+(\w+)\s*:\s*(RepeatedFieldDescriptor|FieldDescriptor)\$TYPE_(\w+)\s*=\s*new\s+(?:Repeated)?FieldDescriptor\$TYPE_\w+\("([^"]+)","([^"]+)",\s*(\d+)\s*<<\s*3\s*\|\s*WireType\.(\w+)(?:,([^)]+))?\)')
pkg_re = re.compile(r'^\s*package\s+([\w.]+)', re.M)
cls_re = re.compile(r'public\s+(?:final\s+|dynamic\s+)*class\s+(\w+)(?:\s+extends\s+(\w+))?')
enum_const_re = re.compile(r'public\s+static\s+const\s+(\w+)\s*:\s*int\s*=\s*(-?\d+)\s*;')

def scan(base):
    res = {}
    for root, dirs, files in os.walk(base):
        for fn in files:
            if not fn.endswith('.as'): continue
            p = os.path.join(root, fn)
            txt = open(p, encoding='utf-8', errors='replace').read()
            pm = pkg_re.search(txt)
            cm = cls_re.search(txt)
            if not cm: continue
            pkg = pm.group(1) if pm else ''
            cls = cm.group(1)
            ext = cm.group(2) or ''
            fq = pkg + '.' + cls if pkg else cls
            if ext == 'Message':
                fields = []
                for m in fd_re.finditer(txt):
                    const, kind, typ, proto_name, name, num, wire, extra = m.groups()
                    f = dict(name=name, number=int(num), type=typ, repeated=(kind=='RepeatedFieldDescriptor'), wire=wire, proto=proto_name)
                    if extra:
                        f['ref'] = extra.strip()
                    fields.append(f)
                # resolve refs to fq names by imports
                imports = re.findall(r'^\s*import\s+([\w.]+)\s*;', txt, re.M)
                refmap = {}
                for imp in imports:
                    refmap[imp.split('.')[-1]] = imp
                for f in fields:
                    if 'ref' in f:
                        r = f['ref']
                        f['ref_fq'] = refmap.get(r, r)
                res[fq] = dict(kind='message', fields=fields, file=p)
            elif ext == '' and enum_const_re.search(txt):
                vals = {m.group(1): int(m.group(2)) for m in enum_const_re.finditer(txt)}
                if vals:
                    res[fq] = dict(kind='enum', values=vals, file=p)
    return res

allres = {}
for sub in ('cs', 'out_base'):
    allres.update(scan(os.path.join(ROOT, sub)))

# messages only, plus enums
msgs = {k:v for k,v in allres.items() if v['kind']=='message'}
enums = {k:v for k,v in allres.items() if v['kind']=='enum'}
print('messages', len(msgs), 'enums', len(enums))
# check refs
missing = set()
for k,v in msgs.items():
    for f in v['fields']:
        if 'ref_fq' in f and f['type'] in ('MESSAGE','ENUM'):
            if f['ref_fq'] not in msgs and f['ref_fq'] not in enums:
                # try find by ending
                cands = [x for x in list(msgs)+list(enums) if x.endswith('.'+f['ref_fq']) or x==f['ref_fq']]
                if cands:
                    f['ref_fq'] = cands[0]
                else:
                    missing.add((k, f['name'], f['ref_fq'], f['type']))
print('missing refs', len(missing))
for m in sorted(missing)[:30]: print('  ', m)
json.dump(dict(messages=msgs, enums=enums), open(OUT,'w',encoding='utf-8'), ensure_ascii=False, indent=1)
print('written', OUT)
# stats
for k in ('cs.S2C_Login','cs.C2S_Login','cs.S2C_ProcessOrder'):
    if k in msgs:
        print(k, [(f['number'], f['name'], f['type'], f.get('ref_fq')) for f in msgs[k]['fields']])
