# 三国杀 1v1 数值实验室 · 学习性模拟 Demo

一个能在浏览器里一步一步打完三国杀 1v1 的学习性 Demo，并把此前的数值分析结论（武将强度、体力断层、界关羽技能）做进可交互界面。

> **个人研究学习用途，非盈利。** 本 Demo 使用开源规则引擎 [Nevergoodstudy/sanguosha-zhongduanban](https://github.com/Nevergoodstudy/sanguosha-zhongduanban)（pyproject 声明 MIT，但上游缺独立 LICENSE、数据/文本授权范围待确认）。来源、我们做了什么、授权说明详见 [ATTRIBUTION.md](ATTRIBUTION.md)。**非官方客户端，非官方 1v1 赛制，非真人胜率。**

---

## 1. 启动方式

**一键游玩（发给别人）**：双击 `dist\sgs_demo.exe`（单文件 ~16 MB），会自动打开浏览器访问 `http://127.0.0.1:8000`；若没自动打开就手动访问该地址。关闭时关掉那个黑色控制台窗口即可。exe 内含引擎与全部数据，**不依赖任何本机路径、无需 Python**。已实测：把本机引擎仓库和统计目录全部改名后，exe 仍能正常开局、跑完整局。

**源码运行（开发用）**：双击 `run_demo.bat`，浏览器打开 <http://127.0.0.1:8000>。停止服务在终端按 `Ctrl+C`。

启动链：`run_demo.bat`（纯 ASCII，避开 cmd 对中文路径的编码问题）→ `launcher.py`（Python 3 解析中文 venv 路径）→ venv Python 跑 `backend/app.py`。所有中文路径只在 Python 脚本里出现，bat 文件保持全 ASCII。

源码运行的环境依赖（一键 exe 不需要）：

- Python 3.10+ 与依赖 `pydantic / rich / textual / typing-extensions`（装到你的 venv）
- 上游引擎仓库（**不修改本体**）：放在与本项目同级的 `../spike_sgs_repo/sanguosha-zhongduanban-main`，或按 `backend/paths.py::engine_root()` 调整
- 统计 JSON：`sgs_1v1_matrix/` `sgs_2v2/` `sgs_guanyu/`（已随本仓库提供，位于项目根目录；`backend/paths.py` 会自动定位）
- 浏览器无需联网；禁用一切 CDN / 外部字体 / 远程图片

手动启动等价命令（在项目根目录）：

```powershell
python backend\app.py
```

**重新打包（改了源码后）**：

```powershell
python -m pip install pyinstaller==6.22.3
python build_demo.py
```

输出 `dist\sgs_demo.exe`。打包脚本用 PyInstaller onefile，把 `backend/` + `frontend/` + 三份统计 JSON + 引擎的 `ai/data/game/i18n` 全部打进单文件；运行期路径由 `backend/paths.py` 统一解析（打包态读 `sys._MEIPASS`，开发态读源码目录），因此源码里不再有本机绝对路径依赖。`_scratch/` 与 `exports/` 不打包。

## 2. 操作说明

**对战模式（默认）**

1. 左选玩家武将、右选 AI 武将，显示各自的 1v1 历史胜率与体力；可填随机种子（留空随机，同种子可复现牌堆）。
2. 点「开始对局」。先手方由种子决定并写在顶栏（资料先手胜率 57.5%）。
3. 出牌阶段：点手牌 → 合法目标区高亮（金色边框 + 「目标」徽标）→ 点目标 → 点「确认」；或点技能按钮发动主动技；不合法目标点不动并给出 toast 提示。结束出牌走「结束出牌」。
4. 手牌超过体力时进入弃牌阶段，手牌多选后点「确认弃牌」。
5. 响应窗口（对手打出杀 / 锦囊时）：中央弹出，选牌「打出」或「不出」（闪、桃、无懈等）。主动技确认（突袭 / 朱雀羽扇 / 反间选花色 / 观星）同样在响应窗口完成。
6. 一局结束弹出遮罩：胜 / 败 / 平、轮数、种子、本局统计；可「同种子再来一局」或返回选将。
7. 右下角「战报」折叠面板可看逐条日志（摸牌、出杀、出闪、受伤、技能、弃牌、濒死求桃）。

**数值面板（第二页签）**

四块内容全部读取现有统计 JSON，不重算、不编造：

1. 1v1 胜率排名（27 将横向条形图，4 血绿 / 3 血红）+ 体力断层 67.7% vs 32.3% + 先手 57.5%。点排名条上的武将会把对手设为该武将并跳回选将页。
2. 1v1 vs 2v2 逐将对比（双条 + 差值 pp）+ Spearman ρ = 0.853 + 陈到 54.9%。
3. 界关羽技能消融 5 变体柱状图（白板 53.0 / 仅武圣 68.6 / 仅整军 63.3 / 武圣+整军 79.0 / +方块距离 78.4）+ 分解 +15.5 / +10.3 / +25.9 pp + 牌堆 126 张组成 + 起手 4 张有杀 72.1% → 98.5%。注明：**界关羽为本地技能组（武圣+整军），非官方义绝。**
4. 2v2 前 8 名 + 体力边际（4+4 49.0 / 4+3 39.6 / 3+3 31.2）+ 诸葛亮+界张辽 +9.3pp, z=+5.8。

页签切换不丢当前对局。所有数字保留 1 位小数，来源仅写文件名（见各卡片角落），不写本机路径。

**对局可观察性**：AI 回合中央会显示「对手行动」列表（摸牌/装备/出杀/技能/判定逐条可见，按类型配色）；双方装备区除牌名外还标注攻击范围与 ±1 马距离；判定区（乐不思蜀/兵粮寸断/闪电）在双方武将旁以紫卡显示，判定过程在中央战报高亮。HTTP 模式下 AI 回合按 `PACE_AI` 环境变量（默认 0.15 秒/条）轻量 pacing，让对手动作逐步呈现；脚本测试不受影响。

## 3. 架构

```
sgs_demo/
  backend/
    __init__.py       导出 GameSession，先注入引擎 sys.path
    rules_patch.py    子类/注入补丁：DemoEngine / DemoTurnManager / 界关羽本地化 /
                      对称 1v1 / HERO_POOL / init_demo_engine（禁止改引擎本体）
    human_handler.py  BlockingRequestHandler：13 类请求 + 突袭确认，人类阻塞 / AI 走 super
    game_session.py   每局一个线程 + threading.Condition；pending/submit/snapshot/
                      compute_legal（合法性唯一来源在后端）/ state_hash（复现校验）
    stats.py          读同级 sgs_1v1_matrix / sgs_2v2 / sgs_guanyu 的 JSON → build_stats()
    app.py            ThreadingHTTPServer 127.0.0.1:8000，静态前端 + JSON API
    test_session.py   脚本模拟人类打 3 局 + 覆盖断言 + 同 seed 复现
  frontend/
    index.html / style.css / app.js   两页签 UI，纯 CSS/JS，断网可跑
  exports/            4 张 1920×1080 截图 + demo_20s.gif
  _scratch/           阶段 0 探针与截图/联调脚本（开发留档，正式代码不依赖）
  launcher.py          纯 ASCII bat 的中文路径启动引导（系统 Python 解析 venv 路径）
  run_demo.bat / README.md
```

数据流：浏览器 → `POST /api/action` → `GameSession.submit()` 放答案并唤醒 worker 线程 → 引擎推进到下一个人类决策点 → 新的 pending 写入快照 → 响应返回 / 前端 420ms 轮询 `GET /api/state`。规则只在引擎侧（后端 `compute_legal`），前端只做展示。

## 4. API 列表

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| `GET` | `/api/heroes` | — | `{heroes:[{id,name,max_hp,winrate_1v1,winrate_2v2}]}` |
| `POST` | `/api/new` | `{hero_id,enemy_id,seed?,difficulty?}` | `{game_id,state}` |
| `GET` | `/api/state?game_id=` | — | `{state}` |
| `POST` | `/api/action` | `{game_id,pending_id,action}` | `{ok,error?,state}` |
| `GET` | `/api/stats` | — | 数值面板聚合 JSON（§8.5 结构） |
| `POST` | `/api/reset` | — | `{ok}` |

`action.type`：`play_card`（card_id, target_ids, via 可选 `wusheng` / `zhangba`；丈八蛇矛附 `card_ids` 两张）、`use_skill`（skill_id, card_ids, target_ids）、`end_play`、`discard`（card_ids）、`respond`（card_id 或 null）、`confirm`（tuxi / zhuque / suit / guanxing）、`weapon`（weapon, use, card_ids；武器效果弃牌确认）。

`state` 关键字段：`round, phase, state, finished, winner_seat, current_seat, first_seat, deck_count, discard_count, seed, players:[{seat,name,is_human,hero_id,hero_name,hp,max_hp,alive,hand,hand_count,equip,judge_area,is_chained,can_use_sha,skills}], pending, log`。

## 5. 已验证技能 / 排除项

**通过冒烟与整局测试**：突袭（人类确认分支 + AI）、整军（yijue）、武圣（红牌当杀，AI wrapper 与人类响应均实测）、英姿、反间、制衡、咆哮、无双、空城、观星；锦囊（过河拆桥 / 顺手牵羊 / 无中生有 / 南蛮入侵 / 万箭齐发 / 决斗 / 火攻 / 借刀）；装备、濒死求桃、铁索结算顺序修复。

**铁索连环**：选 1~2 名目标横置 / 重置其武将牌（属性伤害传导）；**重铸**也已可用——选中铁索后不选任何目标直接点「确认」即重铸（弃此牌、摸 1 张），选中时操作条会明确提示。引擎 `card_resolver.use_tiesuo` 无目标即重铸，Demo 的 `compute_legal` 给铁索的目标集含空集 `[]`、`min_targets=0`，前端只需不选目标即可提交。

**规则与手感细节**：AI 回合**分步结算**——每条关键动作后随机等待 2~5 秒（`PACE_AI_MIN` / `PACE_AI_MAX` 环境变量可调），玩家能清楚看到对手逐条决策，而非一闪而过。**八卦阵**改为手动——被杀时若装备八卦阵，会先弹「是否发动判定」，选否直接出闪、选是才翻判定牌（红色视为闪）；AI 仍自动判定。**濒死**时自己有【酒】可用来自救回 1 血（酒不能救别人，只能救自己）。**贯石斧**被闪后弃两张牌强制命中，但不会把自己（正在装备的贯石斧）弃掉。**武圣**可将任意红色牌（红桃/方块，含**装备区的红牌**、红桃闪/无懈等）当【杀】使用；**制衡**可弃置手牌 + **装备区**的任意数量牌；**火攻**可对自己使用（除火攻本身外还有手牌即可）。

**排除**：曹操【奸雄】——当前引擎路径 `DAMAGE_INFLICTED` 事件不携带 card、伤害牌未进弃牌堆，奸雄无法拿到造成伤害的牌，故移出可选池（符合任务书 §2.3）。可选池共 7 将：界张辽、吕布、界关羽（本地技能组）、周瑜、张飞、孙权、诸葛亮。

## 5.1 装备 / 武器效果实现状态

引擎仓库自带的 `docs/CARD_COVERAGE.md` 标注：9 把武器中有 5 把「仅提供攻击距离」、特效未实现。本 Demo **不改引擎本体**，在 `backend/rules_patch.py` 的 `DemoCombatSystem`（注入 `engine.combat`）中补齐了这 5 把武器的效果，其余装备沿用引擎实现。

| 类别 | 装备 | 效果 | 实现方 |
|---|---|---|---|
| 武器 | 青龙偃月刀 | 闪避后可再杀 | 引擎 ✅ |
| 武器 | 诸葛连弩 | 无限出杀 | 引擎 ✅ |
| 武器 | 古锭刀 | 目标空手 +1 伤 | 引擎 ✅ |
| 武器 | 朱雀羽扇 | 杀转火杀 | 引擎 ✅ |
| 武器 | **寒冰剑** | 造成伤害时防止伤害，改为弃目标 2 张牌 | **Demo 补丁** |
| 武器 | **贯石斧** | 杀被闪后弃 2 张牌强制命中 | **Demo 补丁** |
| 武器 | **麒麟弓** | 造成伤害时弃目标 1 匹马 | **Demo 补丁** |
| 武器 | **丈八蛇矛** | 两张手牌当杀使用 | **Demo 补丁** |
| 武器 | **方天画戟** | 杀是最后手牌时可额外选至多 2 目标 | **Demo 补丁** |
| 防具 | 八卦阵 / 仁王盾 / 藤甲 / 白银狮子 | 判定闪 / 黑杀无效 / 普攻免疫+火伤+1 / 伤害封顶+脱离回血 | 引擎 ✅ |
| 坐骑 | 赤兔 / 的卢 / 爪黄飞电 / 绝影 / 大宛 / 紫骍 | ±1 距离修正 | 引擎 ✅ |

寒冰剑 / 贯石斧 / 麒麟弓发动时弹出「发动 / 不发动」响应窗（需选够指定张数）。寒冰剑按目标实际牌数**强制弃 $\min(2,\ \text{目标牌数})$ 张**——目标有两张及以上弃两张、只有一张弃一张，伤害都被防止；贯石斧弃两张、麒麟弓弃一匹马。丈八蛇矛在出牌阶段切换「丈八当杀」并选 2 张手牌；**任意手牌（杀 / 桃 / 酒 / 锦囊 / 闪）都保留两条路径**：既能按原牌名使用（桃酒对自己、锦囊照常打出），也能作为两张之一当杀。方天画戟按多目标出牌。AI 对手也会按简单策略发动这些效果（不阻塞）。所有效果走 `engine.log_event`，战报可见。

## 6. 验收记录

- 后端 3 局脚本测试（`backend\test_session.py`，venv python）：3 局全部 finished，覆盖「出杀→AI 闪 / AI 杀→我闪 / 锦囊 / 装备 / 濒死求桃 / 技能 ≥1」全部断言通过，打印 `PASS`、退出码 0；同 seed 两次 `state_hash` 一致（`d80d2c21f31ec036d60db24ea0fcfcec`）。
- 武器效果专项测试（`backend\test_weapons.py`）：5 把武器逐项验证（寒冰剑弃 2 牌不掉血 / 贯石斧弃 2 牌强制命中 / 麒麟弓弃马 / 丈八蛇矛两牌当杀 / 方天画戟多目标）+ `test_session` 回归，全部通过，打印 `WEAPONS PASS`、退出码 0，state_hash 与基线一致。
- HTTP 端到端联调：走完 `/api/heroes` → `/api/stats` → `/api/new` → `/api/action` → `/api/state` 完整一局，无死锁，pending 各类型正确响应。
- 浏览器渲染验证（Playwright Chromium 1920×1080）：零 console/page error；截图 4 张 + GIF 见 `exports/`，无裁切、无滚动条。

## 7. 已知限制

- 仅研究/展示用；无联机、账号、存档、排行榜；不接实盘、不收费。
- 「方块杀无距离」变体未实现（界关羽按本地技能组的普通距离结算）。
- AI 难度仅 normal（与统计口径一致），hard 未开放。
- 未做移动端适配；布局基准 1440×900 / 1920×1080。
- 数值为历史模拟统计（对称自定规则 + normal AI），不代表官方胜率或真人胜率。

---

*任务书版本 2026-12-16；数据口径以 sgs_1v1_matrix / sgs_2v2 / sgs_guanyu 三份报告与 HANDOFF.md 为准。*
