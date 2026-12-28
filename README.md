# AI 进阶学习台（ai-learning-by-workbuddy）

> **来自 WorkBuddy** · Generated with [WorkBuddy](https://www.workbuddy.cn)
>
> 本项目由 WorkBuddy 全程生成与维护：学习路线编排、页面实现、每日 10:15 自动出题与归档闭环。

一个可长期演进的自适应 AI 学习页面：面向有 Java 后端经验的开发者，从 LLM 工程接入起步，进阶到提示词工程、RAG、Agent 编排与上线治理。

## 特性

- **6 阶段 / 43 知识节点**：每个节点声明先修依赖（`prereq`），支持 L1 识别 → L2 原理 → L3 应用 → L4 综合 螺旋复现。
- **每日 10:15 自动归档**：生成 10 条知识点 + 10 道选择题，写入 `data/state.json` 并幂等重渲染页面。
- **确定性调度 + 内容生成解耦**：配额由 R0–R7 规则计算，任何偏离都会写入 `changeLog`（含触发规则与依据数值）。
- **三层去重**：内容哈希 → 30 天内「主题 × 螺旋层 × 认知步骤」语义签名排除 → 相似度合并。
- **答题即提交即导出**：选择题作答后点【提交】，自动判分并下载 `study-record-YYYY-MM-DD.json`，放入 `data/inbox/` 后由次日自动任务合并。
- **单文件页面**：`index.html` 无外部依赖，玻璃拟态 UI，含柱状图 / 雷达图 / 饼图与 9 个功能模块。

## 目录结构

```
ai-learning-by-workbuddy/
├── index.html          # 渲染产物（勿手改），由 build.py 生成
├── template.html       # 页面模板与全部交互逻辑
├── build.py            # 幂等渲染器 + 数据校验（依赖环 / 稳定 ID / 清单计数）
├── sync.py             # 一键同步：合并 inbox → 渲染 → commit → push
├── server.py           # 本地同步服务：接收页面提交并触发 sync.py
├── data/
│   ├── state.json      # 唯一数据源：路线、每日内容、学习记录、已推送清单、变更日志
│   ├── inbox/          # 放入导出的 study-record-*.json，次日自动任务合并
│   └── daily/          # 每日归档快照
└── README.md
```

## 本地使用

```bash
python3 build.py        # 校验 state.json 并重新渲染 index.html
open index.html         # 浏览器打开页面
```

## 一键同步到 GitHub（sync.py）

答完题把导出的 `study-record-YYYY-MM-DD.json` 放进 `data/inbox/`，然后：

```bash
python3 sync.py --dry-run     # 预演：只打印将合并的记录，不写盘、不提交
python3 sync.py               # 合并 → 渲染 → commit → push
python3 sync.py --no-push     # 只做本地合并与提交，不推送
GITHUB_TOKEN=github_pat_xxx python3 sync.py   # 用临时 PAT 推送（仅本次进程内存传入，不落盘）
```

- 同一日期重复提交按 `submitted_at` 保留最新，较旧的提交会被跳过。
- 合并后的文件自动移到 `data/inbox/archive/`，不会重复计入。
- 无变更时自动跳过 commit，重复运行安全（幂等）。
- 推送凭据优先读取环境变量 `GITHUB_TOKEN`，否则使用本机 git 凭据（SSH key / 钥匙串）。
- 每天 10:15 自动任务新增的知识点会直接写入 `state.json`；之后执行一次 `python3 sync.py`（或 `git push`）即可把当日新内容同步上线。

## 从页面【提交】直接触发同步（server.py）

浏览器不能直接执行本地命令，因此用一个只监听 `127.0.0.1` 的轻量服务作为桥梁：

```bash
python3 server.py                                  # 默认端口 8765，保持终端开着
GITHUB_TOKEN=github_pat_xxx python3 server.py      # 让本次服务进程具备推送能力（env 不落盘）
WB_SYNC_PORT=9000 python3 server.py                # 自定义端口（页面端口相应调整 SYNC_URL）
```

服务启动后，页面【提交】按钮会自动：
1. 下载 `study-record-YYYY-MM-DD.json`（原有行为保留）；
2. 把同一份记录 POST 给 `http://127.0.0.1:8765/api/submit`；
3. 服务将记录写入 `data/inbox/`，并调用 `sync.py` 完成合并 → 渲染 → 提交 → 推送；
4. 页面回执显示同步结果（成功 / 本地已提交但推送失败 / 服务未启动）。

约束：服务只绑定本机、不接收或存储任何凭据；推送能力由服务进程的环境变量或本机 git 凭据提供。服务未启动时页面仍照常导出 JSON，不阻断答题流程。

## 页面模块

| 模块 | 说明 |
|---|---|
| 概览 | 关键指标、正确率柱状图、六域覆盖雷达图、螺旋层分布饼图 |
| 阶段目标 | 6 个阶段的阶段目标与可交付验收物 |
| 主题顺序 | 知识图谱与 43 个节点的先修关系 |
| 每日学习内容 | 按日期切换，查看当日知识点 |
| 选择题练习 | 作答即时判分 + 解析；【提交】自动导出学习记录 |
| 学习记录 | 历史正确率与逐题明细 |
| 已推送内容清单 | 已推送内容归档与搜索 |
| 配额变更日志 | 每次配额调整的规则、依据数值与结果 |
| 调整依据 | R0–R7 规则的触发条件与阈值 |

## 每日学习闭环

1. 上午 10:15 自动任务读取 `state.json` 中的历史记录、已推送清单与变更日志；
2. 按 R0–R7 规则计算当日配额（默认 10 + 10，允许 6–15）；
3. 按先修拓扑、遗忘风险与薄弱度选点，排除近 30 天语义签名；
4. 生成知识点与选择题，追加 `daily` / `pushLog`，必要时追加 `changeLog`；
5. 运行 `build.py` 幂等重渲染页面；
6. 你在页面答题并点【提交】→ 把导出的 JSON 放入 `data/inbox/` → 次日任务合并进 `studyRecord` 并据此调整配额。

## 数据与合规

- 所有学习内容与学习记录均为本地文件，不涉及外部账号数据。
- `data/state.json` 是唯一数据源，请勿手动修改 `index.html`。

---

**来自 WorkBuddy** · 由 WorkBuddy 生成与维护
