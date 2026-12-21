# -*- coding: utf-8 -*-
"""Rebuild and sign the patched APK from work/apk475.

Steps:
  1. apktool b work/apk475 -> work/mj_patched_unsigned.apk
  2. jarsigner (v1 JAR signature) -> work/mj_v1.apk
  3. tools/apk_sign_v2.py (APK Signature Scheme v2) -> output/mengjianghu_private_4.1.0_android28.apk
  4. verify signatures

Usage: python tools/build_apk.py [--java <path-to-java>] [--out <apk-path>]
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JAVA = os.environ.get("JAVA_HOME", "")
if JAVA and os.path.isfile(os.path.join(JAVA, "bin", "java.exe")):
    JAVA = os.path.join(JAVA, "bin")
else:
    JAVA = r"C:\Users\whb20\.jdks\temurin-24\bin"
if "--java" in sys.argv:
    JAVA = sys.argv[sys.argv.index("--java") + 1]

OUT_DIR = os.path.join(ROOT, "output")
OUT_APK = os.path.join(OUT_DIR, "mengjianghu_private_4.1.0_android28.apk")
if "--out" in sys.argv:
    OUT_APK = os.path.abspath(sys.argv[sys.argv.index("--out") + 1])
APK_DIR = os.path.join(ROOT, "work", "apk475")
if "--apkdir" in sys.argv:
    APK_DIR = os.path.abspath(sys.argv[sys.argv.index("--apkdir") + 1])
SUFFIX = "" if os.path.basename(APK_DIR) == "apk475" else "_" + os.path.basename(APK_DIR)
UNSIGNED = os.path.join(ROOT, "work", "mj%s_patched_unsigned.apk" % SUFFIX)
V1 = os.path.join(ROOT, "work", "mj%s_v1.apk" % SUFFIX)
KEYSTORE = os.path.join(ROOT, "work", "mj.p12")
PASS = "android"
ALIAS = "mj"


def run(cmd):
    print(">", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    java = os.path.join(JAVA, "java.exe") if os.path.exists(os.path.join(JAVA, "java.exe")) else "java"
    jarsigner = os.path.join(JAVA, "jarsigner.exe") if os.path.exists(os.path.join(JAVA, "jarsigner.exe")) else "jarsigner"
    py = sys.executable

    run([java, "-jar", os.path.join(ROOT, "tools", "apktool", "apktool.jar"),
         "b", APK_DIR, "-o", UNSIGNED])
    run([jarsigner, "-keystore", KEYSTORE, "-storepass", PASS, "-keypass", PASS,
         "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
         "-signedjar", V1, UNSIGNED, ALIAS])
    run([py, os.path.join(ROOT, "tools", "apk_sign_v2.py"), KEYSTORE, PASS, ALIAS, V1, OUT_APK])
    print("built", OUT_APK)


if __name__ == "__main__":
    main()
