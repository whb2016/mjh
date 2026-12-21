# -*- coding: utf-8 -*-
"""Game static data loaded from the client XML configs (server/data/*.xml)."""
import os
import time
import xml.etree.ElementTree as ET

_here = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_here, "data")

SERVER_TZ_OFFSET = 8 * 3600  # game server day boundary (UTC+8)


def load_xml(name):
    return ET.parse(os.path.join(DATA_DIR, name)).getroot()


def _num(v):
    if isinstance(v, str) and v.lstrip("-").isdigit():
        return int(v)
    return v


def _attrs(row):
    return {k: _num(v) for k, v in row.attrib.items()}


class GameData(object):
    def __init__(self):
        self.recharge = {}       # id -> dict
        self.recharge_by_pid = {}
        self.month_cards = {}    # id -> dict
        self.role_levels = {}    # level -> dict
        self.vip_levels = []     # [(level, low_value)]
        self.vip_level_rows = {}  # level -> full vip_level_info row (rights + daily gift)
        self.extend_functions = {}  # id -> extend_function_info row (VIP privilege values)
        self.vip_level_gifts = {}  # id -> vip_level_gift_info row (VIP1..12 大礼包)
        self.vip_shop_items = {}   # id -> vip_shop_item_info row (VIP daily-limit shop)
        self.items = {}          # id -> dict
        self.items_by_name = {}  # name -> id
        self.knights = {}        # id -> dict (minimal attrs)
        self.knights_by_name = {}
        self.equipment = {}      # id -> dict
        self.tasks = {}          # task id -> dict
        self.task_next = {}      # task id -> next task id
        self.chapter_first = {}  # chapter id -> first task id
        self.chapter_last = {}   # chapter id -> last task id
        self.chapters = {}       # chapter id -> dict
        self.maps = {}           # map id -> dict
        self.monsters = {}       # monster id -> dict
        self.drops = {}          # drop id -> name
        self.words = {}          # text id -> comment
        self.lottery = {}        # id -> dict
        self.mails = {}          # id -> dict
        # arena
        self.arena_award = {}    # id -> dict
        self.dekaron_buy = {}    # num (bought count) -> money (gold)
        self.shop_items = []     # shop_item_info.xml rows
        self.shop_items_by_id = {}
        # gacha / shop
        self.pokie_rewards = {}  # id -> dict
        self.pokie_rank_rewards = []
        self.sale_items = {}     # id -> dict
        self.exchange = {}       # id -> dict
        self.exchange_by_item = {}  # item_info.value -> exchange row
        self.daily_login_rewards = []
        self.daily_login_groups = {}  # group id -> [rows]
        self.activities = {}     # activity_info id -> row
        self.collections = {}    # Collection_info id -> row (收集活动)
        self.handbook = {}       # handbook_info id -> row (+ "values": non-zero linked ids)
        self.achievements = {}   # achievement_info id -> row
        self.achievement_awards = {}  # achievement_award_info id -> row
        # card growth tables
        self.skills = {}         # skill_info id -> row
        self.refining_money = {}  # (type, star, quality) -> base
        self.knight_skill_refining = {}  # (star, quality, lv) -> num
        self.equip_buff_refining = {}    # skill/buff id -> row
        self.knight_adv_refining = {}    # (star, quality, lv) -> row
        self.equip_adv_refining = {}     # (star, quality, lv) -> row
        self.equip_raise_refining = {}   # card xml id -> row
        self.book_integrate = {}         # product book xml id -> row
        self.resolve = {}                # (type, star, quality) -> row
        self.fragment_item = {}          # exchange_info id -> fragment item xml id
        self.reincarnate_groups = {}     # reincarnate_code -> [knight ids]
        # dungeons: difficulty 0 = normal, 1 = elite
        self.dungeons = {0: {}, 1: {}}
        self.dungeon_next = {0: {}, 1: {}}
        self.dungeon_first = {0: 0, 1: 0}
        self.dungeon_maps = {0: {}, 1: {}}
        self.dungeon_chapters = {0: {}, 1: {}}
        self.frag_info = {}
        self.frag_next = {}
        self.frag_first = {}     # first dungeon id of each map
        self.frag_maps = {}
        self.fest_info = {}
        self.fest_next = {}
        self.fest_first = {}
        self.fest_maps = {}
        self.raise_star = {}     # (type, info_id) -> row
        self.knight_advanced = {}  # id / order level -> row
        self.equip_advanced = {}
        self.reproduce_info = {}
        self.reproduce_cost = {}  # (type, star, quality, num) -> row
        # guild (sept)
        self.sept_cfg = {}       # masterlevel / memberlevel / gold / money / maxlevel / colddowntime / battlemoney / grantcontribute
        self.sept_rights = {}    # position tier 0..4 -> bitmask
        self.sept_levels = {}    # level 1..12 -> row
        self.sept_tasks = {}     # task id 1001..1024 -> row
        self.sept_task_order = []
        self.sept_chapters = {}  # chapter id 101..112 -> row
        self.invaders = {}       # mission_id 1..56 -> row
        self.rank_rewards = []   # rank_reward_info.xml rows
        # world boss / contest
        self.boss_info = {}      # boss id -> row
        self.boss_rewards = []   # boss_reward.xml rows
        self.fight_titles = {}   # title id -> row
        self._extra_loaders = []
        self._load()

    def _load(self):
        for row in load_xml("recharge_info.xml").findall("data"):
            r = _attrs(row)
            self.recharge[r["id"]] = r
            self.recharge_by_pid[r["product_id"]] = r
        for row in load_xml("month_card_info.xml").findall("data"):
            r = _attrs(row)
            self.month_cards[r["id"]] = r
        for row in load_xml("role_info.xml").findall("data"):
            r = _attrs(row)
            self.role_levels[r["level"]] = r
        for row in load_xml("vip_level_info.xml").findall("data"):
            self.vip_levels.append((int(row.attrib["level"]), int(row.attrib["low_value"])))
            self.vip_level_rows[int(row.attrib["level"])] = _attrs(row)
        self.vip_levels.sort()
        for row in load_xml("extend_function_info.xml").findall("data"):
            r = _attrs(row)
            self.extend_functions[r["id"]] = r
        for row in load_xml("item_info.xml").findall("data"):
            r = _attrs(row)
            self.items[r["id"]] = r
            if r.get("name"):
                self.items_by_name[r["name"]] = r["id"]
        # equipment_info.xml: keep every attribute (numeric strings -> int)
        for row in load_xml("equipment_info.xml").findall("data"):
            a = _attrs(row)
            self.equipment[a["id"]] = a
        # knight_info.xml is ~12MB: stream it and keep only the attributes the
        # server needs.
        keep = ("id", "name", "star", "quality", "min_level", "init_exp",
                "exp_growth", "max_level", "is_star", "skill_info_id_1",
                "skill_info_id_2", "skill_info_id_3", "skill_info_id_4", "faction",
                "init_min_attack", "min_attack_growth", "init_max_attack",
                "max_attack_growth", "init_min_defend", "min_defend_growth",
                "init_max_defend", "max_defend_growth", "sacrifice_exp",
                "sacrifice_cost", "reincarnate_code", "reincarnate_knight_size",
                "reincarnate_prop_size", "max_reincarnate_count", "advanced_id",
                "advance_max_level", "raise_star_knight_info_id", "star_skill",
                "reincarnate_icon", "own_exp")
        for _ev, elem in ET.iterparse(os.path.join(DATA_DIR, "knight_info.xml"),
                                      events=("end",)):
            if elem.tag != "data":
                continue
            a = elem.attrib
            if "id" in a and a.get("star") is not None:
                k = {}
                for key in keep:
                    if key in a:
                        k[key] = _num(a[key])
                self.knights[k["id"]] = k
                if k.get("name"):
                    self.knights_by_name.setdefault(k["name"], k["id"])
            elem.clear()
        self._load_tasks()
        self._load_monsters()
        for row in load_xml("drop_info.xml").findall("data"):
            a = row.attrib
            if a.get("id"):
                self.drops[int(a["id"])] = a.get("name", "")
        for row in load_xml("words_info.xml").findall("data"):
            a = row.attrib
            if a.get("id"):
                self.words[int(a["id"])] = a.get("comment", "") or a.get("resume", "")
        for row in load_xml("lottery.xml").findall("data"):
            a = _attrs(row)
            if "id" in a:
                self.lottery[a["id"]] = a
        for row in load_xml("mail_info.xml").findall("data"):
            a = row.attrib
            if a.get("id"):
                self.mails[int(a["id"])] = dict(a)
        self._load_extra()
        self._load_dungeons()
        for fn in self._extra_loaders:
            fn(self)

    def _load_optional(self, name):
        path = os.path.join(DATA_DIR, name)
        if not os.path.exists(path):
            return []
        return ET.parse(path).getroot().findall("data")

    def _load_extra(self):
        for row in self._load_optional("activity_info.xml"):
            r = _attrs(row)
            self.activities[r["id"]] = r
        for row in self._load_optional("Collection_info.xml"):
            r = _attrs(row)
            self.collections[r["id"]] = r
        for row in self._load_optional("handbook_info.xml"):
            r = _attrs(row)
            vals = []
            for i in range(1, 6):
                v = int(r.get("value_%d" % i, 0) or 0)
                if v:
                    vals.append(v)
            r["values"] = vals
            self.handbook[r["id"]] = r
        for row in self._load_optional("achievement_info.xml"):
            r = _attrs(row)
            self.achievements[r["id"]] = r
        for row in self._load_optional("achievement_award_info.xml"):
            r = _attrs(row)
            self.achievement_awards[r["id"]] = r
        for row in self._load_optional("arena_award_info.xml"):
            r = _attrs(row)
            self.arena_award[r["id"]] = r
        for row in self._load_optional("arena_dekaron_buy.xml"):
            r = _attrs(row)
            self.dekaron_buy[r.get("num", 0)] = r.get("money", 0)
        for row in self._load_optional("shop_item_info.xml"):
            r = _attrs(row)
            self.shop_items.append(r)
            self.shop_items_by_id[r["id"]] = r
        for row in self._load_optional("pokie_reward_info.xml"):
            r = _attrs(row)
            self.pokie_rewards[r["id"]] = r
        for row in self._load_optional("pokie_rank_reward_info.xml"):
            r = _attrs(row)
            self.pokie_rank_rewards.append(r)
        self.pokie_rank_rewards.sort(key=lambda x: x.get("min_ranking", 0))
        for row in self._load_optional("sale_item_info.xml"):
            r = _attrs(row)
            self.sale_items[r["id"]] = r
        for row in self._load_optional("exchange_info.xml"):
            r = _attrs(row)
            self.exchange[r["id"]] = r
            if r.get("fragment_id"):
                self.exchange_by_item[r["fragment_id"]] = r
        for row in self._load_optional("daily_login_rewards.xml"):
            r = _attrs(row)
            self.daily_login_rewards.append(r)
            self.daily_login_groups.setdefault(r.get("group") or r.get("type") or 0, []).append(r)
        for row in self._load_optional("raise_star_info.xml"):
            r = _attrs(row)
            self.raise_star[(r.get("type", 0), r.get("info_id", 0))] = r
        for row in self._load_optional("knight_advanced_info.xml"):
            r = _attrs(row)
            self.knight_advanced[r["id"]] = r
        for row in self._load_optional("equip_advanced_info.xml"):
            r = _attrs(row)
            self.equip_advanced[r["id"]] = r
        for row in self._load_optional("reproduce_info.xml"):
            r = _attrs(row)
            self.reproduce_info[r["id"]] = r
        for row in self._load_optional("reproduce_cost_info.xml"):
            r = _attrs(row)
            self.reproduce_cost[(r.get("type", 0), r.get("star", 0), r.get("quality", 0), r.get("num", 0))] = r
        for row in self._load_optional("skill_info.xml"):
            r = _attrs(row)
            self.skills[r["id"]] = r
        for row in self._load_optional("refining_give_money.xml"):
            r = _attrs(row)
            self.refining_money[(r.get("type", 0), r.get("star", 0), r.get("quality", 0))] = r.get("base", 0)
        for row in self._load_optional("knight_skill_refining.xml"):
            r = _attrs(row)
            self.knight_skill_refining[(r.get("star", 0), r.get("quality", 0), r.get("lv", 0))] = r.get("num", 0)
        for row in self._load_optional("equip_buff_refining.xml"):
            r = _attrs(row)
            self.equip_buff_refining[r["id"]] = r
        for row in self._load_optional("knight_advanced_refining.xml"):
            r = _attrs(row)
            self.knight_adv_refining[(r.get("star", 0), r.get("quality", 0), r.get("lv", 0))] = r
        for row in self._load_optional("equip_advanced_refining.xml"):
            r = _attrs(row)
            self.equip_adv_refining[(r.get("star", 0), r.get("quality", 0), r.get("lv", 0))] = r
        for row in self._load_optional("equipment_raise_star_refining.xml"):
            r = _attrs(row)
            self.equip_raise_refining[r["id"]] = r
        for row in self._load_optional("book_integrate.xml"):
            r = _attrs(row)
            self.book_integrate[r.get("id_newbook", 0)] = r
        for row in self._load_optional("resolve.xml"):
            r = _attrs(row)
            self.resolve[(r.get("type", 0), r.get("star", 0), r.get("quality", 0))] = r
        for item in self.items.values():
            if item.get("type") in (9, 11) and item.get("value"):
                self.fragment_item.setdefault(int(item["value"]), int(item["id"]))
        for k in self.knights.values():
            code = k.get("reincarnate_code") or 0
            if code:
                self.reincarnate_groups.setdefault(int(code), []).append(k["id"])
        for ids in self.reincarnate_groups.values():
            ids.sort()
        self._load_sept()
        self._load_boss()

    def _load_sept(self):
        path = os.path.join(DATA_DIR, "sept.xml")
        if not os.path.exists(path):
            return
        root = ET.parse(path).getroot()
        for child in root:
            tag = child.tag
            if tag in ("masterlevel", "memberlevel", "gold", "money", "maxlevel", "colddowntime",
                       "battlemoney", "grantcontribute"):
                self.sept_cfg[tag] = _num(child.attrib.get("value", 0))
            elif tag == "rights":
                for row in child.findall("right"):
                    self.sept_rights[int(row.attrib["id"])] = int(row.attrib["value"])
            elif tag == "levels":
                for row in child.findall("level"):
                    r = _attrs(row)
                    self.sept_levels[r["id"]] = r
        for row in self._load_optional("sept_chapter_info.xml"):
            r = _attrs(row)
            self.sept_chapters[r["id"]] = r
        for row in self._load_optional("sept_task_info.xml"):
            r = _attrs(row)
            self.sept_tasks[r["id"]] = r
        self.sept_task_order = sorted(self.sept_tasks)
        for row in self._load_optional("invader_info.xml"):
            r = _attrs(row)
            self.invaders[r["mission_id"]] = r
        self.rank_rewards = [_attrs(r) for r in self._load_optional("rank_reward_info.xml")]
        for row in self._load_optional("vip_level_gift_info.xml"):
            r = _attrs(row)
            self.vip_level_gifts[r["id"]] = r
        for row in self._load_optional("vip_shop_item_info.xml"):
            r = _attrs(row)
            self.vip_shop_items[r["id"]] = r

    def _load_boss(self):
        for row in self._load_optional("boss_info.xml"):
            r = _attrs(row)
            self.boss_info[r["id"]] = r
        self.boss_rewards = [_attrs(r) for r in self._load_optional("boss_reward.xml")]
        for row in self._load_optional("fighttitle_info.xml"):
            r = _attrs(row)
            self.fight_titles[r["id"]] = r

    def _load_dungeons(self):
        specs = ((0, "dungeon_info.xml", "dungeon_map_info.xml", "dungeon_chapter_info.xml"),
                 (1, "elite_dungeon_info.xml", "elite_dungeon_map_info.xml", "elite_dungeon_chapter_info.xml"))
        for diff, info_fn, map_fn, chapter_fn in specs:
            by_id = self.dungeons[diff]
            for row in self._load_optional(info_fn):
                r = _attrs(row)
                by_id[r["id"]] = r
            for did in sorted(by_id):
                front = by_id[did].get("front_dungeon_id", 0)
                if front:
                    self.dungeon_next[diff][front] = did
                else:
                    self.dungeon_first[diff] = did
            for row in self._load_optional(map_fn):
                r = _attrs(row)
                self.dungeon_maps[diff][r["id"]] = r
            for row in self._load_optional(chapter_fn):
                r = _attrs(row)
                self.dungeon_chapters[diff][r["id"]] = r

        def load_chain(info_fn, map_fn, info, nxt, first, maps):
            for row in self._load_optional(map_fn):
                r = _attrs(row)
                maps[r["id"]] = r
            for row in self._load_optional(info_fn):
                r = _attrs(row)
                info[r["id"]] = r
            for did in sorted(info):
                front = info[did].get("front_dungeon_id", 0)
                if front:
                    nxt[front] = did
                else:
                    mid = info[did].get("map_id", 0)
                    first[mid] = did
        load_chain("fragact_info.xml", "fragact_map_info.xml", self.frag_info, self.frag_next,
                   self.frag_first, self.frag_maps)
        load_chain("festival_dungeon_info.xml", "festival_dungeon_map_info.xml", self.fest_info,
                   self.fest_next, self.fest_first, self.fest_maps)

    def _load_tasks(self):
        for row in load_xml("task_info.xml").findall("data"):
            a = _attrs(row)
            tid = a["id"]
            self.tasks[tid] = a
            front = a.get("front_task_id", 0)
            if front:
                self.task_next[front] = tid
            cid = a.get("chapter_id", 0)
            if a.get("child_id", 1) <= 1 or cid not in self.chapter_first:
                self.chapter_first[cid] = tid if cid not in self.chapter_first else self.chapter_first[cid]
            self.chapter_last[cid] = tid
        for row in load_xml("chapter_info.xml").findall("data"):
            a = _attrs(row)
            self.chapters[a["id"]] = a
        for row in load_xml("map_info.xml").findall("data"):
            a = _attrs(row)
            self.maps[a["id"]] = a

    def _load_monsters(self):
        p = os.path.join(DATA_DIR, "monster_info.xml")
        for _ev, elem in ET.iterparse(p, events=("end",)):
            if elem.tag != "data":
                continue
            a = elem.attrib
            if "id" in a:
                mid = int(a["id"])
                knights = []
                for i in range(1, 21):
                    kid = int(a.get("knight_info_id_%d" % i, 0) or 0)
                    if kid:
                        knights.append({
                            "knightInfoId": kid,
                            "level": int(a.get("level_%d" % i, 1) or 1),
                            "skillInfoId": int(a.get("skill_info_id_%d" % i, 0) or 0),
                            "equipmentInfoId": int(a.get("equipment_info_id_%d" % i, 0) or 0),
                            "equipbuffInfoId": int(a.get("equipbuff_info_id_%d" % i, 0) or 0),
                        })
                self.monsters[mid] = {
                    "id": mid, "name": a.get("name", ""),
                    "level": int(a.get("monster_level", 1) or 1),
                    "attack": int(a.get("attack", 0) or 0),
                    "defend": int(a.get("defend", 0) or 0),
                    "knights": knights,
                }
            elem.clear()

    # ---- helpers ----
    def role_level(self, level):
        return self.role_levels.get(level) or self.role_levels[min(self.role_levels)]

    def role_level_floor(self, level):
        """Highest role level whose id <= level."""
        if level in self.role_levels:
            return self.role_levels[level]
        keys = [k for k in self.role_levels if k <= level]
        return self.role_levels[max(keys)] if keys else self.role_levels[min(self.role_levels)]

    def vip_privileges(self, vip_level):
        """Returns {function_type: function_id} for a VIP level, mirroring the
        client's VipModel.setupRights(): lower levels fill in missing types."""
        priv = {}
        for lv in range(int(vip_level or 0), 0, -1):
            row = self.vip_level_rows.get(lv)
            if not row:
                continue
            own = {}
            for k in range(1, 11):
                fid = int(row.get("function_id_%d" % k, 0) or 0)
                ftype = int(row.get("function_type_%d" % k, 0) or 0)
                if fid:
                    own[ftype] = fid
            for t, fid in own.items():
                priv.setdefault(t, fid)
        return priv

    def vip_function_value(self, vip_level, ftype):
        """value_1 of the extend_function_info row for privilege type `ftype`
        (3 = 行动丹每日可使用次数, 4 = 体力丹每日可使用次数, ...)."""
        fid = self.vip_privileges(vip_level).get(int(ftype))
        ext = self.extend_functions.get(fid) if fid else None
        return int(ext.get("value_1", 0) or 0) if ext else 0

    def compute_vip(self, vip_exp):
        lv = 0
        for level, low in self.vip_levels:
            if vip_exp >= low:
                lv = level
        return lv

    def task_next_id(self, task_id):
        return self.task_next.get(task_id, 0)

    def task_is_chapter_last(self, task_id):
        t = self.tasks.get(task_id)
        if not t:
            return False
        nxt = self.task_next.get(task_id, 0)
        if not nxt:
            return True
        return self.tasks.get(nxt, {}).get("chapter_id") != t.get("chapter_id")

    def chapter_of_task(self, task_id):
        return self.tasks.get(task_id, {}).get("chapter_id", 0)

    def next_chapter_first_task(self, task_id):
        """First task of the chapter following the chapter of task_id (0 if none)."""
        nxt = self.task_next.get(task_id, 0)
        if not nxt:
            return 0
        nt = self.tasks.get(nxt)
        if not nt:
            return 0
        if nt.get("chapter_id") == self.chapter_of_task(task_id):
            return 0
        return nxt

    def task_cost_energy(self, task_id, difficulty):
        t = self.tasks.get(task_id)
        if not t:
            return 0
        val = float(t.get("consumption_val", 0) or 0)
        mult = 1500.0 if t.get("complete_type") == 1 else 1200.0
        d = 2
        while d <= difficulty:
            val = int(val * mult / 1000.0)
            d += 1
        return int(val)

    def task_award_exp(self, task_id, difficulty):
        t = self.tasks.get(task_id)
        if not t:
            return 0
        val = float(t.get("award_val_1", 0) or 0)
        mult = 1500.0 if t.get("complete_type") == 1 else 1200.0
        d = 2
        while d <= difficulty:
            val = int(val * mult / 1000.0)
            d += 1
        return int(val)

    @staticmethod
    def day_index(ts=None):
        if ts is None:
            ts = time.time()
        return int((ts + SERVER_TZ_OFFSET) // 86400)


GAME = GameData()
