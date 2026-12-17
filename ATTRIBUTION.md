# 来源与授权声明 / Attribution

## 本项目性质

本项目（sgs_demo，三国杀 1v1 数值实验室 Demo）是**个人研究和学习用途**的衍生作品，**不做盈利、不公开发布为商业产品、不提供任何形式的付费服务**。作者：ChengFoon0602。

## 上游引擎来源

本 Demo 的规则引擎来自开源项目：

- **名称**：sanguosha-zhongduanban（三国杀终端版）
- **上游仓库**：<https://github.com/Nevergoodstudy/sanguosha-zhongduanban>
- **授权声明**：上游 `pyproject.toml` 声明 MIT License
- **来源版本**：本地镜像 `sanguosha-zhongduanban-main`，README 指向上游 5.0.0 系列

本 Demo 通过子类/注入方式复用上游引擎（`game/`、`ai/`、`i18n/`、`data/`），未修改引擎仓库本体源码。运行时由 `backend/paths.py` 定位引擎资源。

## ⚠️ 上游授权待确认事项（重要）

上游仓库自身的审计文档 `docs/research/phase-1-3-candidate.md` 明确记载：

> "pyproject.toml 声明 MIT，GitHub 仓库当前缺少独立的项目许可文件。新增许可文件需要确认著作权人、年份以及代码与随包游戏数据、文本的授权范围。"

即：上游虽在 `pyproject.toml` 标了 MIT，但仓库中**没有独立的 LICENSE 文件**，且**游戏数据（`cards.json` / `heroes.json` 等）与文本（i18n）的授权范围尚未由上游明确**。本 Demo 的 exe 会随包重新分发这些资源。

因此：

1. 本项目不对上游代码和数据主张任何著作权，全部权利归上游作者所有。
2. 若上游权利人对再分发有异议，作者将在收到通知后立即停止分发并删除相关 release。
3. 使用者应自行评估使用本项目（含 exe）的合规性；本项目仅用于个人研究学习，不用于任何商业或盈利场景。

## 本项目（我们）做了什么

| 模块 | 内容 |
|---|---|
| `backend/paths.py` | 新增统一资源路径解析（开发态 / PyInstaller `_MEIPASS` 双态） |
| `backend/rules_patch.py` | 注入式引擎适配层：对称 1v1、人类张辽突袭、界关羽本地技能组、**5 把武器效果**（寒冰剑/贯石斧/麒麟弓/丈八蛇矛/方天画戟）、可观察日志、修复伤害结算顺序 |
| `backend/game_session.py` | 每局 worker 线程 + 条件变量并发模型、pending/submit、合法集、快照、`ai_actions` 可观察流、state_hash 复现校验 |
| `backend/human_handler.py` | 人类阻塞请求处理（响应/锦囊/技能/武器/判定），AI 走引擎原逻辑 |
| `backend/stats.py` | 数值面板聚合层：读取既有统计 JSON（不重算、不编造） |
| `backend/app.py` | 标准库 HTTP 服务（127.0.0.1）+ 静态前端路由 |
| `frontend/` | 两页签 UI（对战 + 数值面板）、一步一确认交互、判定区/装备/AI 动作流可视化 |
| `demo_entry.py` `build_demo.py` | 单 exe 打包入口与 PyInstaller 构建脚本 |
| 统计 JSON（`sgs_1v1_matrix/` `sgs_2v2/` `sgs_guanyu/`） | 本项目此前独立模拟研究产出的统计结果，非上游资产 |

## 第三方依赖

运行时 Python 依赖见引擎 `pyproject.toml`：`pydantic`、`rich`、`textual`、`typing-extensions`（均由 PyInstaller 打包进 exe）。打包工具：`pyinstaller==6.22.3`（仅构建时需要，不随项目分发源码）。

## 联系

对上游授权有异议请联系上游仓库所有者。本项目使用问题可提 Issue。
