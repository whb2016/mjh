# -*- coding: utf-8 -*-
"""成就 / 图鉴 (achievement + handbook): GetHandbook, AddHandbook, GetAchievement,
GetAchievementAward, ReceiveAchievementAward.

Handbook (图鉴) rows live in handbook_info.xml: every row lists up to 5 linked
ids in value_1..value_5.
  type 1 侠客图鉴: linked ids are knight_info ids (base + 真/圣/神/星级 forms
         of the same knight share one row)
  type 2 装备图鉴: linked ids are equipment_info ids
  type 3 技能图鉴: linked ids are skill_info ids (the native skills of a knight,
         skill_info_id_1..4, plus the currently active skill_info_id)
A row lights up as soon as the role owns any card using one of its linked ids.
Unlocked handbook ids are persisted in kv (handbook_ids) so they stay lit even
if the card is later consumed (reincarnation / resolve / strengthening).

Achievements (成就) are evaluated from the state the server actually tracks and
persisted in kv (ach_ids), so an unlocked achievement never goes dark.  Only
the process types the server can evaluate reliably are implemented:
  type 1: 1 role level, 6? (slot count - not tracked)
  type 2: 8 first knight of N stars, 9 reincarnations (kv counter),
          13 克制技能 level, 14 knight strengthening level
  type 3: 15 specific task done, 16 task difficulty done
  type 4: 23/24/25 handbook picture counts (侠客/装备/技能)
Other rows simply stay unlit until the matching systems track their counters.
"""
import logging

from mjdata import GAME
import rewards

log = logging.getLogger("mj.achievement")

RET_OK = 0
RET_ERROR = 1

KV_HANDBOOK = "handbook_ids"
KV_ACH = "ach_ids"
KV_ACH_CLAIMED = "ach_awards"
KV_REINC_COUNT = "ach_reinc_count"


def _parse_ids(raw):
    out = set()
    if raw is None:
        return out
    for part in str(raw).split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


def _dump_ids(ids):
    return ",".join(str(i) for i in sorted(ids))


class AchievementMixin(object):
    # ------------------------------------------------------------------
    # handbook (图鉴)
    # ------------------------------------------------------------------
    def _owned_handbook_sets(self):
        knights, equips, skills = set(), set(), set()
        for c in self.store.get_cards(self.role_id):
            if c["kind"] == 0:
                xml_id = int(c["xml_id"] or 0)
                knights.add(xml_id)
                active = int(c["skill_info_id"] or 0)
                if active:
                    skills.add(active)
                info = GAME.knights.get(xml_id) or {}
                for i in range(1, 5):
                    v = int(info.get("skill_info_id_%d" % i, 0) or 0)
                    if v:
                        skills.add(v)
            else:
                equips.add(int(c["xml_id"] or 0))
        return knights, equips, skills

    def _handbook_from_cards(self):
        knights, equips, skills = self._owned_handbook_sets()
        out = set()
        for hid, row in GAME.handbook.items():
            t = row.get("type", 0)
            vals = row.get("values") or []
            if t == 1:
                ok = any(v in knights for v in vals)
            elif t == 2:
                ok = any(v in equips for v in vals)
            elif t == 3:
                ok = any(v in skills for v in vals)
            else:
                ok = False
            if ok:
                out.add(hid)
        return out

    def _sync_handbook(self, push=True):
        """Merges the handbook ids implied by current cards into kv; pushes AddHandbook for new ones."""
        if not self.role_id:
            return []
        raw = self.store.kv_get(self.role_id, KV_HANDBOOK, None)
        first = raw is None
        stored = _parse_ids(raw)
        computed = self._handbook_from_cards()
        new_ids = computed - stored
        all_ids = stored | computed
        if new_ids or first:
            self.store.kv_set(self.role_id, KV_HANDBOOK, _dump_ids(all_ids))
        if push and not first and new_ids:
            self.send("AddHandbook", {"handbookInfoId": sorted(new_ids)})
            log.info("role %s new handbook %s", self.role_id, sorted(new_ids))
        return sorted(all_ids)

    def on_GetHandbook(self, req):
        if not self.role_id:
            self.send("GetHandbook", {"ret": RET_OK, "handbookInfoId": []})
            return
        ids = self._sync_handbook(push=False)
        self.send("GetHandbook", {"ret": RET_OK, "handbookInfoId": ids})

    # ------------------------------------------------------------------
    # achievements (成就)
    # ------------------------------------------------------------------
    def _achievement_stats(self, handbook_ids):
        r = self.store.get_role(self.role_id) or {}
        cards = self.store.get_cards(self.role_id)
        max_knight_star = 0
        max_knight_level = 0
        max_control_skill_lv = 0
        for c in cards:
            if c["kind"] != 0:
                continue
            xml_id = int(c["xml_id"] or 0)
            info = GAME.knights.get(xml_id) or {}
            max_knight_star = max(max_knight_star, int(info.get("star", 1) or 1))
            max_knight_level = max(max_knight_level, int(c["level"] or 1))
            sids = set()
            active = int(c["skill_info_id"] or 0)
            if active:
                sids.add(active)
            for i in range(1, 5):
                v = int(info.get("skill_info_id_%d" % i, 0) or 0)
                if v:
                    sids.add(v)
            for sid in sids:
                srow = GAME.skills.get(sid)
                if not srow:
                    continue
                stype = int(srow.get("type", 0) or 0)
                if 1 <= stype <= 11:
                    max_control_skill_lv = max(max_control_skill_lv, int(srow.get("level", 1) or 1))
        done = self.store.get_done_tasks(self.role_id)
        done_ids = set(int(d["task_id"] or 0) for d in done)
        max_diff = 0
        for d in done:
            max_diff = max(max_diff, int(d["difficulty"] or 1))
        pic_counts = {1: 0, 2: 0, 3: 0}
        for hid in handbook_ids:
            row = GAME.handbook.get(hid)
            if row and row.get("type") in pic_counts:
                pic_counts[row["type"]] += 1
        return {
            "level": int(r.get("level", 1) or 1),
            "max_knight_star": max_knight_star,
            "max_knight_level": max_knight_level,
            "max_control_skill_lv": max_control_skill_lv,
            "done_task_ids": done_ids,
            "max_task_diff": max_diff,
            "pic_counts": pic_counts,
            "reincarnate_count": self._kv_int(KV_REINC_COUNT, 0),
        }

    @staticmethod
    def _achievement_met(row, st):
        pt = int(row.get("process_type", 0) or 0)
        pv = int(row.get("process_value", 0) or 0)
        if pt == 1:
            return st["level"] >= pv
        if pt == 8:
            return st["max_knight_star"] >= pv
        if pt == 9:
            return st["reincarnate_count"] >= pv
        if pt == 13:
            return st["max_control_skill_lv"] >= pv
        if pt == 14:
            return st["max_knight_level"] >= pv
        if pt == 15:
            return pv in st["done_task_ids"]
        if pt == 16:
            return st["max_task_diff"] >= pv
        if pt == 23:
            return st["pic_counts"][1] >= pv
        if pt == 24:
            return st["pic_counts"][2] >= pv
        if pt == 25:
            return st["pic_counts"][3] >= pv
        return False

    def _sync_achievements(self, push=True):
        """Evaluates achievements, merges newly met ones into kv; pushes AddAchievement for new ones."""
        if not self.role_id:
            return []
        raw = self.store.kv_get(self.role_id, KV_ACH, None)
        first = raw is None
        stored = _parse_ids(raw)
        handbook_ids = self._sync_handbook(push=push)
        st = self._achievement_stats(handbook_ids)
        computed = set()
        for aid, row in GAME.achievements.items():
            if self._achievement_met(row, st):
                computed.add(aid)
        new_ids = computed - stored
        all_ids = stored | computed
        if new_ids or first:
            self.store.kv_set(self.role_id, KV_ACH, _dump_ids(all_ids))
        if push and not first and new_ids:
            self.send("AddAchievement", {"achievementInfoId": sorted(new_ids)})
            log.info("role %s new achievement %s", self.role_id, sorted(new_ids))
        return sorted(all_ids)

    def _ach_points(self, ids):
        total = 0
        for aid in ids:
            row = GAME.achievements.get(aid)
            if row:
                total += int(row.get("number", 0) or 0)
        return total

    def _ach_claimed(self):
        return _parse_ids(self.store.kv_get(self.role_id, KV_ACH_CLAIMED, ""))

    def _ach_next_award(self, total, claimed):
        """Returns the first unclaimed award whose threshold is reached, else 0."""
        for aid in sorted(GAME.achievement_awards):
            if aid in claimed:
                continue
            row = GAME.achievement_awards[aid]
            if int(row.get("number", 0) or 0) <= total:
                return aid
        return 0

    def _ach_first_unclaimed(self, claimed):
        for aid in sorted(GAME.achievement_awards):
            if aid not in claimed:
                return aid
        return 0

    def on_GetAchievement(self, req):
        if not self.role_id:
            self.send("GetAchievement", {"ret": RET_OK, "achievementInfoId": []})
            return
        ids = self._sync_achievements(push=False)
        # The client fires UIAchievment.update() synchronously when S2C_GetAchievement
        # arrives, before its own S2C_GetHandbook reply is handled; send the handbook
        # list first so the 图鉴 counters are already populated when that happens.
        self.send("GetHandbook", {"ret": RET_OK, "handbookInfoId": self._sync_handbook(push=False)})
        self.send("GetAchievement", {"ret": RET_OK, "achievementInfoId": ids})

    def on_GetAchievementAward(self, req):
        if not self.role_id:
            self.send("GetAchievementAward", {"ret": RET_ERROR, "achievementNumber": 0,
                                              "achievementAwardInfoId": 0})
            return
        ids = self._sync_achievements(push=False)
        total = self._ach_points(ids)
        claimed = self._ach_claimed()
        aid = self._ach_first_unclaimed(claimed)
        # when the next unclaimed award is not reached yet the client shows the
        # remaining points (award.number - achievementNumber) and keeps the button closed
        self.send("GetAchievementAward", {"ret": RET_OK, "achievementNumber": total,
                                          "achievementAwardInfoId": aid})

    def on_ReceiveAchievementAward(self, req):
        resp = {"ret": RET_OK, "gold": 0, "money": 0, "itemId": 0, "itemSize": 0}
        if not self.role_id:
            resp["ret"] = RET_ERROR
            self.send("ReceiveAchievementAward", resp)
            return
        ids = self._sync_achievements(push=False)
        total = self._ach_points(ids)
        claimed = self._ach_claimed()
        aid = self._ach_next_award(total, claimed)
        if not aid:
            # nothing claimable (stale client click); reply ret 0 so the client can
            # clear its waiting overlay instead of hanging on a non-zero ret
            log.info("role %s achievement award: nothing claimable (points=%s claimed=%s)",
                     self.role_id, total, sorted(claimed))
            self.send("ReceiveAchievementAward", resp)
            return
        row = GAME.achievement_awards[aid]
        for i in (1, 2):
            rtype = int(row.get("type_%d" % i, 0) or 0)
            val = int(row.get("value_%d" % i, 0) or 0)
            if not rtype or val <= 0:
                continue
            if rtype in (1, 3):     # gold (元宝)
                rewards.grant_gold(self.store, self.role_id, val)
                resp["gold"] += val
            elif rtype == 2:        # silver (银两)
                rewards.grant_silver(self.store, self.role_id, val)
                resp["money"] += val
            else:
                log.warning("role %s achievement award %s type %s value %s not handled",
                            self.role_id, aid, rtype, val)
        claimed.add(aid)
        self.store.kv_set(self.role_id, KV_ACH_CLAIMED, _dump_ids(claimed))
        self.push_all()
        self.send("ReceiveAchievementAward", resp)
        log.info("role %s claim achievement award %s -> gold=%s money=%s",
                 self.role_id, aid, resp["gold"], resp["money"])
