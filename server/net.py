# -*- coding: utf-8 -*-
"""Binary framing + schema lookup for the client protocol.

Wire format (big-endian, from GameSocket.as):
  [u32 total_len = 16 + body_len][u32 msg_id][u32 1][u32 1][body: protobuf]
"""
import json
import os
import struct

import proto

_here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_here, "ids.json"), "r", encoding="utf-8") as _f:
    IDS = json.load(_f)

C2S_BY_ID = {}
S2C_BY_NAME = {}
for _name, _id in IDS.items():
    if _name.startswith("ID_C2S_"):
        C2S_BY_ID[_id] = _name[len("ID_C2S_"):]
    elif _name.startswith("ID_S2C_"):
        S2C_BY_NAME[_name[len("ID_S2C_"):]] = _id

for _n in ("GetRole", "Login", "Create", "Select", "Flush", "GetCard", "GetSlotList",
           "GetItem", "GetSimpleMail", "GetArena", "GetTime", "KeepAlive", "ProcessOrder",
           "GetActivity", "GetVipInfo", "GetMonthCardInfo", "UseMonthCard", "GetVipGiftStatus",
           "GetRanking", "GetArenaAward", "GetSynthesis"):
    assert _n in S2C_BY_NAME, _n


def s2c_id(name):
    return S2C_BY_NAME[name]


def has_schema(name):
    return ("cs." + name) in proto.MESSAGES


def encode_msg(s2c_suffix, obj):
    cls = "cs.S2C_" + s2c_suffix
    if cls not in proto.MESSAGES:
        return b""
    return proto.encode(cls, obj if obj is not None else {})


def encode_c2s(c2s_suffix, obj):
    cls = "cs.C2S_" + c2s_suffix
    if cls not in proto.MESSAGES:
        return b""
    return proto.encode(cls, obj if obj is not None else {})


def decode_s2c(s2c_suffix, body):
    cls = "cs.S2C_" + s2c_suffix
    if cls not in proto.MESSAGES or not body:
        return {}
    return proto.decode(cls, body)


def decode_msg(c2s_suffix, body):
    cls = "cs.C2S_" + c2s_suffix
    if cls not in proto.MESSAGES:
        return {}
    if not body:
        return {}
    return proto.decode(cls, body)


def pack(name, obj=None, msg_id=None):
    if msg_id is None:
        msg_id = s2c_id(name)
    body = encode_msg(name, obj)
    total = 16 + len(body)
    return struct.pack(">IIII", total, msg_id, 1, 1) + body


def pack_id(msg_id, body=b""):
    total = 16 + len(body)
    return struct.pack(">IIII", total, msg_id, 1, 1) + body


class FrameParser(object):
    """Incremental parser for one TCP stream."""

    def __init__(self):
        self.buf = bytearray()
        self._need = None

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            if self._need is None:
                if len(self.buf) < 4:
                    break
                length = struct.unpack_from(">I", self.buf, 0)[0]
                if length < 16 or length > (1 << 22):
                    raise ValueError("bad frame length %d" % length)
                self._need = length
            if len(self.buf) < self._need:
                break
            frame = bytes(self.buf[:self._need])
            del self.buf[:self._need]
            self._need = None
            length, msg_id, _a, _b = struct.unpack_from(">IIII", frame, 0)
            out.append((msg_id, frame[16:]))
        return out
