# -*- coding: utf-8 -*-
"""Sign an APK with APK Signature Scheme v2 (and keep any existing v1 signature).

Usage:
    python tools/apk_sign_v2.py <keystore.p12> <storepass> <keyalias-or-empty> <in.apk> <out.apk>
"""
import hashlib
import struct
import sys

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import pkcs12

SIG_RSA_PKCS1_SHA256 = 0x0103
APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
V2_BLOCK_ID = 0x7109871A
CHUNK_SIZE = 1024 * 1024


def lp(data):
    return struct.pack("<I", len(data)) + data


def seq(items):
    return lp(b"".join(lp(i) for i in items))


def find_eocd(d):
    i = d.rfind(b"PK\x05\x06", max(0, len(d) - 65557))
    while i != -1:
        comment_len, = struct.unpack_from("<H", d, i + 20)
        if i + 22 + comment_len == len(d):
            return i
        i = d.rfind(b"PK\x05\x06", 0, i)
    raise ValueError("EOCD not found")


def section_digest(sections):
    chunk_digests = []
    for sec in sections:
        for k in range(0, len(sec), CHUNK_SIZE):
            c = sec[k:k + CHUNK_SIZE]
            chunk_digests.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunk_digests)) + b"".join(chunk_digests)).digest()


def sign_apk(keystore, password, alias, in_path, out_path):
    with open(keystore, "rb") as f:
        p12 = f.read()
    key, cert, extra = pkcs12.load_key_and_certificates(p12, password.encode("utf-8") if password else None)
    if key is None or cert is None:
        raise ValueError("no key/cert in %s" % keystore)
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    pub_der = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    d = open(in_path, "rb").read()
    eocd_off = find_eocd(d)
    cd_size, cd_off = struct.unpack_from("<II", d, eocd_off + 12)
    assert cd_off + cd_size == eocd_off, "unexpected zip layout"
    # EOCD with central directory offset pointing at the signing block start
    eocd = bytearray(d[eocd_off:])
    struct.pack_into("<I", eocd, 16, cd_off)
    digest = section_digest([d[:cd_off], d[cd_off:eocd_off], bytes(eocd)])

    digests = seq([struct.pack("<I", SIG_RSA_PKCS1_SHA256) + lp(digest)])
    certs = seq([cert_der])
    attrs = seq([])
    signed_data_inner = digests + certs + attrs
    signature = key.sign(signed_data_inner, padding.PKCS1v15(), hashes.SHA256())
    signatures = seq([struct.pack("<I", SIG_RSA_PKCS1_SHA256) + lp(signature)])
    signer = lp(signed_data_inner) + signatures + lp(pub_der)
    v2_value = seq([signer])

    pair = struct.pack("<QI", len(v2_value) + 4, V2_BLOCK_ID) + v2_value
    block_size = len(pair) + 8 + 16  # pairs + trailing size field + magic
    block = struct.pack("<Q", block_size) + pair + struct.pack("<Q", block_size) + APK_SIG_BLOCK_MAGIC

    new_d = bytearray()
    new_d += d[:cd_off]
    new_d += block
    new_d += d[cd_off:eocd_off]
    new_eocd = bytearray(d[eocd_off:])
    struct.pack_into("<I", new_eocd, 16, cd_off + len(block))
    new_d += new_eocd
    open(out_path, "wb").write(new_d)
    print("v2 signed: %s -> %s (block %d bytes, digest %s)" % (in_path, out_path, len(block), digest.hex()[:16]))


def verify_v2(path):
    """Re-parse our own output and verify signature + content digest."""
    d = open(path, "rb").read()
    eocd_off = find_eocd(d)
    cd_size, cd_off = struct.unpack_from("<II", d, eocd_off + 12)
    assert cd_off + cd_size == eocd_off
    magic_off = d.rfind(APK_SIG_BLOCK_MAGIC, 0, cd_off)
    assert magic_off != -1
    size, = struct.unpack_from("<Q", d, magic_off - 8)
    block_start = cd_off - size - 8
    assert struct.unpack_from("<Q", d, block_start)[0] == size

    def lp_at(buf, p):
        n, = struct.unpack_from("<I", buf, p)
        return buf[p + 4:p + 4 + n], p + 4 + n

    pos = block_start + 8
    end = magic_off - 8
    v2 = None
    while pos < end:
        ln, = struct.unpack_from("<Q", d, pos)
        pid, = struct.unpack_from("<I", d, pos + 8)
        if pid == V2_BLOCK_ID:
            v2 = d[pos + 12:pos + 8 + ln]
        pos += 8 + ln
    assert v2 is not None
    signers, _ = lp_at(v2, 0)
    signer, _ = lp_at(signers, 0)
    sd, p = lp_at(signer, 0)
    sigs, p = lp_at(signer, p)
    pub, p = lp_at(signer, p)
    digests, q = lp_at(sd, 0)
    certs, q = lp_at(sd, q)
    attrs, q = lp_at(sd, q)
    assert q == len(sd)
    dg, r = lp_at(digests, 0)
    alg, = struct.unpack_from("<I", dg, 0)
    dig, _ = lp_at(dg, 4)
    s1, _ = lp_at(sigs, 0)
    salg, = struct.unpack_from("<I", s1, 0)
    sig, _ = lp_at(s1, 4)
    pk = serialization.load_der_public_key(pub)
    pk.verify(sig, sd, padding.PKCS1v15(), hashes.SHA256())
    eocd = bytearray(d[eocd_off:])
    struct.pack_into("<I", eocd, 16, block_start)
    calc = section_digest([d[:block_start], d[cd_off:eocd_off], bytes(eocd)])
    assert calc == dig, "digest mismatch"
    print("verify OK: alg=%08x digest=%s" % (alg, calc.hex()[:16]))


if __name__ == "__main__":
    if sys.argv[1] == "--verify":
        verify_v2(sys.argv[2])
    else:
        sign_apk(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "", sys.argv[4], sys.argv[5])
        verify_v2(sys.argv[5])
