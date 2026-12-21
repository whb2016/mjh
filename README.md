# 萌江湖 4.1.0 私服 + 新版安卓适配

目标 APK：`apks/475745.apk`（Adobe AIR 15 游戏，包名 `air.com.uuzu.mjhapk.A360`，版本 4.1.0 / 4001000，仅 armeabi-v7a）。

- 后端服务：`server/`
- 改好的安装包（AIR 15 / 仅 armeabi-v7a，旧版）：`output/mengjianghu_private_4.1.0_android28.apk`（prod）、`output/mengjianghu_private_4.1.0_android28_local.apk`（本地），v1 + v2 签名，minSdk 23 / targetSdk 28
- arm64 版安装包（AIR 33 运行时，`lib/arm64-v8a` + `lib/armeabi-v7a`，已移除 360 SDK）：`output/mengjianghu_private_4.1.0_arm64.apk`（prod）、`output/mengjianghu_private_4.1.0_arm64_local.apk`（本地），供纯 64 位设备 / 鸿蒙卓易通使用
- 解包/重打包工作目录：`work/apk475/`（AIR 15，apktool 解码，已修改）；`work/apk33/`（AIR 33，arm64 版）

## 1. 启动后端

```powershell
cd D:\tmp\mengjianghu\server
python main.py
```

- 监听：HTTP `0.0.0.0:30000`，游戏 TCP `0.0.0.0:30001`（配置见 `server/config.json`；原 HTTP 8080 端口已改用 30000）。
- 数据：`server/mj.db`（SQLite，首次运行自动建表），静态表 XML 来自 `server/data/`。
- `server/config.json` 用于本地/局域网：`public_host=192.168.5.40`、`bind_host=0.0.0.0`、HTTP 30000 / 游戏 30001，手机与电脑需在同一局域网，Windows 防火墙需放行入站 30000 / 30001 端口。
- 云端部署用 `server/config.prod.json`（`python3 main.py --config config.prod.json`）：`bind_host=0.0.0.0`、`public_host=<你的域名>`（仓库里的 `config.prod.json` 用占位符 `your-domain.example`，部署前改成自己的域名），HTTP 30000 / 游戏 30001 直接监听；HTTP 由服务器 nginx 的 80 端口反代到 `127.0.0.1:30000`，游戏 TCP 30001 由安全组放行后客户端直连后端（不需要 nginx stream；30000 不对外开放）。若想让 30001 也走 nginx，则把 `bind_host` 改回 `127.0.0.1` 并加 stream 块（见下方“部署到云服务器”）。
- 自测：
  - `python tools/test_client.py`（模拟完整登录/创角/选角/抽卡/装备/充值/月卡流程 + 任务/竞技场/副本/转盘/签到等玩法协议冒烟，末行输出 `ALL TESTS PASSED`）。
  - `python work/test_play.py`（玩法详细用例：任务、竞技场、普通/精英副本、扫荡、碎片/节日副本、转盘抽奖、商城、邮件、签到、强化，末行 `FAILS: 0`；会新建角色并直接改 `server/mj.db` 造数据，仅用于测试）。
  - `python work/test_growth.py`（养成用例：合成/进阶/升星/转生/洗练/分解/秘籍融合/碎片兑换/复刻/秘籍合成，末行 `FAILS: 0`）。
  - `python work/test_social.py`（帮派、世界 Boss、比武/武道/夺宝协议用例，两个客户端模拟帮主/成员，末行 `FAILS: 0`；同样会新建角色并直接改 `server/mj.db`，注意它会清空 `sept_*`/`world_boss` 表，会重置模拟器角色的帮派归属）。
  - `python work/test_activity.py`（活动领奖用例：升级礼包/首充礼包/100天奖励/对酒/参拜神仙的 `FinishActivity` 发奖、`AddActivity` 推送顺序、`Flush→GetActivity` 持久化、重复领取/条件不足错误码、参拜连续天数与断签、对酒用假时钟在进程内直接调 `MoreMixin.on_FinishActivity` 验证窗口与回满行动力体力，46 项断言，末行 `FAILS: 0`；新建临时角色测完即删）。
  - `python work/test_collect.py`（收集活动 `GetCollectionUI`/`ExecuteCollectionTask` 协议用例，8 项断言，末行 `FAILS: 0`；新建临时角色测完即删）。
  - `python work/test_handbook.py`（成就/图鉴 `GetHandbook`/`AddHandbook`/`GetAchievement`/`AddAchievement`/`GetAchievementAward`/`ReceiveAchievementAward` 协议用例，22 项断言，末行 `FAILS: 0`；新建临时角色测完即删）。
  - `python work/test_rank.py`（排行页 `GetRoleGradeRank`/`DeadBattleSort` 以及打开排行页时的 5 连发请求 `GetRoleGradeRank`+`GetSeptGradeRank`+`GetRanking`+`DeadBattleSort`+`GetChivalrousRank` 全部回包校验，24 项断言，末行 `FAILS: 0`；新建临时角色测完即删）。
  - `python work/test_pills.py`（升级回满行动力、`FlushPrivilegeItemStatus` 每日行动丹/体力丹可用次数、`UseItem` 次数扣减/上限 10102/已满 10158·10159、VIP1~3 上限、充值升 VIP 推送，26 项断言，末行 `FAILS: 0`；新建临时角色测完即删）。

`server/config.json` 主要字段：`public_host`（下发给客户端/用于拼接的局域网 IP）、`game_port`、`http_port`、`zone_id`、`starting_silver`、`skip_tutorial`（默认 `false`，即新角色走完整新手引导；设为 `true` 则创角即跳过引导，见第 4 节“新手引导说明”）。

### HTTP 接口

- `POST /login.php`（JSON 或表单）
  - `action=register` / `reg`：`username`（2-20 位字母/数字/下划线，`^[A-Za-z0-9_]{2,20}$`）、`password`（4-32 位可见 ASCII）。成功 `{"ret":0,"uuid":...}`；用户名重复 `ret=1001`；格式不合法 `ret=1003`。
  - `action=login` / `signin`：成功 `{"ret":0,"uuid":...}`；用户名或密码错误 `ret=1002`。
  - 旧版 `uuid` 登录仍兼容（无账号时自动生成）。
- `GET /login.php?password=acct:<username>:<password>&...`：客户端拿到 `acct:` 凭据后换取游戏 token 的流程。
- `GET /login.php?uuid=<uuid>&...`：直接用 uuid 换游戏 token。
- `/__pay?serial=&product=&role=&zone=&amount=`：本地支付回调，立即把订单标记为已支付并发放元宝/VIP/月卡（由 `LocalBridge` 在点击充值时调用）。
- `/com.uuzu.mjhapk.360.version`、`/com.uuzu.mjhapk.360/4.1.0/patch.xml`：热更新检查（空补丁）。
- `/health`

日志中 `password` 参数统一显示为 `***`。

### 已实现协议

- 账号/角色：`Login`、`Create`、`Select`、`Pick`（新手选侠客 → `AddCard`/`Pick`）、`Flush`。
- `Flush` 的顺序：先推 `GetRole`、`GetCard`、`GetSlotList`、`GetItem`、`GetSimpleMail`、`GetArena`、`GetActivity`、`FlushPrivilegeItemStatus`，最后才发 `Flush` 本身。客户端同步处理每个包，`HandlerGame.flush()` 会立刻读取侠客/卡牌模型，顺序反了会抛异常并导致客户端反复重发请求。
- 装备/卸下（`EquipCard`/`UnequipCard`）、引导（`Guide`）、`GetTime`/`KeepAlive`、主页与活动状态（`GetMainUIStatus`、`GetRemainingDuration`、`GetRanking`、`GetVipInfo`、`GetMonthCardInfo`、`GetGodOfWealthStatus`、`GetSecretAreaTime`、`RequestCrossTime`、`CheckFortuneBagStatus`、`GetBRichTime`、`GetAchievement`、`GetHandbook`、`GetGroupbuyStart` 等）。成就/图鉴另有 `AddHandbook`/`AddAchievement` 推送与 `GetAchievementAward`/`ReceiveAchievementAward` 成就宝箱领取（见第 4 节“成就 / 图鉴”）。
- `GetAutoDungeonStatus`：客户端 C2S 用 `NORMAL=1/ELITE=2`，S2C 处理器却按 `0/1` 匹配，服务端回包时已做 `difficulty-1` 映射，否则主界面“刷新客户端数据...”的等待遮罩不会消失。
- `EnterActivitiesUI`、`EnterActivityUI`、`ConfigurableActivityState`、`GetConfigurableActivityReward`、`GetRecommandedActivity`、`SaleItemCheck`：商城/活动界面所需的空实现，避免等待遮罩卡住。
- 充值/月卡：`ProcessOrder`、`UseMonthCard`、`__pay` 本地回调（`order granted ...` 日志会记录发放结果）。
- 玩法后端（`server/gameplay.py`、`gameplay_arena.py`、`gameplay_dungeon.py`、`gameplay_more.py`，与 `game.Session` 混入）：
  - **任务/闯荡江湖**：`TaskList`、`ExecuteTask`（剧情/收集类分步累加进度，战斗类按 `combat` 战力对比判定胜负；体力消耗、经验/银两/掉落奖励、章节推进与难度 1-5 循环，完成时推 `AddTask`）。
  - **竞技场**：`GetArenaRole`（真实玩家排名 + 按名次生成的机器人对手与对应侠客）、`Arena`（战力对比、排名交换、声望/经验奖励、战报、冷却与每日次数）、`GetRanking`、`NewArenaReportNum`、`ArenaReportList`、`GetArenaShopUI`、`PurchaseGoods`（声望商店）、`GetArenaDekaronBuyCost`/`BuyArenaDekaron`（元宝购买次数）、`GetRemainingArenaAwardDuration`/`GetArenaAward`/`ReceiveArenaAward`（每日 21:00 结算宝箱）。
  - **副本**：`GetDungeon`/`ExecuteDungeon`（普通+精英 HideCity 链式副本、解锁进度、体力消耗、经验/银两/掉落、战力对比）、`GetResetDungeonPrice`/`ResetDungeon`（VIP 加成重置次数）、`GetAutoDungeonStatus`/`GetAutoDungeon`/`OpenAutoDungeon`/`CloseAutoDungeon`/`SpeedAutoDungeon`（30 秒一步的自动扫荡、元宝加速）；碎片活动副本 `GetActivityDungeon`/`ExecuteActivityDungeon`/`GetResetActivityDungeonPrice`/`ResetActivityDungeon`；节日副本 `CheckFestivalStatus`/`GetFestivalDungeon`/`ExecuteFestivalDungeon`。
  - **夺宝转盘（幸运转盘/积分抽奖）**：`CheckPokieStatus`、`PokieBaseInfo`、`ApplyPokieList`（8 个奖品格刷新）、`StartPlayPokie`（1/10/50 连抽，消耗转盘礼券 114，奖励与积分/点数入账）、`GetPokieRank`、`GetPokieRankReward`。
  - **商城/道具**：`PurchaseItem`（银两/元宝/积分购买道具）、`PurchaseSaleItem`（宝箱开侠客/装备/道具/掉落包）、`ExchangeCard`（碎片兑换卡牌）、`UseItem`（体力/行动力/银票/经验丹等）。
  - **VIP（`server/gameplay_more.py`、`server/mjdata.py`）**：充值弹窗“查看详情”打开的 VIP 面板按 `GetVipInfo` → `GetVipGiftStatus` → `GetVipShopItemStatus` 的顺序请求数据，缺任何一个回包都会一直卡在“正在请求VIP数据”。现实现：`GetVipInfo`（`vip.level/exp` 与 `canGetGift`：VIP≥1 且今日未领）、`GetVipGiftStatus`（12 个 VIP 大礼包 `canBuy`，按 kv `vip_gifts_bought` 永久限购 1 次）、`GetVipShopItemStatus`（`vip_shop_item_info.xml` 全部 189 条，`infoId`=行 id、`count`=当日剩余可购次数）、`GetVipDailyGift`（按 `vip_level_info.xml` 当日礼包发放，奖励入账并推状态，重复领取回 10099）、`BuyVipGift`（按 `vip_level_gift_info.xml` 校验 VIP 等级、扣元宝/银两、发奖，重复/超限回 10101）、VIP 商城购买（`PurchaseItem`/`PurchaseSaleItem` 的 `purchaseType=6`：按角色当前 VIP 等级匹配 `vip_shop_item_info.xml` 行的 `re_type/re_id`，校验单价与每日限购 `ban_num`，购买后推一条只含该行的 `GetVipShopItemStatus` 以刷新客户端对应商品）。充值发放（`on_ProcessOrder` 成功发元宝）后在 `GetRole` 之前主动推送一条最新 `GetVipInfo`（`push_vip_info`，含新 `vip_exp`/`vip_level`/`canGetGift`），客户端补丁见第 2 节 `VipService`/`UIRechargeList`，使打开的 VIP 面板和充值弹窗在每次充值后实时刷新经验进度与“再充值 X 元宝”文字。`server/rewards.py` 的 `grant_by_text` 同时把不带“宝箱”二字的“必出四星侠客 / 必出五星武器”等名称交给 `_grant_chest`，否则 VIP1~6 大礼包里的 `必出X星…` 奖励会发不出东西。 `_pick_knight`/`_pick_equipment` 排除强化材料/测试卡（9998 受伤的无牙道姑、9999 武将狗粮1W一个、9999 装备狗粮1W一个、10000/10001 测试用武器/防具），否则商城“五星侠客宝箱”等随机 5 星宝箱会抽出“武将狗粮1W一个”；排除后商城 5 星侠客宝箱（207，450 元宝）从 68 个 5★基础侠客中随机，阵营宝箱 203~206 按豪侠/情侠/义侠/群侠各抽对应阵营（15/14/15/24 个），只会出基础形态，不会出【真】【圣】【神】或高星形态。
  - **签到/活动**：`LoginReward`/`LoginRewardBranch`（免费领取侠客，每日 3 次）、`GetDailyLoginRewards`/`ExecuteDailyLoginRewards`（每日登录翻牌）、`FinishActivity` + `GetActivity`/`AddActivity`（活动领奖：升级礼包 1201~1227 按等级永久一次、首充礼包 1001 按 `recharge_count`、100天奖励 1101~1200 按 `login_count`、对酒 1301/1302 每日 12-13 点 / 18-19 点回满行动力体力、参拜神仙 3010~3012 每日一次按连续天数发 80/100/120 元宝）。按 `activity_info.xml` 的 `award_type` 发放：2 银两、3 元宝、4 `drop_info.xml` 掉落（数量取掉落名里的 `*N`，无则取 `summary_N`，如小喇叭×10、免战牌×1；随机星级的侠客/装备/宝箱由 `rewards.grant_drop`/`grant_by_text` 解析）。领奖成功先推 `AddActivity{id,endTime}` 再回 `FinishActivity`，`Flush` 的 `GetActivity` 返回全部已完成活动（永久活动 kv `activity_done_<id>`；对酒 kv `activity_day_<id>` 存时间戳，仅当日有效；参拜按 `angel_day`/`angel_streak` 推导前 N 个已完成并回填 `angel_done_<id>`）；客户端 `ActivityModel.addActivity`/`setActivityList` 据此把按钮置灰为“已领取/已完成”（`btnGo` 第 3 帧）并刷新页签红点。重复领取永久活动回 10098“您已经领过奖励了”，每日活动回 10113“大侠，您已领取今日奖励！请明天再来！”，等级不足回 10012，条件不足回 10041，未到时间回 10163。 收集活动：`GetCollectionUI`（读 `Collection_info.xml` 返回每条的 `isAward`/`rewardTime`，已领记 kv `collection_done_<id>`）、`ExecuteCollectionTask`（按 `typeN/idN` 校验角色卡牌 combo code——侠客取 `knight_info.xml` 的 `reincarnate_code`，与客户端 `CCard.comboCode` 一致，【神】形态同码；达标后发放 `rewardtype`/`value` 侠客或装备并推 `GetCard` 再回包，重复领回 10098、未达标回 10041）。
  - **邮件**：`GetMail`、`ReadMail`、`ProcessMail`（附件领取，状态 1→2→3）。
  - **侠客培养**：`StrengthenCard`（消耗其他卡牌强化目标，经验按品质倍率与随机 0.6-0.7 折算、消耗银两）。
  - **帮派（`server/gameplay_sept.py`）**：`CreateSept`/`GetCreateSeptColdDownTime`（400 元宝 + 30000 银两，初始化 24 条帮派任务）、`GetSeptList`/`FindSeptByName`/`LookSeptInfo`、`RequestAddSept`/`ConfirmAddSept`（邮件 15 申请 → 帮主审批，通过/拒绝分别发邮件 16/17 并推 `AddSimpleMail`）、`GetNotify`/`SetNotify`、`GetSeptMemberList`/`SetPosition`/`ResetPosition`/`ChangeMaster`/`DeleteMember`/`QuitSept`/`Disband`、`UpLevel`（建设度升级）、`GrantExploit`（6 小时冷却、≥2 帮贡可授予元宝/银两）、`GetSeptTask`/`ExecuteSeptTask`（进度类 + 打怪类，奖励帮贡/银两/个人帮贡+贡献）、`GetResetSeptTaskPrice`/`ResetSeptTask`/`MemberResetSeptTask`、`GetSeptEventList`（事件 40001-40004）、帮战：`GetSeptBattleMoney`/`SeptBattlePreview`/`SeptBattleApply`（报名费、10 个据点、推 `SeptBattleNotify`）、`SeptBattlePoint`/`SeptBattleChallenge`（占点/夺点、60 秒冷却、推 `Att/DefSeptChallengeNotify`、5/5 据点或 600 秒结束并推 `SeptBattleEnd`）、帮派入侵：`GetSeptMonsterInfo`/`AttackSeptMonster`/`BuySeptSoulBuf`（每日 50 元宝鼓舞、魂额外 ×1.5）/`GetSoul`/`RequestSeptMemHelp`/`GetSeptGradeRank`。`GetMail` 现会返回邮件 `key/value/sourceId` 正文；商城 `_pay_currency` 支持 pay 3（个人帮贡）与 pay 7（帮派魂值）。
  - **世界 Boss（`server/gameplay_worldboss.py`）**：`EnterWorldBossUI`/`EnterWorldBossBattleUI`（30 级开放，每日 10:00-24:00 UTC+8，配置 `worldboss_start`/`worldboss_duration`/`worldboss_hp`(每击 -1 血)/`worldboss_cd`/`worldboss_kill_bonus`/`worldboss_boss`，默认按日轮换 boss 1..8）、`WorldBossRank`（真实玩家 + 风清扬/令狐冲/郭靖 NPC 补位）、`WorldBossBattle`（按攻/防计算本次侠义值，写 `wb_score`，击杀者加击杀奖励并结算，冷却 30 秒，推 `WorldBossSurpusCount`）、`WorldBossClearCD`（元宝清冷却，VIP8 七折）、`WorldBossEnd`（上次结算信息）、`WorldBossGiveReward`（按 `boss_reward.xml` 的排名/侠义值/击杀奖励发放，结算时向全体推送 `WorldBossEndNotify`）。
  - **比武/武道/夺宝（`server/gameplay_arena.py`）**：`GetChallengeRole`/`GetEnemyRole`/`SearchChallengeRole`（列表 10 条分页，真实玩家不足时补机器人，带武道值与称号）、`GetChivalrousInfo`/`GetChivalrousUI`/`GetChivalrousRank`、`BuyChivalrousBuf`（双倍/三倍比武 buff 次数，首买免费/VIP 优惠）、`Challenge`（消耗行动力，攻防对比定胜负，胜利得经验/银两/武道值/比武积分，双/三倍倍率 5/10/15、可抢银两，失败扣武道值）、`GetChivalrousReward`（每周按排名档位发 `rank_rewards.xml` 奖励，重复领取 10026）、夺宝：`GetLootRole`/`Loot`（消耗行动力、胜利获得持有道具）。武道 tab 由客户端 150 级限制。
  - **养成（`server/gameplay_growth.py`）**：`CompoundEquip`（装备合成）、`AdvanceCard`（进阶）、`RaiseStar`（升星）、`Reincarnate`（转生，道具/侠客两种模式）、`Refining`（洗练）、`Resolve`（分解）、`ExecuteIntegrate`（秘籍融合）、`ExchangeFragment`（碎片兑换侠客）、`ReproduceCard`（复刻）、`StartSynthesis`/`EndSynthesis`（秘籍合成）。
- 其余玩法（好友/聊天/跨服 PK/玫瑰/摇钱树 BRich/福袋/至尊转盘/点券夺宝/精华商店商品/至尊转盘等）暂未实现；`GetSecretShopData`/`RefreshSecretShop` 返回空商品列表（让固定活动页“精华商店”的等待遮罩消失，可切到“江湖BOSS”页签），其余未知请求只记录 `unhandled ... id=...` 日志、不回包。

## 2. APK 修改内容

### 新版安卓兼容（minSdk 23 / targetSdk 28）
- `AndroidManifest.xml`：minSdk 23（Android 6.0）/ targetSdk 28；`usesCleartextTraffic="true"`、`extractNativeLibs="true"`；`AppEntry` 设 `exported="true"`；360 SDK 的 Activity/Service/Receiver 全部 `enabled="false"`；补齐 `res/raw` 占位文件与 `res/values/raws.xml`。
- 原生库（`lib/armeabi-v7a/`）：
  - `libCore.so`（17 处 text relocation）与 `libysshared.so`（3 处）：由 `tools/fix_elf_textrel.py` 将 `ldr` 改写为 PC 相对 `add`（远端 7 处改写为指向字面量池中的短字符串 `%s`/`x`），并把 text relocation 置为 `R_ARM_NONE`、移除 `DT_TEXTREL`，不产生 W+E 段（targetSdk ≥ 26 的 linker 会拒绝 W+E）。
  - 原私有平台库 `libstagefright_froyo.so`、`libstagefright_honeycomb.so` 已删除；新增自建桩库 `libutils.so`、`libstagefright.so`、`libui.so`（`tools/build_stub_libs.py`）满足 `libCore.so` 的 `android::` 依赖。
- 签名：`work/mj.p12`（storepass/keypass `android`，alias `mj`），v1（jarsigner）＋ v2（`tools/apk_sign_v2.py`）。

### 账号登录/注册（替换 360 登录）
- `work/apk475/smali/com/uuzu/ane/function/LocalAuth.smali`（由 `tools/auth_src/com/uuzu/ane/function/LocalAuth.java` 编译，dex 反汇编工具见 `work/auth_build/toolsrc/Dex2Smali.java`）：原生 `AlertDialog`，标题“萌江湖”，提示“请输入账号密码，首次使用请点击‘注册’”，用户名/密码两个输入框，按钮“注册 / 取消 / 登录”。
  - 注册/登录：POST JSON 到 `http://192.168.5.40:8080/login.php`（`action=register|login`），成功后把用户名/密码存入 `SharedPreferences("mj_auth")`，并派发 `login_result` 状态事件，`<authorizationCode>` 为 `acct:<username>:<password>`；下次启动自动用已保存账号静默登录。
  - 取消：退出应用。
- `D360LoginFunction.smali`、`D360SwitchLoginFunction.smali`：`call()` 不再启动 360 登录页，直接 `LocalAuth.start(context)`。
- `Open360AndroidProxy.as`（主 SWF）：
  - `hasLogin()` 改为 `this._sid != null && this._sid != ""`（原判断在 AS3 里 `null != ""` 为真，导致拿到 `acct:` 凭据后不请求 token）。
  - `statusHandler` 的 `login_result` 分支总是调用 `requestToken()`。
  - `onWantBuyProduct` 在 `addBillHistory` 之后立即调用 `_loopPay.checkWaitingList(true)`，点击充值马上发 `C2S_ProcessOrder`。

### 点击即支付成功（替换 360 支付）
- `D360PayFunction.smali`：点击充值后不再打开 360 支付页，改为 `localPay()` → `LocalBridge.notifyPay(serial, product, role, zone, amount)`，同步（最多 2 秒）HTTP 请求 `http://192.168.5.40:8080/__pay`，服务端立即把订单标记为已支付并发放元宝/VIP；客户端随后的 `C2S_ProcessOrder` 拿到成功状态即弹“充值成功”。
- `D360InitFunction` / `D360onDestoryFunction` / `D360UserexecuteFunction`：360 SDK 初始化/销毁/BBS 调用改为 no-op。
- `AndroidLibImeiFunction.smali`：异常时返回空字符串 `FREObject`，避免 360 相关调用崩溃。

### 主 SWF 补丁（干净版）
- 最终使用的 SWF：`work/main_clean19.swf`，共替换了 15 个脚本（源码在 `work/clean_src/`）：
  - `apploader.HardcodeSetting`：`PATCH_SERVER = "http://192.168.5.40:8080/"`
  - `platform.open360android.Open360AndroidProxy`：上述登录/支付相关修改
  - `ui.uiBeforeInGame.uiBeforeInGameMain.PatchLoadingController`：无补丁内容时（服务端 `patch.xml` 返回 `<root/>`，没有 `<zConfig>` 节点）的 `zConfig` 判断简化为 `String(this._xmlContent.zConfig.@file) != ""`，直接走 `onLoadedZConfig()`，不做任何热更新文件下载。
  - `u3Package.utils.ModifyTextField`：中文字体替换。保留原 TextFormat 的字号/颜色等属性（原实现新建空白 TextFormat 会丢样式），强制 `embedFonts = true`、`bold = false`、字体改为 `zhunyuan`；对带 HTML 标签的文本（`htmlText`）把 `<font face="SimHei/Microsoft YaHei/Arial/...">` 改成 `zhunyuan`、给没有 `face` 属性的 `<font size=... color=...>` 标签（`TxtUtil.setToHtmlTxt` 生成的就是这种）补上 `face="zhunyuan"` 并去掉 `<b>`，重设 `htmlText` 后再按字符用 `getTextFormat/setTextFormat` 保留原字号/颜色、只覆盖字体（原版很多界面文字如“售价：”是 SWF 内嵌 HTML 文本，安卓上没有 SimHei 等系统字体就显示成“☒☒☒”方块）。早退条件收紧为“`embedFonts` 且默认字体是 `zhunyuan` 且首字符实际字体也是 `zhunyuan`”，这样代码之后又把 `htmlText` 改写成纯文本的字段（如比武预览的武道值）也会被重新套用字体。对 `TextFieldType.INPUT` 输入框（起名框 `roleName`）走单独分支：不再重写 `htmlText`（避免把玩家/输入法正在编辑的文本冲掉），只设置 `needsSoftKeyboard = true`、`embedFonts = true` 并套用 `defaultTextFormat`/`setTextFormat`。
  - `u3Package.utils.SearchChildByType`：`searchChildInMovieClip` 遍历完各帧后回到第 1 帧并把第 1 帧的文本字段再收集一次（原实现停在最后一帧，回到第 1 帧时新建的 TextField 实例不会被替换字体）。
  - `MengApplication`（`work/clean_src/MengApplication.as`）：`run()` 里开启 `U3Setting.isReplaceTextField = true`、`U3Setting.localTextFontName = "zhunyuan"`，并从 `ApplicationDomain.currentDomain.getDefinition("language.EmbedCN_ZHUNYUAN_TTF")` 取出 `embbed.swf` 内嵌的中文字体类调用 `flash.text.Font.registerFont` 注册（原版从不注册，所以即使替换成 `zhunyuan` 也渲染不出来）；另外启动一个 300ms 的 `Timer` 递归扫描舞台上的 `TextField`，把所有字段都交给 `ModifyTextField` 处理一遍（不再跳过 `embedFonts == true` 的字段：动态皮肤 SWF 里大量 `DefineEditText` 引用的是空的占位内嵌字体 `SimHei`/`Microsoft YaHei`，原版在安卓上全是方块，例如夺宝结果预览的“夺宝”按钮）；同时遍历 `SimpleButton` 的 `upState/overState/downState`（`SimpleButton` 不是 `DisplayObjectContainer`，按钮状态里的文字字段无法通过子节点遍历访问，这正是夺宝预览按钮文字残留方块的原因）。
  - `ui.uiRequestBattle.TxtPrintJob`：战斗结算逐字打印（`changeTxt`/`goComplete`）原先直接给 `_tf.htmlText` 赋值纯文本，Flash 会按 HTML 默认字体渲染，嵌入字体失效导致经验/银两等数字空白；现改为赋值后按字符 `getTextFormat/setTextFormat` 重新套用 `U3Setting.localTextFontName`（`embedFonts = true`、`bold = false`），再交给 `ColorManager` 上色。
  - `ui.uiPartner.UIPartner`：`equipOperate`（监听 `SLOTCARDCHANGE`）原先在 `cKnightId` 为 0/-1 时直接 return，且只刷新事件对应的那个卡槽；现改为每次装备/卸下/替换后刷新全部卡槽（`SlotUnit.update()`），保证卸下后显示“点击侠客上阵”、替换后旧侠客/空位立即刷新。
  - `ui.uiShop.award.UIShopAward`：商城→抽奖“免费领取侠客”页每秒刷新倒计时时，原先每秒把 `timer1/2/3.htmlText` 重新赋值（`setToHtmlTxt` 生成的 HTML 不带 `face`，Flash 解析 HTML 的那一帧文字会消失，录屏可见每秒 1~2 帧空白，肉眼看就是“可领取/倒计时一直在闪”）。现改为：用 `_lastTxt` 记录每个字段上次渲染的状态键（`a`=可领取、`e`=今日次数已用完、`t`+倒计时串），状态/秒数没变就不重写；需要更新时用 `setPlain()` 直接 `embedFonts=true` + `defaultTextFormat`/`setTextFormat`（`TextFormat(zhunyuan, size, color, false)`）+ `.text` 纯文本渲染，不再走 HTML 解析。
  - `u3Package.utils.TxtUtil`：`setToHtmlTxt` 生成的 `<font size=... color=...>` 标签在 `U3Setting.isReplaceTextField` 时自动带上 `face="zhunyuan"`（并修正原字符串 `'20'color` 缺空格的问题），这样其它界面每秒/每帧用 `setToHtmlTxt` 重设 `htmlText` 的倒计时文字也能立即用内嵌字体渲染，不再等 300ms 字体扫描补字体。
  - `ui.uiVip.service.VipService`：`onGetVipInfo` 每次收到 `S2C_GetVipInfo`（包括服务端在充值发放后主动推送的最新 VIP 信息）都会更新 `_vipInfo`；原版只有在 VIP 等级变化（`SELF.vip` setter 触发 `VIP_UPDATE`）时界面才重绘，且重绘读的还是旧经验。现改为：记录赋值前的 `SELF.vip`，等级未变化时也派发 `VIP_UPDATE`，让打开的 VIP 面板用新的 `_vipInfo.vip.exp` 立即刷新进度条和“再充值 X 元宝升到 VIPn”文字。
  - `platform.recharge.UIRechargeList`：充值弹窗监听 `VIP_UPDATE`（`onVipUpdate`），按新的 `SELF.vip` 和 `_vipService.vipProgress()` 重算并刷新 `discTxt`（“大侠,再充值 X 元宝,就可以升到 VIPn 哦!”），`destroy` 时移除监听。原版只在弹窗打开时算一次，充值后文字不变。
  - `ui.uiPopUp.GameUIPopUpControl`：`initUINotice`/`showUINotice` 改为空实现，不再创建和显示启动后的“游戏公告”界面（`GuideTypeHandleManager` 派发的 `SHOWUINOTICE` 被忽略），进入游戏后直接到首页。
  - `ui.uiChat.chatbubble.ChatButtle`：`init`/`isShow`/`show`/`hide`/`levUp` 改为空实现，去掉主界面右下角悬浮的聊天气泡（原版会加载 `tag/chatIcon0`、`chatIcon1` 并随等级≥5 显示）。
  - `ui.uiLogin.UICreatRole`：创角起名界面（见下方“创角起名输入框与软键盘”）。原脚本只在本地主 SWF 里，`UICreatRole.swf` 只有图形和 `roleName` 输入文本框。
- `work/rep_main/` 里的其他脚本是调试用的日志插桩，**不要打进发布包**。
- `PatchLoadingController` 等脚本里不要插入 `getTimer()` 等未导入的 API，FFDec 替换后运行时会抛异常（`setTextFormat` 的参数顺序是 `(format, beginIndex, endIndex)`，传错会抛 `TypeError #1034`）。

### 其他
- `assets/zConfig/zone.xml`、`zone.test.xml`、`config.xml`：服务器地址改为 `192.168.5.40:30001`，登录地址 `http://192.168.5.40:8080`。
- `assets/Meng360Apk.swf` 的 `PATCH_SERVER` 同样已改为 `http://192.168.5.40:8080/`。

### AIR 33 运行时（arm64-v8a + armeabi-v7a）与移除 360 SDK（`work/apk33/`）
- 动机：原包只有 AIR 15 的 32 位 `libCore.so`，纯 64 位环境（鸿蒙卓易通等）装不上或开屏闪退。改用 Harman AIR SDK 33.1.1.935 的 Android 运行时：`lib/arm64-v8a/{libCore.so,libc++.so,libc++_shared.so,libysshared.so}` + `lib/armeabi-v7a/` 同名库（SDK 自带的 `runtimes/air/android/device/arm8/Runtime.apk` 与 `device/Runtime.apk`，无需再改 text relocation；AIR 33 的 `libCore.so` 已内置 FRE JNI）。
- 获取 SDK：`https://airsdk.wxlift.com`（先 GET `/api/config-settings/download` 拿会话 cookie + id，再 GET `/api/versions/33.1.1.935/sdks/AIRSDK_Windows.zip?id=<id>`；单连接限速，可用 `work/_air/dl.py` 分段多线程下载，684MB）。解压后关键文件：`lib/adt.jar`、`lib/android/lib/runtimeClasses.jar`、`lib/android/lib/resources/{app_entry,captive_runtime}/res`、`lib/android/bin/{aapt,aapt2,adb.exe}`、`runtimes/air/android/device/{,arm8/}Runtime.apk`。
- 打包方式：用 ADT 生成骨架 APK（`java -jar adt.jar -package -target apk-captive-runtime -arch armv8|armv7 -storetype pkcs12 -keystore work/mj.p12 -storepass android -alias mj -keypass android out.apk app_ext.xml -extdir anes -C app .`），`app` 为原 assets（去掉旧 META-INF），`anes/` 为两个占位 ANE（extension.xml 里在原 `Android-ARM` 平台外克隆一份 `Android-ARM64`；jar 里的 `FREInitializer` 桩类须用 `javac --release 8` 编译，否则 ADT 自带的 dx 解析不了 Java 24 class）。ADT 会生成新的 `AppEntry`（`air.com.uuzu.mjhapk.A360.AppEntry`）、资源和新 `classes.dex`（AIR 33 `com.adobe.air.*`/`com.adobe.flashruntime.*`/`com.harman.*` 运行时类）。生成的 `res/values/raws.xml` 会让 apktool 重打包失败，已改为空占位文件 `res/raw/{debugger,mms_cfg,ss_cfg,ss_sgn}` 并删掉 `raws.xml`。
- `work/apk33/` 是在 ADT 骨架（apktool 反编译）上改出来的：`smali/com/uuzu/` 换回旧工程的 `ane`/`androidlib`（LocalAuth/LocalBridge/D360* 等真实类）；`lib/arm64-v8a` 用 armv8 版、`lib/armeabi-v7a` 用 armv7 版；`assets/META-INF/AIR/extensions/*/META-INF/ANE/extension.xml` 含 `Android-ARM64` 平台，扩展目录里保留 `Android-ARM64/library.swf` 与顶层 `library.swf`。
- 移除 360 SDK：
  - 删除 `smali/com/qihoo*`、`smali/com/qihoopp*`、`smali/com/alipay*`、`smali/com/yeepay*`、`smali/cn/pp*` 等 360/支付 SDK 包；`smali/com/uuzu/ane/function/` 里 `D360LoginFunction`/`D360SwitchLoginFunction` 改为直接 `LocalAuth.start(freContext)`，`D360UserexecuteFunction` 改为空实现，`D360PayFunction` 去掉 360 支付回调与 `getPayIntent`，只保留 `localPay()` → `LocalBridge.notifyPay(...)`（类名/方法名保留，因为主 SWF 里的 AS3 扩展接口仍按这些名字调用）；`LocalAuth`、`LocalBridge`、`QihooPayInfo` 等本地实现类保留。
  - `AndroidManifest.xml`：删除全部 `com.qihoo*`/`com.qihoopp*` Activity/Service/Receiver、`QHOPENSDK_*` meta-data 和 `<queries>`；加 `<uses-sdk minSdkVersion=23 targetSdkVersion=28/>`、`android:extractNativeLibs="true"`、`android:usesCleartextTraffic="true"`。包名仍是 `air.com.uuzu.mjhapk.A360`（SWF/扩展名/资源名未改）。
  - 删除 `assets/360sdk_res`、`assets/libclearsdk.gzip(.ver)`、`assets/so`。
  - `assets/META-INF/AIR/application.xml` 的 `<android>` 块重写为干净的最小配置（uses-sdk、supports-screens、权限只留 INTERNET/网络状态/存储等，去掉短信/电话/定位，application 为空），`<extensions>` 仍列 `com.uuzu.ane.android360`、`com.uuzu.ane.androidlib`（打包时嵌入的 ANE 描述符）。
- 软键盘补丁（AIR 33 版）：与 AIR 15 版同样的思路移植到 `work/apk33/smali/com/adobe/air/AIRWindowSurfaceView.smali`（`mjKbTask/mjKbShown/mjKbWatching` 字段、`mjStartWatch/mjShowKb/mjWatchKeyboard/run` 方法、`onCreateInputConnection` 可编辑分支调用、`onTouchEvent` 末尾 `nativeIsEditable()` 为真时 `mjShowKb()`）；`AndroidActivityWrapper.getOverlaysLayout(Z)` 同样始终创建 overlays 布局。AIR 33 的 `showSoftKeyboard(true)` 会 `requestFocus()` + `requestFocusFromTouch()` + `imm.showSoftInput(view, 1, receiver)`。
- 实测（MuMu Player 12 / Android 12 x86_64，Houdini 以 arm64-v8a 运行）：`AIR RUNTIME: Version 33,1,1,935 - platform Android-ARM64`，两个扩展 `Loading extension ... on Android-ARM64`；注册 `mj33test2`/`test1234` → 创角（点起名框 `showSoftInput`，`mInputShown=true`，输入 “Meng33”）→ 新手引导 → 主界面；商城 → 充值 → 6 元：服务端 `__pay` 回调 `order granted ... recharge_gold 60`，界面 VIP1、元宝 60。测试账号（`mj33test`、`mj33test2`，角色 156/157）及其数据已从 `server/mj.db` 清理（清理前备份在 `work/mj.db.bak_before_mj33_cleanup`）。

## 3. 重新构建

```powershell
# 1) 如需重建主 SWF（从原版 SWF 开始，依次替换 8 个脚本）
cp work/orig_check/com.uuzu.mjhapk.360.swf work/main_clean.swf
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean.swf work/main_clean2.swf apploader.HardcodeSetting work/clean_src/HardcodeSetting.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean2.swf work/main_clean3.swf platform.open360android.Open360AndroidProxy work/clean_src/Open360AndroidProxy.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean3.swf work/main_clean4.swf ui.uiBeforeInGame.uiBeforeInGameMain.PatchLoadingController work/clean_src/PatchLoadingController.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean4.swf work/main_clean5.swf u3Package.utils.ModifyTextField work/clean_src/ModifyTextField.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean5.swf work/main_clean6.swf u3Package.utils.SearchChildByType work/clean_src/SearchChildByType.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean6.swf work/main_clean7.swf MengApplication work/clean_src/MengApplication.as
# 以上 clean5/clean7 已是带最新 ModifyTextField / MengApplication 的版本；若基于本地已有的旧 main_clean7.swf，则再从 clean7 依次应用下面 6 步
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean7.swf work/main_clean8.swf u3Package.utils.ModifyTextField work/clean_src/ModifyTextField.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean8.swf work/main_clean9.swf MengApplication work/clean_src/MengApplication.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean9.swf work/main_clean10.swf ui.uiRequestBattle.TxtPrintJob work/clean_src/TxtPrintJob.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean10.swf work/main_clean11.swf ui.uiPartner.UIPartner work/clean_src/UIPartner.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean11.swf work/main_clean12.swf ui.uiShop.award.UIShopAward work/clean_src/UIShopAward.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean12.swf work/main_clean13.swf u3Package.utils.TxtUtil work/clean_src/TxtUtil.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean13.swf work/main_clean14.swf ui.uiVip.service.VipService work/clean_src/VipService.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean14.swf work/main_clean15.swf platform.recharge.UIRechargeList work/clean_src/UIRechargeList.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean15.swf work/main_clean16.swf ui.uiPopUp.GameUIPopUpControl work/clean_src/GameUIPopUpControl.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean16.swf work/main_clean17.swf ui.uiChat.chatbubble.ChatButtle work/clean_src/ChatButtle.as
# clean17 → clean18/clean19：起名输入框（ModifyTextField 更新 + 新增 UICreatRole）
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean17.swf work/main_clean18.swf u3Package.utils.ModifyTextField work/clean_src/ModifyTextField.as
java -jar tools/ffdec/ffdec-cli.jar -format script:as -replace work/main_clean18.swf work/main_clean19.swf ui.uiLogin.UICreatRole work/clean_src/UICreatRole.as
copy /Y work\main_clean19.swf work\apk475\assets\com.uuzu.mjhapk.360.swf

# 4) 按目标服务器地址打包（自动替换主 SWF / Meng360Apk.swf 的 HardcodeSetting.PATCH_SERVER、
#    zConfig/{zone.xml,zone.test.xml,config.xml}、LocalAuth.smali 的 login.php、LocalBridge$PayTask.smali 的 __pay 地址，
#    替换完后调用 build_apk.py --out 打包）：
#   local -> output/mengjianghu_private_4.1.0_android28_local.apk  (HTTP http://192.168.5.40:30000, TCP 192.168.5.40:30001)
#   prod  -> output/mengjianghu_private_4.1.0_android28.apk        (HTTP http://<你的域名>, TCP <你的域名>:30001；先在 tools/pack_target.py 的 TARGETS["prod"] 填自己的域名)
python tools/pack_target.py local
python tools/pack_target.py prod

# AIR 33 / arm64 版（工作目录 work/apk33，产物 output/mengjianghu_private_4.1.0_arm64[_local].apk）：
python tools/pack_target.py local --air33
python tools/pack_target.py prod --air33
# 底层打包脚本：python tools/build_apk.py [--apkdir work/apk33] [--out <apk>]（默认 apk475；apk33 用独立临时文件 mj_apk33_*.apk）

# 2) 如需重新生成原生库
python tools/fix_elf_textrel.py work/orig_libs/libCore.so work/apk475/lib/armeabi-v7a/libCore.so
python tools/fix_elf_textrel.py work/orig_libs/libysshared.so work/apk475/lib/armeabi-v7a/libysshared.so
python tools/build_stub_libs.py

# 3) 打包 + v1 签名 + v2 签名 -> output/mengjianghu_private_4.1.0_android28.apk
python tools/build_apk.py
```

注意：`work/main_clean19.swf` 是最终干净版（即当前 `work/apk475/assets/com.uuzu.mjhapk.360.swf` 和 `output/` 里 APK 使用的版本）。FFDec CLI 需要 JRE：本机在 `C:\Users\whb20\.jdks\temurin-24\bin\java.exe`（PATH 里没有 `java`）。

### 部署到云服务器（以自己的服务器 IP / 域名为例，下文用 `<你的域名>` 表示）
- 仓库里涉及公网地址的地方都用了占位符（`your-domain.example` / `<你的域名>`）：`server/config.prod.json` 的 `public_host`、`tools/pack_target.py` 的 `TARGETS["prod"]`、本 README；部署和打产品包前改成自己的域名即可（本地/局域网的 `192.168.5.40` 是示例地址，按需改 `server/config.json` 和 `TARGETS["local"]`）。
- 仓库 `https://github.com/whb2016/mjh` 只放后端与构建脚本（`server/`、`tools/` 里的脚本、`docs/`、`README.md`）；systemd 单元（工作目录 `/opt/mjh_code/server`，`ExecStart=<python3> main.py --config config.prod.json`，`Restart=always`）和 `/etc/nginx/conf.d/mj.conf` 按下方说明在服务器上自行配置。`work/`、`output/`、`apks/`、`server/mj.db`、`work/mj.p12` 签名证书以及 apktool/ffdec 等第三方大文件不入库。
- 客户端地址（产品包）：HTTP `http://<你的域名>`（nginx 80 端口），游戏 TCP `<你的域名>:30001`（`zone.xml`/`config.xml` 里写域名，由 `flash.net.Socket` 自行 DNS 解析到你的服务器 IP）。
- 服务器上把 `server/` 目录拷过去（`*.py`、`config.json`、`config.prod.json`、`ids.json`、`schema.json`、`data/`；`mj.db` 可选，不要就自动建空库），启动：`cd server && python3 main.py --config config.prod.json`（建议用 systemd 托管，`Restart=always`）。
- `config.prod.json` 的 `bind_host` 是 `0.0.0.0`：安全组只放行 TCP 80、30001（不要放行 30000），游戏 TCP 30001 由客户端直连后端，不走 nginx：
  - HTTP：`/etc/nginx/conf.d/mj.conf` 里 `server { listen 80; server_name <你的域名>; location / { proxy_pass http://127.0.0.1:30000; proxy_set_header Host $host; } }`。
  - 30001 不需要 nginx stream。若以后想让 30001 也走 nginx：把 `bind_host` 改为 `127.0.0.1`，nginx 1.20.1 已装 `nginx-mod-stream`（`/usr/share/nginx/modules/mod-stream.conf` 会被 `nginx.conf` 的 `include /usr/share/nginx/modules/*.conf;` 自动加载），在 `/etc/nginx/nginx.conf` 的 `http {}` 结束括号之后加 `include /etc/nginx/mj-stream.conf;`，内容 `stream { upstream mj_game { server 127.0.0.1:30001; } server { listen 30001; proxy_pass mj_game; proxy_connect_timeout 5s; proxy_timeout 3600s; } }`。
  - `nginx -t && systemctl reload nginx`。自测：`curl http://127.0.0.1:30000/health`、`curl -H "Host: <你的域名>" http://127.0.0.1/health`。
- 服务器换了 IP/域名时：改 `tools/pack_target.py` 里 `TARGETS` 的地址后重新 `python tools/pack_target.py prod`；同时改 `server/config.prod.json` 的 `public_host`。

### 如果电脑局域网 IP 变了
需要同步改并重新构建（或直接改 `tools/pack_target.py` 里 `TARGETS["local"]` 的地址后 `python tools/pack_target.py local`）：
1. `server/config.json` 的 `public_host`（改完重启后端）。
2. `work/clean_src/HardcodeSetting.as`（及 `work/clean_src/Meng360Apk_HardcodeSetting.as`）的 `PATCH_SERVER` → 按上面步骤重建 SWF 并复制到 `work/apk475/assets/`（`pack_target.py` 会自动生成目标地址版本，不改这两个模板文件）。
3. `tools/auth_src/com/uuzu/ane/function/LocalAuth.java` 的 `BASE_URL`（`pack_target.py` 会直接改 `work/apk475/smali/.../LocalAuth.smali` 和 `LocalBridge$PayTask.smali`）（重新编译 dex 并反汇编成 smali 放回 `work/apk475/smali/com/uuzu/ane/function/`；`work/auth_build/` 中有编译产物）。
4. `work/apk475/smali/com/uuzu/ane/function/LocalBridge$PayTask.smali`（及 `LocalBridge.smali`）里的 `http://192.168.5.40:8080/__pay`。
5. `work/apk475/assets/assets/cn/zConfig/zone.xml`、`zone.test.xml`、`config.xml`。
6. 然后 `python tools/build_apk.py`。

## 4. 在 MuMu 模拟器上的实测（Android 12 / x86_64 + Houdini 运行 armeabi-v7a）

已在本机 MuMu Player 12（`emulator-5554`，1440x2560）上完成端到端验证：
- 清空数据启动 → 弹出原生登录框 → 注册新账号（`finaltest`）→ 服务端 `user registered` → 自动 `login.php` 换取 token → 进入游戏。
- “立即进入游戏” → 创建角色（服务端 `role created`，当时 `skip_tutorial=true`，`guide_info_id=2147483647` 跳过新手引导）→ 选侠客（`picked knight 129`）→ 进入主界面，加载顺利越过 50%，主界面可正常操作、无输入锁死。（现在默认 `skip_tutorial=false`，新号会走完整新手引导，见下方“新手引导说明”。）
- 商城 → 充值 → 点“6元 充值”：服务端收到 `/__pay ... amount=600` 并 `order granted recharge_gold=60`，两端界面显示元宝 60、VIP1。
- 已有账号（`tester02`、`player01`）自动登录同样正常。
- 中文字体修复验证（MuMu）：启动加载页（“正在检查数据”）、登录页（“点击选区”“立即进入游戏”“同意用户协议”）、注册新账号（`fonttest`）→ 创角界面（“请在下面输入昵称哟”）→ 选侠客界面（简介文字）→ 主界面顶栏（昵称/等级/元宝/银两/精力/行动力）、商城四个页签（宝箱/礼包/道具/抽奖，含“售价：”“当前碎片数量：0/80”与物品说明）、购买提示弹窗、充值弹窗（含点击 6 元充值后元宝 60→120）中文全部正常显示，无“☒☒☒”方块，logcat 无 AS3 异常。
- `python tools/test_client.py`：`ALL TESTS PASSED`。
- 玩法实测（MuMu，角色 `上宫秋水`，为测高级副本/竞技场把角色等级和一张侠客卡等级在 `mj.db` 中调高）：
  - 首页 → 参拜神仙：点“参拜”提示“参拜成功，获得80元宝！”，元宝 0→80；重复点击被拒绝（每日一次）。
  - 抽奖页签 → 免费领取侠客：领取 4 星侠客并弹出“获得侠客”卡牌展示。
  - 每日登录奖励：翻牌获得银票(小)*2，可抽次数 35→34。
  - 副本 → 普通 → 风雪惊变：节点状态（第一关可挑战、后续锁定）正确；点段立行 → 对决 → 战斗回放 → “战斗胜利”，体力 8→7、经验、银两增加，段立行标记【击败】，下一关解锁。
  - 竞技场：显示排名 10000、剩余次数 10/10 与对手列表；挑战第 9996 名梅超风 → 战斗胜利 → 排名变为 9996、声望 34、次数 9/10、对手列表刷新。
  - 幸运转盘（夺宝）：获得 10 张转盘礼券后 10 连转 → 转动动画 → 抽奖结算弹窗列出奖励，转盘积分 100、点数 60、礼券清零；无礼券时提示“抽奖券不足，是否购买?”。
  - 江湖（任务）：点击“闯荡江湖”推进第 1 回（进度 50%→100%，经验/银两/体力正确变化）→ 自动切到第 2 回；第 2 回为战斗任务，一次通关并获得宝箱道具，推进到第 3 回。
  - 帮派（MuMu）：无帮派 → “创建帮会/加入帮会”弹窗 → 帮会列表（测试帮会 Lv5，1/28）→ 帮会详情（级别/帮主/成员/公告）→ 申请加入（服务端日志 `applied to sept`）→ 帮主审批通过后进入帮会主页（测试帮会 Lv5、成员 2/28、帮贡 414、公告“欢迎加入”，事件/成员/商店/建设/帮战入口）；“建设”显示第 1 章已完成 100%、后续章节 0%；协议用例还覆盖了任务、重置、升级、授予、帮战报名/占点/结算、帮派入侵/魂值/等级排行等（`work/test_social.py`）。
  - 世界 Boss（MuMu）：首页右侧固定活动按钮 → 固定活动页“江湖BOSS”页签：活动时间每天 10:00-0:00、距离结束倒计时正确、上次排名/侠义值；“进入战斗” → 江湖BOSS 界面（BOSS 名、剩余时间、排行榜前 3 为 NPC 风清扬 3200 / 令狐冲 1800 / 郭靖 900、可攻击次数 1000/1000、当前侠义值）→ 点击 BOSS 开打 → 战斗胜利结算（显示“侠义值”行）→ 返回后侠义值 526、排名第 4“上宫秋水 526”、可攻击次数 999/1000，数据库 `world_boss.hp` 300→299、`wb_score=526`；击杀结算/领奖/清冷却/结束通知由 `work/test_social.py` 覆盖。
  - 比武（MuMu）：首页“比武”进入单挑列表（真实角色 + 机器人，头像/攻防范围/等级）；点“比武” → 结果预览（胜利奖励 EXP+130、银两+320，失败 EXP+5）→ 确认 → 战斗回放 → “战斗胜利”结算 → 返回列表后经验 293→423、银两 0→320、行动力 3/4→2/4、武道值 0→10→20；服务端日志 `contest vs 游588058 win=True budo 0->10`。武道 tab 客户端 150 级才开放。
  - 成长界面（MuMu）：首页底部“强化”图标可正常打开强化界面（待强化/材料卡/强化按钮）；其余养成入口（合成/进阶/升星/转生/洗练/分解/秘籍融合/碎片兑换/复刻/秘籍合成）以 `work/test_growth.py` 协议用例覆盖。
  - 战斗结算/夺宝预览显示修复（MuMu 实测）：战斗胜利结算页“EXP 经验：20”数字正常显示（原 `TxtPrintJob` 逐字打印为空）；夺宝结果预览的开战按钮从“☒☒”方块恢复为“夺宝”。
  - VIP 面板（MuMu 实测）：商城 → 充值 → 查看详情不再卡在“正在请求VIP数据”，正常打开 VIP 面板；“VIP充值/查看特权/每日礼包”三个页签、VIP 等级与升级进度条、特权描述与每日礼包列表均正常显示。把测试角色 69 临时调为 VIP3 实测：每日礼包“领取”→ 提示“您已经领取了 银票(小)*1, 体力大还丹*1, 行动丹(大)*1”并置灰为“已领取”；VIP 商城“道具”页签显示“VIP3每日限购N,还可购买N个”，购买五星武器碎片 → 数量弹窗 → 提示购买成功、元宝 -75、数量 +1、该商品变为不可购买；“礼包”页签 VIP1~3 大礼包可买、VIP4+ 灰色，购买 VIP1 大礼包 → 确认弹窗 → 礼包奖励弹窗（必出四星侠客、银票(大)*2、体力大还丹、行动丹(大)）、元宝 -36、按钮变为“已购买”。测完已把角色 69 的 VIP 等级/元宝/新增卡牌道具全部还原（恢复 VIP0、元宝 80）。协议用例见 `work/test_vip.py`（覆盖以上全部协议与限购/重复/越权/余额校验，`ALL TESTS PASSED`）。
  - VIP8 实测（角色 69 充值后为 VIP8，元宝 58160）：重启客户端后走 VIP 充值 → 查看详情 → VIP 商城；“礼包”页签 VIP1~8 为绿色“购买”、VIP9~12 为灰色按钮（不可点的设计，点了无反应）；点 VIP1 大礼包“购买”→ 确认购买弹窗 → 确认后服务端日志 `buy vip gift 1 cost=36`、弹出礼包奖励、按钮变“已购买”。“道具”页签 VIP8 共 17 项：侠客/装备强化材料包（大）为银两价（9350/8075），银两不足时弹“购买失败：你没有足够的银两购买此道具！”；其余元宝商品点“购买”弹数量/确认弹窗，四星情侠侠客宝箱确认后成功获得四星侠客（`vip shop buy sale item 7 row=80 cost=300`）。测试产生的购买已回滚（元宝恢复 58160、删除测试卡牌 904/905 与测试道具、清空当日 VIP 礼包/商城购买记录）。`work/test_vip_sweep.py` 在临时角色上把 12 个 VIP 等级大礼包和全部 189 条 VIP 商城商品（按各自 VIP 等级）各买一遍，全部 `ret=0`、扣款正确、奖励入库、限购计数递减（`ALL TESTS PASSED`）。
  - 去掉启动“游戏公告”与悬浮聊天（MuMu 实测，APK 已重建为含 `work/main_clean17.swf` 的版本）：重启客户端后不再弹出“游戏公告”界面，直接进入首页；首页/商城/充值弹窗/VIP 商城均不再显示右下角悬浮聊天气泡（`main_clean17.swf` 相对 `main_clean15.swf` 新增替换 `ui.uiPopUp.GameUIPopUpControl` 与 `ui.uiChat.chatbubble.ChatButtle`），logcat 无 AS3 报错。（之前提到的悬浮气泡遮挡 VIP 商城购买按钮的问题随之消失。）灰色“购买”按钮（礼包页签 VIP 等级不足/已购买，或限购用完）点击无反应仍是客户端原有设计。
  - VIP 经验实时刷新（MuMu 实测，APK 已重建为含 `main_clean15.swf` 的版本）：角色 69 冲到 VIP9（经验 139440/200000）后，打开充值弹窗显示“再充值 60560 元宝可升 VIP10”，点 6 元充值 → 元宝 155576→155636，弹窗文字立即变为 60500；点“查看详情”打开 VIP 面板（VIP9、进度条约 70%、再充值 60500）；在面板上点“充值”→ 弹窗叠在面板上充值 6 元 → 弹窗文字变 60440，关闭弹窗后面板进度条与“再充值 60440 元宝可升 VIP10”同样已更新（经验 139560）。`work/test_vip.py` 增加用例：模拟充值后收到的推送顺序为 `ProcessOrder` → `GetVipInfo`（exp 1000→1060）→ `GetRole`，以及跨级（1970→2030，VIP3→VIP4）时 `GetVipInfo` 先于 `GetRole(vipLevel=4)`，`FAILS: 0`。

### 侠客上阵/替换与奖励池修复
- 服务端 `server/game.py` 的 `on_EquipCard`/`on_UnequipCard`：装备、卸下、替换后先 `send_cards()` 重发完整 `GetCard`（按 `slots` 表重新划分已上阵/未上阵侠客与装备），再回 `EquipCard`/`UnequipCard`。原因：客户端 `SlotUnit` 通过 `CSlot.cKnight` → `CardModel.getEquippedCKnigthById` 只查 `_equippedCKnightArr`，而客户端 `equipCard` 回包处理只改 `slot.cKnightId` 不会把卡在已上阵/未上阵数组间搬动，原服务端只回 `EquipCard` 导致上阵/替换后卡槽一直显示“点击侠客上阵”。配合客户端补丁（`UIPartner.equipOperate` 刷新全部卡槽），MuMu 实测：空位点“点击侠客上阵”→ 选侠客点“上阵”→ 卡槽立即显示；已有侠客点“更换” → 选另一侠客 → 卡槽立即替换为新侠客。
- 服务端 `server/rewards.py` 的 `_pick_knight`：只从 `reincarnate_code > 0` 的可拥有侠客中抽取，排除 NPC/怪物侠客（`reincarnate_code == 0` 的 1.2 万条记录，之前每日登录翻牌等随机奖励会抽到无卡牌 UI 的怪物侠客，上阵后显示空白）。已清理测试角色 69 之前抽到的怪物卡 665/666/667，并补发一张 4 星可拥有侠客“段皇爷”（卡 668）。
- 商城→抽奖“免费领取侠客”三张卡（`server/gameplay_more.py` `on_LoginReward`/`on_LoginRewardBranch`）：原实现三张卡共用一个当日总次数，`times` 永远返回过去时间，导致领过的卡不会置灰、再点回 `ret=1` 报错；现改为每张卡每天各可领 1 次，用 kv `loginreward_slots` 位掩码记录已领卡（兼容旧 `loginreward_count`），`LoginReward.times[i]` 对已领卡返回次日 0 点（UTC+8）重置时间戳、未领返回过去时间，`timer` 返回剩余可领张数。奖励池按卡面概率：卡 3（左，大概率五星保底四星）70% 五星否则四星；卡 2（中，大概率四星保底三星）70% 四星否则三星；卡 1（右，小概率四星保底三星）20% 四星否则三星（注意 SWF 内 `getAwardBtn1` 在最右、`getAwardBtn3` 在最左）。MuMu 实测：领一张后该卡立即置灰显示“冷却中 + 倒计时”，剩余次数递减，再点灰按钮只弹“领取奖励时间未到”不发请求；三张领完后全部置灰、右侧显示“今日次数已用完”、“今日可领取：0次”；重进页面状态保持。闪烁问题用 `adb shell screenrecord` 录屏 + ffmpeg 按 24fps 拆帧逐帧统计文字像素验证：修复前“可领取”每秒消失 1 帧、倒计时每秒消失 2 帧；修复后三张卡在“全部可领取 / 领了 1 张 / 全部领完”三种状态下每一帧文字像素都稳定存在（只有倒计时秒数正常变化）。

### 活动奖励领取与“领过不置灰、再点报错”修复（升级礼包 / 参拜神仙 / 首充礼包 / 100天奖励 / 对酒 / 收集）
- 现象：活动页（升级礼包、参拜神仙等）点“领取/参拜”后奖励到账，但按钮不变灰、页签红点不消失，再点还会弹出错误提示。
- 原因：旧版 `on_FinishActivity` 是占位实现——从不向客户端推送 `AddActivity`，`on_Flush` 的 `GetActivity` 永远回空列表，客户端 `ActivityModel` 根本不知道活动已完成（`status` 永远不是 `STATUS_DONE`），所以按钮保持蓝色可点；再点服务端只回 `10026`（SocketError 弹窗“（S）客户端请求出错！”）。同时旧实现把所有活动都当每日一次记录（kv `activity_day_<id>`），且只发银两/元宝，`award_type=4` 的掉落（行动丹、喇叭、随机侠客/装备等）全部没发，对酒也只记次数不回体力行动力。
- 修复：
  - `server/gameplay_more.py` 重写 `on_FinishActivity`：按类型校验（等级/登录天数/充值次数/对酒时段/参拜是否今日已领），发放银两、元宝与全部掉落（`_activity_drop_count` 处理 `summary` 数量），对酒把行动力/体力回满；成功时先 `_push_granted`（GetCard/GetItem/GetRole）再推 `AddActivity{id,endTime}` 最后回 `FinishActivity(ret=0)`。永久活动（首充/100天/升级礼包）记 `activity_done_<id>`（Unix 时间戳），对酒记 `activity_day_<id>`（时间戳，仅当日有效），参拜按 `angel_day`/`angel_streak` 连续天数决定发 3010/3011/3012（80/100/120 元宝，≥3 天一直 120），断签清零并清掉 `angel_done_*`。
  - `server/gameplay_more.py` `_finished_activities()` + `server/game.py` `on_Flush`：`GetActivity` 返回所有已完成活动及 `endTime`；兼容旧占位实现留下的 kv（`activity_day_1201` 这类日序号值迁移为 `activity_done_<id>`；对酒日序号按当天判断；参拜只有 `angel_day`/`angel_streak` 时按连续天数回填 `angel_done_<id>`，`endTime` 按距今天数回推，供客户端 `getAngelFinishedToday()` 判断）。
  - `server/rewards.py`：`grant_by_text`/`_grant_text_one` 支持活动掉落里出现的全部写法（“X星武器/防具/侠客/坐骑”随机卡、`随机老超5星`、带“不出群侠”的随机侠客、宝箱、“活动，首充掉落XXX”多候选拆分、“超五豪侠侠客碎片”别名等），89 个活动掉落 id 全部可解析；新增 `免战牌`→道具 110 别名。
  - 修复第二个隐藏问题：`_angel_state` 原先在“今天已参拜”（`last == today`）时把连续天数当成 0，导致当天重登后 `GetActivity` 不带 3010~3012、参拜页恢复成可领（再点报 10113）；现 `last == today` 保留连续天数，重登后仍显示已参拜（灰按钮 +“明日可领取: 100”）。
  - 角色 69（拓拔婉儿）的补偿：其 10 级升级礼包在旧占位实现下领过，当时只拿到 100 银两，缺大行动力丹药×5（道具 102）、小喇叭×10（道具 108）、3 星武器“莫邪剑”（装备 23，卡 3362）；对酒 1302 当天领了也没回行动力。已通过 `rewards.grant_drop` 补发以上三样并把行动力回满到 46/46。
- 验证：`work/test_activity.py` 46 项断言 `FAILS: 0`；回归 `tools/test_client.py`（参拜重复领取断言由 10026 改为 10113）、`work/test_vip.py`、`work/test_growth.py`、`work/test_play.py` 全部通过。
- 收集活动（MuMu 实测）：点“收集”页签不再一直转“请求收集活动数据...”，正常显示“收集卡牌，领绝世奖励”页：奖励卡叶孤城（5 星）+ 收集目标 无情/铁手/追命/冷血（`Collection_info.xml` 仅此 1 条）；角色 69 没有这 4 张卡时按钮为灰色（frame 3），点了无请求。临时给角色 69 加上 4100~4103 重登后按钮变蓝“领取” → 点击 → 弹出“【获得侠客】叶孤城”5 星卡展示，关闭后客户端自动重新 `GetCollectionUI`，按钮变为灰色“已领取”（frame 2），再点无请求无报错，服务端日志 `collection task 1 reward type=1 value=5504 size=1`；测完已删除临时加的 4 张卡、叶孤城卡和 `collection_done_1`，角色 69 恢复原状。`work/test_collect.py`（8 项断言，`FAILS: 0`）覆盖：初始 `isAward=false`、未集齐回 10041、非法 id 回 10026、【神】形态按 `reincarnate_code` 计入、`GetCard` 先于回包推送、领后 `isAward=true`、重复领回 10098。
- MuMu 实测（角色 69）：重登后“参拜神仙”直接显示灰按钮“明日可领取：100”，页签红点消失；升级礼包列表中 10 级已领的被自动排除，15 级/20 级“领取” → 弹出“恭喜你获得了15级/20级升级大礼包”奖励弹窗（行动丹×5/银两 200/玉衡/3星防具；4星侠客/300 银两/行动丹(大)×5/免战牌×1），按钮立即变灰“已领取”，页签红点 2→1→消失；再点灰色“已领取”无任何请求与报错；首充礼包“领取奖励” → “恭喜你领取了首充奖励”（黄裳/天虹宝剑/惊雷银雕），页签“首充礼包”随即隐藏；服务端日志 `finish activity 1202/1203/1001` 与发奖明细正确，logcat 无 AS3 报错；再次强制重启重登后，参拜仍为灰按钮“明日可领取：100”，升级礼包列表从 25 级开始（10/15/20 均已标记完成），状态持久化正常。

### 成就 / 图鉴（侠客、装备、技能卡牌点亮）
- 现象：成就 → 图鉴页里已经拥有的侠客/装备/技能卡牌没有点亮，计数全为 0，成就页也全是灰的。
- 原因：`server/game.py` 的 `on_GetHandbook`/`on_GetAchievement` 原来只是返回空列表的占位实现，`GetAchievementAward`/`ReceiveAchievementAward` 完全没处理。客户端 `AchievmentModel` 在 `FLUSHDATACOMPLETE` 时请求 `GetAchievement`+`GetHandbook`，`_picList`/`_achList` 永远为空，`PictureAchDetail` 对所有图鉴项调用 `unDone()` 上灰罩，`AchievmentArea` 的 `requestAward()` 也收不到成就点/奖励档位。
- 修复（新增 `server/gameplay_achievement.py` 的 `AchievementMixin`，并入 `Session`；`server/mjdata.py` 加载 `handbook_info.xml`、`achievement_info.xml`、`achievement_award_info.xml`，三个 XML 已从 `work/apk475/assets/assets/cn/zConfig/` 复制到 `server/data/`）：
  - 图鉴：`handbook_info.xml` 共 418 条（侠客 248 / 装备 151 / 技能 19），每条 `value_1..5` 是关联 id。服务端按角色当前卡牌计算：侠客图鉴 = 拥有的 `kind=0` 卡的 `xml_id` 命中任一 `value_*`（基础/真/圣/神等多形态共用一条，如 1089 轲能包含 89/169/249/322）；装备图鉴 = `kind=1` 卡的 `xml_id`；技能图鉴 = 拥有侠客的 `skill_info_id_1..4`（侠客原生技能）+ 卡上已激活的 `skill_info_id` 命中技能 id（如 铁手 4101 点亮 6004 号令天下、6015 天下无双）。已点亮 id 持久化在 kv `handbook_ids`（只增不减），之后卡被转生/分解/强化消耗也不会再变灰。`GetHandbook` 返回完整列表；`send_role`/`send_cards`/`on_Pick`/`on_Reincarnate` 里对比 kv 自动推 `AddHandbook`（首次初始化静默补齐）。另因客户端在 `GetAchievement` 回包时会同步刷新界面（此时自己的 `GetHandbook` 回包还没处理），服务端在 `GetAchievement` 前先主动推一份 `GetHandbook`，保证图鉴计数立即正确。
  - 成就：每次同步按服务端实际掌握的状态计算并持久化到 kv `ach_ids`（只增不减），新达成时推 `AddAchievement`（首次初始化静默）。目前能自动达成的 `process_type`：1 角色等级、8 首次获得 N 星侠客、9 侠客转生次数（`on_Reincarnate` 成功时累加 kv `ach_reinc_count`）、13 克制技能最高等级、14 侠客强化最高等级、15 完成指定任务、16 完成过最高任务难度、23/24/25 侠客/装备/技能图鉴数量（即 401~416 图鉴成就随图鉴自动点亮）。其余需要统计任务/副本/比武/夺宝/防守/在阵人数等数据的成就（类型 1 的攻防加成与上阵人数、类型 2 的组合、类型 3 的 18~22 等）暂未统计，保持灰色。
  - 成就宝箱：`GetAchievementAward` 返回当前成就点总数（已达成成就 `number` 之和）与下一个未领取奖励档位 id（`achievement_award_info.xml` 35 档，5~1550 点）；`ReceiveAchievementAward` 领取第一个未领且点数已达标的档位（`type 2` 发银两、`type 1` 发元宝，kv `ach_awards` 记录已领档位），回包前 `push_all()` 推最新角色/卡牌/道具并回 `ReceiveAchievementAward{ret=0,gold,money,...}`；无可领档位时也回 `ret=0` 且不发奖，避免客户端等待遮罩卡死。
- 验证：`work/test_handbook.py` 22 项断言 `FAILS: 0`（新角色空列表、多形态侠客 89→1089、装备 17→2017、技能 6004/6015、卡牌消耗后仍点亮、成就集合与独立按 XML 计算结果完全一致、成就点 125/下一档位、领奖发银两/元宝与 kv 记录、连续领完所有达标档位、多领不发奖、`Flush` 推 `AddAchievement`）；回归 `work/test_activity.py`、`work/test_collect.py`、`work/test_play.py`、`work/test_growth.py`、`work/test_vip.py`、`tools/test_client.py` 全部通过。
- MuMu 实测（角色 69 拓拔婉儿，未改角色数据）：主页菜单右滑点“成就” → 成就页显示“当前成就点:140 / 成就完成度 11%”，个人 3/48、侠客 6/16、历练 0/52、图鉴 5/16，宝箱与“领取奖励”按钮正常出现；切到“图鉴”页显示侠客卡牌 17/248、装备卡牌 6/151、技能卡牌 8/19（完成度 7%，与服务端按拥有卡牌计算完全一致）。进入技能卡牌：情侠王者/豪侠王者/号令天下/情侠英豪/豪侠英豪/号令群雄/天下无双/重复无用 共 8 张彩色点亮，其余 11 张灰色；侠客卡牌滚动到 1228~1240 区间，大内总管/铁手/陆小凤 3 张点亮，其余灰色；装备卡牌 莫邪剑 点亮，其余灰色。logcat 无 AS3 报错，服务端日志无异常。

### 排行（等级 / 帮会 / 竞技场 / 血战 / 武道）
- 现象：从主界面菜单打开“排行”一直停在“正在加载…”（`UIWaiting 33020`），五个页签都没有内容；服务端日志 `unhandled GetRoleGradeRank id=15101`、`unhandled DeadBattleSort id=13006`。
- 原因：客户端 `CompositeRankModel.request()` 同时发 5 个请求（`GetRoleGradeRank` 等级、`GetSeptGradeRank` 帮会、`GetRanking` 竞技场、`DeadBattleSort` 血战、`GetChivalrousRank` 武道），必须 5 个回包全部到达才派发 `COMPLETE_REQUEST` 关闭加载遮罩。其中帮会/竞技场/武道三个已有处理，等级排行与血战排行没有 handler，导致永远少 2 个回包。
- 修复（新增 `server/gameplay_rank.py` 的 `RankMixin`，并入 `Session`）：
  - `on_GetRoleGradeRank`：从 `roles` 表取已完成创角选角（`is_picked=1`）的角色按等级降序、同等级按经验降序、再按 id 取前 20 名，带头像的 `knightId` 取该角色上阵/最强侠客（`combat.own_battle_side`）；回 `{ret, mylevel=自己等级, ranks:[{roleName, roleLevel, knightId, roleId}]}`。
  - `on_DeadBattleSort`：血战（DeadBattle）玩法本身尚未在服务端实现，排行返回 20 条确定性 NPC 数据（名字、等级、闯关层数 48→29、得星、头像 `pk.knightInfoId`）。
  - 两个榜单都只返回 20 行：客户端名次徽章 `roleRank`（等级/血战/武道共用皮肤）只有 1~20 帧，`gotoAndStop(rank)` 对 21 以上会停在最后一帧显示成“20th”；因此等级排行不做“自己不在榜时追加到末尾”，未进前 20 时客户端按原设计显示“未进入排行榜,大侠努力哦!”。
- 验证：`work/test_rank.py` 24 项断言 `FAILS: 0`（等级榜与独立 SQL 计算的前 20 一致、等级非递增、上限 20、头像为所选侠客、自己等级 `mylevel`、血战 20 条字段/降序/唯一、五连发请求全部回包、帮会/武道/竞技场回包字段与排序）；回归 `work/test_handbook.py`、`work/test_activity.py`、`work/test_collect.py`、`work/test_play.py`、`work/test_growth.py`、`work/test_vip.py`、`tools/test_client.py` 全部通过。
- MuMu 实测（角色 69 拓拔婉儿）：菜单右滑点“排行”正常打开不再卡加载；等级页“我的排名：20 / 我的等级：20”，1st~20th 名次徽章正确、第 20 名是拓拔婉儿且显示自己的侠客头像，列表止于 20 条；帮会页 1st 测试帮会（帮主/成员 2/28/帮贡 414）；竞技场页“我的排名：10000 / 我的等级：20”及列表正常；血战页 1st 独孤求败（90 级、闯关 48、得星 144）…20th 苗人凤，名次止于 20th；武道页“未进入排行榜 / 我的武道值：0”，1st【义士】上宫秋水（武道值 20）等 10 条正常显示；logcat 无 AS3 报错。

### 创角起名输入框与软键盘
- 现象：注册后在创角界面点击起名输入框，手机不会弹出软键盘，也无法通过输入法输入昵称（只能点骰子换随机名）。
- 原因（两层）：
  1. AIR 15 安卓运行时的 Java 层 `AIRWindowSurfaceView.onTouchEvent` 只有 `mActivityWrapper.getOverlaysLayout(false)` 非空时才调用 `requestFocus()`；而这个 overlays 布局默认不创建（`getOverlaysLayout(false)` 在 `mOverlaysLayout == null` 时直接返回 null），所以游戏视图从未拿到 Android 焦点，输入法 `mServedView` 一直是 DecorView，`onCreateInputConnection` 从没被调用（`nativeIsEditable()` 自然一直是 false）。
  2. 即使切到可编辑并收到输入连接，AIR 15 原生运行时对经典 `TextField` 也不会调用 Java 的 `showSoftKeyboard(true)`（AS3 的 `needsSoftKeyboard`/`requestSoftKeyboard()` 在安卓上不生效）。
- 修复（smali，`work/apk475/smali/com/adobe/air/`）：
  - `AndroidActivityWrapper.getOverlaysLayout(Z)`：把方法开头 `if-eqz p1, :cond_0`（非强制时返回 null）改成 `nop`，始终按需创建 overlays 布局，从而触摸时 `AIRWindowSurfaceView` 能拿到焦点。
  - `AIRWindowSurfaceView.smali`：类新增 `.implements Ljava/lang/Runnable;` 和字段 `mjKbTask:Ljava/lang/Runnable;`、`mjKbShown:Z`、`mjKbWatching:Z`；`onCreateInputConnection(EditorInfo)` 可编辑分支（设置完 `EditorInfo` 之后、返回 `mInputConnection` 之前）调用 `mjStartWatch()` + `mjShowKb()`；`onTouchEvent` 末尾（`inTouch` 赋值之后、`return` 之前）若 `nativeIsEditable()` 为真再调用 `mjShowKb()`（用户按返回键收起键盘后再次点输入框能重新弹出）；新增方法：
    - `mjShowKb()`：`mjKbShown = true`，调用 `showSoftKeyboard(true)`（即 `InputMethodManager.showSoftInput(this, 0, mInputMethodReceiver)`），再调用 `mjStartWatch()` 保证监视循环在跑。
    - `mjStartWatch()`：`mjKbTask` 为空时设为 `this`；若未在监视（`mjKbWatching == false`）则置 true 并立即执行一次 `mjWatchKeyboard()`。
    - `mjWatchKeyboard()` / `run()`：每 200ms 用 `postDelayed(this, 200)` 轮询 `nativeIsEditable()`；当它变为 false（输入框失去编辑状态，如离开起名界面、输入过长被拒后弹提示）且 `mjKbShown` 为 true 时，调用 `getInputMethodManager().hideSoftInputFromWindow(getWindowToken(), 0)` 收起键盘并清 `mjKbShown`；当既不可编辑又未显示时停止轮询（`mjKbWatching = false`）。
- 修复（AS3，`work/clean_src/UICreatRole.as`）：`overLoader` 里给 `_roleNameTxt` 设 `needsSoftKeyboard = true` 并监听 `FocusEvent.FOCUS_IN`；`clickRoleNameTxt`（点击输入框）设置 `stage.focus`、调用 `requestSoftKeyboard()` 并把文本全选（方便直接输入替换随机名）；`nameFocusIn` 调用 `requestSoftKeyboard()` 并在 150ms 后 `selectRandomName` 全选 `_lastRandomName` 对应的随机名（普通 TextField 不会自动全选，原版点一下只是把光标放进随机名中间）；`setRandomName` 记录 `_lastRandomName`，聚焦状态下换随机名后重新全选；`destroy()` 把 `needsSoftKeyboard` 置 false 并清掉 `stage.focus`、移除监听。
- 验证（MuMu Player 12 / Android 12）：MuMu 自带的搜狗输入法窗口高度恒为 0（连原生登录框的 `EditText` 也不会画出键盘，`Window{... InputMethod} Requested w=1440 h=0`），所以模拟器上看不到软键盘图形属于环境限制，改用系统输入法状态和日志验证：
  - 点起名框：logcat `InputMethodManager: showSoftInput() view=com.adobe.air.AIRWindowSurfaceView ... reason=SHOW_SOFT_INPUT`，`dumpsys input_method` 中 `mShowRequested=true mInputShown=true`（与原生登录框 `EditText` 点中时的状态一致），界面随机名整段蓝底选中。
  - `adb shell input text "tester"` 直接替换选中的随机名并正常渲染；再点“进入游戏”创建角色成功（服务端 `role created`）。
  - 按返回键：`mInputShown=false`；再点输入框：重新 `showSoftInput`，`mInputShown=true`。
  - 点“进入游戏”后进入选侠客界面：`mInputShown=false`（监视器在 `nativeIsEditable()` 变为 false 后调用了 `hideSoftInputFromWindow`），键盘不再残留在下个界面。
  - logcat 无 AS3 报错、无崩溃；测试账号 kbtest01~kbtest10 及其角色已在 `mj.db` 中清理。
- 说明/限制：本次只针对创角起名框做了补丁；游戏内其它需要文字输入的界面（如改名面板、聊天等，原版本就没有可用的软键盘）未逐一适配，需要时可按同样方式（Java 补丁已全局生效，AS3 侧给对应 TextField 补 `needsSoftKeyboard`/`requestSoftKeyboard` 与全选逻辑即可）。真机上软键盘的实际弹出/收起画面未在模拟器上肉眼验证（MuMu 不显示键盘），需在手机上确认。

### 新手引导说明
- 已开启并实测通过：`server/config.json` 默认 `skip_tutorial: false`，新建角色 `guide_info_id=0`，客户端按 `newPlayerGuide.xml` 从 guide 1 一路走到 57（第 1 章任务线），5 级自动接上夺宝引导 72–79，之后正常进入主界面（无遮罩/无输入锁死）。设为 `true` 则创角直接 `guide_info_id=2147483647` 跳过引导。
- 引导主线：开场动画/助手 1–4 → 闯荡江湖 101011（guide 5–10，含升级弹窗 clickLevUPClose）→ 101012 得三星侠客（11–14）→ 阵容上阵（15–19）→ 101013 战斗任务（20–24）→ 101014 得低星卡（25–27）→ 强化教学 29–38（选两张材料卡强化欧霸天）→ 比武教学 39–57（假人战斗、结算关闭）→ 5 级后夺宝教学 72–79（抢夺残卷、获得《游龙神掌》残卷一）。20 级另有副本开启引导 80–83（客户端升级时触发，本次实测只弹出“新功能开启·副本”弹窗，未触发 80–83；其 guideOver 走的是已验证的普通 C2S_Guide 路径）。
- 服务端为引导做的特殊处理：
  - `server/rewards.py` 的 `grant_tutorial_drop`：引导专用掉落 5（任务宝箱，固定给一件道具，保证出现领奖弹窗）、1001（固定三星侠客 93 郭傲宇）、1002（随机 1–2 星侠客 1–88）、1003（比武假人：50 银两）、1004（夺宝假人：《游龙神掌》残卷一 物品 213）。
  - `server/gameplay.py`：首个任务 101011 只给 3 经验，而引导第 9 步等升级弹窗、第 14 步起需要 2 个卡槽（2 级开放），因此在引导未过 10 且角色 1 级时，完成任务 101011 自动补足到 2 级所需经验（实测 +7 经验升到 2 级）。
  - `server/game.py` `on_Guide`：引导中的比武/夺宝假人战斗由客户端直接发 `C2S_Guide{guideInfoId:52}`（比武）或 `77`（夺宝），服务端按 1003/1004 发奖并回 `exp/money/card/itemId`，客户端据此拼出假战斗与结算；这两个 id 用 kv `guide_award_52/77` 防重复领取（客户端 guideOver 会把 51.1/77.1 截断成 51/77 再发一次）。
- 测试账号：`guide01` / `123456`（角色 `拓拔婉儿`，已走完引导，`guide_info_id=79`；测试夺宝时在 `mj.db` 里把等级调到 5/19/20 并在结束后把等级留在 20）；`work/reset_role69.py` 可把该角色重置为全新 1 级引导状态以便重新体验。
- 早期版本的引导期显示小问题（假人战斗结算数字为空、夺宝预览按钮方块）已通过上面的客户端 SWF 补丁修复（`TxtPrintJob`、`MengApplication` 遍历 `SimpleButton` 状态 + `ModifyTextField`）。

### 升级回满行动力 / VIP 每日行动丹·体力丹次数
- 升级后行动力回满：`server/rewards.py` 的 `add_role_exp` 在角色升级（`gained > 0`，含连升多级）时把 `energy` 设为新等级 `role_info.xml` 的 `max_energy` 并重置 `energy_ts`（体力不变，上限随等级增长）。所有加经验的入口（闯荡江湖、副本、竞技场/比武/夺宝、引导假人战斗等）都会在之后 `send_role()`/`push_all()` 把新行动力推给客户端。
- VIP 每日行动丹/体力丹次数：客户端的“行动力不足”弹窗（`UINoItemDialog.updateVip`）显示 `今日可使用次数：{count}/{limit}`，其中 `count` 来自服务端 `S2C_FlushPrivilegeItemStatus.pitem`（`VipPrivilegeItem{itemInfoId,count}` 为该道具今日剩余可用次数），`limit` 由客户端按 `SELF.vipPowerByType(3/4)` 从 `vip_level_info.xml` + `extend_function_info.xml` 计算（非 VIP 固定 8 次，VIP1 行动丹 9 次/体力丹 9 次、VIP2 10/10、VIP3 12/11……）；`useHandler` 在 `count <= 0` 时直接提示“行动丹使用次数到达上限”，不再发 `C2S_UseItem`。
  - 之前服务端 `FlushPrivilegeItemStatus` 的 `pitem` 一直是空列表，`_vipItemDic` 里没有记录，`getItemCount()` 返回 `undefined` 被 AS3 转成 int 0，所以弹窗永远显示 `0/9`（开 VIP 后也一样），且服务端没有每日次数限制。
  - 修复：`server/mjdata.py` 新增 `extend_functions`（加载 `extend_function_info.xml`，已从 `assets/assets/cn/zConfig/` 复制到 `server/data/`）和 `vip_privileges()` / `vip_function_value()`（与客户端 `VipModel.setupRights` 一致：本级没有的特权类型向低等级继承）；`server/gameplay_more.py` 新增 `send_privilege_items()` 和每日计数（kv `pill_energy_day/pill_energy_used`、`pill_physical_day/pill_physical_used`，按 `GAME.day_index()` 自然日重置）：
    - `C2S_Flush` 时下发 `FlushPrivilegeItemStatus`：`101/102`（行动丹小/大）剩余次数 = 行动丹每日上限 − 今日已用，`103`（体力大还丹）= 体力丹每日上限 − 今日已用。
    - `on_UseItem`：行动丹（item type 1）/体力丹（type 2）使用前检查行动力/体力是否已满（已满返回 `10158`/`10159`，不扣道具）、今日已用次数是否达到上限（返回 `10102`，不扣道具）；成功使用后计数 +1，`push_all()` 并重新下发 `FlushPrivilegeItemStatus`。
    - 充值发放元宝后（`on_ProcessOrder`，`kind == "gold"`）也补发一次 `FlushPrivilegeItemStatus`，升 VIP 后弹窗上限与剩余次数立即更新。
  - MuMu 实测（AIR 33 本地包，VIP1 角色 10 级、行动力 0/26、行动丹(大)×5）：点闯荡江湖弹出“行动力不足”，显示“今日可使用次数：9/9”；点使用后行动力 26/26、道具变 4，服务端日志 `used energy pill ... today 1/9`，再次 `Flush` 下发 `101/102=8, 103=9`。

## 5. 已知限制

- arm64 版（AIR 33，`output/*_arm64*.apk`）在 MuMu 模拟器（Houdini 以 arm64-v8a 运行）上验证过登录/注册、创角与软键盘、新手引导、主界面、商城、充值；并已在鸿蒙卓易通真机上确认能进入并游玩（用户实测），但真机上的键盘弹出画面、长时间游玩等未逐一核对。旧版 AIR 15 包（`output/*_android28*.apk`，仅 armeabi-v7a）保留，在带 32 位兼容的设备上仍可用。
- arm64 版的 ANE 只在 `Android-ARM64` 平台下提供 `library.swf`（ADT 按 armv8 打包时的原样），纯 32 位设备上即使装了也可能加载不到扩展；32 位设备请用旧版 AIR 15 包。AIR 33 运行时在 Android 14+ 上个别系统行为（权限、存储、WebView 帮助页等）也未在真机上验证。
- 游戏逻辑仍是 2015 年的 AIR 15 SWF 内容，AIR 33 只是替换了 Android 运行时；游戏内其余未适配的界面（聊天、改名等）同上。
- 起名输入框的软键盘修复在 MuMu 模拟器上只能通过 `dumpsys input_method`/logcat 验证（MuMu 的输入法窗口高度恒为 0，连系统登录框也不显示键盘），真机上的键盘弹出画面需自行确认；其余文字输入界面未适配。
- 后端已覆盖登录/注册、创角、选角、选侠客、装备、充值、月卡、VIP（面板数据/VIP 每日礼包/VIP 大礼包/VIP 商城购买）、主界面/商城/充值界面，以及任务、战斗、竞技场、副本（普通/精英/碎片/节日/自动扫荡）、转盘抽奖、商城道具、签到/日常奖励、邮件、侠客强化、帮派（任务/建设/帮战/入侵/魂值/审批/权限）、世界 Boss（江湖BOSS）、比武（单挑/武道/夺宝/双三倍 buff/周奖励）、养成（合成/进阶/升星/转生/洗练/分解/秘籍融合/碎片兑换/复刻/秘籍合成）等玩法；好友/聊天、跨服 PK 与跨服战（“跨服战”入口客户端 100 级开放但服务端未实现）、血战（DeadBattle，入口 100 级开放，服务端未实现玩法，排行页“血战”榜为 20 条 NPC 数据）、玫瑰、摇钱树 BRich、福袋、至尊转盘、点券夺宝、精华商店（`GetSecretShopData` 为空列表占位）、帮派改名/商店实际兑换、帮派入侵排行奖励发放等仍未实现或仅部分实现，进入相应界面可能无回包或显示空列表。
- `server/mjdata.py` 的静态表来自 `work/apk475/assets/assets/cn/zConfig/` 复制到 `server/data/`；本次新增 `sept.xml`、`sept_chapter_info.xml`、`sept_task_info.xml`、`invader_info.xml`、`boss_info.xml`、`boss_reward.xml`、`fighttitle_info.xml`、`handbook_info.xml`、`achievement_info.xml`、`achievement_award_info.xml`（以及之前的 `book_integrate.xml`、`knight_advanced_refining.xml`）。世界 Boss 的数值（血量 300 击、冷却 30 秒、击杀奖励 5000、开启时间 10:00-24:00）为 `server/config.json` 可调项 `worldboss_hp`/`worldboss_cd`/`worldboss_kill_bonus`/`worldboss_start`/`worldboss_duration`/`worldboss_boss`。
- 成就系统中依赖任务/副本/比武/夺宝/防守/在阵人数等统计的成就（类型 1 的攻防加成与上阵人数、类型 2 的侠客组合、类型 3 的 18~22）暂未接入自动达成，界面保持灰色；已接入的等级、星级图鉴、转生、强化、技能、任务与图鉴类成就正常点亮并可领取成就宝箱。
- 玩法数值为按配置表 + 简化规则实现（例如战斗用攻防总值对比、转盘奖励、强化经验倍率为近似），与官方线上数值不完全一致。
- 极少数未打开验证过的界面可能仍有个别文本使用原版加粗/特殊字体样式（已统一替换为 `zhunyuan` 常规体，字形不会显示为方块）。
