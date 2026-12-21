# -*- coding: utf-8 -*-
"""Minimal protobuf codec driven by schema.json extracted from the client AS3 sources."""
import json, os, struct

_SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.json")
with open(_SCHEMA_PATH, "r", encoding="utf-8") as _f:
    _S = json.load(_f)
MESSAGES = _S["messages"]
ENUMS = _S["enums"]

# Build per-message lookup by number and name
_BY_NUM = {}
_BY_NAME = {}
for _fq, _m in MESSAGES.items():
    _BY_NUM[_fq] = {f["number"]: f for f in _m["fields"]}
    _BY_NAME[_fq] = {f["name"]: f for f in _m["fields"]}

WIRE_VARINT = 0
WIRE_64 = 1
WIRE_LEN = 2
WIRE_32 = 5


def _wvarint(v):
    if v < 0:
        v &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _rvarint(data, pos):
    shift = 0
    val = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
        if shift > 70:
            raise ValueError("varint too long")


def _encode_value(f, val, out):
    t = f["type"]
    if t in ("UINT32", "UINT64", "INT32", "INT64", "BOOL", "ENUM"):
        out += _wvarint(int(val))
    elif t == "STRING":
        b = val.encode("utf-8") if isinstance(val, str) else bytes(val)
        out += _wvarint(len(b))
        out += b
    elif t == "BYTES":
        b = bytes(val)
        out += _wvarint(len(b))
        out += b
    elif t == "MESSAGE":
        b = encode(f["ref_fq"], val)
        out += _wvarint(len(b))
        out += b
    elif t in ("FIXED32", "SFIXED32", "FLOAT"):
        out += struct.pack("<f" if t == "FLOAT" else "<I", val)
    elif t in ("FIXED64", "SFIXED64", "DOUBLE"):
        out += struct.pack("<d" if t == "DOUBLE" else "<Q", val)
    else:
        raise ValueError("unsupported type %r" % t)


def encode(fq, obj):
    """Encode dict {fieldName: value} (nested dicts for messages) to protobuf bytes."""
    fields = _BY_NUM.get(fq)
    if fields is None:
        raise KeyError("unknown message " + fq)
    out = bytearray()
    if obj is None:
        return b""
    for name, val in obj.items():
        f = _BY_NAME[fq].get(name)
        if f is None:
            # allow numeric keys
            f = fields.get(name) if isinstance(name, int) else None
        if f is None:
            raise KeyError("unknown field %s.%s" % (fq, name))
        if val is None:
            continue
        if f["repeated"]:
            for item in val:
                out += _wvarint((f["number"] << 3) | WIRE_LEN if f["type"] in ("STRING", "MESSAGE", "BYTES") else (f["number"] << 3) | WIRE_VARINT)
                _encode_value(f, item, out)
        else:
            wt = WIRE_LEN if f["type"] in ("STRING", "MESSAGE", "BYTES") else WIRE_VARINT
            out += _wvarint((f["number"] << 3) | wt)
            _encode_value(f, val, out)
    return bytes(out)


def _decode_scalar(f, data, pos, wt):
    t = f["type"]
    if t in ("UINT32", "UINT64"):
        v, pos = _rvarint(data, pos)
        if t == "UINT32":
            v &= 0xFFFFFFFF
        return v, pos
    if t in ("INT32", "INT64"):
        v, pos = _rvarint(data, pos)
        if t == "INT32" and v >= (1 << 31):
            v -= (1 << 32)
        elif t == "INT64" and v >= (1 << 63):
            v -= (1 << 64)
        return v, pos
    if t == "BOOL":
        v, pos = _rvarint(data, pos)
        return bool(v), pos
    if t == "ENUM":
        v, pos = _rvarint(data, pos)
        return v, pos
    if t == "STRING":
        n, pos = _rvarint(data, pos)
        return data[pos:pos+n].decode("utf-8", "replace"), pos + n
    if t == "BYTES":
        n, pos = _rvarint(data, pos)
        return bytes(data[pos:pos+n]), pos + n
    if t == "MESSAGE":
        n, pos = _rvarint(data, pos)
        return decode(f["ref_fq"], data[pos:pos+n]), pos + n
    if t in ("FIXED32", "SFIXED32"):
        return struct.unpack_from("<i" if t == "SFIXED32" else "<I", data, pos)[0], pos + 4
    if t == "FLOAT":
        return struct.unpack_from("<f", data, pos)[0], pos + 4
    if t in ("FIXED64", "SFIXED64"):
        return struct.unpack_from("<q" if t == "SFIXED64" else "<Q", data, pos)[0], pos + 8
    if t == "DOUBLE":
        return struct.unpack_from("<d", data, pos)[0], pos + 8
    raise ValueError("unsupported scalar type %r" % t)


def decode(fq, data, _ignore_unknown=True):
    """Decode protobuf bytes into {fieldName: value}; repeated fields are lists."""
    fields = _BY_NUM.get(fq)
    if fields is None:
        raise KeyError("unknown message " + fq)
    res = {}
    pos = 0
    n = len(data)
    while pos < n:
        tag, pos = _rvarint(data, pos)
        num = tag >> 3
        wt = tag & 7
        f = fields.get(num)
        if f is None:
            # skip unknown
            if wt == 0:
                _, pos = _rvarint(data, pos)
            elif wt == 1:
                pos += 8
            elif wt == 2:
                ln, pos = _rvarint(data, pos)
                pos += ln
            elif wt == 5:
                pos += 4
            else:
                raise ValueError("unknown wire type %d" % wt)
            continue
        if f["repeated"] and wt == 2 and f["type"] not in ("STRING", "MESSAGE", "BYTES"):
            ln, pos = _rvarint(data, pos)
            end = pos + ln
            arr = res.setdefault(f["name"], [])
            while pos < end:
                v, pos = _decode_scalar(f, data, pos, 0)
                arr.append(v)
            continue
        v, pos = _decode_scalar(f, data, pos, wt)
        if f["repeated"]:
            res.setdefault(f["name"], []).append(v)
        else:
            res[f["name"]] = v
    return res


if __name__ == "__main__":
    # self-test
    for name in ("cs.C2S_Login", "cs.S2C_Login", "cs.S2C_GetRole", "cs.S2C_GetCard", "cs.S2C_ProcessOrder"):
        print(name, [(f["number"], f["name"], f["type"], f.get("ref_fq"), f["repeated"]) for f in MESSAGES[name]["fields"]])
    b = encode("cs.S2C_Login", {"ret": 0, "isNormal": True, "roleId": [12345]})
    print("roundtrip", decode("cs.S2C_Login", b))
    b = encode("cs.S2C_GetRole", {"role": {"id": 1, "name": "test", "level": 1, "safeMoney": 10, "isPicked": False}})
    print("role", decode("cs.S2C_GetRole", b))
