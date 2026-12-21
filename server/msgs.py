# -*- coding: utf-8 -*-
"""Protobuf message builders shared between game.py and gameplay.py."""


def card_knight(c):
    return {
        "id": c["id"],
        "level": c["level"],
        "exp": c["exp"],
        "skillInfoId": c["skill_info_id"],
        "time": c["create_time"],
        "knightInfoId": c["xml_id"],
        "knightAdvance": c["advance"],
        "advanceExp": c["advance_exp"],
        "initStar": c["init_star"],
    }


def card_equipment(c):
    return {
        "id": c["id"],
        "level": c["level"],
        "exp": c["exp"],
        "time": c["create_time"],
        "equipmentInfoId": c["xml_id"],
        "skillInfoId": c["skill_info_id"],
        "equipmentAdvance": c["advance"],
        "advanceExp": c["advance_exp"],
        "initStar": c["init_star"],
    }


def card_msg(c):
    return card_knight(c) if c["kind"] == 0 else card_equipment(c)


def item_msg(it):
    return {"id": it["id"], "stackSize": it["stack_size"], "itemInfoId": it["xml_id"]}


def simple_mail_msg(m):
    return {"id": m["id"], "mailInfoId": m["mail_info_id"]}


def role_msg(r):
    return {
        "id": r["id"],
        "name": r["name"],
        "level": r["level"],
        "exp": r["exp"],
        "purchasedGold": r["purchased_gold"],
        "presentedGold": r["presented_gold"],
        "unsafeMoney": r["unsafe_money"],
        "safeMoney": r["safe_money"],
        "energy": r["energy"],
        "physical": r["physical"],
        "offenseCount": 0,
        "offenseWinCount": 0,
        "offenseMoney": 0,
        "offenseCardAndItemCount": 0,
        "defenseCount": 0,
        "defenseWinCount": 0,
        "defenseMoney": 0,
        "guideInfoId": r["guide_info_id"],
        "addedSlotSize": r["added_slot_size"],
        "isPicked": bool(r["is_picked"]),
        "loginCount": r["login_count"],
        "lastLoginTime": r["last_login_time"],
        "rechargeCount": r["recharge_count"],
        "lastRechargeTime": r["last_recharge_time"],
        "friendSize": r["friend_size"],
        "roleInfoId": r["level"],
        "inviteCode": r["invite_code"] or "",
        "usedInviteCode": r["used_invite_code"] or "",
        "usedGiftCode": r["used_gift_code"] or "",
        "weiboCount": r["weibo_count"],
        "vipLevel": r["vip_level"],
        "goldConsume": r["gold_consume"],
        "credits": r["credits"],
        "inspireWulinNum": 0,
    }
