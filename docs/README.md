# 演示页（GitHub Pages 静态站点）

纯静态：`index.html` + `style.css` + `app.js` + `stats.json` + `assets/`，无后端、无 CDN、无外部字体。

- `stats.json`：由 `tools/build_static.py` 复用 `backend/stats.py::build_stats()` 生成（数据来自 `sgs_1v1_matrix/`、`sgs_2v2/`、`sgs_guanyu/` 的既有离线统计 JSON，不重算），另附 `guanyu_1v1.json` 的 `variants[*].stats_per_game` 技能发动频次（次/局）。
- `assets/demo.mp4`：本地 Demo 实录，1440×900，H.264，约 28 秒（选将 → 出牌 → 响应窗 → 数值面板）。
- `assets/poster.jpg`：录屏封面。

重新生成数据（项目 venv python，在 `sgs_demo` 根目录）：

```powershell
python tools/build_static.py
```

发布方式：仓库 Settings → Pages → Source 选 `main` 分支 `/docs` 目录，演示页地址为
https://chengfoon0602.github.io/sgs_demo/ 。
