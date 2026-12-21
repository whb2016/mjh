# -*- coding: utf-8 -*-
"""World boss (江湖BOSS): daily window, attacks, ranking, cooldown, settlement and rewards."""
import json
import logging
import re
import time

from mjdata import GAME
import combat
import rewards

log = logging.getLogger("mj.worldboss")

RET_OK = 0
RET_ERROR = 1
RET_NO_GOLD = 10005
RET_NO_TARGET = 10008
RET_MAX_ATTACK_COUNT = 10009
RET_LEVEL = 10012
RET_WORLD_BOSS_CLOSED = 10072
RET_WORLD_BOSS_CD = 10073

DEFAULT_START = "10:00"
DEFAULT_DURATION = 50400       # 10:00 - 24:00
DEFAULT_HP = 300
DEFAULT_CD = 30
DEFAULT_KILL_BONUS = 5000
RANK_NPCS = (("风清扬", 3200), ("令狐冲", 1800), ("郭靖", 900))


def _parse_hhmm(text):
    try:
        h, m = str(text).split(":")[:2]
        return int(h) * 3600 + int(m) * 60
    except (TypeError, ValueError):
        return 10 * 3600


class WorldBossMixin(object):
    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _wb_cfg(self, key, default):
        cfg = getattr(self, "cfg", None) or {}
        val = cfg.get(key, default)
        return default if val is None else val

    def _wb_today(self):
        return GAME.day_index()

    def _wb_window(self):
        now = int(time.time())
        shifted = now + 8 * 3600
        day_start = shifted - (shifted % 86400) - 8 * 3600
        start_secs = _parse_hhmm(self._wb_cfg("worldboss_start", DEFAULT_START))
        dur = int(self._wb_cfg("worldboss_duration", DEFAULT_DURATION) or DEFAULT_DURATION)
        return day_start + start_secs, day_start + start_secs + dur

    def _wb_boss_id(self):
        day = self._wb_today()
        bid = int(self._wb_cfg("worldboss_boss", 0) or 0)
        if bid in GAME.boss_info:
            return bid
        ids = sorted(GAME.boss_info) or [1]
        return ids[day % len(ids)]

    def _wb_sq(self, sql, args=(), fetch=None):
        cur = self.store.db.execute(sql, args)
        rows = cur.fetchall()
        if fetch == "one":
            return dict(rows[0]) if rows else None
        if fetch == "all":
            return [dict(r) for r in rows]
        self.store._commit()
        return cur

    def _wb_row(self, create=True):
        day = self._wb_today()
        row = self._wb_sq("SELECT * FROM world_boss WHERE day=?", (day,), fetch="one")
        if row or not create:
            return row
        start, end = self._wb_window()
        hp_max = int(self._wb_cfg("worldboss_hp", DEFAULT_HP) or DEFAULT_HP)
        self._wb_sq("INSERT OR IGNORE INTO world_boss(day, boss_id, hp, hp_max, start_time, end_time, ended) "
                    "VALUES(?,?,?,?,?,?,0)", (day, self._wb_boss_id(), hp_max, hp_max, start, end))
        return self._wb_sq("SELECT * FROM world_boss WHERE day=?", (day,), fetch="one")

    def _wb_kv_int(self, key, default=0):
        try:
            v = self.store.kv_get(self.role_id, key, None)
            return int(v) if v not in (None, "") else default
        except (TypeError, ValueError):
            return default

    def _wb_role_state(self, role_id=None):
        """Returns (score, used, cd_until, day) resetting per-role state on a new day."""
        rid = self.role_id if role_id is None else role_id
        today = self._wb_today()
        day = self._wb_kv_int("wb_day", -1)
        if day != today:
            # keep last session's rank/score for the page; reset live counters
            old_score = self._wb_kv_int("wb_score", 0)
            if old_score and self._wb_kv_int("wb_score_last", -1) < 0:
                self.store.kv_set(rid, "wb_score_last", old_score)
            self.store.kv_set(rid, "wb_day", today)
            self.store.kv_set(rid, "wb_score", 0)
            self.store.kv_set(rid, "wb_used", 0)
            self.store.kv_set(rid, "wb_cd_until", 0)
            return 0, 0, 0, today
        return (self._wb_kv_int("wb_score", 0), self._wb_kv_int("wb_used", 0),
                self._wb_kv_int("wb_cd_until", 0), day)

    def _wb_reward_from_text(self, text):
        text = str(text or "")
        m = re.search(r"(\d+)\s*合成石", text)
        if m:
            return [{"type": 5, "value": 113, "size": int(m.group(1))}]
        m = re.search(r"(\d+)\s*银两", text)
        if m:
            return [{"type": 2, "value": 0, "size": int(m.group(1))}]
        m = re.search(r"(\d+)\s*元宝", text)
        if m:
            return [{"type": 1, "value": 0, "size": int(m.group(1))}]
        m = re.search(r"(\d+)\s*转生丹", text)
        if m:
            return [{"type": 5, "value": 109, "size": int(m.group(1))}]
        m = re.search(r"(\d+)\s*造化丹", text)
        if m:
            return [{"type": 5, "value": 115, "size": int(m.group(1))}]
        return []

    def _wb_reward_row(self, boss_id, btype, value):
        rows = [r for r in GAME.boss_rewards if int(r.get("relevance_boss_id", 0) or 0) == int(boss_id)]
        if not rows:
            rows = [r for r in GAME.boss_rewards if int(r.get("relevance_boss_id", 0) or 0) == 0]
        cand = [r for r in rows if int(r.get("btype", 0) or 0) == btype]
        if btype == 3:
            return cand[0] if cand else None
        if btype == 1:
            for r in cand:
                if int(r.get("btype_value_A", 0) or 0) <= value <= int(r.get("btype_value_B", 0) or 0):
                    return r
            return None
        if btype == 2:
            best = None
            for r in sorted(cand, key=lambda x: int(x.get("btype_value_A", 0) or 0)):
                if value >= int(r.get("btype_value_A", 0) or 0):
                    best = r
            return best
        return None

    def _wb_settle(self, row, killer_name="", killer_role=0):
        """Finalises the day's session: ranks, rewards, resets. Returns True if it settled now."""
        if not row or int(row["ended"] or 0):
            return False
        day = int(row["day"])
        boss_id = int(row["boss_id"] or 1)
        self._wb_sq("UPDATE world_boss SET ended=1 WHERE day=?", (day,))
        rows = self._wb_sq(
            "SELECT k.role_id AS role_id, CAST(k.value AS INTEGER) AS score, r.name AS name "
            "FROM kv k JOIN roles r ON r.id = k.role_id "
            "WHERE k.key='wb_score' AND EXISTS(SELECT 1 FROM kv d WHERE d.role_id=k.role_id AND d.key='wb_day' "
            "AND d.value=?) AND CAST(k.value AS INTEGER) > 0 ORDER BY score DESC, k.role_id ASC", (str(day),),
            fetch="all")
        top = [{"name": x["name"], "role_id": x["role_id"], "score": x["score"]} for x in rows]
        top_names = [x["name"] for x in top[:3]]
        if not killer_name and top:
            killer_name = ""
        self._wb_sq("UPDATE world_boss SET killer_name=?, killer_role=?, top_json=? WHERE day=?",
                    (killer_name, int(killer_role or 0), json.dumps(top, ensure_ascii=False), day))
        item_totals = {}
        for idx, x in enumerate(top):
            rank = idx + 1
            rw = []
            if rank <= 10:
                r = self._wb_reward_row(boss_id, 1, rank)
                if r:
                    rw.extend(self._wb_reward_from_text(r.get("instuction")))
            r2 = self._wb_reward_row(boss_id, 2, int(x["score"] or 0))
            if r2:
                rw.extend(self._wb_reward_from_text(r2.get("instuction")))
            if killer_role and x["role_id"] == killer_role:
                r3 = self._wb_reward_row(boss_id, 3, 0)
                if r3:
                    rw.extend(self._wb_reward_from_text(r3.get("instuction")))
            # merge into <= 4 entries
            merged = []
            for e in rw:
                hit = None
                for m in merged:
                    if m["type"] == e["type"] and m["value"] == e["value"]:
                        hit = m
                        break
                if hit:
                    hit["size"] += e["size"]
                else:
                    merged.append(dict(e))
            rid = x["role_id"]
            self.store.kv_set(rid, "wb_last_day", day)
            self.store.kv_set(rid, "wb_rank", rank if rank <= 10 else 0)
            self.store.kv_set(rid, "wb_score_last", int(x["score"] or 0))
            self.store.kv_set(rid, "wb_rewards", json.dumps(merged[:4], ensure_ascii=False))
            self.store.kv_set(rid, "wb_score", 0)
            self.store.kv_set(rid, "wb_used", 0)
            self.store.kv_set(rid, "wb_cd_until", 0)
        log.info("world boss day=%s boss=%s settled killer=%r top=%s", day, boss_id, killer_name, top[:3])
        try:
            self.broadcast("WorldBossEndNotify", {})
        except Exception:
            pass
        return True

    def _wb_check_end(self):
        row = self._wb_row()
        if not row or int(row["ended"] or 0):
            return row
        now = int(time.time())
        if int(row["hp"] or 0) <= 0 or now >= int(row["end_time"] or 0):
            self._wb_settle(row, row.get("killer_name") or "", row.get("killer_role") or 0)
            row = self._wb_row()
        return row

    def _wb_is_open(self, row):
        now = int(time.time())
        return (row and not int(row["ended"] or 0) and int(row["hp"] or 0) > 0
                and int(row["start_time"] or 0) <= now < int(row["end_time"] or 0))

    def _wb_boss_side(self, row):
        boss = GAME.boss_info.get(int(row["boss_id"] or 1)) or GAME.boss_info.get(1) or {}
        monster_id = int(boss.get("monster_id", 0) or 10001)
        role, knights, _a, _d = combat.monster_battle_side(monster_id)
        if not knights:
            kid = 4000101 if 4000101 in GAME.knights else next(iter(sorted(GAME.knights)), 140)
            knights = [combat._battle_knight(-1, kid, 100, 100, 0)]
        return monster_id, role, knights, boss

    # ------------------------------------------------------------------
    # handlers
    # ------------------------------------------------------------------
    def on_EnterWorldBossUI(self, req):
        if not self.require_role():
            return
        row = self._wb_check_end()
        start, end = self._wb_window()
        day = self._wb_today()
        state = self._wb_is_open(row)
        last_day = self._wb_kv_int("wb_last_day", -1)
        rank = self._wb_kv_int("wb_rank", 0) if last_day >= 0 else 0
        score_last = self._wb_kv_int("wb_score_last", 0) if last_day >= 0 else 0
        cur_score = self._wb_kv_int("wb_score", 0) if self._wb_kv_int("wb_day", -1) == day else 0
        rw = []
        raw = self.store.kv_get(self.role_id, "wb_rewards", None)
        if raw:
            try:
                rw = json.loads(raw) or []
            except (TypeError, ValueError):
                rw = []
        if state and cur_score > score_last:
            score_last = cur_score
        self.send("EnterWorldBossUI", {"rank": int(rank or 0), "score": int(score_last or 0),
                                       "rewards": rw[:4], "startTime": start, "endTime": end,
                                       "state": bool(state)})

    def on_EnterWorldBossBattleUI(self, req):
        r = self.require_role()
        if not r:
            return
        row = self._wb_check_end()
        if r["level"] < 30:
            self.send("EnterWorldBossBattleUI", {"ret": RET_LEVEL, "score": 0, "count": 0, "bossId": 0,
                                                 "name": "", "cdTime": 0})
            return
        if not self._wb_is_open(row):
            self.send("EnterWorldBossBattleUI", {"ret": RET_WORLD_BOSS_CLOSED, "score": 0, "count": 0,
                                                 "bossId": 0, "name": "", "cdTime": 0})
            return
        score, used, cd_until, _day = self._wb_role_state()
        monster_id, _role, _knights, boss = self._wb_boss_side(row)
        max_att = int(boss.get("attack_time", 1000) or 1000)
        name = (GAME.monsters.get(monster_id) or {}).get("name") or ""
        self.send("EnterWorldBossBattleUI", {"ret": RET_OK, "score": score, "count": max(0, max_att - used),
                                             "bossId": int(row["boss_id"] or 1), "name": name,
                                             "cdTime": cd_until if cd_until > int(time.time()) else 0})

    def on_WorldBossRank(self, req):
        if not self.require_role():
            return
        self._wb_check_end()
        day = self._wb_today()
        rows = self._wb_sq(
            "SELECT r.name AS name, CAST(k.value AS INTEGER) AS score FROM kv k JOIN roles r ON r.id=k.role_id "
            "WHERE k.key='wb_score' AND EXISTS(SELECT 1 FROM kv d WHERE d.role_id=k.role_id AND d.key='wb_day' "
            "AND d.value=?) AND CAST(k.value AS INTEGER) > 0 ORDER BY score DESC, k.role_id ASC LIMIT 10",
            (str(day),), fetch="all")
        entries = [{"name": x["name"], "score": int(x["score"] or 0)} for x in rows]
        # pad with a few NPCs so the board never looks empty, then keep ascending (client shows last as #1)
        npc = [{"name": n, "score": s} for n, s in RANK_NPCS]
        entries.extend(npc)
        entries.sort(key=lambda x: x["score"])
        entries = entries[-10:]
        self.send("WorldBossRank", {"ret": RET_OK, "rank": entries})

    def on_WorldBossBattle(self, req):
        r = self.require_role()
        if not r:
            return
        row = self._wb_check_end()
        if not self._wb_is_open(row):
            self.send("WorldBossBattle", {"ret": RET_WORLD_BOSS_CLOSED})
            return
        score, used, cd_until, _day = self._wb_role_state()
        now = int(time.time())
        if cd_until and now < cd_until:
            self.send("WorldBossBattle", {"ret": RET_WORLD_BOSS_CD})
            return
        monster_id, opp_role, opp_knights, boss = self._wb_boss_side(row)
        max_att = int(boss.get("attack_time", 1000) or 1000)
        if used >= max_att:
            self.send("WorldBossBattle", {"ret": RET_MAX_ATTACK_COUNT})
            return
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        if not own_knights:
            opp_knights = opp_knights or []
            own_knights = opp_knights[:1] or [combat._battle_knight(-1, 140, 100, 100, 0)]
        cd = int(self._wb_cfg("worldboss_cd", DEFAULT_CD) or DEFAULT_CD)
        stat = own_role["attack"] if int(boss.get("type", 1) or 1) == 1 else own_role["defend"]
        gain = max(1, 10 + int(stat) // 50)
        used += 1
        hp = int(row["hp"] or 0) - 1
        killer_name, killer_role = "", 0
        if hp <= 0:
            hp = 0
            bonus = int(self._wb_cfg("worldboss_kill_bonus", DEFAULT_KILL_BONUS) or 0)
            gain += bonus
            killer_name, killer_role = r["name"], r["id"]
        self._wb_sq("UPDATE world_boss SET hp=?, killer_name=?, killer_role=? WHERE day=?",
                    (hp, killer_name, killer_role, row["day"]))
        self.store.kv_set(self.role_id, "wb_day", self._wb_today())
        self.store.kv_set(self.role_id, "wb_score", score + gain)
        self.store.kv_set(self.role_id, "wb_used", used)
        self.store.kv_set(self.role_id, "wb_cd_until", now + cd)
        self.send("WorldBossBattle", {"ret": RET_OK, "isOwnOffensive": True, "ownRole": own_role,
                                      "opponent": opp_role, "ownKnight": own_knights,
                                      "opponentKnight": opp_knights, "score": int(gain), "cd": cd})
        self.send("WorldBossSurpusCount", {"count": max(0, max_att - used)})
        if hp <= 0:
            row2 = self._wb_sq("SELECT * FROM world_boss WHERE day=?", (row["day"],), fetch="one")
            self._wb_settle(row2, killer_name, killer_role)

    def on_WorldBossClearCD(self, req):
        r = self.require_role()
        if not r:
            return
        row = self._wb_check_end()
        now = int(time.time())
        cd_until = self._wb_kv_int("wb_cd_until", 0)
        if self._wb_kv_int("wb_day", -1) != self._wb_today() or not self._wb_is_open(row) or cd_until <= now:
            if cd_until and cd_until > now:
                self.store.kv_set(self.role_id, "wb_cd_until", 0)
            self.send("WorldBossClearCD", {"ret": RET_OK})
            return
        rem = cd_until - now
        cost = (rem + 59) // 60 * 10
        if int(r["vip_level"] or 0) >= 8:
            cost = cost * 7 // 10
        cost = max(0, cost)
        if not self.store.spend_gold(self.role_id, cost):
            self.send("WorldBossClearCD", {"ret": RET_NO_GOLD})
            return
        self.store.kv_set(self.role_id, "wb_cd_until", 0)
        self.send("WorldBossClearCD", {"ret": RET_OK})
        self.send_role()

    def on_WorldBossEnd(self, req):
        if not self.require_role():
            return
        self._wb_check_end()
        row = self._wb_sq("SELECT * FROM world_boss WHERE ended=1 ORDER BY day DESC LIMIT 1", fetch="one")
        if not row:
            self.send("WorldBossEnd", {"killer": "", "one": "", "two": "", "three": "", "score": 0, "rank": 0})
            return
        try:
            top = json.loads(row.get("top_json") or "[]")
        except (TypeError, ValueError):
            top = []
        names = [str(x.get("name", "")) for x in top[:3]] + ["", "", ""]
        score = rank = 0
        if self._wb_kv_int("wb_last_day", -1) == int(row["day"]):
            score = self._wb_kv_int("wb_score_last", 0)
            rank = self._wb_kv_int("wb_rank", 0)
        self.send("WorldBossEnd", {"killer": row.get("killer_name") or "", "one": names[0], "two": names[1],
                                   "three": names[2], "score": score, "rank": rank})

    def on_WorldBossGiveReward(self, req):
        if not self.require_role():
            return
        raw = self.store.kv_get(self.role_id, "wb_rewards", None)
        rw = []
        if raw:
            try:
                rw = json.loads(raw) or []
            except (TypeError, ValueError):
                rw = []
        if not rw:
            self.send("WorldBossGiveReward", {"ret": RET_NO_TARGET})
            return
        out = []
        for e in rw:
            self._grant_reward(e.get("type", 0), e.get("value", 0), e.get("size", 0), out)
        self.store.kv_set(self.role_id, "wb_rewards", "[]")
        self._push_granted(out)
        self.send("WorldBossGiveReward", {"ret": RET_OK})
        log.info("role %s claimed world boss rewards %s", self.role_id, rw)
