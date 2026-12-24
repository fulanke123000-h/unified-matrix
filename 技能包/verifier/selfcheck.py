# -*- coding: utf-8 -*-
"""selfcheck.py — 安装自检：装到任意 harness 后，逐项确认「依赖环境齐不齐、能不能跑」。

为什么需要：本技能的核心（SKILL.md）纯文本、零依赖，任何 harness 都能用；但「外部验证/
门禁/记忆 hook」那层是 python 脚本，换机器/换 harness 可能缺东西。这个自检让你一眼看清
哪一层可用、缺什么、怎么办——而不是等它静默失效。

检查项（只读、零依赖、任何有 python 的环境可跑）—— **共 14 项，顺序同 `run_checks()`**：
  1. Python 版本（≥3.8；hooks/验证器用到 dataclasses 等）          [`chk_python`]
  2. 必需文件齐全                                                [`chk_files`]
  3. 参考文件布局（REFERENCE 是否齐全、命名是否一致）              [`chk_reference_layout`]
  4. 全部 .py 可编译                                              [`chk_compile`]
  5. 纯 stdlib（无第三方 import，无需 pip install）                 [`chk_stdlib`]
  6. 运行期目录可写（<cwd>/memory：ledger / staging / 审计台账的家）  [`chk_writable`]
  7. stdout 可 UTF-8（中文 Windows 下 hook 输出依赖此）              [`chk_utf8`]
  8. hook 接线状态（T2 可选；探测常见 harness 配置）                 [`chk_hooks`]
  9. 版本 + 更新提示                                              [`chk_version`]
 10. **作废口径扫描**（已废止的说法不得残留——用户文档命中即 FAIL）    [`chk_stale_claims`]
 11. **记忆判据一致性**（记忆子系统的判据与实现同源）                  [`chk_memory_same_criteria`]
 12. **必写节存在性**（SKILL 声明的必写节须真在 SKILL 里）            [`chk_policy_sections`]
 13. **default-on 上收**（每篇 default-on 在 SKILL 正文里须有运行判据） [`chk_default_on_uplift`]
 14. **速读摘要行号**（摘要块「关键节」的行号须真的指向那一节）    [`chk_summary_line_refs`]
> ★ 2026-10-01 更正：原 docstring 只列 8 项，而 `run_checks()` **实调 12 项**（缺 3/10/11/12）——
> 典型「改了实现没回头改说法」。此清单现已与实现对齐。
> ★ 2026-10-05：**新增第 14 项**（速读摘要块行号可核验，**证伪式**）——★ 首次运行即抓出
**6 个漂移行号**（20 篇中 2 篇，准确率 93%）；★ 已过三向证伪（行号越界／删关键节行／指向错节，
三者各须 FAIL、现各须 PASS）。★ 详见 `_backups/falsify_summary_lines.py` 同名脚本。
> ★ 2026-10-04 批 20：**新增第 13 项**（判据见下）——**同轮已同步本清单**（★ 守"改了实现要回头改说法"）。

用法：
  python verifier/selfcheck.py                      # 人读报告（退出码：有 FAIL=1）
  python verifier/selfcheck.py --json               # 机器可读
  python verifier/selfcheck.py --quiet              # 只在有 FAIL 时输出
  python verifier/selfcheck.py --hook --cache-hours 24   # 自动触发入口（挂 UserPromptSubmit）

自动触发（回应「用户不会主动跑自检」）：
  --hook 模式按「安装指纹」去重——同一安装、上次体检健康 → **永不再跑**（一次安装只自检一次）；
  上次有问题 → 最多每 cache-hours（默认 24h）提醒一次，不每轮打扰；**只有 FAIL 才吭声**
  （T2 hook 未接线之类 WARN 属正常，不打扰用户）。彻底关闭：环境变量 `UM_NO_SELFCHECK=1`
  或 `UM_NO_AUTOCHECK=1`。
"""
import sys, os, re, json, py_compile, tempfile, subprocess, argparse, datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_root(here):
    """定位技能根目录（必须兼容两种布局）：
       标准：<root>/verifier/selfcheck.py  → root = dirname(here)
       扁平（历史布局兼容，v3.6.108 起五方已统一为标准布局）：<root>/selfcheck.py → root = here
    判据用 SKILL.md 的位置，不靠固定层级。"""
    if os.path.isfile(os.path.join(here, "SKILL.md")):
        return here
    parent = os.path.dirname(here)
    if os.path.isfile(os.path.join(parent, "SKILL.md")):
        return parent
    return parent


ROOT = _find_root(HERE)
PY = sys.executable or "python3"

# ---- 布局唯一真源（v3.6.105 新增）----------------------------------------------
# 24 个 *-REFERENCE.md 的落点在此**单点声明**，selfcheck 与 audit_verifier 共用：
#   REFERENCE_DIR = ""            → 在技能根（当前布局）
#   REFERENCE_DIR = "references"  → 在 references/ 子目录（目录重构目标）
# 存在的理由：把"文件移动"从**静默断裂**变成**可核验断言**——否则移错了：
# ① selfcheck 报"必需文件缺失"（可见）；② audit_verifier 的清单门禁找不到文件 → 返回
# NEED_EXTERNAL → run_as_hook 只拦 FAIL → **fail-closed 门禁静默失效**（不可见）。
# 后者正是本技能「元教训5：取证器静默失真」的形态，故必须由断言兜住。
REFERENCE_DIR = "references"
# ★ 2026-10-05 去重：`system-mechanisms-REFERENCE.md` 原在名单中重复 4 次（系按「内部参考模块清单」多行视图录入所致），
#   致本项把 20 个唯一文件报成「23 项」——与实际篇数（SKILL/README 均记 20）不符。已去重，断言集合不变。
REFERENCE_NAMES = [
    "mechanism-inventory-REFERENCE.md",
    "cognitive-thinking-REFERENCE.md", "system-mechanisms-REFERENCE.md", "protocol-core-REFERENCE.md",
    "civilization-crisis-REFERENCE.md", "civilization-path-REFERENCE.md",
    "cosmo-ontology-REFERENCE.md",
    "vt-gaming-REFERENCE.md", "dialectical-realization-REFERENCE.md",
    "business-REFERENCE.md", "practice-toolkit-REFERENCE.md",
    "youth-decision-guide-REFERENCE.md", "meta-sociology-REFERENCE.md",
    "cognitive-capability-REFERENCE.md", "meta-programming-REFERENCE.md", "memory-subsystem-REFERENCE.md",
    "four-valued-logic-REFERENCE.md",
    "judgment-harness-REFERENCE.md",
    "writing-realization-REFERENCE.md",
    "foresight-projection-REFERENCE.md",
]


def reference_rel(name):
    """REFERENCE 的**规范相对路径**——布局相关拼接的唯一出口。"""
    return (REFERENCE_DIR + "/" + name) if REFERENCE_DIR else name


# v3.6.130：理论修订新增的四个必写节（缺一即 FAIL）——「承诺-实现同步」：凡文档声称必写的节，必须有机制兜。
POLICY_SECTIONS = [
    ("SKILL.md", "### 七格（结局落点）"),
    ("SKILL.md", "### 四层判据（自指结构层）与三层判据（交互网络层）"),
    ("SKILL.md", "### 判别法：断崖之后，需不需要"),
    ("SKILL.md", "### 创生理论——给可能性，不给保证（E ＝ 涌现）"),
]


def chk_policy_sections():
    miss = []
    for rel, marker in POLICY_SECTIONS:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), rel)
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            miss.append(rel); continue
        if marker not in t:
            miss.append("%s 缺「%s」" % (rel, marker[:18]))
    if miss:
        add("FAIL", "理论修订必写节缺失", "；".join(miss))
    else:
        add("PASS", "理论修订必写节齐全", "%d 节（七格/四层判据/判别法/创生·可能性）" % len(POLICY_SECTIONS))


REQUIRED = [
    "SKILL.md", "README.md",
    # v3.6.129：随包分发的**作者理论书稿（HTML）**——见 README「为什么技能包里会有两个 HTML？」节。
    # 「承诺-实现同步」：README/SKILL 声称"包里带书"，就必须有机制兜——文件不在即 FAIL。
    "AI时代的冲浪指南与生存手册_优化版.html",
    # v3.7.0：随包分发的**关系操作系统测评（HTML）**——本技能第二卷（关系）的实操版，不单独对外。
    # 同上「承诺-实现同步」：SKILL/README 声称"装上技能、它跟着来"，就必须有机制兜——文件不在即 FAIL。
    "关系操作系统测评.html",
    "verifier/audit_verifier.py", "verifier/run_as_hook.py", "verifier/probe_hook.py",
    "verifier/memory_hook.py", "verifier/setup_hooks.py", "verifier/check_update.py",
    "verifier/harness_hook_contract.json", "verifier/skill_meta.json",
    "memory_validate.py", "memory_maintain.py", "memory_stage.py",
    # v3.6.99：补齐全部 *-REFERENCE.md（旧版只列 2 个）。
    # v3.6.105：改由 REFERENCE_NAMES + reference_rel() 拼装——布局翻转时**不必再改本列表**。
] + [reference_rel(n) for n in REFERENCE_NAMES]
OPTIONAL = ["scripts/matrix_pan.py", "scripts/bagua64.py"]

STDLIB = {
    "os", "sys", "json", "re", "subprocess", "tempfile", "datetime", "hashlib", "argparse",
    "glob", "shutil", "pathlib", "collections", "io", "typing", "time", "traceback", "uuid",
    "itertools", "math", "functools", "dataclasses", "urllib", "zipfile", "statistics",
    "audit_verifier", "matrix_pan", "bagua64",
}
LOCAL_MODULES = {"audit_verifier", "matrix_pan", "bagua64", "run_as_hook", "probe_hook",
                 "memory_hook", "setup_hooks", "check_update", "memory_validate",
                 "memory_maintain", "memory_stage"}

results = []  # (level, name, detail)


def add(level, name, detail=""):
    results.append((level, name, detail))


def chk_python():
    v = sys.version_info
    s = "%d.%d.%d" % (v.major, v.minor, v.micro)
    if v >= (3, 8):
        add("PASS", "Python 版本 %s" % s, "满足 ≥3.8")
    else:
        add("FAIL", "Python 版本 %s" % s, "过低，需 ≥3.8（建议 3.10+）")


def _resolve(rel):
    """布局容错：① 标准形态 `<rel>`；② 扁平回退（**历史布局兼容**——v3.6.108 前的源蒸馏包把 verifier/x.py、scripts/x.py 平铺到根；现五方已统一，此支为防御保留）；
    ③ **REFERENCE 的在两处候选位置互找**（root ↔ references/，v3.6.105 新增）——加载/运行本身也兼容，
    自检不应比运行时更严。**注意**：本函数是"容忍态"，"严格态"由 chk_reference_layout() 的断言负责。"""
    p = os.path.join(ROOT, rel)
    if os.path.isfile(p):
        return p
    flat = os.path.join(ROOT, os.path.basename(rel))
    if os.path.isfile(flat):
        return flat
    if rel.endswith("-REFERENCE.md"):
        name = os.path.basename(rel)
        for cand in (os.path.join(ROOT, "references", name), os.path.join(ROOT, name)):
            if os.path.isfile(cand):
                return cand
    return None


def chk_reference_layout():
    """REFERENCE 布局断言（v3.6.105 新增，**证伪式**）。

    ① 规范位置（按 REFERENCE_DIR）必须存在；② 「另一种布局」下必须**不存在**（防两处留副本）。
    证伪力自测：临时把 REFERENCE_DIR 翻成 "references" 而文件仍在根 → 本项必 FAIL。
    它存在的唯一理由：让"文件移动"这件事**可被外部核验**，而不是靠"我记得移过了"
    （元教训3：能靠声称通过的审计不是审计）。"""
    want = "技能根" if not REFERENCE_DIR else "references/ 子目录"
    other_dir = "references" if not REFERENCE_DIR else ""
    wrong, dup = [], []
    for n in REFERENCE_NAMES:
        if not os.path.isfile(os.path.join(ROOT, reference_rel(n))):
            wrong.append(n)
        alt = os.path.join(ROOT, other_dir, n) if other_dir else os.path.join(ROOT, n)
        if os.path.isfile(alt):
            dup.append(n)
    if wrong:
        add("FAIL", "REFERENCE 布局", "声明布局＝%s，但 %d 个不在该位置：%s（若刚做过目录重构，请核对 REFERENCE_DIR 与文件是否同步移动）"
            % (want, len(wrong), "、".join(wrong[:5]) + ("…" if len(wrong) > 5 else "")))
    elif dup:
        add("FAIL", "REFERENCE 布局", "两处重复（规范位置与另一布局并存，共 %d 个）：%s"
            % (len(dup), "、".join(dup[:5]) + ("…" if len(dup) > 5 else "")))
    else:
        add("PASS", "REFERENCE 布局", "%d 项均在声明位置（%s），无重复副本" % (len(REFERENCE_NAMES), want))


def chk_files():
    miss = [r for r in REQUIRED if not _resolve(r)]
    if not miss:
        add("PASS", "必需文件齐全", "%d 项（兼容标准/扁平布局）" % len(REQUIRED))
    else:
        add("FAIL", "必需文件缺失", "、".join(miss))
    miss_o = [r for r in OPTIONAL if not _resolve(r)]
    if miss_o:
        add("WARN", "可选文件缺失", "、".join(miss_o) + "（matrix_pan/bagua64 只影响交互诊断盘）")


def chk_compile():
    bad = []
    for dp, _, fs in os.walk(ROOT):
        if "__pycache__" in dp or "backup" in dp:
            continue
        for fn in fs:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(dp, fn)
            try:
                py_compile.compile(p, doraise=True,
                                   cfile=os.path.join(tempfile.gettempdir(), "_umchk.pyc"))
            except Exception as e:
                bad.append("%s: %s" % (os.path.relpath(p, ROOT), e))
    if bad:
        add("FAIL", "脚本编译", "；".join(bad))
    else:
        add("PASS", "脚本编译", "全部 .py 通过 py_compile")


def chk_stdlib():
    ext = set()
    for dp, _, fs in os.walk(ROOT):
        if "__pycache__" in dp or "backup" in dp:
            continue
        for fn in fs:
            if not fn.endswith(".py"):
                continue
            for line in open(os.path.join(dp, fn), encoding="utf-8", errors="replace"):
                m = re.match(r"\s*(?:import|from)\s+([A-Za-z_][\w]*)", line)
                if m:
                    mod = m.group(1)
                    if mod not in STDLIB and mod not in LOCAL_MODULES:
                        ext.add(mod)
    if ext:
        add("WARN", "第三方依赖", "检测到非 stdlib import：%s（需 pip install）" % "、".join(sorted(ext)))
    else:
        add("PASS", "纯 stdlib", "无需 pip install，任意 python 环境可直接运行")


def _in_package(path):
    """path 是否位于**本技能包内**（含 ROOT 本身）。"""
    try:
        p = os.path.abspath(path)
        r = os.path.abspath(ROOT)
        return p == r or p.startswith(r + os.sep)
    except Exception:
        return False


def _state_dir():
    """**状态落点**（v3.6.107 改造：把状态移出包外）。

    默认＝`<cwd>/memory`——符合「运行期记忆层落 working dir」的分层设计（见 memory-subsystem-REFERENCE §0）。
    **但绝不在技能包内落任何状态**：若 cwd 位于包内（典型＝在技能根手动跑自检，或某 harness 以包根为 cwd），
    改用**包外**的用户级目录 `<home>/.unified-matrix`。

    为什么必须包外（实证 v3.6.106）：包内的 `memory/.selfcheck.json` 会被五方同步**当普通文件分发出去**，
    于是 ① 用户的首次自检被**上一台机器的缓存**命中而跳过（用陌生人的检查结果冒充他的）；
    ② 违反本包「运行期状态永不进五方副本」纪律。同步侧已加排除兜底（EXCLUDE_BASENAMES），
    此处是从**源头**杜绝——不再在包内产生该文件。"""
    if _in_package(os.getcwd()):
        home = os.path.expanduser("~")
        base = home if (home and os.path.isdir(home)) else tempfile.gettempdir()
        return os.path.join(base, ".unified-matrix")
    return os.path.join(os.getcwd(), "memory")


def chk_writable():
    d = _state_dir()
    outside = _in_package(os.getcwd())
    label = "运行期状态目录可写" + ("（包外，cwd 在技能包内→状态不落包）" if outside else "")
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".selfcheck_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        add("PASS", label, d)
    except Exception as e:
        add("FAIL", label.replace("可写", "不可写"), "%s（%s）——记忆子系统/审计台账无法落盘" % (d, e))


def chk_utf8():
    try:
        enc = getattr(sys.stdout, "encoding", None)
        sys.stdout.write("")
        # 试写一个非 GBK 字符
        test = "✅"
        if enc and enc.lower().replace("-", "") in ("cp936", "gbk", "gb2312", "ascii"):
            add("WARN", "stdout 编码", "当前 %s；hook 已自带 reconfigure(utf-8)，直接 print 中文时留意" % enc)
        else:
            add("PASS", "stdout 编码", "当前 %s，可输出 UTF-8" % (enc or "?"))
    except Exception as e:
        add("WARN", "stdout 编码", "探测异常：%s" % e)


def chk_hooks():
    cands = [
        ("WorkBuddy/CodeBuddy", os.path.join(os.path.expanduser("~"), ".workbuddy", "settings.json")),
        ("Claude Code", os.path.join(os.path.expanduser("~"), ".claude", "settings.json")),
        ("Codex CLI", os.path.join(os.path.expanduser("~"), ".codex", "config.json")),
        ("Cursor", os.path.join(os.path.expanduser("~"), ".cursor", "settings.json")),
    ]
    norm = HERE.replace("\\", "/")
    wired = []
    for name, p in cands:
        if not os.path.isfile(p):
            continue
        try:
            txt = open(p, encoding="utf-8").read().replace("\\", "/")
            if norm in txt:
                wired.append(name)
        except Exception:
            pass
    if wired:
        add("PASS", "hook 接线", "已接线：%s（T2 生效）" % "、".join(wired))
    else:
        add("WARN", "hook 接线", "未检测到本技能 hook（T2 未启用，可选）——核心能力不受影响；"
                                 "如需自动门禁，跑 verifier/setup_hooks.py 看配方")


def chk_version():
    v = "未知"
    try:
        head = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read(4000)
        # v3.6.127 修（终审 B⑥）：v3.6.97 起版本的**单一真源**是 frontmatter 的 `version:`，
        # 而旧版仍从 `description:` 里抠版本号——只因 description 恰好以版本号开头才**凑巧正确**，
        # 一旦 description 改格式就**静默取不到版本**（典型静默失效）。现改读 `version:`，保留 description 兜底。
        m = (re.search(r"(?m)^version:\s*v(\d+(?:\.\d+)+)", head)
             or re.search(r"description:\s*v(\d+(?:\.\d+)+)", head))
        if m:
            v = "v" + m.group(1)
    except Exception:
        pass
    add("PASS", "包内版本 %s" % v, "更新检查：python verifier/check_update.py（基于发布产物身份）")


def _state_path():
    """状态文件路径（v3.6.107 起经 `_state_dir()` 解析）。

    - cwd **在技能包内** → 恒用**包外**目录（`<home>/.unified-matrix`，按需创建）——绝不在包内落状态；
    - cwd 在包外（正常使用场景）→ 沿用旧语义：**仅当 `<cwd>/memory` 已存在才写**（不擅自替用户建目录）。
    """
    d = _state_dir()
    if _in_package(os.getcwd()):
        return os.path.join(d, ".selfcheck.json")
    # v3.6.128 修（终审 B③）：旧版此处 `if os.path.isdir(d) else None` —— `<cwd>/memory` 不存在时返回 None
    # ⇒ 状态恒不可读/不可写 ⇒ **每次 UserPromptSubmit 都跑全量自检**（与 docstring「一次安装只自检一次」不符），
    # 且无任何提示（静默失效）。现回落到技能自有状态目录 `<home>/.unified-matrix`（v3.6.107 约定，按需创建）。
    if os.path.isdir(d):
        return os.path.join(d, ".selfcheck.json")
    fallback = os.path.join(os.path.expanduser("~"), ".unified-matrix")
    try:
        os.makedirs(fallback, exist_ok=True)
        return os.path.join(fallback, ".selfcheck.json")
    except Exception:
        return None


def _state_read():
    p = _state_path()
    if not p or not os.path.isfile(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def _state_write(rec):
    p = _state_path()
    if not p:
        return
    try:
        cur = _state_read()
        cur.update(rec)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cur, f, ensure_ascii=False)
    except Exception:
        pass


def _fingerprint():
    """安装指纹 = 根目录 + Python 版本 + 必需文件在否。同一安装结果不变，据此实现「一次安装只自检一次」。"""
    import hashlib
    h = hashlib.md5()
    h.update((ROOT + "|" + "%d.%d.%d" % sys.version_info[:3] + "|").encode("utf-8", "replace"))
    for rel in REQUIRED:
        h.update((rel + ":" + ("1" if _resolve(rel) else "0") + "|").encode("utf-8", "replace"))
    return h.hexdigest()


# ---- stale-claims 自检（v3.6.118 新增）-----------------------------------------
# 动机（第四轮审计实证）：37 处问题里 **28 处是同一根因——"改了实现没回头改说法"**。
# v3.6.112–115 把功能升上去了，但 SKILL/docstring 里的旧口径没跟着改，散落各处、只能靠某轮
# 审计碰运气才被发现。本检查把"已作废的口径"列成**黑名单**，每次自检扫一遍——**改实现时自动提醒回头改说法**。
#
# 分级（防误报伤及正常引述）：
#   - **发布给用户的文档**（SKILL.md / README.md / references/*.md）命中 → **FAIL**（用户读到即被误导）；
#   - **代码注释 / docstring**（verifier/*.py、memory_*.py）命中 → **WARN**（注释常需引述历史，不宜硬拦）；
#   - **历史语境豁免**：行内含「旧版/曾经/原先/此前/历史/已作废/原状/复盘/教训…」→ 视为"在讲历史"，不计。
STALE_CLAIMS = [
    ("恒返回 NEED_EXTERNAL", "项 3/4/5/6/7/17 已改**双层核验**（结构层可 PASS/FAIL），不再是恒 NEED_EXTERNAL"),
    ("恒 NEED_EXTERNAL", "同上：6 项已可判结构层 PASS/FAIL"),
    ("降为 WARN", "项 10 按需已在 v3.6.113 **升回 FAIL**，不再是 WARN"),
    ("零约束力", "6 项已有结构层约束力，不再是零约束力"),
    ("六十四重卦", "v3.6.116 起统一作「64 重卦」"),
    ("四个 🔴 必写节", "v3.6.113 起口径为 **6 个**（4 常驻 + 2 条件性）"),
    ("四个必写节", "同上：6 个（4 常驻 + 2 条件性）"),
    ("所有闸门分为两级", "v3.6.116 起改述为「两表只覆盖 17 道，G0/G18–G24 分级另在矩阵」"),
    ("清单门禁**自身**跑不起来也阻断", "v3.6.99 起清单门禁自身异常已改 **fail-open + 告警**"),
    ("门禁自身跑不起来", "同错：门禁自身异常（verifier 未载入/输出不可解析）是 **fail-open + 告警**，不是阻断——v3.6.77 曾定为 fail-closed，v3.6.99 已回退"),
    ("也升为 fail-closed 阻断", "同错：v3.6.99 起「自身异常」不阻断，只有「真孤儿」才阻断"),
    ("唯一 fail-closed 例外", "同错：清单门禁自身异常是 fail-open，不是 fail-closed"),
    ("元跃迁", "v3.6.130 起「元跃迁（M）」为**已废弃概念**——不进入/删除即可，**严禁做任何说明**；机制层改述为「协议换代」（落点＝**D-I 退守式／C-I 断裂式**两条路径，**不是单格 C-I**）"),
    # ★ 2026-10-02 新增：书稿正名回溯批（作者裁定 + 书稿卷零第十一章为准）
    ("识别悖论", "书稿正名＝**识别（Recognize）**（REDU 第一步；旧版 SKILL 自造词，书稿 0 次）"),
    ("评估承受力", "书稿正名＝**评估（Evaluate）**（REDU 第二步；旧版自造词，书稿 0 次）"),
    ("切断旧逻辑", "书稿正名＝**切断（Disconnect）**（REDU 第三步；旧版自造词，书稿 0 次）"),
    ("升级/降级", "书稿正名＝**替换（Upgrade）**（REDU 第四步＝**标的非动作**；旧版自造词，书稿 0 次）"),
    ("Reflect 反思", "ODDIER 第六步正名＝**Recurse 递归**（书稿卷零第十一章；**不是 Reflect**）"),
    ("L1-R", "**已废弃代号**（它粘住两套编号）——属 ODDIER 第六步者写 **`Recurse（递归）`**；属 REDU 者写 **`REDU（锐渡协议）`**"),
    ("meta-leap", "v3.6.130 起模块改名为 `protocol-shift`；★ **2026-10-03 批 9·E1 起该模块已并入 `protocol-core` 步骤 3B**（`protocol-shift-REFERENCE.md` 已不存在，不应再作为独立模块引用）"),
    ("自指性锐渡", "v3.6.146 起**本体系不再有这个说法**——锐渡按**意图**只分两支：**保护性／催化性**；「执行者＝外部主体，还是母系统对它的子系统」只是**相对位置**（没有绝对的外部），**不是一种类型**，**不另起名**。不进入/删除即可，**严禁做任何说明**"),
    ("到了极限不等于判了死刑", "2026-10-01 作者裁定：**这句是错的（典型的元跃迁残留）**。错在**把 M 的对象从「系统」挪到「旧结构」**，会让读者读成「旧结构有救」。正解：**旧结构触及哥德尔极限必死**；□(G → ◇M) 说的是「**好结果必然存在**」，对象是**系统**，不是旧结构。不进入/删除即可，**严禁做任何说明**"),
    ("必可不然", "正本**无此词**（自造）。本体系只有两个：**必可然** □(G → ◇M) ／ **必不可然** □(S → ¬◇O)。不进入/删除即可，**严禁做任何说明**"),
    ("成功的可能性就必然存在", "**非书稿原文**（伪引文）。书稿逐字为「**在触及自身极限的地方，向上突破的可能必然存在**」。★ 用「成功」指称 M 是旧「元跃迁」语义的残留——M 是**价值判断**（实现／反实现），**不是**事实结局。不进入/删除即可，**严禁做任何说明**"),
]
_HIST_MARKS = ("旧版", "曾经", "原先", "此前", "历史", "已作废", "原状", "复盘", "教训",
               "自相矛盾", "改为", "已改", "不再", "起降为", "v3.6.", "对比", "曾写", "原写")


def chk_stale_claims():
    """扫「已作废口径」残留（治第四轮审计的最大根因：改了实现没回头改说法）。"""
    targets = [("SKILL.md", "FAIL"), ("README.md", "FAIL")]
    refs_dir = os.path.join(ROOT, "references")
    if os.path.isdir(refs_dir):
        for fn in sorted(os.listdir(refs_dir)):
            if fn.endswith(".md"):
                targets.append(("references/" + fn, "FAIL"))
    # v3.6.126 修（终审 B②）：旧扫描面**不含 scripts/ 与 verifier/*.json** ⇒ 那两处的作废口径
    # 一直逃检（实测 scripts/bagua64.py 有「64 重卦」、matrix_pan.py 有 5 处、
    # harness_hook_contract.json 有「四 🔴 必写节」——正是本检查声称要根治的那一类）。
    for rel in ("verifier/audit_verifier.py", "verifier/run_as_hook.py", "verifier/setup_hooks.py",
                "verifier/memory_hook.py", "verifier/probe_hook.py", "verifier/check_update.py",
                "verifier/harness_hook_contract.json", "verifier/skill_meta.json",
                "scripts/matrix_pan.py", "scripts/bagua64.py",
                "memory_validate.py", "memory_stage.py", "memory_maintain.py"):
        targets.append((rel, "WARN"))
    doc_hits, code_hits = [], []
    for rel, lvl in targets:
        p = os.path.join(ROOT, rel.replace("/", os.sep))
        if not os.path.exists(p):
            continue
        for i, ln in enumerate(open(p, encoding="utf-8", errors="replace").read().split("\n"), 1):
            if any(h in ln for h in _HIST_MARKS):
                continue
            for pat, why in STALE_CLAIMS:
                if pat in ln:
                    (doc_hits if lvl == "FAIL" else code_hits).append("%s:%d → %s" % (rel, i, why))
                    break
    if not doc_hits and not code_hits:
        add("PASS", "stale-claims 口径残留", "未检出发作废口径")
        return
    if doc_hits:
        add("FAIL", "stale-claims 残留（用户文档，须回头改说法）",
            "；".join(doc_hits[:40]) + ("" if len(doc_hits) <= 40 else "　…等 %d 处" % len(doc_hits)))
    if code_hits:
        add("WARN", "stale-claims 残留（代码注释，建议顺手改）",
            "；".join(code_hits[:40]) + ("" if len(code_hits) <= 40 else "　…等 %d 处" % len(code_hits)))


def chk_memory_same_criteria():
    """三个记忆脚本的 type 白名单**须同判据**（v3.6.128 新增，治终审 B⑧）。

    背景：`memory_validate.py` / `verifier/memory_hook.py` / `memory_stage.py` 各存一份
    `VALID_TYPES`，注释自称"同判据"，实为**独立副本**（存在漂移风险：改一处忘两处，
    且后果是**校验口径不一致**——一处放行、一处拒绝，最难查的那种不一致）。

    **为何不抽公共模块**：三脚本需**各自独立可运行**（`memory_hook` 作为 Stop hook 直接被执行、
    `memory_stage` 供 agent 单跑），抽公共会引入跨文件依赖，得不偿失。
    → 故**用检查代替重构**：逐文件抽出 `VALID_TYPES` 字面量比对，不一致即 FAIL。
    """
    pat = re.compile(r"VALID_TYPES\s*=\s*(\{[^}]*\})")
    seen = {}
    for rel in ("memory_validate.py", "verifier/memory_hook.py", "memory_stage.py"):
        p = os.path.join(ROOT, rel.replace("/", os.sep))
        if not os.path.exists(p):
            continue
        m = pat.search(open(p, encoding="utf-8", errors="replace").read())
        if not m:
            add("WARN", "记忆校验同判据", "%s 未找到 VALID_TYPES 字面量（跳过比对）" % rel)
            return
        seen[rel] = re.sub(r"\s+", "", m.group(1))
    if len(seen) < 3:
        add("WARN", "记忆校验同判据", "只找到 %d 份 VALID_TYPES（应为 3）" % len(seen))
        return
    if len(set(seen.values())) > 1:
        add("FAIL", "记忆校验同判据",
            "三份 VALID_TYPES **不一致**（改一处忘两处）：" + "；".join("%s=%s" % kv for kv in sorted(seen.items())))
    else:
        add("PASS", "记忆校验同判据", "三脚本 VALID_TYPES 一致（%d 份 · %s）"
            % (len(seen), list(seen.values())[0]))


# ---- default-on 上收自检（2026-10-04 批 20 新增 · 判据批 19 立）------------------------
# 判据：**凡 default-on 篇，SKILL 正文里必须至少有一处它的运行判据。**
# 理由：default-on ＝ **每轮必读**（边际成本已付）⇒ 若 SKILL 正文零对应，**"读它"没有任何
#   行为后果** ⇒ 退化为纯上下文负担（★ 与「落点栏」同源之病）。
# 实测背景：批 19 之前 `foresight-projection` 是唯一反例（197 行、8 次出现全是"指路"）
#   ⇒ 已上收为「运行纪律 · 二十一」；本检查把该判据**固化**，防以后新增 default-on 篇时重犯。
def _default_on_stems():
    """default-on 词干清单 —— **与 `audit_verifier._DEFAULT_ON` 同源**（单一真源）。"""
    try:
        import audit_verifier as _av
        return [r[:-len("-REFERENCE")] for r in _av._DEFAULT_ON]
    except Exception:
        # 兜底：audit_verifier 不可用时的内置副本（与批 19 的 10 篇一致）
        return ["cognitive-thinking", "system-mechanisms", "protocol-core", "civilization-crisis",
                "cosmo-ontology", "meta-sociology", "vt-gaming", "dialectical-realization",
                "foresight-projection", "civilization-path"]


def chk_default_on_uplift():
    """凡 default-on 篇，SKILL 正文里须至少有一处「自 `<stem>` 上收」式的运行判据。"""
    sk = os.path.join(ROOT, "SKILL.md")
    if not os.path.isfile(sk):
        add("WARN", "default-on 上收", "SKILL.md 不存在，跳过")
        return
    try:
        txt = open(sk, encoding="utf-8", errors="replace").read()
    except Exception as e:
        add("WARN", "default-on 上收", "读 SKILL.md 失败：%s" % e)
        return
    stems = _default_on_stems()
    miss = [s for s in stems
            if not re.search(r"自 `%s`[^）]{0,24}上收" % re.escape(s), txt)]
    if miss:
        add("FAIL", "default-on 上收",
            "以下 default-on 篇在 SKILL 正文里**找不到运行判据**（「自 `<stem>` 上收」式）："
            + "、".join(miss)
            + "——★ 它们每轮必读、却在 SKILL 里零对应 ⇒ **读它没有行为后果**。"
              "补法：把该篇的**运行判据**上收为「运行纪律」新块（★ 参见批 19 的前瞻推演）")
    else:
        add("PASS", "default-on 上收", "%d/%d 篇均有运行判据" % (len(stems), len(stems)))


def chk_summary_line_refs():
    """速读摘要块的「关键节」行号须真的指向那一节（2026-10-05 新增第 14 项，**证伪式**）。

    背景：每篇 reference 顶部有「📌 速读摘要」，其中「关键节」给的是 `行号＋节名`。
    ★ **行号会漂移**——在它前面插入内容后，指过去的行就错了（首次运行即抓出
    20 篇中 2 篇共 6 个行号失准，准确率 93%）。
    ★ **这恰是该机制自身的副作用**：它承诺"足以判断要不要深读"，行号错了就会读错地方。
    与「守 L167」同病（行号锚点随文件重写失效），但**可机械检查**。

    判据：对每篇的每个 `行号 节名` 配对，回读该行，断言其含该节名前6 字。
    ★ 容差：`（…）` 括注会截断节名，故只比前 6 字。
    """
    refdir = os.path.join(ROOT, "references")
    if not os.path.isdir(refdir):
        add("WARN", "速读摘要行号", "references/ 不存在，跳过")
        return
    names = [f for f in sorted(os.listdir(refdir)) if f.endswith("-REFERENCE.md")]
    seg_re = re.compile(r"★\s*\*\*关键节\*\*：(.+)")
    pair_re = re.compile(r"(?<!\d)(\d{1,5})\s+([^／/｜|]+?)(?=\s*[／/｜|]|$)")
    checked = drift = noblock = 0
    bad = []
    for name in names:
        path = os.path.join(refdir, name)
        try:
            lines = open(path, encoding="utf-8", errors="replace").read().split("\n")
        except Exception as e:
            noblock += 1
            bad.append("%s：读取失败（%s）" % (name, e))
            continue
        m = seg_re.search("\n".join(lines[:30]))
        if not m:
            noblock += 1
            bad.append("%s：首 30 行无「关键节」行（摘要块缺失或被移位）" % name)
            continue
        for num, nm in pair_re.findall(m.group(1)):
            num = int(num)
            nm = nm.strip().strip("·*")
            if not nm:
                continue
            checked += 1
            if not (2 <= num <= len(lines)):
                drift += 1
                bad.append("%s L%d「%s」：行号越界（全篇 %d 行）" % (name, num, nm[:14], len(lines)))
                continue
            key = nm[:6]
            if key and key not in lines[num - 1]:
                drift += 1
                bad.append("%s L%d「%s」→ 该行实为「%s」"
                           % (name, num, nm[:14], lines[num - 1].strip()[:28]))
    if drift or noblock:
        add("FAIL", "速读摘要行号",
            "%d 个行号失准／%d 篇读不到摘要块（已核 %d 个）——★ 摘要块承诺『读它≠读全文但足以判断"
            "要不要深读』，行号错会让读者读错地方。修法：按右列实际行号改回；或在插入内容后重校本行。"
            % (drift, noblock, checked)
            + ("\n    · " + "\n    · ".join(bad[:8])
               + ("\n    · …共 %d 条" % len(bad) if len(bad) > 8 else "")))
    else:
        add("PASS", "速读摘要行号", "%d 篇／%d 个行号全部对得上" % (len(names), checked))


def run_checks():
    del results[:]
    chk_python(); chk_files(); chk_reference_layout(); chk_compile(); chk_stdlib()
    chk_writable(); chk_utf8(); chk_hooks(); chk_version(); chk_stale_claims()
    chk_memory_same_criteria(); chk_policy_sections(); chk_default_on_uplift()
    chk_summary_line_refs()
    nf = sum(1 for r in results if r[0] == "FAIL")
    nw = sum(1 for r in results if r[0] == "WARN")
    return nf, nw


def _problems():
    return ["%s（%s）" % (n, d) for lvl, n, d in results if lvl == "FAIL"]


def _report():
    print("=" * 64)
    print("unified-matrix 安装自检  @ %s" % ROOT)
    print("=" * 64)
    icon = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}
    for lvl, name, detail in results:
        print("%s %-22s %s" % (icon.get(lvl, "? "), name, detail))
    n_fail = sum(1 for r in results if r[0] == "FAIL")
    n_warn = sum(1 for r in results if r[0] == "WARN")
    print("-" * 64)
    if n_fail:
        print("结论：%d 项 FAIL、%d 项 WARN —— 核心能力（T0 prompt）通常仍可用，"
              "但上述 FAIL 会让外部验证/记忆层不可用。" % (n_fail, n_warn))
    elif n_warn:
        print("结论：全部通过，%d 项可选/提示（多为 T2 hook 未接线，属正常）。" % n_warn)
    else:
        print("结论：全部通过 ✅")


def main():
    ap = argparse.ArgumentParser(description="unified-matrix 安装自检")
    ap.add_argument("--hook", action="store_true",
                    help="自动触发入口（挂 UserPromptSubmit）：健康则永不再跑，有问题才输出 systemMessage")
    ap.add_argument("--quiet", action="store_true", help="只在有 FAIL 时输出")
    ap.add_argument("--json", action="store_true", help="机器可读")
    ap.add_argument("--cache-hours", type=float, default=24.0,
                    help="自动模式下同一问题最多每 N 小时提醒一次（默认 24）")
    args = ap.parse_args()

    if any(os.environ.get(k, "").strip().lower() in ("1", "true", "yes", "on")
           for k in ("UM_NO_SELFCHECK", "UM_NO_AUTOCHECK")):
        if args.hook:
            print(json.dumps({"continue": True}))
        elif not args.quiet:
            print("· 安装自检已由环境变量关闭（UM_NO_SELFCHECK / UM_NO_AUTOCHECK）。")
        return 0

    fp = _fingerprint()
    st = _state_read()

    if args.hook:
        # ① 同一安装 + 上次健康 → 永不再跑（一次安装只自检一次，零持续开销）
        if st.get("fingerprint") == fp and int(st.get("n_fail", 1)) == 0:
            print(json.dumps({"continue": True}))
            return 0
        # ② 上次有问题 → 最多每 cache-hours 提醒一次，不每轮打扰
        if int(st.get("n_fail", 0)) > 0:
            try:
                age = (datetime.datetime.now()
                       - datetime.datetime.fromisoformat(st["checked_at"])).total_seconds()
                if age < args.cache_hours * 3600:
                    print(json.dumps({"continue": True}))
                    return 0
            except Exception:
                pass
        nf, nw = run_checks()
        _state_write({"fingerprint": fp, "checked_at": datetime.datetime.now().isoformat(),
                      "n_fail": nf, "n_warn": nw, "problems": _problems()[:5]})
        if nf:
            msg = ("unified-matrix 安装自检发现问题（%d 项 FAIL）：%s —— 运行 `python verifier/selfcheck.py` 看详情；"
                   "核心能力（纯文本协议）通常仍可用，受影响的是外部验证 / 记忆层。" % (nf, "；".join(_problems()[:3])))
            print(json.dumps({"continue": True, "systemMessage": msg}, ensure_ascii=False))
        else:
            print(json.dumps({"continue": True}))
        return 0

    nf, nw = run_checks()
    if args.json:
        print(json.dumps({"root": ROOT, "n_fail": nf, "n_warn": nw,
                          "results": [{"level": l, "name": n, "detail": d} for l, n, d in results]},
                         ensure_ascii=False))
    elif args.quiet:
        if nf:
            print("unified-matrix 自检：%d 项 FAIL —— %s" % (nf, "；".join(_problems())))
    else:
        _report()
    _state_write({"fingerprint": fp, "checked_at": datetime.datetime.now().isoformat(),
                  "n_fail": nf, "n_warn": nw})
    return 1 if nf else 0


if __name__ == "__main__":
    sys.exit(main())
