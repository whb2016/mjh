# -*- coding: utf-8 -*-
"""Composite rank (排行) handlers.

Opening the 排行 page makes the client send five requests and wait for all
five replies before dismissing its loading overlay:
  C2S_GetRoleGradeRank  -> S2C_GetRoleGradeRank   (等级排行)  - here
  C2S_GetSeptGradeRank  -> S2C_GetSeptGradeRank   (帮会排行)  - gameplay_sept
  C2S_GetRanking        -> S2C_GetRanking         (竞技场排行) - gameplay_arena
  C2S_DeadBattleSort    -> S2C_DeadBattleSort     (血战排行)  - here
  C2S_GetChivalrousRank -> S2C_GetChivalrousRank  (武道排行)  - gameplay_arena

等级排行 lists picked roles ordered by level (then exp), each with the role's
leading battle knight as the portrait.  Both lists are capped at 20 rows: the
client rank badge MovieClip
(roleRank / roleGradeRankUnit) only has frames 1..20 and gotoAndStop clamps
anything higher to "20th".  A role outside the level top 20 therefore gets
"未进入排行榜" on the 排行 page.
血战排行 (DeadBattle) has no player-side gameplay on this server yet, so the
list is filled with deterministic NPC entries.
"""
import logging
import random

import combat
from gameplay_arena import BOT_ID_BASE, _BOT_NAMES, _BOT_KNIGHTS

log = logging.getLogger("mj.rank")

RET_OK = 0
RANK_DISPLAY_LIMIT = 20
ROLE_RANK_LIMIT = RANK_DISPLAY_LIMIT
DEAD_BATTLE_SORT_LIMIT = RANK_DISPLAY_LIMIT
DEAD_BATTLE_ID_BASE = BOT_ID_BASE + 500000
DEAD_BATTLE_MAX_LEVEL = 48


class RankMixin(object):
    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _lead_knight_id(self, role):
        """knight_info id of the first knight the role would field in battle."""
        try:
            _r, knights, _a, _d = combat.own_battle_side(self.store, role)
        except Exception:
            log.exception("lead knight for role %s failed", role.get("id"))
            return 0
        return int(knights[0]["knightInfoId"]) if knights else 0

    def _dead_battle_sort_rows(self):
        out = []
        for i in range(DEAD_BATTLE_SORT_LIMIT):
            rng = random.Random((i + 1) * 6151 + 7)
            battle_level = max(1, DEAD_BATTLE_MAX_LEVEL - i)
            star = max(1, battle_level * 3 - rng.randint(0, 2))
            out.append({
                "id": DEAD_BATTLE_ID_BASE + i + 1,
                "name": _BOT_NAMES[(i * 3) % len(_BOT_NAMES)],
                "star": star,
                "battleLevel": battle_level,
                "level": max(1, 90 - i * 2),
                "pk": {"id": 0,
                       "knightInfoId": _BOT_KNIGHTS[(i * 5 + 1) % len(_BOT_KNIGHTS)],
                       "knightAdvance": 0},
            })
        return out

    # ------------------------------------------------------------------
    # handlers
    # ------------------------------------------------------------------
    def on_GetRoleGradeRank(self, req):
        me = self.store.get_role(self.role_id) if self.role_id else None
        mylevel = int(me["level"] or 0) if me else 0
        try:
            rows = self.store.db.execute(
                "SELECT * FROM roles WHERE is_picked=1 ORDER BY level DESC, exp DESC, id ASC LIMIT ?",
                (ROLE_RANK_LIMIT,)).fetchall()
        except Exception:
            log.exception("role grade rank query failed")
            rows = []
        ranks = []
        for row in rows:
            r = dict(row)
            ranks.append({"roleName": r["name"], "roleLevel": int(r["level"] or 0),
                          "knightId": self._lead_knight_id(r), "roleId": int(r["id"])})
        self.send("GetRoleGradeRank", {"ret": RET_OK, "mylevel": mylevel, "ranks": ranks})

    def on_DeadBattleSort(self, req):
        self.send("DeadBattleSort", {"ret": RET_OK, "info": self._dead_battle_sort_rows()})
