# unified-matrix（有易元矩阵）

> **给 AI 装一套「思考纪律」的 Agent Skill。**
> 同一个麻烦，普通 AI 递给你一段四平八稳的套话；它先追问，再拆层，最后给你**有依据的判断**——而不是正确但没用的废话。

[![SkillHub](https://img.shields.io/badge/SkillHub-1700%2B%20downloads-2ea44f)](https://skillhub.cn/skills/user_7fe4e887/meta-matrix)
![version](https://img.shields.io/badge/version-v3.8.0-blue)
![license](https://img.shields.io/badge/license-MIT-green)

- 🧠 **适合**：越想越乱的关系、拿不准的选择、复盘「当时为什么慌了」、长期两难
- 🚫 **不适合**：30 分钟内必须拍板的急事、纯操作题（写代码／翻译／算数）、情绪正上头只想被接住
- 📦 纯 Markdown + 少量 Python 脚本，**不依赖任何 API key 或模型权重**
- ⬇️ **SkillHub 1700+ 次下载**（首发上架）· MIT 协议

---

## 安装

**一行命令**（自动识别 `技能包/` 为技能本体，装进 Claude Code、Cursor、Codex 等 50+ 个 Agent 的 skills 目录）：

```bash
npx skills add fulanke123000-h/unified-matrix
```

**手动安装**：把仓库里的 `技能包/` 整个复制到你的 skills 目录，并重命名为 `unified-matrix`：

```bash
git clone --depth 1 https://github.com/fulanke123000-h/unified-matrix.git
cp -r unified-matrix/技能包 ~/.claude/skills/unified-matrix
```

（Claude Code 是 `~/.claude/skills/`，其他 Agent 换成各自约定的 skills 目录即可。）

---

## 装完怎么用

不用先通读 SKILL.md，也不用背流程。**把你的困境原话贴过来就行**：

| 你想做什么 | 开口就这么说 |
|---|---|
| 关系 / 人际卡住了 | 「我有一段关系越想越乱：[简述人物 + 发生了什么]」 |
| 工作 / 组织里拿不准 | 「我面临一个选择拿不准：[A 还是 B，背景是 ___]」 |
| 生意 / 创业遇到瓶颈 | 「我在做一个生意遇到瓶颈：[现状 + 卡在哪]」 |
| 存在性迷茫、方向感丢失 | 「我最近一直陷在一种说不清的无力感里：[具体表现]」 |
| 时间紧、只要快判断 | 「时间有限，基于现有信息给我最快的判断：[问题]」 |
| 只想轻量建议、别追问 | 「给我个轻量判断就行，不用追问：[问题]」 |

它会按你要的篇幅给回三档之一，**不用猜怎么说话**：

| 你说 | 它给 | 多长 |
|---|---|---|
| 随口描述困境，没要求分析 | 短回 | 200–400 字，一句话点关键矛盾 |
| 「帮我分析 / 你怎么看 / 给点建议」 | 诊断卡 | 600–1000 字，摘要先行 |
| 「完整报告 / 系统分析」 | 完整报告 | ≤2000 字（复杂可放宽到 3500） |

想调长短，直接说「说短点 / 展开」；嫌它写太多，说「给我诊断卡别写报告」就能纠偏，不用重问。

---

## 它和普通提示词模板有什么不同

- **先追问再答**：信息不够会先问一轮，而不是编一个看起来完整的答案
- **显式划界**：接不了会直接说「这个我接不了」，不硬编
- **有坐标**：不是给你一堆正确建议，而是指出你卡在哪一层、关键矛盾是什么
- **随包带理论正本**：概念的定义与出处都在包里（见下），不用外求

---

## 包里有什么

仓库根目录的 **`技能包/`** 就是技能本体：

| 路径 | 内容 |
|---|---|
| `技能包/SKILL.md` | 技能本体：六层递归推演协议（L0–L5） |
| `技能包/README.md` | 完整说明书：六个真实例子、边界判据、常见问题 |
| `技能包/references/` | 20 篇专题参考（关系、商业、博弈、判断、记忆……），按需读取 |
| `技能包/scripts/` | 排盘、矩阵等小工具脚本 |
| `技能包/verifier/` | 自检、更新检查、钩子脚本 |
| `技能包/AI时代的冲浪指南与生存手册_优化版.html` | 作者理论书稿全文（十卷本），随包分发的理论正本，双击即读 |
| `技能包/关系操作系统测评.html` | 关系卷的实操测评，单文件离线可用，结果只存在浏览器本地 |

两个 HTML 加起来约 2MB，属于技能的一部分（`selfcheck.py` 会校验它们在不在）。

---

## 关于作者

**学马克思的侯学长（有易）**——马克思主义中国化研究硕士，「学马克思的侯学长」「佘山闲人」公众号作者。
`unified-matrix` 把作者与 AI 合作沉淀出来的「元矩阵」思考方式，做成了一套可安装的推理协议。

- 首发与发布渠道：**[SkillHub · 有易元矩阵](https://skillhub.cn/skills/user_7fe4e887/meta-matrix)**
- 理论书稿：《AI时代的冲浪指南与生存手册》（已随包分发）

---

<details>
<summary><b>给开发者 / 维护者（结构、版本、自检）</b></summary>

- **安装器识别**：本仓库是单技能仓库，`npx skills add fulanke123000-h/unified-matrix` 识别 `技能包/SKILL.md` 并安装为 `unified-matrix`
- **版本**：当前 v3.8.0，以 `技能包/SKILL.md` frontmatter 的 `version:` 为准
- **自检**：`python 技能包/verifier/selfcheck.py`
- **更新检查**：`python 技能包/verifier/check_update.py --remember`（发布后刷新基线）
- **CI / 外部引用请以 `技能包/` 为准**，根目录的 README/LICENSE 是仓库门面

</details>

---

## License

[MIT](LICENSE) © 2026 侯泽宇（学马克思的侯学长 / 有易）

> 商用、二创、二次分发均无需另行授权，保留版权声明即可；也欢迎把改进提回本仓库。

---

## For English readers

**unified-matrix** is an agent skill (pure Markdown + a few Python scripts, no API key required) that gives AI a *reasoning discipline*: it asks before answering, decomposes the problem into layers, and returns an evidence-backed judgment instead of generic boilerplate.

```bash
npx skills add fulanke123000-h/unified-matrix
```

Content is in Chinese. 1,700+ downloads on [SkillHub](https://skillhub.cn/skills/user_7fe4e887/meta-matrix). MIT licensed.
