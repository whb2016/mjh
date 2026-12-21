# -*- coding: utf-8 -*-
"""Patch the decoded smali of 475745.apk:

* bypass the 360 SDK login (immediately report a fake authorization code)
* replace the 360 SDK pay dialog with an instant "payment succeeded" notify
  to our own private server (LocalBridge -> GET /__pay?...)
* disable Matrix.init / Matrix.destroy / 360 BBS so the old 360 SDK is never
  touched on modern Android
"""
import os
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "work", "apk475", "smali",
                    "com", "uuzu", "ane", "function")
PAY_SERVER = "http://192.168.5.40:8080/__pay?serial="


def patch_file(name, fn):
    path = os.path.join(BASE, name)
    src = open(path, "r", encoding="utf-8").read()
    dst = fn(src)
    if dst != src:
        open(path, "w", encoding="utf-8").write(dst)
        print("patched", name)
    else:
        print("unchanged", name)


def bypass_login(cls):
    def fn(s):
        old = (
            "    invoke-virtual {p1}, Lcom/adobe/fre/FREContext;->getActivity()Landroid/app/Activity;\n"
            "\n"
            "    move-result-object v3\n"
            "\n"
            "    iget-object v4, p0, Lcom/uuzu/ane/function/%s;->mLoginCallback:Lcom/qihoo/gamecenter/sdk/common/IDispatcherCallback;\n"
            "\n"
            "    invoke-static {v3, v1, v4}, Lcom/qihoo/gamecenter/sdk/matrix/Matrix;->invokeActivity(Landroid/content/Context;Landroid/content/Intent;Lcom/qihoo/gamecenter/sdk/common/IDispatcherCallback;)V\n"
        ) % cls
        new = (
            "    const-string v3, \"{\\\"access_token\\\":\\\"local-360\\\",\\\"expires_in\\\":86400}\"\n"
            "\n"
            "    invoke-static {v3}, Lcom/uuzu/ane/function/%s;->parseJson(Ljava/lang/String;)V\n"
        ) % cls
        if old not in s:
            raise SystemExit("login pattern not found in " + cls)
        return s.replace(old, new, 1)
    return fn


def patch_pay(s):
    old = (
        "    invoke-direct {p0, v3}, Lcom/uuzu/ane/function/D360PayFunction;->getPayIntent(Z)Landroid/content/Intent;\n"
        "\n"
        "    move-result-object v1\n"
        "\n"
        "    .line 57\n"
        "    .local v1, \"intent\":Landroid/content/Intent;\n"
        "    invoke-virtual {p1}, Lcom/adobe/fre/FREContext;->getActivity()Landroid/app/Activity;\n"
        "\n"
        "    move-result-object v3\n"
        "\n"
        "    iget-object v4, p0, Lcom/uuzu/ane/function/D360PayFunction;->mPayCallback:Lcom/qihoo/gamecenter/sdk/common/IDispatcherCallback;\n"
        "\n"
        "    invoke-static {v3, v1, v4}, Lcom/qihoo/gamecenter/sdk/matrix/Matrix;->invokeActivity(Landroid/content/Context;Landroid/content/Intent;Lcom/qihoo/gamecenter/sdk/common/IDispatcherCallback;)V\n"
    )
    new = (
        "    invoke-virtual {p0}, Lcom/uuzu/ane/function/D360PayFunction;->localPay()V\n"
    )
    if old not in s:
        raise SystemExit("pay pattern not found")
    s = s.replace(old, new, 1)
    if "->localPay()V" not in s.split(".method public call")[0]:
        local_pay = '''
.method public localPay()V
    .locals 6

    iget-object v0, p0, Lcom/uuzu/ane/function/D360PayFunction;->qihooPay:Lcom/uuzu/ane/function/QihooPayInfo;

    if-eqz v0, :cond_0

    invoke-virtual {v0}, Lcom/uuzu/ane/function/QihooPayInfo;->getAppOrderId()Ljava/lang/String;

    move-result-object v1

    invoke-virtual {v0}, Lcom/uuzu/ane/function/QihooPayInfo;->getProductId()Ljava/lang/String;

    move-result-object v2

    invoke-virtual {v0}, Lcom/uuzu/ane/function/QihooPayInfo;->getAppUserId()Ljava/lang/String;

    move-result-object v3

    invoke-virtual {v0}, Lcom/uuzu/ane/function/QihooPayInfo;->getAppExt1()Ljava/lang/String;

    move-result-object v4

    invoke-virtual {v0}, Lcom/uuzu/ane/function/QihooPayInfo;->getMoneyAmount()Ljava/lang/String;

    move-result-object v5

    invoke-static {v1, v2, v3, v4, v5}, Lcom/uuzu/ane/function/LocalBridge;->notifyPay(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V

    :cond_0
    return-void
.end method
'''
    # insert before the public call method
    marker = ".method public call(Lcom/adobe/fre/FREContext;[Lcom/adobe/fre/FREObject;)Lcom/adobe/fre/FREObject;"
    assert marker in s
    s = s.replace(marker, local_pay.lstrip("\n") + "\n" + marker, 1)
    return s


def nop_matrix(s, signature):
    line = "    invoke-static " + signature + "\n"
    if line not in s:
        raise SystemExit("matrix pattern not found: " + signature)
    return s.replace(line, "    nop\n", 1)


LOCAL_BRIDGE = '''.class public Lcom/uuzu/ane/function/LocalBridge;
.super Ljava/lang/Object;
.source "LocalBridge.java"


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static notifyPay(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    .locals 6

    move-object v1, p0

    move-object v2, p1

    move-object v3, p2

    move-object v4, p3

    move-object v5, p4

    :try_start_0
    new-instance v0, Lcom/uuzu/ane/function/LocalBridge$PayTask;

    invoke-direct/range {v0 .. v5}, Lcom/uuzu/ane/function/LocalBridge$PayTask;-><init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V

    new-instance v1, Ljava/lang/Thread;

    invoke-direct {v1, v0}, Ljava/lang/Thread;-><init>(Ljava/lang/Runnable;)V

    invoke-virtual {v1}, Ljava/lang/Thread;->start()V

    const-wide/16 v2, 2000

    invoke-virtual {v1, v2, v3}, Ljava/lang/Thread;->join(J)V
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    return-void
.end method
'''

PAY_TASK = '''.class public Lcom/uuzu/ane/function/LocalBridge$PayTask;
.super Ljava/lang/Object;
.source "LocalBridge.java"
# interfaces
.implements Ljava/lang/Runnable;


# instance fields
.field private final serial:Ljava/lang/String;

.field private final product:Ljava/lang/String;

.field private final role:Ljava/lang/String;

.field private final zone:Ljava/lang/String;

.field private final amount:Ljava/lang/String;


# direct methods
.method public constructor <init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->serial:Ljava/lang/String;

    iput-object p2, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->product:Ljava/lang/String;

    iput-object p3, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->role:Ljava/lang/String;

    iput-object p4, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->zone:Ljava/lang/String;

    iput-object p5, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->amount:Ljava/lang/String;

    return-void
.end method


# virtual methods
.method public run()V
    .locals 3

    :try_start_0
    new-instance v0, Ljava/lang/StringBuilder;

    const-string v1, "%(url)s"

    invoke-direct {v0, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget-object v1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->serial:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    const-string v1, "&product="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    iget-object v1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->product:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    const-string v1, "&role="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    iget-object v1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->role:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    const-string v1, "&zone="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    iget-object v1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->zone:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    const-string v1, "&amount="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    iget-object v1, p0, Lcom/uuzu/ane/function/LocalBridge$PayTask;->amount:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    new-instance v1, Ljava/net/URL;

    invoke-direct {v1, v0}, Ljava/net/URL;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1}, Ljava/net/URL;->openConnection()Ljava/net/URLConnection;

    move-result-object v0

    check-cast v0, Ljava/net/HttpURLConnection;

    const/16 v1, 2000

    invoke-virtual {v0, v1}, Ljava/net/HttpURLConnection;->setConnectTimeout(I)V

    invoke-virtual {v0, v1}, Ljava/net/HttpURLConnection;->setReadTimeout(I)V

    invoke-virtual {v0}, Ljava/net/HttpURLConnection;->getResponseCode()I

    invoke-virtual {v0}, Ljava/net/HttpURLConnection;->disconnect()V
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    return-void
.end method
'''


def main():
    patch_file("D360LoginFunction.smali", bypass_login("D360LoginFunction"))
    patch_file("D360SwitchLoginFunction.smali", bypass_login("D360SwitchLoginFunction"))
    patch_file("D360PayFunction.smali", patch_pay)
    patch_file("D360InitFunction.smali",
               lambda s: nop_matrix(s, "{v2}, Lcom/qihoo/gamecenter/sdk/matrix/Matrix;->init(Landroid/app/Activity;)V"))
    patch_file("D360onDestoryFunction.smali",
               lambda s: nop_matrix(s, "{v1}, Lcom/qihoo/gamecenter/sdk/matrix/Matrix;->destroy(Landroid/content/Context;)V"))
    patch_file("D360UserexecuteFunction.smali",
               lambda s: nop_matrix(s, "{v3, v1, v4}, Lcom/qihoo/gamecenter/sdk/matrix/Matrix;->invokeActivity(Landroid/content/Context;Landroid/content/Intent;Lcom/qihoo/gamecenter/sdk/common/IDispatcherCallback;)V"))
    open(os.path.join(BASE, "LocalBridge.smali"), "w", encoding="utf-8").write(LOCAL_BRIDGE)
    open(os.path.join(BASE, "LocalBridge$PayTask.smali"), "w", encoding="utf-8").write(PAY_TASK % {"url": PAY_SERVER})
    print("wrote LocalBridge.smali / LocalBridge$PayTask.smali")


if __name__ == "__main__":
    main()
