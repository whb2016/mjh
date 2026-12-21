# -*- coding: utf-8 -*-
"""Protocol-level test client: simulates the game client login/flush/pay flow."""
import json
import os
import socket
import struct
import sys
import time
import urllib.parse
import urllib.request
import uuid

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_here, "..", "server"))
import net  # noqa: E402

HOST = "127.0.0.1"
HTTP_PORT = 30000
GAME_PORT = 30001


def http_get(path, params=None):
    url = "http://%s:%d%s" % (HOST, HTTP_PORT, path)
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read().decode("utf-8")


class Client(object):
    def __init__(self):
        self.sock = socket.create_connection((HOST, GAME_PORT), timeout=5)
        self.parser = net.FrameParser()
        self.inbox = []

    def send(self, name, obj=None):
        msg_id = net.IDS["ID_C2S_" + name]
        self.sock.sendall(net.pack_id(msg_id, net.encode_c2s(name, obj or {})))

    def pump(self, timeout=0.6):
        self.sock.settimeout(timeout)
        end = time.time() + timeout
        while time.time() < end:
            try:
                data = self.sock.recv(65536)
            except socket.timeout:
                break
            if not data:
                break
            for msg_id, body in self.parser.feed(data):
                name = None
                for k, v in net.IDS.items():
                    if v == msg_id and k.startswith("ID_S2C_"):
                        name = k[len("ID_S2C_"):]
                self.inbox.append((name, body))

    def wait(self, name, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            for i, (n, body) in enumerate(self.inbox):
                if n == name:
                    del self.inbox[i]
                    return net.decode_s2c(name, body)
            self.pump(0.3)
        raise AssertionError("timeout waiting for %s; inbox=%s" % (name, [n for n, _ in self.inbox]))

    def drain(self):
        self.pump(0.5)
        out = [(n, net.decode_s2c(n, b)) for n, b in self.inbox]
        self.inbox = []
        return out


def main():
    print("== HTTP version file")
    print(http_get("/com.uuzu.mjhapk.360.version"))
    print("== HTTP patch.xml")
    print(http_get("/com.uuzu.mjhapk.360/4.1.0/patch.xml"))
    print("== HTTP login.php")
    login = json.loads(http_get("/login.php", {"uuid": "", "password": "local", "platform": 7, "version": "4.1.0"}))
    print(login)
    assert login["ret"] == 0

    c = Client()
    c.send("Login", {"token": login["token"], "isNormal": True, "version": "4.1.0", "sid": "1003", "mac": "test"})
    r = c.wait("Login")
    print("Login ->", r)
    assert r["ret"] == 0 and r.get("roleId", []) == []

    name = "侠客%d" % (int(time.time()) % 100000)
    c.send("Create", {"roleName": name})
    r = c.wait("Create")
    print("Create ->", r)
    assert r["ret"] == 0
    role_id = r["roleId"]

    c.send("Select", {"roleId": role_id})
    print("Select ->", c.wait("Select"))

    c.send("Flush", {"isGetRole": True, "isGetCard": True, "isGetSlot": True, "isGetItem": True,
                     "isGetMail": True, "isGetArena": True, "isGetActivity": True})
    print("Flush ->", c.wait("Flush"))
    print("GetRole ->", c.wait("GetRole"))
    print("GetCard ->", c.wait("GetCard"))
    slots = c.wait("GetSlotList")
    print("GetSlotList count=%d first=%s" % (len(slots["slot"]), slots["slot"][0]))
    print("GetItem ->", c.wait("GetItem"))
    print("GetSimpleMail ->", c.wait("GetSimpleMail"))
    print("GetArena ->", c.wait("GetArena"))
    c.drain()

    c.send("GetTime", {})
    print("GetTime ->", c.wait("GetTime"))
    c.send("KeepAlive", {"serial": 7})
    print("KeepAlive ->", c.wait("KeepAlive"))

    for n, obj in [("GetRemainingDuration", {}), ("GetRemainingArenaAwardDuration", {}), ("GetArenaAward", {}),
                   ("GetRanking", {}), ("GetChivalrousInfo", {}), ("GetSoul", {}), ("GetReturnStatus", {}),
                   ("GetBoundaryInfo", {}), ("GetDeadBattleCredits", {}), ("GetMonthCardInfo", {}),
                   ("GetVipInfo", {}), ("GetVipGiftStatus", {}), ("GetSynthesis", {}),
                   ("GetCreateSeptColdDownTime", {}), ("GetDailyLoginRewards", {})]:
        c.send(n, obj)
        print(n, "->", c.wait("S2C_" + n[len("Get"):] if False else n))

    c.send("Pick", {"knightInfoId": 128})
    c.pump(0.5)
    out = c.drain()
    print("Pick events ->", out)
    assert any(n == "Pick" and d["ret"] == 0 for n, d in out)
    knight_id = [d for n, d in out if n == "Pick"][0]["knightId"]

    c.send("EquipCard", {"id": knight_id, "type": 0, "slot": 1})
    print("EquipCard ->", c.wait("EquipCard"))

    # ---- gold recharge ----
    serial = str(uuid.uuid4())
    print("== pay notify", http_get("/__pay", {"serial": serial, "product": "1", "role": role_id, "zone": 1003, "amount": 600}))
    c.send("ProcessOrder", {"serial": serial, "platform": 7})
    r = c.wait("ProcessOrder")
    print("ProcessOrder ->", r)
    assert r["status"] == 1 and r["serial"] == serial
    role = c.wait("GetRole")["role"]
    print("role after pay: purchasedGold=%s presentedGold=%s vip=%s" % (role["purchasedGold"], role["presentedGold"], role["vipLevel"]))
    assert role["purchasedGold"] == 60 and role["presentedGold"] == 0
    c.send("ProcessOrder", {"serial": serial, "platform": 7})
    r = c.wait("ProcessOrder")
    print("ProcessOrder again ->", r)
    assert r["status"] == 3

    # ---- pending order (not yet notified) ----
    serial_pending = str(uuid.uuid4())
    c.send("ProcessOrder", {"serial": serial_pending, "platform": 7})
    r = c.wait("ProcessOrder")
    print("ProcessOrder unknown ->", r)
    assert r["status"] == 0

    # ---- month card ----
    serial_mc = str(uuid.uuid4())
    c.send("BuyMonthCard", {"mcInfoId": 1, "serial": serial_mc})
    print("== pay notify mc", http_get("/__pay", {"serial": serial_mc, "product": "9999", "role": role_id, "zone": 1003, "amount": 2500}))
    c.send("ProcessOrder", {"serial": serial_mc, "platform": 7})
    r = c.wait("ProcessOrder")
    print("ProcessOrder mc ->", r)
    assert r["status"] == 1
    print("GetRole ->", c.wait("GetRole")["role"]["rechargeCount"])
    print("GetMonthCardInfo ->", c.wait("GetMonthCardInfo"))
    c.send("UseMonthCard", {"mcInfoId": 1})
    print("UseMonthCard ->", c.wait("UseMonthCard"))
    print("GetRole ->", c.wait("GetRole")["role"])
    c.drain()

    # ---- gameplay: tasks / arena / dungeons / pokie / festival / login rewards ----
    def ask(name, obj=None):
        c.send(name, obj or {})
        return c.wait(name)

    tl = ask("TaskList")
    print("TaskList ->", tl)
    assert tl["tasks"] and tl["tasks"][-1]["id"] == 101011
    r = ask("ExecuteTask", {"id": tl["tasks"][-1]["id"]})
    print("ExecuteTask ->", r)
    assert r["ret"] == 0 and r["progress"] > 0

    ar = ask("GetArenaRole")
    assert ar["ret"] == 0 and len(ar["role"]) == len(ar["knight"]) and len(ar["role"]) >= 2
    assert [x["rank"] for x in ar["role"]] == sorted(x["rank"] for x in ar["role"])
    opp = [x for x in ar["role"] if x["id"] != role_id and x["rank"] > 10000][0]
    c.send("Arena", {"roleId": opp["id"], "roleRank": opp["rank"]})
    r = c.wait("Arena")
    print("Arena ->", {k: r.get(k) for k in ("ret", "isOwnWinning", "winExp", "winAmount")})
    assert r["ret"] == 0 and r["ownKnight"] and r["opponentKnight"] and "preview" in r
    time.sleep(0.1)
    ev = dict(c.drain())
    assert "GetArena" in ev and ev["GetArena"]["arena"]["remainingCount"] == 9
    assert ask("GetRanking")["role"]
    assert ask("NewArenaReportNum")["ret"] == 0
    assert ask("ArenaReportList")["reports"]
    sh = ask("GetArenaShopUI", {"mall": 1})
    assert sh["ret"] == 0 and sh["ass"]

    g0 = ask("GetDungeon", {"difficulty": 0})
    st0 = {x["id"]: x["status"] for x in g0["dungeon"]}
    print("GetDungeon normal ->", st0.get(201011), st0.get(201012), "count", len(st0))
    assert g0["ret"] == 0 and g0["difficulty"] == 0 and st0[201011] == 2 and st0[201012] == 1
    g1 = ask("GetDungeon", {"difficulty": 1})
    assert g1["ret"] == 0 and g1["difficulty"] == 1 and len(g1["dungeon"]) == 150
    assert ask("GetResetDungeonPrice", {"difficulty": 0})["gold"] > 0
    sts = ask("GetAutoDungeonStatus", {"difficulty": 1})
    assert sts["ret"] == 0 and sts["difficulty"] == 0
    assert ask("GetAutoDungeonStatus", {"difficulty": 2})["difficulty"] == 1
    fg = ask("GetActivityDungeon")
    assert fg["ret"] == 0 and fg["count"] == 3
    fs = ask("CheckFestivalStatus")
    assert fs["ret"] == 0 and fs["startTime"] <= time.time() < fs["closeTime"]
    fd = ask("GetFestivalDungeon")
    assert fd["ret"] == 0 and fd["remainCount"] == 3

    ps = ask("CheckPokieStatus")
    assert ps["ret"] == 0 and ps["startTime"] < time.time() < ps["rewardTime"] < ps["endTime"]
    ap = ask("ApplyPokieList", {"type": 1, "isReset": False})
    assert ap["ret"] == 0 and len(set(ap["ids"])) == 8
    print("PokieBaseInfo ->", ask("PokieBaseInfo"))
    print("GetPokieRank ->", ask("GetPokieRank")["ret"])
    r = ask("StartPlayPokie", {"type": 1, "count": 1})
    print("StartPlayPokie (no tickets) ->", r)
    assert r["ret"] == 0 and r["code"] == 3

    lr = ask("LoginReward")
    assert lr["ret"] == 0 and len(lr["times"]) == 3
    dl = ask("GetDailyLoginRewards")
    assert dl["ret"] == 0
    fa = ask("FinishActivity", {"activityInfoId": 3010})
    print("FinishActivity (shrine) ->", fa)
    assert fa["ret"] == 0 and fa["gold"] >= 80
    fa2 = ask("FinishActivity", {"activityInfoId": 3010})
    assert fa2["ret"] == 10113  # once per day
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
