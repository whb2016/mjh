# -*- coding: utf-8 -*-
"""SQLite persistence for accounts, roles, cards, items, orders."""
import hashlib
import hmac
import json
import os
import sqlite3
import time
import uuid as uuidlib

from mjdata import GAME

SLOT_COUNT = 22
# CardType: 0 knight, 1 weapon, 2 armor, 3 horse, 4 book
SLOT_COLUMNS = {0: "knight_id", 1: "weapon_id", 2: "armor_id", 3: "horse_id", 4: "book_id"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  uuid TEXT PRIMARY KEY,
  created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users(
  username TEXT PRIMARY KEY,
  password_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  uuid TEXT NOT NULL UNIQUE,
  created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tokens(
  token TEXT PRIMARY KEY,
  uuid TEXT NOT NULL,
  zone INTEGER DEFAULT 0,
  created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS roles(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uuid TEXT NOT NULL,
  zone INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL,
  level INTEGER DEFAULT 1,
  exp INTEGER DEFAULT 0,
  purchased_gold INTEGER DEFAULT 0,
  presented_gold INTEGER DEFAULT 0,
  unsafe_money INTEGER DEFAULT 0,
  safe_money INTEGER DEFAULT 0,
  energy INTEGER DEFAULT 8,
  physical INTEGER DEFAULT 3,
  is_picked INTEGER DEFAULT 0,
  login_count INTEGER DEFAULT 0,
  last_login_time INTEGER DEFAULT 0,
  recharge_count INTEGER DEFAULT 0,
  last_recharge_time INTEGER DEFAULT 0,
  vip_level INTEGER DEFAULT 0,
  vip_exp INTEGER DEFAULT 0,
  gold_consume INTEGER DEFAULT 0,
  credits INTEGER DEFAULT 0,
  guide_info_id INTEGER DEFAULT 0,
  added_slot_size INTEGER DEFAULT 0,
  friend_size INTEGER DEFAULT 0,
  weibo_count INTEGER DEFAULT 0,
  invite_code TEXT DEFAULT '',
  used_invite_code TEXT DEFAULT '',
  used_gift_code TEXT DEFAULT '',
  created_at INTEGER DEFAULT 0,
  UNIQUE(zone, name)
);
CREATE TABLE IF NOT EXISTS cards(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_id INTEGER NOT NULL,
  kind INTEGER NOT NULL DEFAULT 0,
  xml_id INTEGER NOT NULL,
  level INTEGER DEFAULT 1,
  exp INTEGER DEFAULT 0,
  skill_info_id INTEGER DEFAULT 0,
  advance INTEGER DEFAULT 0,
  advance_exp INTEGER DEFAULT 0,
  init_star INTEGER DEFAULT 0,
  create_time INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cards_role ON cards(role_id);
CREATE TABLE IF NOT EXISTS slots(
  role_id INTEGER NOT NULL,
  slot INTEGER NOT NULL,
  knight_id INTEGER DEFAULT 0,
  weapon_id INTEGER DEFAULT 0,
  armor_id INTEGER DEFAULT 0,
  horse_id INTEGER DEFAULT 0,
  book_id INTEGER DEFAULT 0,
  PRIMARY KEY(role_id, slot)
);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_id INTEGER NOT NULL,
  xml_id INTEGER NOT NULL,
  stack_size INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_items_role ON items(role_id);
CREATE TABLE IF NOT EXISTS mails(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_id INTEGER NOT NULL,
  mail_info_id INTEGER DEFAULT 0,
  state INTEGER DEFAULT 0,
  created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS month_cards(
  role_id INTEGER NOT NULL,
  mc_info_id INTEGER NOT NULL,
  days INTEGER DEFAULT 0,
  last_time INTEGER DEFAULT 0,
  PRIMARY KEY(role_id, mc_info_id)
);
CREATE TABLE IF NOT EXISTS pending_month_cards(
  serial TEXT PRIMARY KEY,
  role_id INTEGER NOT NULL,
  mc_info_id INTEGER NOT NULL,
  created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders(
  serial TEXT PRIMARY KEY,
  role_id INTEGER DEFAULT 0,
  zone INTEGER DEFAULT 0,
  product_id TEXT DEFAULT '',
  amount INTEGER DEFAULT 0,
  notified INTEGER DEFAULT 0,
  granted INTEGER DEFAULT 0,
  created_at INTEGER DEFAULT 0,
  granted_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS arena(
  role_id INTEGER PRIMARY KEY,
  rank INTEGER DEFAULT 10000,
  highest_rank INTEGER DEFAULT 10000,
  last_rank INTEGER DEFAULT 10000,
  amount INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS done_tasks(
  role_id INTEGER NOT NULL,
  task_id INTEGER NOT NULL,
  difficulty INTEGER DEFAULT 5,
  progress INTEGER DEFAULT 100,
  PRIMARY KEY(role_id, task_id)
);
CREATE TABLE IF NOT EXISTS kv(
  role_id INTEGER NOT NULL,
  key TEXT NOT NULL,
  value TEXT DEFAULT '',
  PRIMARY KEY(role_id, key)
);
CREATE TABLE IF NOT EXISTS arena_reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_id INTEGER NOT NULL,
  opponent_name TEXT DEFAULT '',
  time INTEGER DEFAULT 0,
  is_win INTEGER DEFAULT 0,
  is_initiative INTEGER DEFAULT 1,
  rank INTEGER DEFAULT 0,
  unread INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS arena_shop(
  role_id INTEGER NOT NULL,
  xml_id INTEGER NOT NULL,
  count INTEGER DEFAULT 0,
  day INTEGER DEFAULT 0,
  PRIMARY KEY(role_id, xml_id)
);
CREATE TABLE IF NOT EXISTS mails_body(
  mail_id INTEGER PRIMARY KEY,
  title TEXT DEFAULT '',
  content TEXT DEFAULT '',
  source_id INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS septs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  level INTEGER NOT NULL DEFAULT 1,
  contribute INTEGER NOT NULL DEFAULT 0,
  notify TEXT NOT NULL DEFAULT '',
  master_id INTEGER NOT NULL DEFAULT 0,
  state INTEGER NOT NULL DEFAULT 1,
  battle_time INTEGER NOT NULL DEFAULT 0,
  battle_target INTEGER NOT NULL DEFAULT 0,
  refresh_flag INTEGER NOT NULL DEFAULT 0,
  grant_time INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sept_members(
  role_id INTEGER PRIMARY KEY,
  sept_id INTEGER NOT NULL,
  position INTEGER NOT NULL DEFAULT 0,
  contribute INTEGER NOT NULL DEFAULT 0,
  exploit INTEGER NOT NULL DEFAULT 0,
  refresh_task INTEGER NOT NULL DEFAULT 0,
  joined_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sept_members_sept ON sept_members(sept_id);
CREATE TABLE IF NOT EXISTS sept_applications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sept_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  role_name TEXT NOT NULL DEFAULT '',
  speech TEXT NOT NULL DEFAULT '',
  state INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL DEFAULT 0,
  UNIQUE(sept_id, role_id)
);
CREATE TABLE IF NOT EXISTS sept_tasks(
  sept_id INTEGER NOT NULL,
  task_id INTEGER NOT NULL,
  status INTEGER NOT NULL DEFAULT 1,
  progress INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(sept_id, task_id)
);
CREATE TABLE IF NOT EXISTS sept_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sept_id INTEGER NOT NULL,
  time INTEGER NOT NULL DEFAULT 0,
  type INTEGER NOT NULL DEFAULT 0,
  info TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_sept_events_sept ON sept_events(sept_id, id);
CREATE TABLE IF NOT EXISTS sept_battle_points(
  sept_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  captured INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(sept_id, seq)
);
CREATE TABLE IF NOT EXISTS sept_monsters(
  sept_id INTEGER PRIMARY KEY,
  cleared_level INTEGER NOT NULL DEFAULT 0,
  finish_count INTEGER NOT NULL DEFAULT 0,
  sum_count INTEGER NOT NULL DEFAULT 3,
  has_buf INTEGER NOT NULL DEFAULT 0,
  day INTEGER NOT NULL DEFAULT 0,
  buf_day INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sept_member_cd(
  role_id INTEGER PRIMARY KEY,
  last_challenge INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS world_boss(
  day INTEGER PRIMARY KEY,
  boss_id INTEGER,
  hp INTEGER,
  hp_max INTEGER,
  start_time INTEGER,
  end_time INTEGER,
  ended INTEGER DEFAULT 0,
  killer_name TEXT DEFAULT '',
  killer_role INTEGER DEFAULT 0,
  top_json TEXT DEFAULT '[]'
);
"""

# columns added after the initial release; applied with ALTER TABLE when missing
_ROLE_EXTRA_COLUMNS = (
    ("cur_task_id", "INTEGER DEFAULT 0"),
    ("cur_task_difficulty", "INTEGER DEFAULT 0"),
    ("cur_task_progress", "INTEGER DEFAULT 0"),
    ("energy_ts", "INTEGER DEFAULT 0"),
    ("physical_ts", "INTEGER DEFAULT 0"),
    ("arena_count", "INTEGER DEFAULT 0"),
    ("arena_count_ts", "INTEGER DEFAULT 0"),
    ("daily_ts", "INTEGER DEFAULT 0"),
    ("reincarnate_count", "INTEGER DEFAULT 0"),
    ("last_reward_day", "INTEGER DEFAULT 0"),
    ("login_reward_day", "INTEGER DEFAULT 0"),
)


def now():
    return int(time.time())


class Store(object):
    def __init__(self, db_path):
        d = os.path.dirname(os.path.abspath(db_path))
        if d and not os.path.isdir(d):
            os.makedirs(d)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        cols = set(r[1] for r in self.db.execute("PRAGMA table_info(roles)").fetchall())
        for name, decl in _ROLE_EXTRA_COLUMNS:
            if name not in cols:
                self.db.execute("ALTER TABLE roles ADD COLUMN %s %s" % (name, decl))
        self.db.commit()

    def close(self):
        self.db.commit()
        self.db.close()

    def _commit(self):
        self.db.commit()

    # ---------------- accounts / tokens ----------------
    def issue_token(self, uuid=None, zone=0):
        uuid = (uuid or "").strip()
        if not uuid or len(uuid) > 64:
            uuid = uuidlib.uuid4().hex
        cur = self.db.execute("SELECT uuid FROM accounts WHERE uuid=?", (uuid,))
        if not cur.fetchone():
            self.db.execute("INSERT INTO accounts(uuid, created_at) VALUES(?,?)", (uuid, now()))
        token = uuidlib.uuid4().hex + uuidlib.uuid4().hex[:8]
        self.db.execute("INSERT INTO tokens(token, uuid, zone, created_at) VALUES(?,?,?,?)",
                        (token, uuid, zone, now()))
        self._commit()
        return uuid, token

    def lookup_token(self, token):
        row = self.db.execute("SELECT uuid, zone FROM tokens WHERE token=?", (token,)).fetchone()
        return dict(row) if row else None

    # ---------------- registered users (username + password) ----------------
    _PBKDF2_ROUNDS = 60000

    @classmethod
    def _hash_password(cls, password, salt_hex):
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                   bytes.fromhex(salt_hex), cls._PBKDF2_ROUNDS).hex()

    def get_user(self, username):
        row = self.db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    def create_user(self, username, password):
        """Create a username/password account. Returns its account uuid."""
        salt = os.urandom(16).hex()
        uuid = uuidlib.uuid4().hex
        ts = now()
        self.db.execute("INSERT INTO users(username, password_hash, salt, uuid, created_at) VALUES(?,?,?,?,?)",
                        (username, self._hash_password(password, salt), salt, uuid, ts))
        self.db.execute("INSERT OR IGNORE INTO accounts(uuid, created_at) VALUES(?,?)", (uuid, ts))
        self._commit()
        return uuid

    def verify_user(self, username, password):
        """Return the user row if username/password match, else None."""
        user = self.get_user(username)
        if user is None:
            return None
        calc = self._hash_password(password, user["salt"])
        if not hmac.compare_digest(calc, user["password_hash"]):
            return None
        return user

    # ---------------- roles ----------------
    def roles_for(self, uuid, zone):
        rows = self.db.execute("SELECT * FROM roles WHERE uuid=? AND zone=? ORDER BY id", (uuid, zone)).fetchall()
        return [dict(r) for r in rows]

    def get_role(self, role_id):
        row = self.db.execute("SELECT * FROM roles WHERE id=?", (role_id,)).fetchone()
        return dict(row) if row else None

    def role_name_exists(self, zone, name):
        row = self.db.execute("SELECT id FROM roles WHERE zone=? AND name=?", (zone, name)).fetchone()
        return row is not None

    def create_role(self, uuid, zone, name, starting_silver=0, guide_info_id=0):
        lv = GAME.role_level(1)
        ts = now()
        first_task = 101011 if 101011 in GAME.tasks else (min(GAME.tasks) if GAME.tasks else 0)
        cur = self.db.execute(
            "INSERT INTO roles(uuid, zone, name, level, exp, safe_money, energy, physical, invite_code, created_at, guide_info_id, "
            "cur_task_id, cur_task_difficulty, cur_task_progress, energy_ts, physical_ts) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uuid, zone, name, 1, 0, starting_silver, lv.get("max_energy", 8),
             lv.get("max_physical", 3), "%06d" % (uuidlib.uuid4().int % 1000000), ts, guide_info_id,
             first_task, 1 if first_task else 0, 0, ts, ts))
        role_id = cur.lastrowid
        self.db.execute(
            "INSERT OR IGNORE INTO arena(role_id, rank, highest_rank, last_rank, amount) VALUES(?,?,?,?,?)",
            (role_id, 10000, 10000, 10000, 0))
        self._commit()
        return self.get_role(role_id)

    def touch_login(self, role_id):
        ts = now()
        self.db.execute("UPDATE roles SET login_count=login_count+1, last_login_time=? WHERE id=?", (ts, role_id))
        self._commit()

    def update_role_fields(self, role_id, **fields):
        if not fields:
            return
        cols = ", ".join("%s=?" % k for k in fields)
        self.db.execute("UPDATE roles SET %s WHERE id=?" % cols, list(fields.values()) + [role_id])
        self._commit()

    # ---------------- cards & slots ----------------
    def add_card(self, role_id, kind, xml_id, level=1, exp=0, skill_info_id=0,
                 advance=0, advance_exp=0, init_star=0):
        cur = self.db.execute(
            "INSERT INTO cards(role_id, kind, xml_id, level, exp, skill_info_id, advance, advance_exp, init_star, create_time) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (role_id, kind, xml_id, level, exp, skill_info_id, advance, advance_exp, init_star, now()))
        self._commit()
        return cur.lastrowid

    def get_cards(self, role_id):
        rows = self.db.execute("SELECT * FROM cards WHERE role_id=? ORDER BY id", (role_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_card(self, role_id, card_id):
        row = self.db.execute("SELECT * FROM cards WHERE role_id=? AND id=?", (role_id, card_id)).fetchone()
        return dict(row) if row else None

    def get_slots(self, role_id):
        rows = self.db.execute("SELECT * FROM slots WHERE role_id=? ORDER BY slot", (role_id,)).fetchall()
        out = {}
        for r in rows:
            d = dict(r)
            out[d["slot"]] = d
        return out

    def _ensure_slot(self, role_id, slot):
        self.db.execute("INSERT OR IGNORE INTO slots(role_id, slot) VALUES(?,?)", (role_id, slot))

    def equip_card(self, role_id, slot, card_type, card_id):
        col = SLOT_COLUMNS[card_type]
        self._ensure_slot(role_id, slot)
        # a card can only be equipped once per column
        self.db.execute("UPDATE slots SET %s=0 WHERE role_id=? AND %s=?" % (col, col), (role_id, card_id))
        self.db.execute("UPDATE slots SET %s=? WHERE role_id=? AND slot=?" % col, (card_id, role_id, slot))
        self._commit()

    def unequip_card(self, role_id, slot, card_type):
        col = SLOT_COLUMNS[card_type]
        self.db.execute("UPDATE slots SET %s=0 WHERE role_id=? AND slot=?" % col, (role_id, slot))
        self._commit()

    # ---------------- items ----------------
    def add_item(self, role_id, xml_id, size=1):
        """Stackable items are merged; returns item id."""
        info = GAME.items.get(xml_id, {})
        if info.get("is_stack", 1):
            row = self.db.execute("SELECT id, stack_size FROM items WHERE role_id=? AND xml_id=?",
                                  (role_id, xml_id)).fetchone()
            if row:
                self.db.execute("UPDATE items SET stack_size=? WHERE id=?", (row["stack_size"] + size, row["id"]))
                self._commit()
                return row["id"]
        cur = self.db.execute("INSERT INTO items(role_id, xml_id, stack_size) VALUES(?,?,?)",
                              (role_id, xml_id, size))
        self._commit()
        return cur.lastrowid

    def get_items(self, role_id):
        rows = self.db.execute("SELECT * FROM items WHERE role_id=? ORDER BY id", (role_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_item(self, role_id, item_id):
        row = self.db.execute("SELECT * FROM items WHERE role_id=? AND id=?", (role_id, item_id)).fetchone()
        return dict(row) if row else None

    def set_item_stack(self, item_id, stack_size):
        if stack_size <= 0:
            self.db.execute("DELETE FROM items WHERE id=?", (item_id,))
        else:
            self.db.execute("UPDATE items SET stack_size=? WHERE id=?", (stack_size, item_id))
        self._commit()

    # ---------------- mails ----------------
    def add_mail(self, role_id, mail_info_id):
        cur = self.db.execute("INSERT INTO mails(role_id, mail_info_id, state, created_at) VALUES(?,?,0,?)",
                              (role_id, mail_info_id, now()))
        self._commit()
        return cur.lastrowid

    def get_mails(self, role_id):
        rows = self.db.execute("SELECT * FROM mails WHERE role_id=? ORDER BY id DESC", (role_id,)).fetchall()
        return [dict(r) for r in rows]

    def add_simple_mail(self, role_id, mail_info_id, body=None, source_id=0):
        """Creates a mail with an optional body dict {"key":[...], "value":[...]}."""
        cur = self.db.execute("INSERT INTO mails(role_id, mail_info_id, state, created_at) VALUES(?,?,0,?)",
                              (role_id, mail_info_id, now()))
        mail_id = cur.lastrowid
        if body is not None:
            self.db.execute("INSERT OR REPLACE INTO mails_body(mail_id, title, content, source_id) VALUES(?,?,?,?)",
                            (mail_id, "", json.dumps(body, ensure_ascii=False), int(source_id or 0)))
        self._commit()
        return mail_id

    def get_mail_body(self, mail_id):
        row = self.db.execute("SELECT * FROM mails_body WHERE mail_id=?", (int(mail_id),)).fetchone()
        return dict(row) if row else None

    def get_mail(self, role_id, mail_id):
        row = self.db.execute("SELECT * FROM mails WHERE role_id=? AND id=?", (role_id, int(mail_id))).fetchone()
        return dict(row) if row else None

    def set_mail_state(self, role_id, mail_id, state):
        m = self.get_mail(role_id, mail_id)
        if not m:
            return False
        new_state = min(3, max(int(m["state"] or 1), int(state)))
        self.db.execute("UPDATE mails SET state=? WHERE id=? AND role_id=?", (new_state, int(mail_id), role_id))
        self._commit()
        return True

    # ---------------- arena ----------------
    def get_arena(self, role_id):
        row = self.db.execute("SELECT * FROM arena WHERE role_id=?", (role_id,)).fetchone()
        if not row:
            self.db.execute("INSERT OR IGNORE INTO arena(role_id, rank, highest_rank, last_rank, amount) VALUES(?,?,?,?,?)",
                            (role_id, 10000, 10000, 10000, 0))
            self._commit()
            row = self.db.execute("SELECT * FROM arena WHERE role_id=?", (role_id,)).fetchone()
        return dict(row)

    # ---------------- orders / payments ----------------
    def notify_order(self, serial, product_id, role_id=0, zone=0, amount=0):
        """Records a (simulated) successful payment notification."""
        ts = now()
        row = self.db.execute("SELECT serial FROM orders WHERE serial=?", (serial,)).fetchone()
        if row:
            self.db.execute("UPDATE orders SET notified=1, product_id=?, role_id=?, zone=?, amount=? WHERE serial=?",
                            (product_id, role_id, zone, amount, serial))
        else:
            self.db.execute(
                "INSERT INTO orders(serial, role_id, zone, product_id, amount, notified, granted, created_at) "
                "VALUES(?,?,?,?,?,1,0,?)", (serial, role_id, zone, product_id, amount, ts))
        self._commit()

    def get_order(self, serial):
        row = self.db.execute("SELECT * FROM orders WHERE serial=?", (serial,)).fetchone()
        return dict(row) if row else None

    def add_pending_month_card(self, serial, role_id, mc_info_id):
        self.db.execute("INSERT OR REPLACE INTO pending_month_cards(serial, role_id, mc_info_id, created_at) VALUES(?,?,?,?)",
                        (serial, role_id, mc_info_id, now()))
        self._commit()

    def grant_order(self, order):
        """Grants the goods of a paid order. Returns dict(kind=..., ...) or None if unknown product."""
        serial = order["serial"]
        role_id = order["role_id"] or order.get("session_role_id") or 0
        zone = order["zone"] or 0
        if not role_id:
            return None
        pid = str(order.get("product_id") or "")
        ts = now()
        result = None
        if pid == "9999":
            row = self.db.execute("SELECT * FROM pending_month_cards WHERE serial=?", (serial,)).fetchone()
            if row:
                mc_id = row["mc_info_id"]
                info = GAME.month_cards.get(mc_id)
            else:
                # fall back to most recent pending purchase of this role
                row = self.db.execute("SELECT * FROM pending_month_cards WHERE role_id=? ORDER BY created_at DESC LIMIT 1",
                                      (role_id,)).fetchone()
                mc_id = row["mc_info_id"] if row else 0
                info = GAME.month_cards.get(mc_id) if mc_id else None
            if info:
                self.db.execute(
                    "INSERT OR REPLACE INTO month_cards(role_id, mc_info_id, days, last_time) VALUES(?,?,?,0)",
                    (role_id, mc_id, info.get("payback_days", 30)))
                self.db.execute("UPDATE roles SET recharge_count=recharge_count+1, last_recharge_time=? WHERE id=?",
                                (ts, role_id))
                self.db.execute("DELETE FROM pending_month_cards WHERE serial=? OR (role_id=? AND mc_info_id=?)",
                                (serial, role_id, mc_id))
                result = {"kind": "month_card", "mc_info_id": mc_id}
        else:
            rec = None
            if pid.isdigit():
                rec = GAME.recharge.get(int(pid))
            if rec is None:
                rec = GAME.recharge_by_pid.get(pid)
            if rec is not None:
                role = self.get_role(role_id)
                if role is not None:
                    new_purchased = role["purchased_gold"] + rec.get("recharge_gold", 0)
                    new_presented = role["presented_gold"] + rec.get("gift_gold", 0)
                    new_vip_exp = role["vip_exp"] + rec.get("recharge_gold", 0)
                    vip_level = GAME.compute_vip(new_vip_exp)
                    self.db.execute(
                        "UPDATE roles SET purchased_gold=?, presented_gold=?, vip_exp=?, vip_level=?, "
                        "recharge_count=recharge_count+1, last_recharge_time=? WHERE id=?",
                        (new_purchased, new_presented, new_vip_exp, vip_level, ts, role_id))
                    result = {"kind": "gold", "recharge_gold": rec.get("recharge_gold", 0),
                              "gift_gold": rec.get("gift_gold", 0)}
        if result is not None:
            self.db.execute("UPDATE orders SET granted=1, granted_at=?, role_id=? WHERE serial=?",
                            (ts, role_id, serial))
            self._commit()
            result["role_id"] = role_id
        return result

    # ---------------- month cards ----------------
    def get_active_month_card(self, role_id):
        row = self.db.execute(
            "SELECT * FROM month_cards WHERE role_id=? AND days>0 ORDER BY mc_info_id LIMIT 1",
            (role_id,)).fetchone()
        return dict(row) if row else None

    def use_month_card(self, role_id, mc_info_id, gold_gain, days_left):
        ts = now()
        if days_left <= 0:
            self.db.execute("DELETE FROM month_cards WHERE role_id=? AND mc_info_id=?", (role_id, mc_info_id))
        else:
            self.db.execute("UPDATE month_cards SET days=?, last_time=? WHERE role_id=? AND mc_info_id=?",
                            (days_left, ts, role_id, mc_info_id))
        self.db.execute("UPDATE roles SET presented_gold=presented_gold+? WHERE id=?", (gold_gain, role_id))
        self._commit()

    # ---------------- timers (energy / physical recovery) ----------------
    def tick_role(self, role_id):
        """Lazily applies energy/physical recovery. Returns the refreshed role dict."""
        r = self.get_role(role_id)
        if not r:
            return None
        ts = now()
        lv = GAME.role_level_floor(r["level"])
        fields = {}
        if not r["cur_task_id"] and GAME.tasks:
            first = 101011 if 101011 in GAME.tasks else min(GAME.tasks)
            fields["cur_task_id"] = first
            fields["cur_task_difficulty"] = 1
            fields["cur_task_progress"] = 0
        max_e = int(lv.get("max_energy", 8) or 8)
        dur = int(lv.get("energy_recover_duration", 180) or 180)
        e_ts = r["energy_ts"] or ts
        if r["energy"] >= max_e:
            if e_ts != ts:
                fields["energy_ts"] = ts
        else:
            gain = (ts - e_ts) // dur
            if gain > 0:
                new_e = min(max_e, r["energy"] + int(gain))
                fields["energy"] = new_e
                fields["energy_ts"] = ts if new_e >= max_e else e_ts + int(gain) * dur
        max_p = int(lv.get("max_physical", 3) or 3)
        pdur = int(lv.get("physical_recover_duration", 10800) or 10800)
        p_ts = r["physical_ts"] or ts
        if r["physical"] >= max_p:
            if p_ts != ts:
                fields["physical_ts"] = ts
        else:
            gain = (ts - p_ts) // pdur
            if gain > 0:
                new_p = min(max_p, r["physical"] + int(gain))
                fields["physical"] = new_p
                fields["physical_ts"] = ts if new_p >= max_p else p_ts + int(gain) * pdur
        if fields:
            self.update_role_fields(role_id, **fields)
            r = dict(r)
            r.update(fields)
        return r

    def add_energy(self, role_id, amount):
        r = self.get_role(role_id)
        if not r:
            return
        lv = GAME.role_level_floor(r["level"])
        max_e = int(lv.get("max_energy", 8) or 8)
        new_e = max(0, min(max_e, r["energy"] + int(amount)))
        fields = {"energy": new_e}
        if new_e >= max_e:
            fields["energy_ts"] = now()
        elif amount < 0 and r["energy"] >= max_e:
            fields["energy_ts"] = now()
        self.update_role_fields(role_id, **fields)

    def add_physical(self, role_id, amount):
        r = self.get_role(role_id)
        if not r:
            return
        lv = GAME.role_level_floor(r["level"])
        max_p = int(lv.get("max_physical", 3) or 3)
        new_p = max(0, min(max_p, r["physical"] + int(amount)))
        fields = {"physical": new_p}
        if new_p >= max_p:
            fields["physical_ts"] = now()
        elif amount < 0 and r["physical"] >= max_p:
            fields["physical_ts"] = now()
        self.update_role_fields(role_id, **fields)

    # ---------------- tasks ----------------
    def get_done_tasks(self, role_id):
        rows = self.db.execute("SELECT * FROM done_tasks WHERE role_id=? ORDER BY rowid", (role_id,)).fetchall()
        return [dict(r) for r in rows]

    def add_done_task(self, role_id, task_id, difficulty=5, progress=100):
        self.db.execute("INSERT OR REPLACE INTO done_tasks(role_id, task_id, difficulty, progress) VALUES(?,?,?,?)",
                        (role_id, task_id, difficulty, progress))
        self._commit()

    def set_cur_task(self, role_id, task_id, difficulty, progress):
        self.update_role_fields(role_id, cur_task_id=task_id, cur_task_difficulty=difficulty,
                                cur_task_progress=progress)

    # ---------------- generic key/value per role ----------------
    def kv_get(self, role_id, key, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE role_id=? AND key=?", (role_id, key)).fetchone()
        if row is None:
            return default
        return row["value"]

    def kv_set(self, role_id, key, value):
        self.db.execute("INSERT OR REPLACE INTO kv(role_id, key, value) VALUES(?,?,?)",
                        (role_id, key, str(value)))
        self._commit()

    def kv_items(self, role_id, prefix=""):
        rows = self.db.execute("SELECT key, value FROM kv WHERE role_id=? ORDER BY key", (role_id,)).fetchall()
        return [dict(r) for r in rows if r["key"].startswith(prefix)]

    # ---------------- cards (mutations) ----------------
    def update_card(self, role_id, card_id, **fields):
        if not fields:
            return
        cols = ", ".join("%s=?" % k for k in fields)
        self.db.execute("UPDATE cards SET %s WHERE role_id=? AND id=?" % cols, list(fields.values()) + [role_id, card_id])
        self._commit()

    def delete_card(self, role_id, card_id):
        self.db.execute("UPDATE slots SET knight_id=0 WHERE role_id=? AND knight_id=?", (role_id, card_id))
        for col in ("weapon_id", "armor_id", "horse_id", "book_id"):
            self.db.execute("UPDATE slots SET %s=0 WHERE role_id=? AND %s=?" % (col, col), (role_id, card_id))
        self.db.execute("DELETE FROM cards WHERE role_id=? AND id=?", (role_id, card_id))
        self._commit()

    # ---------------- items (mutations) ----------------
    def count_item(self, role_id, xml_id):
        rows = self.db.execute("SELECT stack_size FROM items WHERE role_id=? AND xml_id=?", (role_id, xml_id)).fetchall()
        return sum(r["stack_size"] for r in rows)

    def consume_item(self, role_id, xml_id, size=1):
        """Removes `size` units of item xml_id across stacks. Returns False if not enough."""
        rows = self.db.execute("SELECT id, stack_size FROM items WHERE role_id=? AND xml_id=? ORDER BY id",
                               (role_id, xml_id)).fetchall()
        total = sum(r["stack_size"] for r in rows)
        if total < size:
            return False
        left = size
        for r in rows:
            if left <= 0:
                break
            take = min(left, r["stack_size"])
            if take >= r["stack_size"]:
                self.db.execute("DELETE FROM items WHERE id=?", (r["id"],))
            else:
                self.db.execute("UPDATE items SET stack_size=? WHERE id=?", (r["stack_size"] - take, r["id"]))
            left -= take
        self._commit()
        return True

    def consume_item_by_id(self, role_id, item_id, size=1):
        row = self.get_item(role_id, item_id)
        if not row or row["stack_size"] < size:
            return False
        self.set_item_stack(item_id, row["stack_size"] - size)
        return True

    # ---------------- arena extensions ----------------
    def update_arena(self, role_id, **fields):
        if not fields:
            return
        self.get_arena(role_id)
        cols = ", ".join("%s=?" % k for k in fields)
        self.db.execute("UPDATE arena SET %s WHERE role_id=?" % cols, list(fields.values()) + [role_id])
        self._commit()

    def arena_top_roles(self, limit=50):
        rows = self.db.execute(
            "SELECT r.*, a.rank AS arena_rank, a.highest_rank, a.last_rank, a.amount AS arena_amount "
            "FROM arena a JOIN roles r ON r.id = a.role_id ORDER BY a.rank ASC, r.id ASC LIMIT ?",
            (int(limit),)).fetchall()
        out = []
        for r in rows:
            rd = dict(r)
            rd["rank"] = rd.pop("arena_rank")
            out.append((rd, {"rank": rd["rank"], "amount": rd.get("arena_amount", 0)}))
        return out

    def add_arena_report(self, role_id, opponent_name, is_win, is_initiative, rank=0, unread=1):
        self.db.execute(
            "INSERT INTO arena_reports(role_id, opponent_name, time, is_win, is_initiative, rank, unread) "
            "VALUES(?,?,?,?,?,?,?)",
            (role_id, opponent_name, now(), 1 if is_win else 0, 1 if is_initiative else 0, int(rank), int(unread)))
        self.db.execute("DELETE FROM arena_reports WHERE role_id=? AND id NOT IN "
                        "(SELECT id FROM arena_reports WHERE role_id=? ORDER BY id DESC LIMIT 50)",
                        (role_id, role_id))
        self._commit()

    def arena_reports(self, role_id, limit=50):
        rows = self.db.execute("SELECT * FROM arena_reports WHERE role_id=? ORDER BY id DESC LIMIT ?",
                               (role_id, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def arena_unread_reports(self, role_id):
        row = self.db.execute("SELECT COUNT(*) AS n FROM arena_reports WHERE role_id=? AND unread=1 AND is_initiative=0",
                              (role_id,)).fetchone()
        return int(row["n"] or 0)

    def arena_mark_reports_read(self, role_id):
        self.db.execute("UPDATE arena_reports SET unread=0 WHERE role_id=?", (role_id,))
        self._commit()

    def arena_shop_counts(self, role_id):
        rows = self.db.execute("SELECT xml_id, count FROM arena_shop WHERE role_id=?", (role_id,)).fetchall()
        return {r["xml_id"]: r["count"] for r in rows}

    def arena_shop_add(self, role_id, xml_id, num):
        self.db.execute(
            "INSERT INTO arena_shop(role_id, xml_id, count, day) VALUES(?,?,?,?) "
            "ON CONFLICT(role_id, xml_id) DO UPDATE SET count = count + excluded.count, day = excluded.day",
            (role_id, int(xml_id), int(num), now() // 86400))
        self._commit()

    def find_role_by_name(self, name):
        row = self.db.execute("SELECT * FROM roles WHERE name=? LIMIT 1", (name,)).fetchone()
        return dict(row) if row else None

    def spend_gold(self, role_id, gold):
        r = self.get_role(role_id)
        if not r or gold < 0:
            return False
        have = (r["purchased_gold"] or 0) + (r["presented_gold"] or 0)
        if have < gold:
            return False
        p = min(r["presented_gold"] or 0, gold)
        self.update_role_fields(role_id, presented_gold=(r["presented_gold"] or 0) - p,
                                purchased_gold=(r["purchased_gold"] or 0) - (gold - p))
        return True
