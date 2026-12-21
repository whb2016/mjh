# -*- coding: utf-8 -*-
"""Guild (帮派/帮会): create/join/list, members & offices, build tasks, events, guild war, guild monster."""
import json
import logging
import time

from mjdata import GAME
import combat
import msgs
import rewards

log = logging.getLogger("mj.sept")

RET_OK = 0
RET_ERROR = 1
RET_NO_PHYSICAL = 10003
RET_NO_ENERGY = 10004
RET_NO_GOLD = 10005
RET_NO_SILVER = 10006
RET_LEVEL = 10012
RET_HAS_SEPT = 10017          # already in a guild
RET_BAD_TYPE = 10018
RET_BAD_NAME = 10019
RET_SEPT_FULL = 10020
RET_NOT_FIND_SEPT = 10021
RET_NOT_MASTER = 10022
RET_NO_MEMBER = 10023
RET_MAX_LEVEL = 10024
RET_NO_CONTRIBUTE = 10025
RET_REPEAT = 10026
RET_HAS_POSITION = 10027
RET_SLOT_FULL = 10028
RET_MASTER_NO_QUIT = 10031
RET_IN_WAR = 10032
RET_WAR_NO_CD = 10034
RET_WAR_ALREADY_CAPTURED = 10035
RET_SEPT_LEVEL_LOW = 10037
RET_MONSTER_FINISH = 10108
RET_MONSTER_ALL_CLEAR = 10109
RET_MONSTER_CURRENT = 10110

OFFICE_KEYS = {1: "master", 2: "vice", 3: "thirdLeft", 4: "thirdRight",
               5: "fourth_1", 6: "fourth_2", 7: "fourth_3", 8: "fourth_4"}
WAR_DURATION = 600
GRANT_COOLDOWN = 6 * 3600
GRANT_CAP_PCT = 50
RESET_TASK_GOLD = 50
MONSTER_DAILY_COUNT = 3
MONSTER_BUF_GOLD = 50
CREATE_COST = {1: ("gold", 400), 2: ("money", 30000)}
TASK_WAIT, TASK_READY, TASK_DONE = 1, 2, 3


class SeptMixin(object):
    # ==================================================================
    # push helpers (session registry lives on GameServer.sessions)
    # ==================================================================
    def _online_session(self, role_id):
        for s in list(getattr(self.server, "sessions", ()) or ()):
            if s.role_id == role_id and not s.closed:
                return s
        return None

    def push_role(self, role_id, name, obj=None):
        s = self._online_session(role_id)
        if s is not None and s is not self:
            s.send(name, obj)
            return True
        if s is self:
            self.send(name, obj)
            return True
        return False

    def broadcast(self, name, obj=None):
        for s in list(getattr(self.server, "sessions", ()) or ()):
            if s.role_id and not s.closed:
                s.send(name, obj)

    # ==================================================================
    # db helpers
    # ==================================================================
    def _sq(self, sql, args=(), fetch=None):
        cur = self.store.db.execute(sql, args)
        rows = cur.fetchall()
        if fetch == "one":
            return dict(rows[0]) if rows else None
        if fetch == "all":
            return [dict(r) for r in rows]
        self.store._commit()
        return cur

    def _sept_row(self, sept_id):
        if not sept_id:
            return None
        return self._sq("SELECT * FROM septs WHERE id=?", (int(sept_id),), fetch="one")

    def _sept_member(self, role_id=None):
        rid = self.role_id if role_id is None else role_id
        if not rid:
            return None
        return self._sq("SELECT * FROM sept_members WHERE role_id=?", (int(rid),), fetch="one")

    def _sept_pair(self, role_id=None):
        m = self._sept_member(role_id)
        if not m:
            return None, None
        g = self._sept_row(m["sept_id"])
        if not g:
            return None, None
        return g, m

    def _sept_members(self, sept_id):
        return self._sq("SELECT m.*, r.name AS role_name, r.level AS role_level FROM sept_members m "
                        "LEFT JOIN roles r ON r.id = m.role_id WHERE m.sept_id=? "
                        "ORDER BY m.position ASC, m.exploit DESC, m.role_id ASC",
                        (int(sept_id),), fetch="all")

    def _sept_member_count(self, sept_id):
        row = self._sq("SELECT COUNT(*) AS n FROM sept_members WHERE sept_id=?", (int(sept_id),), fetch="one")
        return int(row["n"]) if row else 0

    def _sept_role_name(self, role_id):
        row = self._sq("SELECT name FROM roles WHERE id=?", (int(role_id or 0),), fetch="one")
        return row["name"] if row else ""

    def _sept_max_member(self, level):
        lv = GAME.sept_levels.get(int(level or 1)) or GAME.sept_levels.get(1) or {}
        return int(lv.get("members", 20) or 20)

    def _sept_power(self, position):
        pos = int(position or 0)
        if pos == 1:
            return 4
        if pos == 2:
            return 3
        if pos in (3, 4):
            return 2
        if 5 <= pos <= 8:
            return 1
        return 0

    def _sept_has_power(self, position, bit):
        tier = self._sept_power(position)
        val = int(GAME.sept_rights.get(tier, 0) or 0)
        return bool((val >> (bit - 1)) & 1)

    def _sept_names(self, sept_id):
        names = {"master": "", "vice": "", "thirdLeft": "", "thirdRight": "",
                 "fourth_1": "", "fourth_2": "", "fourth_3": "", "fourth_4": ""}
        for m in self._sept_members(sept_id):
            key = OFFICE_KEYS.get(m["position"])
            if key:
                names[key] = m.get("role_name") or ""
        return names

    def _sept_sm(self, guild, member):
        if not guild or not member:
            return {"id": 0, "position": 0, "level": 0, "contribute": 0, "size": 0,
                    "myExploit": 0, "myContribute": 0, "name": "", "master": "", "vice": "",
                    "thirdLeft": "", "thirdRight": "", "fourth_1": "", "fourth_2": "",
                    "fourth_3": "", "fourth_4": "", "battletime": 0, "state": 1, "refreshTask": False}
        names = self._sept_names(guild["id"])
        level = max(1, min(12, int(guild["level"] or 1)))
        sm = {"id": guild["id"], "position": member["position"], "level": level,
              "contribute": guild["contribute"], "size": self._sept_member_count(guild["id"]),
              "myExploit": member["exploit"], "myContribute": member["contribute"],
              "name": guild["name"], "battletime": guild["battle_time"],
              "state": guild["state"] if guild["state"] in (1, 2, 3) else 1,
              "refreshTask": bool(member.get("refresh_task"))}
        sm.update(names)
        return sm

    def _sept_push_role(self, role_id):
        g, m = self._sept_pair(role_id)
        self.push_role(role_id, "Sept", {"sm": self._sept_sm(g, m)})

    def _sept_push_guild(self, sept_id):
        for m in self._sept_members(sept_id):
            self._sept_push_role(m["role_id"])

    def _sept_push_tasks(self, sept_id):
        tasks = self._sept_task_rows(sept_id)
        payload = {"septTask": [{"id": t["task_id"], "status": t["status"], "progress": t["progress"]}
                                for t in tasks]}
        for m in self._sept_members(sept_id):
            self.push_role(m["role_id"], "SetSeptTask", payload)

    def _sept_event(self, sept_id, etype, info):
        self._sq("INSERT INTO sept_events(sept_id, time, type, info) VALUES(?,?,?,?)",
                 (int(sept_id), int(time.time()), int(etype),
                  json.dumps([str(x) for x in info], ensure_ascii=False)))

    def _sept_info(self, guild):
        return {"id": guild["id"], "level": max(1, min(12, int(guild["level"] or 1))),
                "size": self._sept_member_count(guild["id"]), "name": guild["name"],
                "master": self._sept_role_name(guild["master_id"])}

    # ==================================================================
    # create / list / inspect / join
    # ==================================================================
    def on_CreateSept(self, req):
        r = self.require_role()
        if not r:
            return
        name = str(req.get("name", "")).strip()
        stype = int(req.get("type", 0) or 0)
        resp = {"ret": RET_ERROR, "name": name}
        min_lv = int(GAME.sept_cfg.get("masterlevel", 40) or 40)
        if r["level"] < min_lv:
            resp["ret"] = RET_LEVEL
            self.send("CreateSept", resp)
            return
        if self._sept_member():
            resp["ret"] = RET_HAS_SEPT
            self.send("CreateSept", resp)
            return
        if stype not in CREATE_COST:
            resp["ret"] = RET_BAD_TYPE
            self.send("CreateSept", resp)
            return
        if not name or len(name) > 6:
            resp["ret"] = RET_BAD_NAME
            self.send("CreateSept", resp)
            return
        if self._sq("SELECT id FROM septs WHERE name=?", (name,), fetch="one"):
            resp["ret"] = RET_BAD_NAME
            self.send("CreateSept", resp)
            return
        kind, cost = CREATE_COST[stype]
        if kind == "gold":
            cost = int(GAME.sept_cfg.get("gold", cost) or cost)
            if not self.store.spend_gold(self.role_id, cost):
                resp["ret"] = RET_NO_GOLD
                self.send("CreateSept", resp)
                return
        else:
            cost = int(GAME.sept_cfg.get("money", cost) or cost)
            have = int(r["unsafe_money"] or 0) + int(r["safe_money"] or 0)
            if have < cost:
                resp["ret"] = RET_NO_SILVER
                self.send("CreateSept", resp)
                return
            take_unsafe = min(int(r["unsafe_money"] or 0), cost)
            self.store.update_role_fields(
                self.role_id, unsafe_money=int(r["unsafe_money"] or 0) - take_unsafe,
                safe_money=int(r["safe_money"] or 0) - (cost - take_unsafe))
        gid = self._sq("INSERT INTO septs(name, level, contribute, notify, master_id, state, created_at) "
                       "VALUES(?,?,?,?,?,?,?)", (name, 1, 0, "", self.role_id, 1, int(time.time()))).lastrowid
        self._sq("INSERT INTO sept_members(role_id, sept_id, position, contribute, exploit, refresh_task, joined_at) "
                 "VALUES(?,?,?,?,?,?,?)", (self.role_id, gid, 1, 0, 0, 0, int(time.time())))
        self._sept_init_tasks(gid)
        self._sept_event(gid, 40013, [r["name"], name])
        self._sept_push_role(self.role_id)
        self._sept_push_tasks(gid)
        self.send_role()
        resp["ret"] = RET_OK
        self.send("CreateSept", resp)
        log.info("role %s created sept %s id=%s", self.role_id, name, gid)

    def on_GetCreateSeptColdDownTime(self, req):
        self.send("GetCreateSeptColdDownTime", {"ret": RET_OK, "time": 0})

    def on_GetSeptList(self, req):
        begin = int(req.get("startIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 10) or begin + 10)
        rows = self._sq("SELECT * FROM septs ORDER BY level DESC, id ASC", fetch="all")
        self.send("GetSeptList", {"startIndex": begin, "endIndex": end,
                                  "sept": [self._sept_info(g) for g in rows]})

    def on_FindSeptByName(self, req):
        name = str(req.get("name", "")).strip()
        g = self._sq("SELECT * FROM septs WHERE name=?", (name,), fetch="one") if name else None
        if not g:
            self.send("FindSeptByName", {"ret": RET_NOT_FIND_SEPT})
            return
        self.send("FindSeptByName", {"ret": RET_OK, "sept": self._sept_info(g)})

    def on_LookSeptInfo(self, req):
        g = self._sept_row(int(req.get("id", 0) or 0))
        if not g:
            self.send("LookSeptInfo", {"ret": RET_NOT_FIND_SEPT,
                                       "sept": {"id": 0, "level": 1, "size": 0, "name": "", "master": ""},
                                       "notify": ""})
            return
        self.send("LookSeptInfo", {"ret": RET_OK, "sept": self._sept_info(g), "notify": g["notify"] or ""})

    def on_RequestAddSept(self, req):
        r = self.require_role()
        if not r:
            return
        gid = int(req.get("id", 0) or 0)
        text = str(req.get("text", ""))[:50]
        g = self._sept_row(gid)
        if not g:
            self.send("RequestAddSept", {"ret": RET_NOT_FIND_SEPT, "name": "", "id": gid})
            return
        if self._sept_member():
            self.send("RequestAddSept", {"ret": RET_HAS_SEPT, "name": g["name"], "id": gid})
            return
        if r["level"] < int(GAME.sept_cfg.get("memberlevel", 40) or 40):
            self.send("RequestAddSept", {"ret": RET_LEVEL, "name": g["name"], "id": gid})
            return
        if self._sept_member_count(gid) >= self._sept_max_member(g["level"]):
            self.send("RequestAddSept", {"ret": RET_SEPT_FULL, "name": g["name"], "id": gid})
            return
        old = self._sq("SELECT * FROM sept_applications WHERE sept_id=? AND role_id=?", (gid, self.role_id),
                       fetch="one")
        if old and old["state"] == 0:
            self.send("RequestAddSept", {"ret": RET_REPEAT, "name": g["name"], "id": gid})
            return
        self._sq("INSERT OR REPLACE INTO sept_applications(sept_id, role_id, role_name, speech, state, created_at) "
                 "VALUES(?,?,?,?,?,?)", (gid, self.role_id, r["name"], text, 0, int(time.time())))
        master_id = g["master_id"]
        if master_id:
            mid = self.store.add_simple_mail(master_id, 15, {"key": ["name", "speech"],
                                                             "value": [r["name"], text]}, self.role_id)
            self.push_role(master_id, "AddSimpleMail", {"mail": [{"id": mid, "mailInfoId": 15}]})
        self.send("RequestAddSept", {"ret": RET_OK, "name": g["name"], "id": gid})
        log.info("role %s applied to sept %s", self.role_id, gid)

    def on_ConfirmAddSept(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g or not self._sept_has_power(m["position"], 4):
            return
        applicant_id = int(req.get("id", 0) or 0)
        accept = bool(req.get("accept", False))
        app = self._sq("SELECT * FROM sept_applications WHERE sept_id=? AND role_id=? AND state=0",
                       (g["id"], applicant_id), fetch="one")
        if not app:
            return
        op_name = self._sept_role_name(self.role_id)
        if accept:
            if self._sept_member(applicant_id) or \
                    self._sept_member_count(g["id"]) >= self._sept_max_member(g["level"]):
                return
            self._sq("INSERT INTO sept_members(role_id, sept_id, position, contribute, exploit, refresh_task, joined_at) "
                     "VALUES(?,?,0,0,0,0,?)", (applicant_id, g["id"], int(time.time())))
            self._sq("UPDATE sept_applications SET state=1 WHERE id=?", (app["id"],))
            self._sept_event(g["id"], 40005, [app["role_name"]])
            mid = self.store.add_simple_mail(applicant_id, 16, {"key": ["name", "sept"],
                                                                "value": [op_name, g["name"]]}, self.role_id)
            self.push_role(applicant_id, "AddSimpleMail", {"mail": [{"id": mid, "mailInfoId": 16}]})
            self._sept_push_role(applicant_id)
            self._sept_push_guild(g["id"])
        else:
            self._sq("UPDATE sept_applications SET state=2 WHERE id=?", (app["id"],))
            mid = self.store.add_simple_mail(applicant_id, 17, {"key": ["name", "sept"],
                                                                "value": [op_name, g["name"]]}, self.role_id)
            self.push_role(applicant_id, "AddSimpleMail", {"mail": [{"id": mid, "mailInfoId": 17}]})

    # ==================================================================
    # home / notify / members / offices
    # ==================================================================
    def on_GetNotify(self, req):
        g, _m = self._sept_pair()
        self.send("GetNotify", {"notify": (g["notify"] or "") if g else ""})

    def on_SetNotify(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        notify = str(req.get("notify", ""))[:50]
        if not g or not self._sept_has_power(m["position"], 10):
            self.send("SetNotify", {"ret": RET_ERROR})
            return
        self._sq("UPDATE septs SET notify=? WHERE id=?", (notify, g["id"]))
        self._sept_event(g["id"], 40007, [self._sept_role_name(self.role_id), "", "", ""])
        self._sept_push_guild(g["id"])
        self.send("SetNotify", {"ret": RET_OK})

    def on_UpLevel(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g:
            self.send("UpLevel", {"ret": RET_HAS_SEPT})
            return
        if not self._sept_has_power(m["position"], 1):
            self.send("UpLevel", {"ret": RET_ERROR})
            return
        if g["state"] in (2, 3):
            self.send("UpLevel", {"ret": RET_IN_WAR})
            return
        lv = int(g["level"] or 1)
        if lv >= int(GAME.sept_cfg.get("maxlevel", 12) or 12):
            self.send("UpLevel", {"ret": RET_MAX_LEVEL})
            return
        need = int((GAME.sept_levels.get(lv) or {}).get("upexploit", 0) or 0)
        if (g["contribute"] or 0) < need:
            self.send("UpLevel", {"ret": RET_NO_CONTRIBUTE})
            return
        new_lv = lv + 1
        self._sq("UPDATE septs SET level=?, contribute=? WHERE id=?",
                 (new_lv, (g["contribute"] or 0) - need, g["id"]))
        self._sept_event(g["id"], 40009, [str(new_lv)])
        self._sept_open_next_task(g["id"], new_lv)
        self._sept_push_guild(g["id"])          # new level must arrive before the reply
        self._sept_push_tasks(g["id"])
        self.send("UpLevel", {"ret": RET_OK})
        log.info("sept %s leveled up to %s", g["id"], new_lv)

    def on_GrantExploit(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g or not self._sept_has_power(m["position"], 2):
            self.send("GrantExploit", {"ret": RET_ERROR})
            return
        now = int(time.time())
        if g["grant_time"] and now < g["grant_time"] + GRANT_COOLDOWN:
            self.send("GrantExploit", {"ret": RET_REPEAT})
            return
        amounts = {"master": int(req.get("master", 0) or 0), "vice": int(req.get("vice", 0) or 0),
                   "third": int(req.get("third", 0) or 0), "fourth": int(req.get("fourth", 0) or 0),
                   "member": int(req.get("member", 0) or 0)}
        if any(v < 0 for v in amounts.values()):
            self.send("GrantExploit", {"ret": RET_ERROR})
            return
        members = self._sept_members(g["id"])
        counts = {"master": 0, "vice": 0, "third": 0, "fourth": 0, "member": 0}
        for x in members:
            pos = x["position"]
            if pos == 1:
                counts["master"] += 1
            elif pos == 2:
                counts["vice"] += 1
            elif pos in (3, 4):
                counts["third"] += 1
            elif 5 <= pos <= 8:
                counts["fourth"] += 1
            else:
                counts["member"] += 1
        total = sum(amounts[k] * counts[k] for k in counts)
        cap = (g["contribute"] or 0) * GRANT_CAP_PCT // 100
        if total <= 0 or total > cap:
            self.send("GrantExploit", {"ret": RET_NO_CONTRIBUTE if total > cap else RET_ERROR})
            return
        for x in members:
            pos = x["position"]
            if pos == 1:
                amt = amounts["master"]
            elif pos == 2:
                amt = amounts["vice"]
            elif pos in (3, 4):
                amt = amounts["third"]
            elif 5 <= pos <= 8:
                amt = amounts["fourth"]
            else:
                amt = amounts["member"]
            if amt:
                self._sq("UPDATE sept_members SET contribute=contribute+? WHERE role_id=?", (amt, x["role_id"]))
        self._sq("UPDATE septs SET contribute=contribute-?, grant_time=? WHERE id=?", (total, now, g["id"]))
        self._sept_event(g["id"], 40011, [self._sept_role_name(self.role_id), str(amounts["master"]),
                                          str(amounts["vice"]), str(amounts["third"]),
                                          str(amounts["fourth"]), str(amounts["member"])])
        self.send("GrantExploit", {"ret": RET_OK})
        self._sept_push_guild(g["id"])

    def on_GetSeptMemberList(self, req):
        if not self.require_role():
            return
        begin = int(req.get("startIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 100) or begin + 100)
        mtype = int(req.get("type", 1) or 1)
        g, _m = self._sept_pair()
        out = []
        if g:
            for x in self._sept_members(g["id"]):
                role = self.store.get_role(x["role_id"])
                atk = dfn = 0
                lvl = x.get("role_level") or 1
                if role:
                    try:
                        _r, _k, atk, dfn = combat.own_battle_side(self.store, role)
                        lvl = role["level"]
                    except Exception:
                        atk = dfn = 0
                out.append({"name": x.get("role_name") or "", "position": x["position"],
                            "contribute": x["contribute"], "exploit": x["exploit"], "level": lvl,
                            "minAttack": atk // 2, "maxAttack": atk,
                            "minDefence": dfn // 2, "maxDefence": dfn, "id": x["role_id"]})
        self.send("GetSeptMemberList", {"startIndex": begin, "endIndex": end, "type": mtype, "sm": out})

    def on_SetPosition(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        target_id = int(req.get("id", 0) or 0)
        pos = int(req.get("pos", 0) or 0)
        if not g or not self._sept_has_power(m["position"], 4):
            self.send("SetPosition", {"ret": RET_ERROR})
            return
        if g["state"] in (2, 3):
            self.send("SetPosition", {"ret": RET_IN_WAR})
            return
        if pos < 2 or pos > 8:
            self.send("SetPosition", {"ret": RET_ERROR})
            return
        t = self._sept_member(target_id)
        if not t or t["sept_id"] != g["id"]:
            self.send("SetPosition", {"ret": RET_NO_MEMBER})
            return
        if self._sept_power(m["position"]) <= self._sept_power(t["position"]):
            self.send("SetPosition", {"ret": RET_ERROR})
            return
        if t["position"] != 0:
            self.send("SetPosition", {"ret": RET_HAS_POSITION})
            return
        if self._sq("SELECT role_id FROM sept_members WHERE sept_id=? AND position=?", (g["id"], pos), fetch="one"):
            self.send("SetPosition", {"ret": RET_SLOT_FULL})
            return
        self._sq("UPDATE sept_members SET position=? WHERE role_id=?", (pos, target_id))
        self._sept_event(g["id"], 40007, [self._sept_role_name(self.role_id), self._sept_role_name(target_id),
                                          "0", str(pos)])
        self._sept_push_guild(g["id"])
        self.send("SetPosition", {"ret": RET_OK})

    def on_ResetPosition(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        target_id = int(req.get("id", 0) or 0)
        if not g or not self._sept_has_power(m["position"], 4):
            self.send("ResetPosition", {"ret": RET_ERROR})
            return
        if g["state"] in (2, 3):
            self.send("ResetPosition", {"ret": RET_IN_WAR})
            return
        t = self._sept_member(target_id)
        if not t or t["sept_id"] != g["id"]:
            self.send("ResetPosition", {"ret": RET_NO_MEMBER})
            return
        if t["position"] in (0, 1) or self._sept_power(m["position"]) <= self._sept_power(t["position"]):
            self.send("ResetPosition", {"ret": RET_ERROR})
            return
        self._sq("UPDATE sept_members SET position=0 WHERE role_id=?", (target_id,))
        self._sept_event(g["id"], 40007, [self._sept_role_name(self.role_id), self._sept_role_name(target_id),
                                          str(t["position"]), "0"])
        self._sept_push_guild(g["id"])
        self.send("ResetPosition", {"ret": RET_OK})

    def on_ChangeMaster(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        target_id = int(req.get("id", 0) or 0)
        if not g or m["position"] != 1:
            self.send("ChangeMaster", {"ret": RET_NOT_MASTER})
            return
        t = self._sept_member(target_id)
        if not t or t["sept_id"] != g["id"] or target_id == self.role_id:
            self.send("ChangeMaster", {"ret": RET_NO_MEMBER})
            return
        self._sq("UPDATE sept_members SET position=? WHERE role_id=?",
                 (2 if not self._sq("SELECT role_id FROM sept_members WHERE sept_id=? AND position=2",
                                    (g["id"],), fetch="one") else 0, self.role_id))
        self._sq("UPDATE sept_members SET position=1 WHERE role_id=?", (target_id,))
        self._sq("UPDATE septs SET master_id=? WHERE id=?", (target_id, g["id"]))
        self._sept_event(g["id"], 40012, [self._sept_role_name(self.role_id), self._sept_role_name(target_id)])
        self._sept_push_guild(g["id"])
        self.send("ChangeMaster", {"ret": RET_OK})

    def on_DeleteMember(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        target_id = int(req.get("id", 0) or 0)
        if not g or not self._sept_has_power(m["position"], 8):
            self.send("DeleteMember", {"ret": RET_ERROR})
            return
        if g["state"] in (2, 3):
            self.send("DeleteMember", {"ret": RET_IN_WAR})
            return
        t = self._sept_member(target_id)
        if not t or t["sept_id"] != g["id"] or target_id == self.role_id:
            self.send("DeleteMember", {"ret": RET_NO_MEMBER})
            return
        if self._sept_power(t["position"]) >= self._sept_power(m["position"]):
            self.send("DeleteMember", {"ret": RET_ERROR})
            return
        tname = self._sept_role_name(target_id)
        self._sq("DELETE FROM sept_members WHERE role_id=?", (target_id,))
        self._sept_event(g["id"], 40008, [tname, self._sept_role_name(self.role_id)])
        self.store.add_simple_mail(target_id, 11, {"key": ["league_name"],
                                                   "value": [g["name"]]}, self.role_id)
        self.send("DeleteMember", {"ret": RET_OK})
        self._sept_push_role(target_id)
        self._sept_push_guild(g["id"])

    def on_QuitSept(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g:
            self.send("QuitSept", {"ret": RET_HAS_SEPT})
            return
        if m["position"] == 1:
            self.send("QuitSept", {"ret": RET_MASTER_NO_QUIT})
            return
        if g["state"] in (2, 3):
            self.send("QuitSept", {"ret": RET_IN_WAR})
            return
        name = self._sept_role_name(self.role_id)
        self._sq("DELETE FROM sept_members WHERE role_id=?", (self.role_id,))
        self._sept_event(g["id"], 40006, [name])
        self.send("QuitSept", {"ret": RET_OK})
        self._sept_push_role(self.role_id)
        self._sept_push_guild(g["id"])

    def on_Disband(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g or m["position"] != 1:
            self.send("Disband", {"ret": RET_NOT_MASTER})
            return
        if g["state"] in (2, 3):
            self.send("Disband", {"ret": RET_IN_WAR})
            return
        members = [x["role_id"] for x in self._sept_members(g["id"])]
        for table in ("sept_members", "sept_tasks", "sept_events", "sept_battle_points", "sept_monsters",
                      "sept_applications"):
            col = "role_id" if table == "sept_members" else "sept_id"
            self._sq("DELETE FROM %s WHERE %s=?" % (table, col), (g["id"],))
        self._sq("DELETE FROM septs WHERE id=?", (g["id"],))
        self.send("Disband", {"ret": RET_OK})
        for rid in members:
            self._sept_push_role(rid)

    # ==================================================================
    # build tasks
    # ==================================================================
    def _sept_clear_tasks(self, sept_id):
        rows = [{"task_id": tid, "status": TASK_READY if tid == 1001 else TASK_WAIT, "progress": 0}
                for tid in GAME.sept_task_order]
        self._sq("DELETE FROM sept_tasks WHERE sept_id=?", (sept_id,))
        for t in rows:
            self._sq("INSERT INTO sept_tasks(sept_id, task_id, status, progress) VALUES(?,?,?,?)",
                     (sept_id, t["task_id"], t["status"], t["progress"]))

    def _sept_init_tasks(self, sept_id):
        self._sept_clear_tasks(sept_id)

    def _sept_task_rows(self, sept_id):
        rows = self._sq("SELECT * FROM sept_tasks WHERE sept_id=? ORDER BY task_id", (sept_id,), fetch="all")
        by_id = {r["task_id"]: r for r in rows}
        out = []
        for tid in GAME.sept_task_order:
            r = by_id.get(tid)
            if r:
                out.append(r)
        return out

    def _sept_open_next_task(self, sept_id, level):
        tasks = {r["task_id"]: r for r in self._sept_task_rows(sept_id)}
        for tid in GAME.sept_task_order:
            t = GAME.sept_tasks.get(tid) or {}
            row = tasks.get(tid)
            if not row or row["status"] != TASK_WAIT:
                continue
            front = int(t.get("front_sept_task_id", 0) or 0)
            if front and (front not in tasks or tasks[front]["status"] != TASK_DONE):
                continue
            if int(t.get("open_level", 1) or 1) > int(level or 1):
                continue
            self._sq("UPDATE sept_tasks SET status=? WHERE sept_id=? AND task_id=?", (TASK_READY, sept_id, tid))
            return tid
        return 0

    def on_GetSeptTask(self, req):
        if not self.require_role():
            return
        g, _m = self._sept_pair()
        if not g:
            self.send("GetSeptTask", {"ret": RET_OK, "septTask": []})
            return
        self.send("GetSeptTask", {"ret": RET_OK, "septTask": [
            {"id": t["task_id"], "status": t["status"], "progress": t["progress"]}
            for t in self._sept_task_rows(g["id"])]})

    def on_ExecuteSeptTask(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("id", 0) or 0)
        g, m = self._sept_pair()
        cfg = GAME.sept_tasks.get(tid)
        if not g or not cfg:
            self.send("ExecuteSeptTask", {"ret": RET_ERROR, "id": tid, "progress": 0})
            return
        row = self._sq("SELECT * FROM sept_tasks WHERE sept_id=? AND task_id=?", (g["id"], tid), fetch="one")
        if not row or row["status"] == TASK_DONE:
            self.send("ExecuteSeptTask", {"ret": RET_ERROR, "id": tid, "progress": row["progress"] if row else 0})
            return
        if g["state"] in (2, 3):
            self.send("ExecuteSeptTask", {"ret": RET_IN_WAR, "id": tid, "progress": row["progress"]})
            return
        if int(cfg.get("open_level", 1) or 1) > int(g["level"] or 1):
            self.send("ExecuteSeptTask", {"ret": RET_SEPT_LEVEL_LOW, "id": tid, "progress": row["progress"]})
            return
        if row["status"] != TASK_READY:
            self.send("ExecuteSeptTask", {"ret": RET_ERROR, "id": tid, "progress": row["progress"]})
            return
        cost_energy = int(cfg.get("consumption_val", 0) or 0)
        if cost_energy > 0 and int(r["energy"] or 0) < cost_energy:
            self.send("ExecuteSeptTask", {"ret": RET_NO_ENERGY, "id": tid, "progress": row["progress"]})
            return
        ctype = int(cfg.get("complete_type", 1) or 1)
        progress = int(row["progress"] or 0)
        extra = {}
        if ctype == 1:
            step = 100 // max(1, int(cfg.get("complete_val", 10) or 10))
            progress = min(100, progress + step)
            won = progress >= 100
        else:
            monster_id = int(cfg.get("complete_val", 0) or 0)
            own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
            opp_role, opp_knights, opp_atk, opp_def = combat.monster_battle_side(monster_id)
            won = combat.decide_win(own_atk, own_def, opp_atk, opp_def, 1)
            progress = 100 if won else 0
            extra = {"own": own_role, "opponent": opp_role, "ownKnight": own_knights,
                     "opponentKnight": opp_knights}
        if won:
            self._sq("UPDATE sept_tasks SET status=?, progress=? WHERE sept_id=? AND task_id=?",
                     (TASK_DONE, 100, g["id"], tid))
        else:
            self._sq("UPDATE sept_tasks SET progress=? WHERE sept_id=? AND task_id=?", (progress, g["id"], tid))
        # consume energy + awards
        if cost_energy > 0:
            self.store.update_role_fields(self.role_id, energy=max(0, int(r["energy"] or 0) - cost_energy))
        contribute = money = 0
        a1t = int(cfg.get("award_type_1", 0) or 0)
        a1v = int(cfg.get("award_val_1", 0) or 0)
        if a1t == 1 and a1v:
            contribute = a1v
            self._sq("UPDATE septs SET contribute=contribute+? WHERE id=?", (a1v, g["id"]))
        a2t = int(cfg.get("award_type_2", 0) or 0)
        a2v = int(cfg.get("award_val_2", 0) or 0)
        if a2t == 2 and a2v:
            money = a2v
            rewards.grant_silver(self.store, self.role_id, a2v)
        a3t = int(cfg.get("award_type_3", 0) or 0)
        a3v = int(cfg.get("award_val_3", 0) or 0)
        if a3t == 3 and a3v:
            self._sq("UPDATE sept_members SET contribute=contribute+?, exploit=exploit+? WHERE role_id=?",
                     (a3v, a3v, self.role_id))
        if won:
            self._sept_open_next_task(g["id"], int(g["level"] or 1))
            self._sept_push_tasks(g["id"])
        self.send_role()
        self._sept_push_guild(g["id"])
        resp = {"ret": RET_OK, "id": tid, "progress": progress, "contribute": contribute,
                "additionalContribute": 0, "money": money, "additionalMoney": 0, "equipMoney": 0}
        resp.update(extra)
        self.send("ExecuteSeptTask", resp)

    def on_GetResetSeptTaskPrice(self, req):
        self.send("GetResetSeptTaskPrice", {"ret": RET_OK, "gold": RESET_TASK_GOLD})

    def on_ResetSeptTask(self, req):
        r = self.require_role()
        if not r:
            return
        g, m = self._sept_pair()
        if not g or not self._sept_has_power(m["position"], 9):
            self.send("ResetSeptTask", {"ret": RET_ERROR})
            return
        if not self.store.spend_gold(self.role_id, RESET_TASK_GOLD):
            self.send("ResetSeptTask", {"ret": RET_NO_GOLD})
            return
        self._sept_clear_tasks(g["id"])
        self._sq("UPDATE sept_members SET refresh_task=1 WHERE sept_id=?", (g["id"],))
        op_name = self._sept_role_name(self.role_id)
        self._sept_event(g["id"], 40010, [op_name])
        self.send("ResetSeptTask", {"ret": RET_OK})
        self.send_role()
        for x in self._sept_members(g["id"]):
            self.push_role(x["role_id"], "ResetSeptTaskNotify", {"name": op_name})
        self._sept_push_tasks(g["id"])
        self._sept_push_guild(g["id"])

    def on_MemberResetSeptTask(self, req):
        if not self.require_role():
            return
        g, m = self._sept_pair()
        if not g or not m.get("refresh_task"):
            self.send("MemberResetSeptTask", {"ret": RET_REPEAT})
            return
        self._sq("UPDATE sept_members SET refresh_task=0 WHERE role_id=?", (self.role_id,))
        self.send("MemberResetSeptTask", {"ret": RET_OK})
        self._sept_push_role(self.role_id)
        tasks = self._sept_task_rows(g["id"])
        self.send("SetSeptTask", {"septTask": [{"id": t["task_id"], "status": t["status"],
                                                "progress": t["progress"]} for t in tasks]})

    def on_GetSeptEventList(self, req):
        if not self.require_role():
            return
        begin = int(req.get("startIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 10) or begin + 10)
        g, _m = self._sept_pair()
        if not g:
            self.send("GetSeptEventList", {"ret": RET_ERROR, "startIndex": begin, "endIndex": begin,
                                           "isEnd": True, "list": []})
            return
        total = self._sq("SELECT COUNT(*) AS n FROM sept_events WHERE sept_id=?", (g["id"],), fetch="one")["n"]
        limit = max(1, min(50, end - begin)) if end > begin else 10
        rows = self._sq("SELECT * FROM sept_events WHERE sept_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
                        (g["id"], limit, begin), fetch="all")
        out = []
        for e in rows:
            try:
                info = json.loads(e["info"] or "[]")
            except (TypeError, ValueError):
                info = []
            out.append({"type": e["type"], "time": e["time"], "info": [str(x) for x in info]})
        self.send("GetSeptEventList", {"ret": RET_OK, "startIndex": begin,
                                       "endIndex": begin + len(out),
                                       "isEnd": begin + len(out) >= int(total), "list": out})

    # ==================================================================
    # guild war
    # ==================================================================
    def _sept_war_members(self, sept_id):
        return self._sept_members(sept_id)

    def _sept_office_member(self, sept_id, seq):
        members = self._sept_members(sept_id)
        want = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}.get(int(seq), 0)
        for m in members:
            if m["position"] == want:
                return m
        return None

    def _sept_end_war(self, att, dfn, attacker_won):
        now = int(time.time())
        att_lv = GAME.sept_levels.get(int(att["level"] or 1)) or {}
        dfn_lv = GAME.sept_levels.get(int(dfn["level"] or 1)) or {}
        war_c = int(dfn_lv.get("war_contribute", 70) or 70)
        att_gain = war_c if attacker_won else max(1, war_c // 5)
        dfn_gain = max(1, war_c // 5) if attacker_won else int(att_lv.get("war_contribute", 70) or 70)
        self._sq("UPDATE septs SET contribute=contribute+?, state=1, battle_time=0, battle_target=0 WHERE id=?",
                 (att_gain, att["id"]))
        self._sq("UPDATE septs SET contribute=contribute+?, state=1, battle_time=0, battle_target=0 WHERE id=?",
                 (dfn_gain, dfn["id"]))
        self._sq("DELETE FROM sept_battle_points WHERE sept_id IN (?,?)", (att["id"], dfn["id"]))
        self._sept_event(att["id"], 40001 if attacker_won else 40002, [dfn["name"], str(att_gain)])
        self._sept_event(dfn["id"], 40004 if attacker_won else 40003, [att["name"], str(dfn_gain)])
        att2 = self._sept_row(att["id"]) or att
        dfn2 = self._sept_row(dfn["id"]) or dfn
        self._sept_push_guild(att["id"])
        self._sept_push_guild(dfn["id"])
        for m in self._sept_war_members(att["id"]):
            self.push_role(m["role_id"], "SeptBattleEnd", {"ret": RET_OK, "id": dfn2["id"], "name": dfn2["name"],
                                                            "contribute": att_gain, "result": bool(attacker_won)})
        for m in self._sept_war_members(dfn["id"]):
            self.push_role(m["role_id"], "SeptBattleEnd", {"ret": RET_OK, "id": att2["id"], "name": att2["name"],
                                                            "contribute": dfn_gain, "result": not bool(attacker_won)})
        log.info("sept war ended att=%s def=%s attacker_won=%s", att["id"], dfn["id"], attacker_won)

    def _sept_war_tick(self):
        now = int(time.time())
        rows = self._sq("SELECT * FROM septs WHERE state IN (2,3) AND battle_time>0 AND battle_time<=?",
                        (now - WAR_DURATION,), fetch="all")
        for g in rows:
            if g["state"] != 2:
                continue
            dfn = self._sept_row(g["battle_target"])
            if not dfn or dfn["state"] != 3 or dfn["battle_target"] != g["id"]:
                self._sq("UPDATE septs SET state=1, battle_time=0, battle_target=0 WHERE id=?", (g["id"],))
                if dfn:
                    self._sq("UPDATE septs SET state=1, battle_time=0, battle_target=0 WHERE id=?", (dfn["id"],))
                continue
            cap = self._sq("SELECT COUNT(*) AS n FROM sept_battle_points WHERE sept_id=? AND captured=1",
                           (g["id"],), fetch="one")["n"]
            self._sept_end_war(g, dfn, int(cap or 0) >= 5)

    def _sept_my_war_guild(self):
        g, m = self._sept_pair()
        if not g:
            return None, None
        self._sept_war_tick()
        g = self._sept_row(g["id"])
        m = self._sept_member()
        return g, m

    def on_GetSeptBattleMoney(self, req):
        self.send("GetSeptBattleMoney", {"ret": RET_OK,
                                         "money": {"type": 2, "value": int(GAME.sept_cfg.get("battlemoney", 200) or 200)}})

    def on_SeptBattlePreview(self, req):
        rid = int(req.get("id", 0) or 0)
        target = self._sept_row(rid)
        if not target:
            self.send("SeptBattlePreview", {"ret": RET_NOT_FIND_SEPT, "id": rid, "name": "",
                                            "winCon": 0, "lostCon": 0})
            return
        lv = GAME.sept_levels.get(int(target["level"] or 1)) or {}
        self.send("SeptBattlePreview", {"ret": RET_OK, "id": rid, "name": target["name"],
                                        "winCon": int(lv.get("war_contribute", 70) or 70),
                                        "lostCon": int(lv.get("war_member_contribute", 7) or 7)})

    def on_SeptBattleApply(self, req):
        r = self.require_role()
        if not r:
            return
        g, m = self._sept_my_war_guild()
        tid = int(req.get("id", 0) or 0)
        if not g:
            self.send("SeptBattleApply", {"ret": RET_HAS_SEPT})
            return
        if not self._sept_has_power(m["position"], 11):
            self.send("SeptBattleApply", {"ret": RET_ERROR})
            return
        if g["state"] != 1:
            self.send("SeptBattleApply", {"ret": RET_IN_WAR})
            return
        target = self._sept_row(tid)
        if not target or tid == g["id"]:
            self.send("SeptBattleApply", {"ret": RET_NOT_FIND_SEPT})
            return
        if target["state"] != 1:
            self.send("SeptBattleApply", {"ret": RET_IN_WAR})
            return
        fee = int(GAME.sept_cfg.get("battlemoney", 200) or 200)
        if int(r["unsafe_money"] or 0) + int(r["safe_money"] or 0) < fee:
            self.send("SeptBattleApply", {"ret": RET_NO_SILVER})
            return
        take_unsafe = min(int(r["unsafe_money"] or 0), fee)
        self.store.update_role_fields(self.role_id, unsafe_money=int(r["unsafe_money"] or 0) - take_unsafe,
                                      safe_money=int(r["safe_money"] or 0) - (fee - take_unsafe))
        now = int(time.time())
        self._sq("UPDATE septs SET state=2, battle_time=?, battle_target=? WHERE id=?", (now, tid, g["id"]))
        self._sq("UPDATE septs SET state=3, battle_time=?, battle_target=? WHERE id=?", (now, g["id"], tid))
        self._sq("DELETE FROM sept_battle_points WHERE sept_id IN (?,?)", (g["id"], tid))
        for gid in (g["id"], tid):
            for seq in range(1, 6):
                self._sq("INSERT OR REPLACE INTO sept_battle_points(sept_id, seq, captured) VALUES(?,?,0)",
                         (gid, seq))
        self._sept_event(g["id"], 40019, [target["name"]])
        self._sept_event(tid, 40019, [g["name"]])
        self.send("SeptBattleApply", {"ret": RET_OK})
        self.send_role()
        self._sept_push_guild(g["id"])
        self._sept_push_guild(tid)
        for x in self._sept_war_members(tid):
            self.push_role(x["role_id"], "SeptBattleNotify", {"id": g["id"], "name": target["name"]})
        log.info("sept war start att=%s def=%s", g["id"], tid)

    def on_SeptBattlePoint(self, req):
        if not self.require_role():
            return
        rid = int(req.get("id", 0) or 0)
        g, m = self._sept_my_war_guild()
        if not g:
            self.send("SeptBattlePoint", {"ret": RET_HAS_SEPT, "id": 0, "name": "", "info": []})
            return
        if rid == 0:
            target = self._sept_row(g["battle_target"]) if g["state"] == 2 else None
            point_gid = g["id"]            # captured flags recorded on attacker guild rows
            if not target:
                target = g
                point_gid = g["id"]
        else:
            target = self._sept_row(rid) or g
            point_gid = target["id"]
        caps = {x["seq"]: x["captured"] for x in self._sq(
            "SELECT * FROM sept_battle_points WHERE sept_id=?", (point_gid,), fetch="all")}
        lv = GAME.sept_levels.get(int(target["level"] or 1)) or {}
        info = []
        for seq in range(1, 6):
            d = self._sept_office_member(target["id"], seq)
            role_level = 0
            if d:
                rr = self.store.get_role(d["role_id"])
                role_level = rr["level"] if rr else 1
            info.append({"seq": seq, "id": d["role_id"] if d else 0,
                         "name": (d.get("role_name") or "") if d else "",
                         "level": role_level, "state": bool(caps.get(seq, 0)),
                         "exploit": int(lv.get("war_member_exploit", 7) or 7),
                         "contribute": int(lv.get("war_member_contribute", 7) or 7)})
        self.send("SeptBattlePoint", {"ret": RET_OK, "id": target["id"], "name": target["name"], "info": info})

    def on_SeptBattleChallenge(self, req):
        r = self.require_role()
        if not r:
            return
        seq = int(req.get("seq", 0) or 0)
        g, m = self._sept_my_war_guild()
        base = {"ret": RET_ERROR, "isWinning": False, "contribute": 0, "exploit": 0, "isOwnOffensive": True,
                "isEmptyPoint": False, "seq": seq, "ownRole": {"id": r["id"], "name": r["name"], "level": r["level"],
                                                               "attack": 0, "defend": 0},
                "opponentRole": {"id": 0, "name": "", "level": 1, "attack": 0, "defend": 0},
                "ownKnight": [], "opponentKnight": []}
        if not g or g["state"] != 2:
            self.send("SeptBattleChallenge", base)
            return
        target = self._sept_row(g["battle_target"])
        now = int(time.time())
        if not target or target["state"] != 3 or not (1 <= seq <= 5):
            self.send("SeptBattleChallenge", dict(base, ret=RET_IN_WAR))
            return
        if now - int(g["battle_time"] or 0) >= WAR_DURATION:
            self._sept_war_tick()
            self.send("SeptBattleChallenge", dict(base, ret=RET_IN_WAR))
            return
        pts = {x["seq"]: x["captured"] for x in self._sq(
            "SELECT * FROM sept_battle_points WHERE sept_id=?", (g["id"],), fetch="all")}
        if pts.get(seq):
            self.send("SeptBattleChallenge", dict(base, ret=RET_WAR_ALREADY_CAPTURED))
            return
        if any(v for k, v in pts.items() if k != seq):
            self.send("SeptBattleChallenge", dict(base, ret=RET_WAR_NO_CD))
            return
        cd = self._sq("SELECT last_challenge FROM sept_member_cd WHERE role_id=?", (self.role_id,), fetch="one")
        if cd and now < int(cd["last_challenge"] or 0) + 60:
            self.send("SeptBattleChallenge", dict(base, ret=RET_WAR_NO_CD))
            return
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        defender = self._sept_office_member(target["id"], seq)
        def_role = self.store.get_role(defender["role_id"]) if defender else None
        lv_att = GAME.sept_levels.get(int(g["level"] or 1)) or {}
        lv_def = GAME.sept_levels.get(int(target["level"] or 1)) or {}
        empty = def_role is None
        if empty:
            win = True
            opp_role = {"id": 0, "name": "", "level": 1, "attack": 0, "defend": 0}
            opp_knights = own_knights
        else:
            opp_role, opp_knights, opp_atk, opp_def = combat.own_battle_side(self.store, def_role)
            if not opp_knights:
                opp_knights = list(own_knights)
            win = combat.decide_win(own_atk, own_def, opp_atk, opp_def, 1)
        if not own_knights:
            own_knights = list(opp_knights)
        contribute = exploit = 0
        if win:
            contribute = int(lv_def.get("war_member_contribute", 7) or 7)
            exploit = int(lv_def.get("war_member_exploit", 7) or 7)
            self._sq("UPDATE sept_battle_points SET captured=1 WHERE sept_id=? AND seq=?", (g["id"], seq))
            self._sq("UPDATE sept_battle_points SET captured=1 WHERE sept_id=? AND seq=?", (target["id"], seq))
            self._sq("UPDATE sept_members SET contribute=contribute+?, exploit=exploit+? WHERE role_id=?",
                     (contribute, exploit, self.role_id))
            for x in self._sept_war_members(g["id"]):
                self.push_role(x["role_id"], "AttSeptChallengeNotify",
                               {"position": m["position"], "name": r["name"], "septName": target["name"],
                                "seq": seq})
            for x in self._sept_war_members(target["id"]):
                self.push_role(x["role_id"], "DefSeptChallengeNotify",
                               {"seq": seq, "septName": g["name"], "position": m["position"], "name": r["name"]})
        self._sq("INSERT OR REPLACE INTO sept_member_cd(role_id, last_challenge) VALUES(?,?)", (self.role_id, now))
        self.send("SeptBattleChallenge", {"ret": RET_OK, "isWinning": bool(win), "contribute": contribute,
                                          "exploit": exploit, "isOwnOffensive": True, "isEmptyPoint": bool(empty),
                                          "ownRole": own_role, "opponentRole": opp_role,
                                          "ownKnight": own_knights, "opponentKnight": opp_knights, "seq": seq})
        self._sept_push_guild(g["id"])
        if win:
            cap = self._sq("SELECT COUNT(*) AS n FROM sept_battle_points WHERE sept_id=? AND captured=1",
                           (g["id"],), fetch="one")["n"]
            if int(cap or 0) >= 5:
                self._sept_end_war(g, target, True)

    # ==================================================================
    # guild monster (共御外敌)
    # ==================================================================
    def _sept_monster_row(self, sept_id):
        today = GAME.day_index()
        row = self._sq("SELECT * FROM sept_monsters WHERE sept_id=?", (sept_id,), fetch="one")
        if not row:
            self._sq("INSERT OR REPLACE INTO sept_monsters(sept_id, cleared_level, finish_count, sum_count, "
                     "has_buf, day, buf_day) VALUES(?,0,0,?,0,?,0)", (sept_id, MONSTER_DAILY_COUNT, today))
            row = self._sq("SELECT * FROM sept_monsters WHERE sept_id=?", (sept_id,), fetch="one")
        changed = False
        if int(row["day"] or 0) != today:
            row["day"] = today
            row["finish_count"] = 0
            changed = True
        if int(row["buf_day"] or 0) != today:
            row["buf_day"] = today
            row["has_buf"] = 0
            changed = True
        if changed:
            self._sq("UPDATE sept_monsters SET day=?, finish_count=?, buf_day=?, has_buf=? WHERE sept_id=?",
                     (row["day"], row["finish_count"], row["buf_day"], row["has_buf"], sept_id))
        return row

    def on_GetSeptMonsterInfo(self, req):
        if not self.require_role():
            return
        g, _m = self._sept_pair()
        if not g:
            self.send("GetSeptMonsterInfo", {"ret": RET_OK, "highestLevel": 0, "currentLevel": 0,
                                             "finishCount": 0, "sumCount": MONSTER_DAILY_COUNT,
                                             "hasBuf": False, "currentMonsterCount": 0})
            return
        row = self._sept_monster_row(g["id"])
        self.send("GetSeptMonsterInfo", {"ret": RET_OK, "highestLevel": row["cleared_level"],
                                         "currentLevel": row["cleared_level"],
                                         "finishCount": row["finish_count"], "sumCount": row["sum_count"],
                                         "hasBuf": bool(row["has_buf"]), "currentMonsterCount": 0})

    def on_AttackSeptMonster(self, req):
        r = self.require_role()
        if not r:
            return
        lvl = int(req.get("level", 0) or 0)
        g, _m = self._sept_pair()
        base = {"ret": RET_ERROR, "isOwnOffensive": True, "isWinning": False, "currentLevel": 0,
                "ownRole": {"id": r["id"], "name": r["name"], "level": r["level"], "attack": 0, "defend": 0},
                "opponent": {"id": 0, "name": "", "level": 1, "attack": 0, "defend": 0},
                "ownKnight": [], "opponentKnight": []}
        if not g:
            self.send("AttackSeptMonster", dict(base, ret=RET_HAS_SEPT))
            return
        row = self._sept_monster_row(g["id"])
        mission = lvl + 1
        inv = GAME.invaders.get(mission)
        if not inv:
            self.send("AttackSeptMonster", dict(base, ret=RET_MONSTER_ALL_CLEAR, currentLevel=row["cleared_level"]))
            return
        if int(inv.get("sept_level", 0) or 0) > int(g["level"] or 1):
            self.send("AttackSeptMonster", dict(base, ret=RET_SEPT_LEVEL_LOW, currentLevel=row["cleared_level"]))
            return
        if mission != int(row["cleared_level"] or 0) + 1:
            self.send("AttackSeptMonster", dict(base, ret=RET_MONSTER_CURRENT, currentLevel=row["cleared_level"]))
            return
        if int(row["finish_count"] or 0) >= int(row["sum_count"] or MONSTER_DAILY_COUNT):
            self.send("AttackSeptMonster", dict(base, ret=RET_MONSTER_FINISH, currentLevel=row["cleared_level"]))
            return
        cost = int(inv.get("consumption_val", 0) or 0)
        if int(r["physical"] or 0) < cost:
            self.send("AttackSeptMonster", dict(base, ret=RET_NO_PHYSICAL, currentLevel=row["cleared_level"]))
            return
        if cost > 0:
            self.store.add_physical(self.role_id, -cost)
        monster_id = int(inv.get("complete_val", 0) or 0)
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        opp_role, opp_knights, opp_atk, opp_def = combat.monster_battle_side(monster_id)
        win = combat.decide_win(own_atk, own_def, opp_atk, opp_def, 1)
        cleared = int(row["cleared_level"] or 0)
        finish = int(row["finish_count"] or 0) + 1
        if win:
            cleared += 1
        self._sq("UPDATE sept_monsters SET cleared_level=?, finish_count=? WHERE sept_id=?",
                 (cleared, finish, g["id"]))
        if win:
            has_buf = bool(row["has_buf"])
            a1t = int(inv.get("award_type_1", 0) or 0)
            a1v = int(inv.get("award_val_1", 0) or 0)
            t1 = int(inv.get("type_val_1", 0) or 0)
            if a1t == 1 and a1v:
                rewards.grant_silver(self.store, self.role_id, a1v)
            elif a1t == 5 and t1 in GAME.items and a1v:
                rewards.grant_item(self.store, self.role_id, t1, a1v)
            a2t = int(inv.get("award_type_2", 0) or 0)
            a2v = int(inv.get("award_val_2", 0) or 0)
            if a2t == 2 and a2v:
                self._sq("UPDATE septs SET contribute=contribute+? WHERE id=?", (a2v, g["id"]))
            a3t = int(inv.get("award_type_3", 0) or 0)
            a3v = int(inv.get("award_val_3", 0) or 0)
            if a3t == 4 and a3v:
                gain = a3v * 3 // 2 if has_buf else a3v
                try:
                    cur = int(self.store.kv_get(self.role_id, "sept_soul", 0) or 0)
                except (TypeError, ValueError):
                    cur = 0
                self.store.kv_set(self.role_id, "sept_soul", cur + gain)
        self.send_role()
        self.send_items()
        self._sept_push_guild(g["id"])
        self.send("AttackSeptMonster", {"ret": RET_OK, "isOwnOffensive": True, "ownRole": own_role,
                                        "opponent": opp_role, "ownKnight": own_knights,
                                        "opponentKnight": opp_knights, "isWinning": bool(win),
                                        "currentLevel": cleared})

    def on_BuySeptSoulBuf(self, req):
        if not self.require_role():
            return
        g, _m = self._sept_pair()
        if not g:
            self.send("BuySeptSoulBuf", {"ret": RET_HAS_SEPT})
            return
        row = self._sept_monster_row(g["id"])
        if row["has_buf"]:
            self.send("BuySeptSoulBuf", {"ret": RET_REPEAT})
            return
        if not self.store.spend_gold(self.role_id, MONSTER_BUF_GOLD):
            self.send("BuySeptSoulBuf", {"ret": RET_NO_GOLD})
            return
        self._sq("UPDATE sept_monsters SET has_buf=1, buf_day=? WHERE sept_id=?", (GAME.day_index(), g["id"]))
        self.send_role()
        self.send("BuySeptSoulBuf", {"ret": RET_OK})

    # ==================================================================
    # adjacent helpers (soul, grade rank, help)
    # ==================================================================
    def on_GetSoul(self, req):
        if not self.require_role():
            self.send("GetSoul", {"value": 0})
            return
        try:
            val = int(self.store.kv_get(self.role_id, "sept_soul", 0) or 0)
        except (TypeError, ValueError):
            val = 0
        self.send("GetSoul", {"value": val})

    def on_RequestSeptMemHelp(self, req):
        self.send("RequestSeptMemHelp", {"ret": RET_OK})

    def on_GetSeptGradeRank(self, req):
        rows = self._sq("SELECT * FROM septs ORDER BY contribute DESC, id ASC LIMIT 50", fetch="all")
        out = []
        for g in rows:
            out.append({"septName": g["name"], "septLevel": max(1, min(12, int(g["level"] or 1))),
                        "masterName": self._sept_role_name(g["master_id"]),
                        "septSize": self._sept_member_count(g["id"]),
                        "septContribute": g["contribute"], "septId": g["id"]})
        self.send("GetSeptGradeRank", {"ret": RET_OK, "ranks": out})

    def _sept_grant_remaining(self):
        g, _m = self._sept_pair()
        if not g or not g["grant_time"]:
            return 0
        return max(0, int(g["grant_time"]) + GRANT_COOLDOWN - int(time.time()))
