# -*- coding: utf-8 -*-
"""Inject the target server address into work/apk475 and build the APK.

Targets:
  local : LAN / dev server   http://192.168.5.40:30000  + tcp 192.168.5.40:30001
  prod  : public server      http://your-domain.example + tcp your-domain.example:30001
          (fill in your own domain in TARGETS["prod"] below before building)

Usage:
  python tools/pack_target.py local|prod [--out <apk-path>] [--no-build]

Steps:
  1. main SWF   : work/main_clean19.swf -> replace apploader.HardcodeSetting -> work/main_clean19_<name>.swf
  2. app loader : work/apk475/assets/Meng360Apk.swf -> replace apploader.HardcodeSetting
  3. assets/zConfig/{zone.xml,zone.test.xml,config.xml}
  4. smali: LocalAuth (login.php), LocalBridge$PayTask (__pay)
  5. python tools/build_apk.py --out <out>
"""
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JAVA = os.environ.get("JAVA_HOME", "")
if JAVA and os.path.isfile(os.path.join(JAVA, "bin", "java.exe")):
    JAVA = os.path.join(JAVA, "bin", "java.exe")
else:
    JAVA = r"C:\Users\whb20\.jdks\temurin-24\bin\java.exe"

APK_DIR = os.path.join(ROOT, "work", "apk475")
AIR33 = "--air33" in sys.argv
if AIR33:
    APK_DIR = os.path.join(ROOT, "work", "apk33")
ASSETS = os.path.join(APK_DIR, "assets")
MAIN_SWF_BASE = os.path.join(ROOT, "work", "main_clean19.swf")
MAIN_AS_TMPL = os.path.join(ROOT, "work", "clean_src", "HardcodeSetting.as")
LOADER_AS_TMPL = os.path.join(ROOT, "work", "clean_src", "Meng360Apk_HardcodeSetting.as")

TARGETS = {
    "local": {
        "http": "http://192.168.5.40:30000",
        "tcp_host": "192.168.5.40",
        "tcp_port": 30001,
        "out": os.path.join(ROOT, "output", "mengjianghu_private_4.1.0_android28_local.apk"),
    },
    "prod": {
        # Replace with your own public server domain (also update server/config.prod.json public_host).
        "http": "http://your-domain.example",
        "tcp_host": "your-domain.example",
        "tcp_port": 30001,
        "out": os.path.join(ROOT, "output", "mengjianghu_private_4.1.0_android28.apk"),
    },
}


def run(cmd):
    print(">", " ".join(cmd))
    subprocess.run(cmd, check=True)


def read(p):
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def write(p, s):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def make_hardcode_as(tmpl_path, http_base, out_path):
    s = read(tmpl_path)
    s2, n = re.subn(r'(PATCH_SERVER:String\s*=\s*")[^"]*(")',
                    lambda m: m.group(1) + http_base.rstrip("/") + "/" + m.group(2), s)
    if n != 1:
        raise RuntimeError("PATCH_SERVER not found in " + tmpl_path)
    write(out_path, s2)


def ffdec_replace(in_swf, out_swf, cls, as_path):
    run([JAVA, "-jar", os.path.join(ROOT, "tools", "ffdec", "ffdec-cli.jar"),
         "-format", "script:as", "-replace", in_swf, out_swf, cls, as_path])


def patch_zone(path, t):
    s = read(path)
    s, n1 = re.subn(r'ip="[^"]*"', 'ip="%s"' % t["tcp_host"], s, count=1)
    s, n2 = re.subn(r'port="[^"]*"', 'port="%d"' % t["tcp_port"], s, count=1)
    s, n3 = re.subn(r'login="http://[^"]*"', 'login="%s"' % t["http"], s, count=1)
    if (n1, n2, n3) != (1, 1, 1):
        raise RuntimeError("unexpected zone xml format: " + path)
    write(path, s)


def patch_config_xml(path, t):
    s = read(path)
    s, n1 = re.subn(r'<host data="[^"]*"', '<host data="%s"' % t["tcp_host"], s, count=1)
    s, n2 = re.subn(r'<port data="[^"]*"', '<port data="%d"' % t["tcp_port"], s, count=1)
    if (n1, n2) != (1, 1):
        raise RuntimeError("unexpected config.xml format: " + path)
    write(path, s)


def patch_smali(http_base):
    p = os.path.join(APK_DIR, "smali", "com", "uuzu", "ane", "function", "LocalAuth.smali")
    s = read(p)
    s, n1 = re.subn(r'(BASE_URL:Ljava/lang/String; = ")http://[^"]*(")',
                    lambda m: m.group(1) + http_base + m.group(2), s)
    s, n2 = re.subn(r'(")http://[^"]*/login\.php(")',
                    lambda m: m.group(1) + http_base + "/login.php" + m.group(2), s)
    if (n1, n2) != (1, 1):
        raise RuntimeError("unexpected LocalAuth.smali format: %d %d" % (n1, n2))
    write(p, s)

    p = os.path.join(APK_DIR, "smali", "com", "uuzu", "ane", "function", "LocalBridge$PayTask.smali")
    s = read(p)
    s, n = re.subn(r'(const-string v\d+, ")http://[^"]*/__pay\?serial="',
                   lambda m: m.group(1) + http_base + '/__pay?serial="', s)
    if n != 1:
        raise RuntimeError("unexpected LocalBridge$PayTask.smali format: %d" % n)
    write(p, s)


def main():
    args = sys.argv[1:]
    if not args or args[0] not in TARGETS:
        print("usage: python tools/pack_target.py local|prod [--air33] [--out <apk-path>] [--no-build]")
        sys.exit(2)
    name = args[0]
    t = dict(TARGETS[name])
    if AIR33:
        t["out"] = os.path.join(ROOT, "output", "mengjianghu_private_4.1.0_arm64%s.apk" % ("" if name == "prod" else "_local"))
    if "--out" in args:
        t["out"] = os.path.abspath(args[args.index("--out") + 1])
    no_build = "--no-build" in args
    http_base = t["http"].rstrip("/")
    print("target=%s http=%s tcp=%s:%d out=%s" % (name, http_base, t["tcp_host"], t["tcp_port"], t["out"]))

    tmp = os.path.join(ROOT, "work", "_pack_" + name)
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)

    # 1) main SWF (HardcodeSetting) + Meng360Apk.swf (HardcodeSetting)
    main_as = os.path.join(tmp, "HardcodeSetting.as")
    make_hardcode_as(MAIN_AS_TMPL, http_base, main_as)
    main_swf = os.path.join(ROOT, "work", "main_clean19_%s.swf" % name)
    ffdec_replace(MAIN_SWF_BASE, main_swf, "apploader.HardcodeSetting", main_as)
    shutil.copyfile(main_swf, os.path.join(ASSETS, "com.uuzu.mjhapk.360.swf"))

    loader_as = os.path.join(tmp, "Meng360Apk_HardcodeSetting.as")
    make_hardcode_as(LOADER_AS_TMPL, http_base, loader_as)
    loader_swf = os.path.join(ASSETS, "Meng360Apk.swf")
    loader_out = os.path.join(tmp, "Meng360Apk.swf")
    ffdec_replace(loader_swf, loader_out, "apploader.HardcodeSetting", loader_as)
    shutil.copyfile(loader_out, loader_swf)

    # 2) XML config files
    for fn in ("zone.xml", "zone.test.xml"):
        patch_zone(os.path.join(ASSETS, "zConfig", fn), t)
    patch_config_xml(os.path.join(ASSETS, "zConfig", "config.xml"), t)

    # 3) smali URLs
    patch_smali(http_base)

    if no_build:
        print("address files updated (no build)")
        return
    run([sys.executable, os.path.join(ROOT, "tools", "build_apk.py"), "--out", t["out"], "--apkdir", APK_DIR])
    print("built", t["out"])


if __name__ == "__main__":
    main()
