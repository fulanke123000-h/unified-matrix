---
reference_for: unified-matrix
module: memory-subsystem
status: reference_module
description: 记忆子系统——可验证状态机（账本 / 写门禁 / 校验）。**元层·非用户点名**：触发见「按需候选·确定性触发索引」的记忆层条目。本文件为 unified-matrix 的参考模块，非独立技能。
---

# 记忆子系统（· 可验证状态机 · default-on）

> **📌 速读摘要**（★ **读它 ≠ 读全文，但足以判断「要不要深读」**）
> - ★ **它是什么**：记忆子系统——可验证状态机（账本／写门禁／校验）
> - ★ **对象是谁**：本轮出现记忆触发信号（纠正/偏好/决策/具体值）时
> - ★ **归属层**：**记忆层**（事件触发） ｜ ★ **加载**：按需（命中触发条件才读）
> - ★ **关键节**：24 0. 分层（解开"定义同步"与"记忆持久"的／ 37 1. 状态分类学（type 枚举）／ 60 2. 账本条目 schema／ 90 3. 写门禁（WAL ＋ 确认门 ＋ 机制三／ 108 4. 读回/检索纪律（最难的一半是"读"）
> - ★ **分工**：要**用它** ⇒ 见 `SKILL.md`「运行纪律」；要**理解它** ⇒ 继续读本文件。

> 本参考在「场景来」时加载（判定：`记忆`/`上次`/`我之前说过`/跨任务先验注入/纠正沉淀/项目态续接 任一信号出现）。
> 设计判据：把"无状态纯度"升级为**"可溯源的状态"**。任何持久状态必须**异主体可验**——
> 封死 self-improving / proactive-agent 式"agent 自写自引"的自陈（比较报告 D 级）。机制三（强制独立子 agent 鉴证）
> 只是本子系统**写门禁的一个输入**，不是全貌。

---

## 0. 分层（解开"定义同步"与"记忆持久"的纠缠）

| 层 | 内容 | 五方同步 | 位置 |
|---|---|---|---|
| 定义层 | SKILL.md / 本 REFERENCE / `memory_stage.py`（**agent 侧唯一写入入口**，只写 staging）/ `memory_validate.py` / `memory_maintain.py`（生命周期维护 CLI）/ verifier 伴侣检查 | **是**（维护者本地纪律） | skill 目录 |
| 运行期记忆层 | `_staging.jsonl`（**agent 暂存**）→ `ledger.jsonl`（append-only 账本，**由 Stop 上的 `memory_hook.py` flush 落账**）+ `index.md`（人读索引） | **否**（单一可信位置，不复制 5 份） | **working dir `memory/`** |
| 验证层 | `memory_validate.py`（外部可运行校验器）+ `audit_verifier.py` 伴侣检查（不计入 11 项可核验审计） | 是（仅校验器定义） | skill 目录 |

> **关键纪律（user 2026-09-17 定调）**：五方同步仅为维护者本地纪律，网络用户按自身安装路径单副本使用即可。
> 运行期记忆（ledger 数据）**永不进五方副本**——它落 working dir `memory/`，由验证层审计，不复制。

---

## 1. 状态分类学（type 枚举）

不同 type 不同读写/淘汰策略，平账本会塌缩差异：

| type | 含义 | 读写/淘汰特征 |
|---|---|---|
| `correction` | 用户对 agent 的纠正 | 高价值，升 confirmed 后长衰 |
| `reflection` | 反思（agent 自身推导出的原则） | 须机制三 or 用户确认才 confirmed |
| `lesson` | 元教训级可复用原则 | 近 permanent，需确认门 |
| `preference` | 用户偏好/立场 | 长衰，需确认门 |
| `project_state` | 项目态（书稿/中智整改等活物） | 随项目活，频繁更新 |
| `calibration` | 校准（哪些源可靠/哪些论断错） | 触事件失效 |
| `prior` | 领域先验 | 长衰，注入时需显式标源 |

> **★ 涌现尝试记录（用 `calibration` 类型，不新增 type）**：当技能对"创生（E）"给出过**催化培育方向**、用户去试之后，**必须**把结果记成一条 `calibration`——
> - `payload`：**试了什么方向 ／ 依据是什么 ／ 结果如何 ／ 是否真的长出了新东西**；
> - `provenance.source`：`user_stmt`（用户回报结果）；
> - **不美化**：没成就是没成——"事后解释说其实成了"会让这条记录**失去校准价值**。
>
> **为什么值得记**：必可然说"路必然存在"，但**走不走得通只能靠试**；**这些记录是唯一能让"什么条件下新东西会出现"积累起来的东西**（否则每次都在原地重新猜）。

---

## 2. 账本条目 schema

```json
{
  "id": "mem_20260917_001",
  "type": "correction|reflection|lesson|preference|project_state|calibration|prior",
  "scope": "global|temp|domain:<任意主题>|project:<任意项目>（< >内非空）",
  "payload": "…",
  "provenance": {"source": "task_id|user_stmt|mechanism3_verdict", "at": "ISO8601", "evidence": "…"},
  "spatiotemporal": {
    "at": "YYYY-MM-DDTHH:MM:SS±hh:mm",
    "place": {"province": "…", "city": "…", "county": "…"}
  },
  "confidence": "0.0-1.0 或区间字符串",
  "confirmations": 0,
  "status": "tentative|confirmed|archived",
  "created_at": "ISO8601",
  "last_used_at": "ISO8601|null",
  "valid_until": "ISO8601|event:ORG_CHANGE|null",
  "supersedes": "mem_id|null",
  "archive_reason": "attenuation_90d|conflict_resolved|event:ORG_CHANGE|manual_wipe|null"
}
```

- **append-only**：只追加，不修改/不删除已有行。反转/淘汰＝新写一条 `archived` 旧、`tentative` 新，留时间戳，绝不静默改旧行。
- **状态变更＝追加 archived 墓碑行**：任何淘汰/取代/作废一律新写一条 `status:"archived"` 行，带 `supersedes:<旧id>`；旧行原样保留作痕迹（墓碑语义，validator #6 据此判定）。带 `supersedes` 的 archived 行**必须**填 `archive_reason`（∈ 枚举），否则校验 FAIL。
- **ID 唯一**：新条目 `id` 取 `mem_<日期>_<序号>`，序号全局单调。

---

## 3. 写门禁（WAL ＋ 确认门 ＋ 机制三输入）

1. **WAL（Write-Ahead，借 proactive-agent）**：检测到用户输入含纠正/偏好/决策/具体值 → **先把条目写入暂存区（`_staging.jsonl`）再回应**；Stop 上的 `memory_hook.py` 再把它 flush 落 `ledger.jsonl`。即"持久写先于行动"的 WAL 语义由 **agent 写 staging ＋ hook 落账**两段共同保证——**agent 侧不直接写 ledger**（`memory_hook.py` 是 ledger 的唯一写入入口，守"异主体可验"），防上下文丢失、顺序确定。
2. **确认门（自主确认，user 2026-09-17 定调）**：`tentative` 自动写；升 `confirmed` 由 agent **自主确认**——按证据强度判定：
   - 弱信号（单次、低利害）→ 保持 tentative，累积确认；
   - 强信号（用户显式"记住这个" / 3 次独立任务印证 / 高利害领域）→ 升 confirmed；
   - 高利害且涉及他人/组织评价 → 仍须显式升级并标注 provenance。
3. **机制三输入**：凡属**分析派生**条目（reflection/calibration/prior 类由诊断推导者），升 confirmed **额外过机制三**（主→子→裁判三方鉴证 sign-off）方算 confirmed。机制三在此只是写门禁的一个输入。
4. **★ 时空坐标必填（user 2026-09-28 定调）**：**任何事件记录**——用户与 agent 的对话、**用户反馈的实践**、诊断结论——**都必须带时空坐标**，缺失即视为不完整条目。
   - **时间**：`YYYY-MM-DDTHH:MM:SS±hh:mm`（**年月日时分秒**，取事件当时，不取回忆时）；
   - **地点**：**省市县**（用户所在地 / 事件发生地）；不明写 `"unknown"` 并在 `evidence` 里说明**为什么不明**，**不得留空**；
   - **写入门禁兜底**：暂存条目若缺 `spatiotemporal`，`memory_hook.py` 用**落盘时刻**补时间、`place` 补 `unknown`，并在回执里**报出"有几条被自动补"**（守"让静默可见"）。
   - **为什么必须有（这两项确实改变分析结论）**：
     - **时间**：同一句话在不同时点含义不同（"公司要改革"在年会上 vs 深夜私聊）；时效判断（`valid_until` 的基准）；事件顺序（因果）。
     - **地点**：同一个人在**单位** vs **家里**说同一句话，性质不同；**省市县决定制度环境**（社保／落户／地方政策／文化语境）——**它正是"条件"那一项的具体内容**（七种人的"条件"、地方差异、跨地域比较都要靠它）。

---

## 4. 读回/检索纪律（最难的一半是"读"）

- **检索按需/opt-in**，非每任务自动注入（防陈旧先验 poisoning 新生分析）。
- 若因相关**自动注入**，须显式标"**来自记忆 #id（源自…）**"，使机制三的"先验越界挑战"对**跨任务先验**同样适用（机制三原本只管任务内先验）。
- 验证层（VBR 同 proactive-agent）验"注入的先验真在行为中体现"，非仅文件存在。

---

## 5. 命名空间（scope 分区 ＋ 信息边界）

- `scope` 为参数化族：`global` / `temp` / `domain:<任意主题>` / `project:<任意项目>`（`<``>` 内非空即可，不预设固定清单，守元教训4）。
- 全局记忆 bleed 进公众号写作＝失败模式；分区后冲突按**最具体胜**（project > domain > global）。
- 敏感/边界模糊内容**永不自动持久**——是否属敏感由用户判定，agent 不替用户决定持久化，一律**先询问用户**（守元教训4：给判据不给清单，列表示例仅供理解、非穷举禁存表）。

---

## 6. 治理（确认门 ＋ kill switch ＋ 无先验禁存清单）

- **kill switch**：用户可说"遗忘全部"。由 `memory_maintain.py wipe` 执行——`wipe --export <备份目录> --i-understand`：先复制 `ledger.jsonl` 到 `<dir>/ledger_backup_<UTC>.jsonl`，再清空，`index.md` 追加「遗忘全部」标记。强制 `--export`（无备份路径拒绝清空）+ `--i-understand`（非交互防御误触）。清空后 validator 命中空文件 → PASS(exit 0)。
- **禁存清单：不做先验预设（user 2026-09-17 定调，守元教训4 列清单不完备）**。
  凡欲持久**敏感/边界模糊**内容，**主动询问用户**由其自行决定是否持久；用户自行维护自己的边界。
  规则是"问"而非"列一张禁存表"——列表达不全反而会制造"对完表就完事"的错觉。
- 与既有纪律衔接：信息边界（user 2026-09-16 铁律——**数据留在用户手上、方法交给他**）在此上升为"主动询问"动作：agent 不擅自持久化用户未明确许可的边界内容，一律先问。

---

## 7. 时态/有效性窗口（valid_until ＋ 事件触发）

- 条目带 `valid_until`：`ISO8601` 或 `event:ORG_CHANGE` 等事件锚（借  硬时间节点×应期双轴）。
- 非仅衰减计时：事件可即时作废。如组织层级记忆绑"组织变更即失效"。
- 过期未续 → 标 `archived`（留痕不删），或触发一次确认询问。
- 事件作废由 `memory_maintain.py invalidate --event ORG_CHANGE` 驱动：把所有 `valid_until=="event:ORG_CHANGE"` 的 live 条目追加 archived 墓碑（`archive_reason="event:ORG_CHANGE"`）。**关键**：#4 事件锚逻辑校验器**不自判过期**——事件是否发生是外部事实，作废完全由显式 `invalidate` 命令触发，validator 不对 `event:*` 锚做时间过期的 FAIL（避免凭空判死）。

---

## 8. 验证契约（memory_validate.py）

外部可运行校验器，客观 pass/fail（非 agent 自陈，永远只读）。检查项：
1. 每行合法 JSON；append-only 痕迹（ID 唯一、无重复）；
2. 必填字段齐全；`type`/`scope`/`status` 取值合法；
3. `confirmed` 条目须有 `confirmations>=1` 或 `provenance.source` 为显式用户/机制三裁决；分析派生 confirmed 须带机制三裁决引用；
4. `valid_until` 可解析且未过期（或事件锚合法——事件锚**不自判过期**）；
5. 同 `scope`+`type`+`key` 无两条冲突的 **live** 条目（墓碑 `supersedes` 取代的视为已消解，不计入冲突）；
6. **墓碑语义**：带 `supersedes` 的行必须 `status=="archived"` 且 `archive_reason ∈ {attenuation_90d, conflict_resolved, event:ORG_CHANGE, manual_wipe}`（枚举外/缺 → FAIL）；**不再要求目标 archived**（旧约束与 append-only 矛盾——旧行 status 不可改）；双 tombstone（同一目标被多条墓碑取代）→ FAIL；`supersedes` 指向 id 必须存在。
7. （NOTICE，非 FAIL）末尾统计 last_used_at 超 30d 的 live 条目，打印 `NOTICE: N 条 live 条目超过 30d 未用`；仅派生降级提示，不写账本、不阻断（exit 仍 0）。

接入 `audit_verifier.py` 为**伴侣检查**（不计入 11 项可核验审计，守  纪律）：ledger 存在即跑、失败 FAIL；**ledger 不存在时，若交付物自陈写了记忆（命中 `MEMORY_LEDGER`/`memory_stage.py`/「已写入 ledger」等）→ 判 FAIL**（该自陈无外部痕迹支持）；validator 本身缺失（取证通道断裂）→ 亦判 FAIL。

---

## 9. 与你对象化理论的咬合

纯无状态＝永不凝结＝否认自觉性生命对象化。本子系统让 agent 可溯源地凝结经验
（ledger＝物，validator＝回看的可检锚点），且确认门＋kill switch 留你在回路（objectifying 主体位不夺）。
若走 autonomous 共创伙伴，此子系统即从锦上添花变必需——它给 agent 自己的、可溯源的凝结能力，而非永远靠你人肉兜底。

---

## 10. 生命周期维护（Phase 2/3 · `memory_maintain.py`）

维护动作与校验分离：validator 永远只读，所有写入由本 CLI 承担。由「隔离维护 agent」(P10) 或人工触发，**绝不接入每次会话自动写**（守元教训1/8：不增运行时负担）。

### 子命令

| 子命令 | 作用 | 写入形态 |
|---|---|---|
| `report` | 只读汇总：live 计数 / 同域冲突 / 跨域 bleed / 30d+ 派生降级候选 | 无 |
| `attenuate [--dry-run] [--threshold-days 90]` | 90d 物理归档：last_used_at（缺失回退 created_at）超阈值的 live 条目追加 archived 墓碑 | 追加 tombstone(archive_reason=attenuation_90d) |
| `resolve [--dry-run]` | 冲突消解：同域取 winner（确认多→新建）；跨域最具体胜 | 追加 tombstone(archive_reason=conflict_resolved) |
| `invalidate --event ORG_CHANGE [--dry-run]` | 事件作废：把所有 `valid_until=="event:ORG_CHANGE"` 的 live 条目 tombstone | 追加 tombstone(archive_reason=event:ORG_CHANGE) |
| `wipe --export <dir> --i-understand` | kill switch：备份后清空 + index.md 标记「遗忘全部」 | 清空 ledger（唯一例外）+ 标记 |

### 衰减模型（30d 派生 vs 90d 物理）

- **30d 派生降级**：仅在读取时按 `last_used_at` 推算优先级（超 30d 降权），**不写账本、不 FAIL**；validator 打印 NOTICE 提示（见 §8 #7）。
- **90d 可选物理归档**：**仅当显式跑 `attenuate`** 才发生，把超 90d 未用的 live 条目追加 archived 墓碑。不自动跑。

### 冲突消解规则

- 同 `(scope,type,key)` 多条 live → 仅保留 winner（确认数多者胜，并列取 created_at 最新），其余追加 `conflict_resolved` 墓碑。
- 跨域（scope 不同、type+key 同）→ 按 scope 最具体胜（project:→2 / domain:→1 / global→0 / temp→-1），较宽泛者追加 `conflict_resolved` 墓碑。

### archive_reason 枚举（墓碑必填）

`{attenuation_90d, conflict_resolved, event:ORG_CHANGE, manual_wipe}`——validator #6 强制；不在枚举或缺失 → FAIL。

### kill switch 防御

`wipe` 强制 `--export <dir>`（无备份路径拒绝清空）+ `--i-understand`（非交互场景防御误触）；序列＝复制 `ledger.jsonl` 到 `<dir>/ledger_backup_<UTC>.jsonl` → 清空 → `index.md` 追加「遗忘全部 @ <UTC>（备份：<绝对路径>）」。清空后 validator 命中空文件 → PASS(exit 0)。
