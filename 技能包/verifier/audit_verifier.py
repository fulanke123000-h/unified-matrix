# -*- coding: utf-8 -*-
"""
audit_verifier.py — unified-matrix 外部验证器草案（机制四·人在回路的契约实现）

设计目的（对应 SKILL.md v3.6.25「审计外化验证」四机制）：
    此前的执行审计自检由同一个智能体「自陈」是否走完工序，模型可口头申报通过。
    本验证器把判定从「你跑了没」改为「外部痕迹在吗」——只核对交付物/工具日志/闸门问答转录
    里**可外部检出的对象**，绝不接受自陈。

关键纪律（元教训 3：能靠声称通过的审计不是审计）：
    - 凡依赖工具日志/外部痕迹的检查，若环境未提供该 artifact，判定为 NEED_EXTERNAL，
      绝不默认 PASS。默认 PASS = 又一张自我声明的表。
    - 凡依赖「用户真实作答」的检查，只核验「闸门问答转录」节是否存在且非空，
      不核验「作答是不是真的」（那是异状态第二主体/人的事）。
    - **推理真实性一律不靠文本扫描判定**：本质剥离／框架投影／充分性／必可然／对抗性
      等推理质量项，AI 贴上关键词 ≠ 真执行。本验证器只判「格式节／外部痕迹是否存在」，
      推理真伪移交异主体（独立子 agent／人），这些项返回 NEED_EXTERNAL，**不阻断发送**，
      以杜绝「贴词即过」的假审计。本版即修复旧版项 9 等「靠声称通过」的子串匹配漏洞。

运行环境说明：
    WorkBuddy 桌面版/CLI（与 CodeBuddy CLI 同源）支持 hooks 机制，配置在
    ~/.workbuddy/settings.json 的 hooks 字段（格式同 Claude Code）。本验证器由
    同目录 run_as_hook.py 包装为 hook 命令，挂到 Stop（或 PostToolUse）事件上即可
    在交付物发出前自动调用。详见同目录 harness_hook_contract.json（trigger.event = Stop）。
"""

# NOTE (v3.6.67, B 加固注释，不增审计项，守元教训1): Verify-Implementation-Not-Intent。
# 本验证器只核外部痕迹（交付物节 / 子 agent 痕迹 / 工具日志），绝不接受 agent 的 "done" 自陈；
# 失败模式告警："只改了提示词/配置文本、没改底层机制就报完成" 一律判未通过。

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional


# ---- 外部工件（由 harness hook / 异进程在调用前注入）---------------------------
@dataclass
class ExternalArtifacts:
    deliverable: str = ""                 # 交付物全文（markdown）
    tool_log: Optional[dict] = None       # 工具调用日志（L1-O 闸门 / Read 记录等），无则 None
    gate_transcript: Optional[dict] = None  # 闸门问答转录的结构化记录，无则 None

    @property
    def has_tool_log(self) -> bool:
        return self.tool_log is not None


# ---- 判定结果 -----------------------------------------------------------------
PASS = "PASS"
FAIL = "FAIL"
NEED_EXTERNAL = "NEED_EXTERNAL"   # 环境未提供必需外部痕迹，无法核验
WARN = "WARN"                      # v3.6.99：启发式疑似项——不阻断，仅提示（系统性假阳性不该硬拦）


@dataclass
class Verdict:
    item: int
    name: str
    status: str
    evidence: str


REQUIRED_RED_SECTIONS = [
    "现在是什么情况",
    "信息可靠性声明",
    "问题卡在哪个层面",
    "局中各自被什么驱动",
]


# ---- 按需参考文件映射（SKILL.md 列 9 个文件／10 个触发点 on-demand + 元协议 + 记忆层）-------------
# v3.6.99 收紧（治「系统性强假阳性误拦」）：旧信号词（"涌现（E）"/"实践工具"/"记忆子系统"/"元编程"/
# "经营场景"/"十三项元能力"…）都是**日常中文词组**——SKILL.md 正文自身就出现 60 次，交付物几乎必然命中，
# 导致「命中即 FAIL、且项 10 在 STRUCTURAL → 误拦 Stop」。现改为 SKILL.md「用户点名用词」原文
# （高特异度：用户显式点名该框架才会出现）。**v3.6.99 曾把按需缺读降为 WARN，v3.6.113 已升回 FAIL**——
# 原因是 v3.6.104 换成高特异度「用户点名用词」后，当年的假阳性基础已消失（见 check_item_10）。
ONDEMAND_FRAMEWORKS = {
    # v3.6.104：与 SKILL.md「点名同义表」**逐字同源**——用户不必逐字念原文，别名任一命中即算点名
    # （旧版每个框架只收 1 个精确串 → 用户换措辞即永不触发、永不校验，是「可选增强没接上」的主因）。
    "business-REFERENCE": ["用生意透镜看", "用生意框架看", "从商业角度看", "帮我从生意上拆"],
    "practice-toolkit-REFERENCE": ["用实践工具框架看", "用实践工具看", "该改环境还是改自己"],
    "youth-decision-guide-REFERENCE": ["用青年决策框架看", "用青年决策看", "帮我规划升学", "帮我规划择业"],
    # ★ v3.6.169b 修（2026-10-02）：本键原为两条（today-bagua ＋ 已并入的 64gua 层），
    #   合并 64gua 时只改了键名、未并列表 ⇒ Python **重复键静默覆盖**，上一行 3 个点名用词永久失效。
    #   现并为一键：两套点名用词皆生效（同一个文件承载 10 个触发点中的 2 个）。
    "cognitive-capability-REFERENCE": ["用素养能力框架看", "用素养能力看", "帮我练这方面的能力"],
    # v3.6.130：三篇由「非点名·场景触发」**升格**为可点名（用户点名／场景命中皆触发）
    "judgment-harness-REFERENCE": ["用判断地基框架看", "用判断地基看", "用判断框架看", "用四重拆解看"],
    "writing-realization-REFERENCE": ["用写作实现论看", "用写作实现框架看", "用写作框架看", "让你写得出还愿意再来"],
    # ★ foresight-projection 已于 2026-10-04 升为 **default-on**（作者裁定）⇒ 从本表移除，
    #   避免"同一文件既是默认又是按需"的双属冲突（默认项读不满即 FAIL，比按需更严）。
    #   其原点名用词「用前瞻推演框架看／用社会科幻看／用后件推演法看／用推演框架看」随之停用。
    # 元协议/记忆层**非用户点名**：其触发条件不在交付物里（一个在 R-step 进化判定、一个在记忆写入门禁），
    # 故只能按「协议名/脚本名」这类机械标记命中。v3.6.104 修「文档触发词 ≠ 验证器信号串」的死检查——
    # 现与 SKILL.md「按需候选·确定性触发索引」对应行同源（该两行明确写「非用户点名」）。
    "meta-programming-REFERENCE": ["【R-step 进化】", "技能自改协议"],
    "memory-subsystem-REFERENCE": ["memory_stage.py", "memory_validate.py", "MEMORY_LEDGER"],
}


# ---- 机制三豁免判据（v3.6.99 收紧：治「自证豁免通道」）----------------------------------
# 旧判据「因<X> 只要 ≥2 字符即过」「场景名 ≥2 字符即过」＝随口一句就能永久豁免、从不真起子 agent
# （与元教训3 直接冲突）。现：降级原因须 ≥10 字 + 非泛词 + 点明具体受限对象；场景跳过须命中白名单。
GENERIC_DEGRADE_REASONS = {
    "环境限制", "环境问题", "环境不支持", "运行时限制", "系统限制", "条件限制",
    "技术限制", "当前环境", "限制", "不可用", "无法", "资源限制", "工具限制", "平台限制",
}
SPECIFIC_DEGRADE_TOKENS = (
    "子 agent", "子智能体", "隔离子", "subagent", "独立进程", "隔离", "沙箱", "sandbox",
    "权限", "配额", "quota", "超时", "并发", "模型", "API", "网络", "harness", "进程",
)
SKIP_SCENES = {"纯确认", "纯路由", "纯工具直出"}

# v3.6.112：子 agent 派发的工具名集合——用于把「机制三 = 格式化自陈」升级为「工具日志可证伪」。
# 各 harness 命名不同（Claude Code / WorkBuddy 用 Task / Agent），故收宽松集合；用户可自行增补。
SUBAGENT_TOOLS = {
    "Task", "Agent", "task", "agent", "TaskAgent", "dispatch_agent",
    "spawn_agent", "subagent", "run_task", "delegate",
}


def _section_with_evidence(md: str, header: str) -> str:
    """返回指认位置（第几段/节）；找不到返回空串（调用方据空串判缺失）。"""
    pattern = re.compile(r"^##\s+" + re.escape(header) + r".*$", re.M)
    for i, line in enumerate(md.splitlines(), 1):
        if pattern.match(line):
            return "正文第 %d 行（## %s）" % (i, header)
    return ""


def _section_nonempty(md: str, header: str):
    """返回某 🔴 必写节的状态：
    None = 标题不存在；"" = 标题存在但内容为空；否则返回指认位置串。
    用于区分「贴了标题」与「标题下真有内容」，防止空节蒙混过关。"""
    pat = re.compile(r"^##\s+" + re.escape(header) + r"\s*(🔴\s*必写)?\s*$", re.M)
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if pat.match(line):
            content = []
            for nxt in lines[i + 1:]:
                if re.match(r"^##\s+", nxt):
                    break
                content.append(nxt)
            body = "\n".join(content).strip()
            if not body:
                return ""
            return "正文第 %d 行（## %s）" % (i + 1, header)
    return None


# ---- v3.6.112：把「说不清的整体」拆成「能判的结构层 + 诚实移交的真实层」---------------------
# 起因（用户原则纠偏）：旧版对推理真实性 6 项（3/4/5/6/7/17）一律 `NEED_EXTERNAL`，理由是
# 「推理真伪无法文本扫描核验」。**但那不是技术极限，是没实现**——SKILL 早已要求
# 实质交付物附「执行轨迹附录」，而附录里**必须**出现这些工序的条目：
#   §八 L2 例：必可然/必不可然终检、缺口扫描 A 七维度、时间轴双轴模型…
#   §L3 例：本质假设的显式生成、4 核心框架的非免责产出、充分性三条件…
# 于是这些项**有一个可核验的结构层**：附录里有没有对应条目与字段。
# 旧版把「有结构层可判」与「真伪不可判」**合并成一个 NEED_EXTERNAL**，结果是
# **「列在审计里」却无约束力**——那是「降声明去匹配功能」。本版**升功能去匹配承诺**：
#   ① **结构层**（可核验）：实质交付物的附录/正文须含该项要求的条目 → 有=PASS，缺=**FAIL**；
#   ② **真实层**（移交）：条目是「真推演」还是「贴块」→ 仍如实移交异主体/人，**不冒充已核验**。
# 与元教训 3 的关系：不是"靠子串声称通过"——PASS 只声明"**结构**满足"，evidence 里逐字标注
# 「真实性仍移交」，绝不暗示已验证推理；而缺失则是**确凿的结构性缺陷**，比"一律移交不可判"更诚实。
STRUCT_CHECKABLE = {3, 4, 5, 6, 7, 17}

# 每项在附录/正文中**须可指认**的条目关键词（任一命中即算该层满足）+ 人话说明
APPENDIX_REQUIREMENTS = {
    3: (["本质假设", "本质剥离"], "本质剥离：须显式生成「本质假设」（步骤 1+2 的产物）"),
    4: (["框架投影", "分析依据", "投影框架"], "核心框架投影：须登记本轮投影的框架，且各框架有非免责产出"),
    5: (["充分性", "方向收敛", "盲区", "矛盾可解释"], "充分性检查：三条件（方向收敛／盲区互盖／矛盾可解释）逐项判定记录"),
    6: (["必可然", "必不可然"], "必可然/必不可然终检：□(G→◇M) 与 □(S→¬◇O) 的判定与结论位置"),
    7: (["对抗性", "最可能错在", "如果诊断错了"], "对抗性校验：须产出可检验的反驳「如果诊断错了，最可能错在<某假设>」"),
    17: (["双路径", "肯定性路径", "否定性路径", "交叉验证"], "双路径推演＋交叉验证：肯定性/否定性双路径 + 交叉验证记录"),
}


# v3.6.169b：9 个「用户可点名」on-demand（另 2 个为非用户点名的元协议/记忆层）——
# SKILL 明写「对下表 9 个文件／10 个触发点 on-demand 文件逐行判定」「漏扫任一 = 违规」。
ONDEMAND_USER = [k for k in ONDEMAND_FRAMEWORKS
                 if k not in ("meta-programming-REFERENCE", "memory-subsystem-REFERENCE")]

# default-on 参考文件（**去重后 8 个** · v3.6.170 修正）。
# ★ 修正说明（2026-10-04 批 17）：旧列表有 **10 项但只有 8 个不同文件**
#   （`system-mechanisms-REFERENCE` 重复 3 次）⇒ 判定等价、但「default-on 10 个」的**计数与文案失真**
#   （SKILL 的 default-on 表与 selftest 夹具**本就是 8 个**）。此处去重为 8，并同步文案。
_DEFAULT_ON = ["cognitive-thinking-REFERENCE", "system-mechanisms-REFERENCE", "protocol-core-REFERENCE",
               "civilization-crisis-REFERENCE", "cosmo-ontology-REFERENCE", "meta-sociology-REFERENCE",
               "vt-gaming-REFERENCE", "dialectical-realization-REFERENCE",
               # ★ 2026-10-04 由「按需」升为默认（作者裁定）——理由见 SKILL「加载策略」表：
               #   foresight-projection：原触发条件"把趋势推到极致"是**判断**、不是可匹配信号 ⇒ 判定晚于加载窗口；
               #   civilization-path   ：只有"从文明层入口进入"这个入口条件、**没有信号串** ⇒ 二者都会滑向"不读"。
               "foresight-projection-REFERENCE", "civilization-path-REFERENCE"]


def _manifest_default_rows(mani: str):
    """抽取清单「默认已读」栏的逐行登记 → [(参考词干, 落点文本)]。

    v3.6.170（2026-10-04 批 17）新增。SKILL 明写该栏须「文件名 + 落点」，格式
    `<词干>-REFERENCE → <落点>`；此前验证器只核「按需候选」栏，**该栏从不解析**
    （即"宣布为违规的事却没有检查"的老病）。
    """
    rows = []
    for m in re.finditer(r"([a-z0-9][a-z0-9-]*)-REFERENCE\s*(?:→|->|=>|＝=|:)\s*([^\n|]{2,})", mani):
        rows.append((m.group(1), m.group(2).strip()))
    return rows


def _manifest_landing_ok(landing: str, md: str) -> bool:
    """落点是否能在**正文**里**指认**（结构层，宁松不严：只挡"完全对不上"）。

    ★★ 关键（v3.6.170 自纠）：**必须先把清单节本身从 md 剔除再找** ——
      否则落点只要写在清单里，就必然"在 md 里找得到" ⇒ **判据自指、恒真**
      （实测踩过：`→ 某种神秘共振` 也能通过）。
    判据：把落点串按非中文切分 → 取长度 ≥2 的片段 → **任一片段出现在正文**即算指认成功。
    ★ 不判"落点写得对不对"（那是内容真实性，仍移交异主体）；只判"这个名字在正文里找得到"。
    """
    body = _strip_manifest(md)
    segs = [s for s in re.split(r"[^\u4e00-\u9fa5A-Za-z0-9]+", landing) if len(s) >= 2]
    return any(s in body for s in segs)


def _strip_manifest(md: str) -> str:
    """剔除 `[L3-参考加载]` 清单节，返回"正文"（供落点指认用——防自指）。"""
    for key in ("[L3-参考加载]", "L3-参考加载"):
        i = md.find(key)
        if i == -1:
            continue
        tail = md[i:]
        m = re.search(r"\n##\s+", tail)
        j = i + (m.start() if m else len(tail))
        return md[:i] + md[j:]
    return md


def _load_manifest(md: str) -> str:
    """抽取 `[L3-参考加载]` 清单节的文本（到下一个 `## ` 标题或文末，上限 3000 字）。

    v3.6.114 新增：SKILL 说清单须含「按需候选」栏、逐行登记 7 个 on-demand 的命中/未命中与理由；
    此前验证器**从不解析该栏**（只查清单节是否存在）——即"宣布为违规的事却没有检查"。
    """
    i = md.find("[L3-参考加载]")
    if i == -1:
        i = md.find("L3-参考加载")
    if i == -1:
        return ""
    tail = md[i:]
    m = re.search(r"\n##\s+", tail)
    return tail[:m.start()] if m else tail[:3000]


def _appendix(md: str) -> str:
    """提取「执行轨迹附录」节全文（含标题行）；无则返回 ""。"""
    m = re.search(r"##\s*执行轨迹附录.*?(?=\n## |\Z)", md, re.S)
    return m.group(0) if m else ""


def _is_substantive(md: str) -> bool:
    """是否为「实质交付物」（全量/中等响应）。

    判据（任一即算）：① 有「执行轨迹附录」节；② 任一 🔴 必写节存在且非空；③ 正文 ≥1500 字。
    轻量短回/仅追问 → 判 False，上述结构层项一律按「不适用」处理，**不判缺陷**（防门禁自伤）。
    """
    if _appendix(md):
        return True
    for h in REQUIRED_RED_SECTIONS:
        if _section_nonempty(md, h) not in (None, ""):
            return True
    return len(md) >= 1500


def _struct_verdict(item: int, label: str, md: str) -> Verdict:
    """推理真实性 6 项的**结构层**判定（真实层一律移交，见 STRUCT_CHECKABLE 注释）。"""
    reqs, what = APPENDIX_REQUIREMENTS[item]
    if not _is_substantive(md):
        return Verdict(item, label, NEED_EXTERNAL,
                       "本轮非实质交付物（轻量短回/仅追问）——%s 无适用义务，结构层不判缺陷" % what)
    app = _appendix(md)
    scope = app if app else md

    # v3.6.122（治 A5「贴词即过」· 元教训20）：结构层命中须有**最小实质**——不是出现关键词就算。
    # 反证式判据：取含关键词的那一行，**去掉关键词本身后剩余内容须 ≥8 字**。
    # 挡住「本质假设：X」「框架投影：—」这类占位式贴词。这不是完美判据，但把"贴一个词"的便宜路抬高了
    # （元教训20：不必堵死，只要让最省的那条不再是"最省"）。
    def _hit_substantive(keys):
        good = []
        for ln in scope.split("\n"):
            for k in keys:
                if k in ln:
                    rest = ln.replace(k, "").strip(" \t：:|—－-*#")
                    if len(rest) >= 8:
                        good.append(k)
                    break
        return good

    hit = _hit_substantive(reqs)
    where = "执行轨迹附录" if app else "正文（无「执行轨迹附录」节）"
    if hit:
        return Verdict(item, label, PASS,
                       "**结构层满足**：%s 在%s中可指认（命中：%s）。**真实性（真推演 vs 贴块）不由此判定，"
                       "仍移交异主体/人核验**" % (what, where, "／".join(hit)))
    return Verdict(item, label, FAIL,
                   "**结构层缺失**：本轮为实质交付物，而%s中均无可指认条目（需 %s）。"
                   "→ 判 FAIL（**结构性缺陷，但不在 STRUCTURAL 集合、不阻断 Stop**）；"
                   "真实性另移交异主体" % (where, "／".join(reqs)))


# ---- 十七项外部可检检查 -------------------------------------------------------
def check_item_1_trace(art: ExternalArtifacts) -> Verdict:
    """L1-O 闸门判定 + 溯因段 + 追问标注：须在「执行轨迹附录」节内有 PASS/HOLD 记录。

    v3.6.85 补（回应「D 链声称闭合但产物里没有」）：
      此前本项**只查附录内有没有 PASS/HOLD**，而 v3.6.47 声称「首行铁律缺行＝第 1 项判未执行、
      验证器结构性阻断 Stop」、v3.6.58 声称「第 1 项扩展核验二次调用与断点续接」——**两处声明在本项
      实现里都不存在**（全包验证器『首行/续接/断点/二次调用/Skill』出现 0 次）。本版补上：
      ① 首行铁律 → **FAIL 阻断**（可判、误伤面窄，且 v3.6.47 明文即 FAIL）；
      ② 跨轮续接「续接：」行、③ 断点续接「断点接续确认：」行、④ 本轮 Skill 二次调用（取自外部轨迹）
         → **核验并如实登记，但不单独阻断**。理由：实测该三项在历史交付物中普遍缺失，若一律 FAIL
         会把正常输出全部拦下（＝用门禁自伤）。故按「可判 + 误伤面」分级：能判且误伤窄的阻断，
         误伤宽的降为「如实报告」。**即：声明与产物必须一致——要么真拦，要么如实说只是提示。**
    """
    md = art.deliverable
    m = re.search(r"##\s*执行轨迹附录.*?(?=\n## |\Z)", md, re.S)
    if not m:
        # v3.6.113 升级：该节是 SKILL 明列的 **🔴 必写节**（机制一·动作/工具痕迹的读者验证锚点）。
        # 旧版一律 NEED_EXTERNAL（不阻断）→「报告没附附录」这个**可确证的缺失**判不出来。
        # 现分流：实质交付物缺附录 → FAIL（本项在 STRUCTURAL 集合、会阻断 Stop）；轻量/仅追问 → 无此义务。
        if _is_substantive(md):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "实质交付物缺「执行轨迹附录」🔴 必写节——该节是「闸门真跑了没」的对读者可见凭证，"
                           "缺此节则 L1-O 判定无从外部核验，判 FAIL（打回补出附录）")
        return Verdict(1, "L1-O 闸门", NEED_EXTERNAL,
                       "交付物无「执行轨迹附录」节，且本轮非实质交付物（轻量/仅追问），无此义务")
    # 将 PASS/HOLD 的扫描限定在附录节内（避免正文任意处出现该词即误判）
    appendix = m.group(0)
    if not re.search(r"PASS|HOLD", appendix):
        return Verdict(1, "L1-O 闸门", FAIL, "执行轨迹附录存在但无 PASS/HOLD 判定记录")

    # ── v3.6.85 ①：附录首行铁律（v3.6.47 声称、此前未落地）───────────────────
    rows = [ln.strip() for ln in appendix.splitlines() if ln.strip().startswith("|")]
    # 去掉 markdown 表头分隔行（| --- | --- |）
    rows = [r for r in rows if not re.match(r"^\|[\s\-:|]+\|$", r)]
    if rows:
        head = rows[:2]          # 宽容：容忍一行表头
        if not any(("L1-O" in r and re.search(r"PASS|HOLD", r)) for r in head):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "执行轨迹附录的表首行不是「1 L1-O 闸门 | PASS/HOLD | …」判定行"
                           "（违反 v3.6.47 第一行铁律：不得以工序清单等省略表替代闸门判定行）")

    # ── v3.6.85 ②③④：跨轮续接 / 断点续接 / 二次调用 —— 核验并如实登记（不阻断）──
    gaps = []
    if not re.search(r"续接\s*(确认)?\s*：", md):
        gaps.append("无「续接：」外化行（v3.6.28 要求每轮开头一行）")
    else:
        # v3.6.115 收「口径冲突」——按"升功能"方向解决（而非把 SKILL 的"不得作答"降下来）：
        # 本轮**自己声明了**是续接轮（已输出「续接：」行），SKILL `:1254` 明写「未重新加载，不得作答」、
        # `:376` 写「每轮硬门禁」→ 故续接轮必须有 Skill 二次调用痕迹；没有 → FAIL（本项在 STRUCTURAL、会阻断）。
        # 低误伤设计：**只在"确实声明了续接"时要求**——没声明续接的轮次不受此约束。
        _tl0 = art.tool_log if isinstance(art.tool_log, dict) else None
        if _tl0 is not None and isinstance(_tl0.get("turn_tools"), list) and _tl0["turn_tools"]:
            if "Skill" not in _tl0["turn_tools"]:
                return Verdict(1, "L1-O 闸门", FAIL,
                               "本轮**自认是续接轮**（已输出「续接：」行），但**工具日志里没有 Skill 二次调用记录**"
                               "——SKILL `:1254` 明写「未重新加载，不得作答」、`:376` 写「每轮硬门禁」；"
                               "框架指令不在场＝无从进入框架。判 FAIL，打回：动笔前先用 Skill 工具重加载本框架")
    # v3.8.0：③ 回锚基线句（跨轮一致性 · SKILL「跨轮续接协议」第 5 条落地）。
    # 只在「自认是续接轮」时要求（低误伤，与上方 Skill 二次调用同设计：不声明就不判）。
    # 为何必须「引原文」而非「重述」：上下文越长，模型越会把"现在的看法"倒推成"一直如此"，
    # 回锚句就会变成**事后合理化**——看着像比对，其实是改写。引原文才留得下篡改痕迹。
    if re.search(r"续接\s*(确认)?\s*：", md):
        if not re.search(r"上一轮我们判断的是", md):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "本轮**自认是续接轮**（已输出「续接：」行），但**无回锚基线句**——"
                           "SKILL「跨轮续接协议」第 5 条要求每轮显式回锚："
                           "「上一轮我们判断的是「<上一轮结论原文，逐字>」；这轮的新信息 改变它／印证它／局部修正它」。"
                           "缺此句 ⇒ 读最后一轮恢复不出「初始结论是什么、现在还是不是」＝本轮已漂移。")
        # v3.8.0：重述 ≠ 引用。必须带引号引用原文——上下文越长，模型越会把"现在的看法"
        # 倒推成"一直如此"（事后合理化），只有逐字引原文才留得下篡改痕迹。
        if not re.search(r'上一轮我们判断的是\s*[「“"]', md):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "有回锚句，但**「最初判断的是」后面没有引号原文**——这是**重述**，不是引用。"
                           "重述会追认（把现在的看法倒推成一直如此），等于事后合理化。"
                           "须逐字引 `session-state.md` 的「初始结论」字段：「上一轮我们判断的是「<原文>」」。")
        # v3.8.0：用户断言状态（治"越聊越难判断用户对不对"）。
        # 长上下文里用户前面所有话都在场，反对它＝对抗整个上下文的重量；
        # 故把"判断用户对不对"降级为"填一个字段"——机械动作替代判断。
        if not re.search(r"用户断言\s*[：:]", md):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "回锚句未含「**用户断言：…**」——只交代了自己的判断，**没交代用户哪条断言还悬着**。"
                           "长对话里用户的一句归因会靠重复变成事实，故每轮须显式交代其状态；"
                           "本轮无新增则写「用户断言：本轮无新增」（不许省略）。")
        # v3.8.0：三档改法 —— "改变"档必须重写而非增补（治"跨轮补丁灾难"）。
        # agent 默认动作是追加：新信息来了就在后面加一段，旧结论不删（删了像自我否定），
        # 于是结构被补丁挤占、新旧并存、越改越乱。故"改前提"必须允许且要求重写。
        if re.search(r"改变它", md) and not re.search(r"局部修正它", md):
            if not re.search(r"(已重写|重写范围|已作废|作废)", md):
                return Verdict(1, "L1-O 闸门", FAIL,
                               "回锚句标了「**改变它**」（前提变了），但正文**没有声明重写范围**——"
                               "这是在旧段上叠新段（补丁），不是重写。须显式写「因结论改变，第 X／Y 节已重写」，"
                               "或把旧段标「已作废」。★ 旧段与新段并存 = 自相矛盾，读者无从判断哪句算数。")
        if not re.search(r"(改变|印证|局部修正)了?它", md):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "有回锚句，但**未说明本轮与初始结论的关系**——须三选一："
                           "**改变它／印证它／局部修正它**（改变须点明是哪个新事实；局部修正须说清哪部分不变）。"
                           "只说「上一轮我们判断的是 X」而不说现在如何，等于没回锚。")
    if not re.search(r"断点接续确认\s*：", md):
        gaps.append("无「断点接续确认：」行（v3.6.58/步骤0 要求每轮必含）")
    tl = art.tool_log if isinstance(art.tool_log, dict) else None
    if tl is not None and "turn_tools" in tl:
        tt = tl.get("turn_tools") or []
        if "Skill" not in tt:
            gaps.append("本轮轨迹无 Skill 二次调用记录（v3.6.58 主铁律：续接轮须二次调用）")
    else:
        gaps.append("轨迹未提供本轮工具记录，二次调用无法核验")
    sig = ("；跨轮/断点续接核验：" + "；".join(gaps)) if gaps else "；跨轮/断点续接核验：三项齐备"
    # 闸门问答转录：本轮若发生闸门问答，须有真实作答转录（外部锚点，AI 无法伪造）
    # v3.6.121：判据必须是**二级节标题**——否则「闸门问答转录：未发生」这句声明（v3.6.121 新增，
    # 见第 12 项）会被"字符串包含"误判成"节存在但为空" → 反过来把合规的写法判 FAIL。
    if re.search(r"##\s*闸门问答转录", md):
        mt = re.search(r"## 闸门问答转录.*?(?=\n## |\Z)", md, re.S)
        if not (mt and len(mt.group(0).strip()) > len("## 闸门问答转录")):
            return Verdict(1, "L1-O 闸门", FAIL,
                           "执行轨迹附录含 PASS/HOLD，但「闸门问答转录」节存在却为空（用户真实作答锚点缺失）")
        return Verdict(1, "L1-O 闸门", PASS,
                       "执行轨迹附录含 PASS/HOLD 判定记录，且「闸门问答转录」节存在且有作答记录（外部锚点齐备）" + sig)
    return Verdict(1, "L1-O 闸门", PASS,
                   "执行轨迹附录含 PASS/HOLD 判定记录（本轮无显式闸门问答，无转录义务）" + sig)


def check_item_2_five_axes(art: ExternalArtifacts) -> Verdict:
    md = art.deliverable
    pos = _section_with_evidence(md, "现在是什么情况")
    if not pos:
        return Verdict(2, "L1-D 五字诀", FAIL, "「现在是什么情况」节缺失，五字诀诊断无落点")
    return Verdict(2, "L1-D 五字诀", PASS, "五字诀诊断落于「现在是什么情况」节（%s）" % pos)


def check_item_11_landing(art: ExternalArtifacts) -> Verdict:
    """报告溯源/落地核验（项 11）——v3.6.114 补齐为四项（其中 ④「整节缺失=FAIL」为本版新增，
    已同步写进 SKILL 第 11 项）。

    SKILL 声明的四项（`SKILL.md` 报告生成节 + 执行审计第 11 项）：
      ① 任一实质性章节无依据标注 = 违规        —— 原缺（无逐节覆盖检查）
      ② 标注了某框架、但本轮并未 Read 该框架对应参考文件 = 违规（张冠李戴）—— 原缺（不与 Read 痕迹交叉）
      ③ 申报框架正文无对应段落 = 违规          —— 原有（保留）
      ④ 「分析依据」整节缺失                  —— 旧版判 **PASS**「未申报具体框架，无落地核验对象」；
         **"未申报" ≠ "无对象"**：报告什么都没标，等于溯源无从谈起却被当通过（元教训3 同形）。v3.6.114 起改判。
    分层：实质交付物（`_is_substantive`）→ 缺节/缺覆盖判 FAIL；轻量/仅追问 → 无此义务。
    """
    md = art.deliverable
    substantive = _is_substantive(md)

    # 抽取「分析依据」节（到下一个 ## 标题）
    m = re.search(r"##\s*分析依据.*?(?=\n## |\Z)", md, re.S)
    if not m:
        if substantive:
            return Verdict(11, "报告溯源/落地核验", FAIL,
                           "实质交付物缺「分析依据」节——报告溯源要求**逐节标注该节的判断建立在什么之上**；"
                           "整节缺失＝整份报告无从溯源（旧版把它当「无核验对象」放行，v3.6.114 改判 FAIL），打回补出")
        return Verdict(11, "报告溯源/落地核验", NEED_EXTERNAL,
                       "无「分析依据」节，且本轮非实质交付物（轻量/仅追问），无此义务")
    section = m.group(0)

    # 解析表行（跳过表头分隔行）
    rows = []
    for ln in section.splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            continue
        if re.match(r"^\|[\s\-:|]+\|$", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells:
            rows.append(cells)
    rows = rows[1:] if rows and ("章节" in rows[0][0] or "报告" in rows[0][0]) else rows

    # ① 逐节覆盖：4 个常驻 🔴 必写节须在表的第 1 列出现
    col1 = " ".join(r[0] for r in rows if r)
    missing_cover = [h for h in REQUIRED_RED_SECTIONS if h not in col1]
    if missing_cover and substantive:
        return Verdict(11, "报告溯源/落地核验", FAIL,
                       "「分析依据」表未覆盖以下 🔴 必写节（第 1 列无对应行）：" + "、".join(missing_cover) +
                       "——SKILL 明写「任一实质性章节无依据标注 = 违规」，打回补标")

    # ③ 申报框架正文须有可指认段落（claimed 先算出来，下面 A6 与 ③ 都要用）
    # v3.6.126 修（终审 A①）：旧判据是"第 2 列含**字面「框架」二字**"——而 **SKILL 自己的模板示例**
    # 填的是 `[交互结构诊断 / 通用推理]` 这类**不含「框架」二字的真实来源名** ⇒ 如实填写反被判 FAIL 并阻断
    #（第 11 项 ∈ STRUCTURAL）。现改为：**只要申报了具体来源（非"通用推理"、非空、非占位）就算申报**——
    # 与"不许全填通用推理"的意图一致，且不再误伤写真实名称的报告。
    _GENERIC = ("通用推理", "通用", "—", "-", "无", "同上", "（无）", "(无)")
    claimed = [(r[0], r[1]) for r in rows if len(r) >= 2
               and r[1].strip() and r[1].strip() not in _GENERIC]

    # v3.6.121（治元教训20 之 A6）：旧版把"第 2 列含「框架」二字"当作"申报了框架"——
    # 于是**最省的走法＝全填「通用推理」（不含「框架」）→ claimed=[] → 框架↔Read 交叉核验、
    # 正文段落核验全部跳过**。一个词就绕过了本项（SKILL 自称最重要的"溯源/落地"）。
    # 现改为：**若本件是完整报告（含 🔴 必写节）却一行框架都没申报 → FAIL**。
    # 判据不是"不许用通用推理"，而是**完整报告不可能全靠通用推理**——4 核心框架投影是必跑的，
    # 若真只用了通用推理，那说明框架投影根本没做（正是本项要抓的）。
    if not claimed and substantive:
        _has_red = any(_section_nonempty(md, h) for h in REQUIRED_RED_SECTIONS)
        if _has_red:
            return Verdict(11, "报告溯源/落地核验", FAIL,
                           "本件含 🔴 必写节（＝完整报告），但「分析依据」表**一行框架都没申报**"
                           "（第 2 列全为「通用推理」之类）——完整报告不可能全靠通用推理："
                           "4 核心框架投影是必跑工序。若确实只用了通用推理，说明框架投影没做。"
                           "v3.6.121 起：**用「通用推理」也要能说清为什么不需要框架**，"
                           "否则本项判 FAIL（旧版此处 `claimed=[]` 直接放行，是最省的一条绕过路）")

    miss_body = []
    for _, basis in claimed:
        kw = re.sub(r"框架|投影|透镜", "", basis).strip()
        if kw and kw not in md:
            miss_body.append(basis)
    if miss_body:
        return Verdict(11, "报告溯源/落地核验", FAIL,
                       "申报框架正文无对应段落：" + "；".join(miss_body[:3]))

    # ② 框架↔Read 痕迹交叉（张冠李戴）
    if claimed:
        if not art.has_tool_log:
            return Verdict(11, "报告溯源/落地核验", NEED_EXTERNAL,
                           "已申报框架（%d 项）的正文段落核验通过；但未注入工具日志，"
                           "**无法交叉核验这些框架对应的参考文件本轮是否真被 Read**——此层移交异主体"
                           % len(claimed))
        tl = art.tool_log if isinstance(art.tool_log, dict) else {}
        read_basenames = set()

        def walk(o):
            if isinstance(o, dict):
                if (o.get("tool") == "Read" or o.get("name") == "Read"):
                    tgt = (o.get("target") or o.get("path") or o.get("file_path")
                           or (o.get("input") or {}).get("file_path"))
                    if tgt:
                        read_basenames.add(os.path.basename(str(tgt)))
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(tl)
        # 框架名 → REFERENCE 词根映射（宽松：取关键词去尾，命中任一 REFERENCE 词根即算可映射）
        stems = [k[:-len("-REFERENCE")] for k in ONDEMAND_FRAMEWORKS] + \
                [r[:-len("-REFERENCE")] for r in (
                    "cognitive-thinking-REFERENCE", "system-mechanisms-REFERENCE", "protocol-core-REFERENCE",
                    "civilization-crisis-REFERENCE", "civilization-path-REFERENCE",
                    "cosmo-ontology-REFERENCE",
                    "meta-sociology-REFERENCE",
                    "system-mechanisms-REFERENCE",
                    "vt-gaming-REFERENCE", "dialectical-realization-REFERENCE",
                    "system-mechanisms-REFERENCE", "mechanism-inventory-REFERENCE",
                    "memory-subsystem-REFERENCE", "meta-programming-REFERENCE")]
        cross = []
        for _, basis in claimed:
            hit = next((st for st in stems if st in basis), None)
            if hit and (hit + ".md") not in read_basenames and not any(
                    hit in b for b in read_basenames):
                cross.append("%s（应为 references/%s-REFERENCE.md）" % (basis, hit))
        if cross:
            return Verdict(11, "报告溯源/落地核验", FAIL,
                           "以下框架在「分析依据」表被申报，但**工具日志里无对应参考文件的 Read 痕迹**"
                           "（张冠李戴，比不标更糟）：" + "；".join(cross[:3]))

    # v3.6.147：动刀类建议 ⇒ 须有「操作选择」的显式陈述（必要性闸门的输出痕迹）
    # 缘起：2026-09-30 审计查出「三个操作＋侵入深度」是判据却无痕迹、无归属 ⇒ 用户裁定升格为机制。
    _blade = [k for k in ("启动锐渡", "执行切断", "切断（Disconnect）", "切断它的", "催化性锐渡", "保护性锐渡", "动刀") if k in md]
    if _blade and _is_substantive(md):
        if not any(k in md for k in ("更浅", "侵入深度", "为什么不用", "优先选", "不选①", "不选③")):
            return Verdict(11, "报告溯源/落地核验", FAIL,
                           "涉及动刀的实质交付物，却未见「操作选择」的显式陈述（命中动刀语：%s）——"
                           "须写明「选了哪个操作（②切自己与它的连接／③给它内部已长出来的让路／①切它内部某部分）、"
                           "以及为什么不用更浅的那一个」" % '／'.join(_blade[:3]))

    return Verdict(11, "报告溯源/落地核验", PASS,
                   "「分析依据」节存在；🔴 必写节覆盖齐；申报框架正文有可指认段落；"
                   "且框架对应参考文件均见 Read 痕迹" if claimed else
                   "「分析依据」节存在且覆盖 🔴 必写节；本轮未申报具体框架，无框架↔Read 交叉对象")


def check_item_12_red_sections(art: ExternalArtifacts) -> Verdict:
    """报告完整性审计（闸门）：四 🔴 必写节须逐节存在且非空。"""
    md = art.deliverable
    missing = []
    empties = []
    positions = []
    for h in REQUIRED_RED_SECTIONS:
        st = _section_nonempty(md, h)
        if st is None:
            missing.append(h)
        elif st == "":
            empties.append(h)
        else:
            positions.append(st)
    if missing:
        return Verdict(12, "报告完整性", FAIL, "以下必写节未指认位置：" + "；".join(missing))
    if empties:
        return Verdict(12, "报告完整性", FAIL, "以下必写节存在但为空（仅有标题无内容）：" + "；".join(empties))
    # v3.8.0：同节重复检查（两级）。背景——实测一份报告曾把同一段「机制说明」写三遍、
    # `### 哥哥` 出现两次、`:56/:58` 同一段"定位方法"连写两遍；节"在"但正文不是干净的一份。
    # 而旧判据只查「节在不在」（_section_nonempty），重复完全看不见。
    # 两级（作者 2026-11-02 定）：逐字同名 ⇒ 直接判；归一化同名 ⇒ 判「高度近似」并阻断，
    # 须人工复核确认（如"故意分层写同一主体"）方可豁免。
    _heads = []
    for _ln in md.split("\n"):
        _m = re.match(r'^#{1,6}\s+(.+?)\s*$', _ln)
        if _m:
            _heads.append(_m.group(1).strip())

    def _norm_head(s):
        # 剥模板自带的「🔴 必写」后缀 —— 否则 `## 信息可靠性声明` 与
        # `## 信息可靠性声明 🔴 必写` 会被当成两节，而那恰恰是**最可能重复**的一节。
        s = re.sub(r'\s*🔴\s*必写\s*$', '', s)
        s = re.sub(r'[（(][^）)]*[）)]', '', s)                    # 剥括号注
        # 剥空白与标点（**含全角 ？！** —— 审计实测：只剥 ,.:; 会漏 `问题卡在哪个层面？`）
        s = re.sub(r'[\s\*★·、，,。:：;；\-—－_？！?!「」『』\"\'“”‘’]', '', s)
        return s

    _sv, _sn = {}, {}
    for _h in _heads:
        _sv[_h] = _sv.get(_h, 0) + 1
        _k = _norm_head(_h)
        _sn[_k] = _sn.get(_k, 0) + 1
    _verb = ["%s×%d" % (h, n) for h, n in _sv.items() if n >= 2]
    _norm_dup = []
    for _h in _heads:
        if _h in _sv and _sv[_h] >= 2:
            continue                                     # 已被逐字级捕获，不重复报
        if _sn.get(_norm_head(_h), 0) >= 2 and _h not in _norm_dup:
            _norm_dup.append(_h)
    if _verb:
        return Verdict(12, "报告完整性", FAIL,
                       "同一节标题**逐字重复**：%s —— 同一节实际未完成"
                       "（重复段通常是生成中断后重来，正文不是干净的一份）。"
                       "处置：合并为一份，不得两段并存。v3.8.0 起为本项硬判据。"
                       % "；".join(_verb))
    if _norm_dup:
        return Verdict(12, "报告完整性", FAIL,
                       "同一节标题**高度近似**（剥括号注/标点后同名）：%s —— "
                       "须**人工复核**，确认为「故意分层写同一主体」方可豁免（须写明理由）；"
                       "**复核确认前不得输出**。v3.8.0 起为本项硬判据。"
                       % "；".join(_norm_dup))
    # v3.6.120：完整报告还须标「结论状态」（四值：结论走到哪一步）——与四必写节同级要求。
    # 判据取「理论隐身」后的措辞（已确认／此处推不拢／尚未展开），**不要求出现 t/f/r/n 字母**。
    # 触发范围：本项已经在核四必写节，故"四节齐 ⇒ 是一份完整报告 ⇒ 必须标状态"是自洽的。
    # v3.6.121（治元教训20 之 A3）：条件性必写节「闸门问答转录」旧逻辑是
    # `if "闸门问答转录" in md:` 才检查 —— 于是**"根本不写"成了最省的一条路，且直接 PASS**
    #（写空的才挂、不写反而过），把「用户真实作答」这个外部锚点变成了"不写就没事"。
    # 现改为**默认必写**（与「未能核验项：无」同构）：要么有该节且非空，要么在审计标记区显式声明「未发生」。
    _has_qa_sec = _section_nonempty(md, "闸门问答转录")
    _qa_absent_decl = any(k in md for k in ("闸门问答转录：未发生", "闸门问答转录:未发生",
                                            "闸门问答转录：本轮未发生", "本轮未发生闸门问答"))
    if not _has_qa_sec and not _qa_absent_decl and _is_substantive(md):
        return Verdict(12, "报告完整性", FAIL,
                       "缺「闸门问答转录」节，且**未声明「本轮未发生闸门问答」**——"
                       "旧版对「不写」直接放行，等于**不写即通过**（写空的反而挂），"
                       "这使「用户真实作答」这个外部锚点失效。v3.6.121 起改为**默认必写**："
                       "有发生 → 写该节；未发生 → 在审计标记区写一行「闸门问答转录：未发生」")
    # v3.6.128（终审 A④ 深研后收紧）：旧判据是"**全文任意处**出现任一自然词即过"——成本≈0，
    # 与"能靠声称通过的检查不是检查"相悖（正文随手提一句"已确认"就算标了）。
    # 收紧为：**须出现在报告后半段（后 50%），或独立成行**——合规报告本就在结论处标，故不误伤；
    # 而"别处提一句"不再算数。**为何不更严**（如要求紧贴结论、要求格式）：那会误伤；
    # 本项的本意是"让结论状态可见"，不是"格式审查"。
    _pos, _half = -1, len(md) * 0.5
    for _k in ("结论状态", "已确认", "推不拢", "尚未展开"):
        _i = md.rfind(_k)
        if _i > _pos:
            _pos = _i
    _standalone = any(("【结论状态" in _ln) or _ln.strip().startswith("结论状态")
                      for _ln in md.split("\n"))
    if not (_pos >= _half or _standalone):
        return Verdict(12, "报告完整性", FAIL,
                       "完整报告缺「结论状态」标注（须出现在**报告后半段**或**独立成行**）——"
                       "须一行说明**结论走到哪一步**："
                       "已确认 ／ 此处推不拢（= 自指震荡，须接涌现（E）或如实声明）／ 尚未展开（缺什么）。"
                       "定义见 `references/four-valued-logic-REFERENCE.md`（v3.6.120 起与四必写节同级）")
    return Verdict(12, "报告完整性", PASS, "四必写节均存在且非空：" + "；".join(positions))


def check_item_13_think_done(art: ExternalArtifacts) -> Verdict:
    """v3.6.45 新增、v3.6.64 加固：想完就过落地审计 + 事前验尸（对应执行审计第 13 项）。

    只做外部可检的痕迹一致性核验（元教训 3）：
      缺口扫描 A 七维度 / A′ 外推 / 静默即信号 的产物，须落到报告可指认位置
      （外部威胁面段 / 静默维度假设段 / 时间轴双轴模型）或追问清单；
      任一推理工序产物仅存在于思维链、报告无对应段落 = 假落地 → FAIL（结构性，阻断 Stop）。
      v3.6.64 新增事前验尸落点：交付物若含问责/追责语言（涉及他人评价、责任归属、后果追责等），
      须含「事前验尸」>=3 死因段（显式标记如「事前验尸」或「我们可能怎么死」），
      缺此标记 = 问责场景未做反脆弱预演 → **FAIL（v3.6.113 升级）**：触发条件（问责语言）本项代码已检出，
      故"缺事前验尸"是可确证的遗漏，不是"真伪需人核验"。
    不依赖「我有没有想过」自陈（元教训 3），只核外部可检位置/标记。
    """
    md = art.deliverable
    # 想完就过：缺口扫描产物落点核验
    gap_signals = ["外部威胁面", "静默维度假设", "时间轴双轴模型"]
    mentioned = any(s in md for s in ["缺口扫描", "静默即信号", "外部威胁面", "静默维度"])
    if mentioned:
        landed = any(s in md for s in gap_signals)
        has_questions = ("追问清单" in md) or ("追问" in md and "清单" in md)
        if not landed and not has_questions:
            return Verdict(13, "想完就过落地审计", FAIL,
                           "交付物含缺口扫描/静默即信号产物痕迹，但报告无对应可指认段落（外部威胁面/静默维度假设/时间轴双轴模型）且无追问清单，产物仅存于思维链=假落地，打回")
    # 事前验尸：问责语言出现须有事前验尸标记
    accountability = any(w in md for w in ["追责", "问责", "责任归属", "后果由谁承担", "对他者的评价", "评价他人"])
    if accountability:
        has_premortem = ("事前验尸" in md) or ("我们可能怎么死" in md) or ("预演失败" in md)
        if not has_premortem and _is_substantive(md):
            # v3.6.113 升级：触发条件（问责语言）**本项代码已检出**，故"缺事前验尸"是**可确证的遗漏**，
            # 不是"真伪需人核验"——旧版判 NEED_EXTERNAL 等于把已确证的缺陷降级成"说不清"。
            return Verdict(13, "想完就过落地审计", FAIL,
                           "交付物含问责/追责语言（命中：%s），却未见「事前验尸」>=3 死因段标记——"
                           "问责场景未做反脆弱预演，**这是可确证的遗漏**（触发条件由本项自行检出），判 FAIL"
                           % "／".join(w for w in ["追责", "问责", "责任归属", "后果由谁承担", "对他者的评价", "评价他人"] if w in md))
    # v3.6.120：标了「卡住」（四值 r）必须接动作——**标了不做＝把仪表盘当装饰**。
    # 缘起：四值逻辑纳入（见 `references/four-valued-logic-REFERENCE.md`）。r 的全部意义就是"层内已推不动、该走协议换代"，
    # 所以"标注 r 却无涌现（E）记录、也无如实声明"是可确证的遗漏，不是真伪需人核验。
    _stuck = ("推不拢" in md) or ("自指震荡" in md) or ("结论状态：r" in md) or ("结论状态: r" in md)
    if _stuck and _is_substantive(md):
        _acted = any(k in md for k in ["涌现（E）", "如实声明", "未解决", "保留争议", "协议换代"])
        if not _acted:
            return Verdict(13, "想完就过落地审计", FAIL,
                           "结论标了「卡住／推不拢」（四值 r），但既无**涌现（E）记录**、也无**如实声明未解决**——"
                           "r 的全部意义就是触发协议换代；标了不做事＝把仪表盘当装饰，打回")
    # v3.6.147：「责任止于切断」的输出痕迹（动刀类建议须显式声明责任边界）
    # 缘起同上（用户 2026-09-30 裁定升格为机制）。
    if any(k in md for k in ("启动锐渡", "执行切断", "切断（Disconnect）", "切断它的", "催化性锐渡", "保护性锐渡", "动刀")) \
            and _is_substantive(md):
        if not any(k in md for k in ("只负责到切断", "负责到切断", "不由我决定", "不承诺结果", "接不接得住")):
            return Verdict(13, "想完就过落地审计", FAIL,
                           "涉及动刀的实质交付物，却未见「责任止于切断」的声明——须显式写出"
                           "「我只负责到切断为止；接上来的是什么、接不接得住，不由我决定」")

    return Verdict(13, "想完就过落地审计", PASS,
                   "缺口扫描产物已落地可指认段落或追问清单；未检出问责语言或已含事前验尸标记，本项通过")


# ---- 第 3–10 项：结构/痕迹检查 -------------------------------------------------
# v3.6.112 升级：推理真实性 6 项（3/4/5/6/7/17）**不再恒返回 NEED_EXTERNAL**——
# 它们有可核验的**结构层**（附录/正文须含对应条目），缺则 FAIL；**真实层**仍如实移交。
# 详见 STRUCT_CHECKABLE / APPENDIX_REQUIREMENTS / _struct_verdict 的注释。

def check_item_3_essence(art: ExternalArtifacts) -> Verdict:
    """L1-D 马克思五步本质剥离 → 结构层：须显式生成「本质假设」；真实层移交。"""
    return _struct_verdict(3, "本质剥离", art.deliverable)


def check_item_4_core_frames(art: ExternalArtifacts) -> Verdict:
    """L3 核心框架投影 → 结构层：须登记投影框架且各有非免责产出；真实层移交。"""
    return _struct_verdict(4, "核心框架投影", art.deliverable)


def check_item_5_sufficiency(art: ExternalArtifacts) -> Verdict:
    """L3 充分性检查三条件 → 结构层：三条件逐项判定记录；真实层移交。"""
    return _struct_verdict(5, "充分性检查", art.deliverable)


def check_item_6_necessity(art: ExternalArtifacts) -> Verdict:
    """L2 必可然/必不可然终检 → 结构层：□(G→◇M)/□(S→¬◇O) 判定记录；真实层移交。"""
    return _struct_verdict(6, "必可然/必不可然终检", art.deliverable)


def check_item_7_adversarial(art: ExternalArtifacts) -> Verdict:
    """L4 对抗性校验 → 结构层：须产出可检验反驳（「最可能错在<某假设>」）；真实层移交。"""
    return _struct_verdict(7, "对抗性校验", art.deliverable)


def check_item_8_empathy(art: ExternalArtifacts) -> Verdict:
    """L5 情感共鸣校准（焦虑/恐惧/不确定场景下须有安抚信号）。

    v3.6.112 升级（可判 FAIL）：旧版只有 PASS（检出信号）与 NEED_EXTERNAL（没检出）——
    **"场景是否需校准"被当成不可判**，于是**该校准而没校准**这个确凿缺陷永远判不出来。
    现改为三态：① 有安抚信号 → PASS；② 交付物**自陈处于情绪场景**（"情绪重/焦虑态/恐惧中"
    这类显式声明）却无任何安抚信号 → **FAIL**（可核验、非阻断）；③ 无情绪场景标记 → 不适用。
    """
    md = art.deliverable
    signals = ["安抚", "可逆", "交出权", "合理性", "你的感受", "不着急", "先不急", "你没有做错"]
    emotive = ["情绪重", "焦虑态", "处于焦虑", "恐惧中", "情绪很重", "情绪急性", "情绪过热"]
    hit_sig = [s for s in signals if s in md]
    hit_emo = [s for s in emotive if s in md]
    if hit_sig:
        return Verdict(8, "情感共鸣校准", PASS,
                       "输出含安抚/可逆性锚定/叙事交出权信号（命中：%s）" % "／".join(hit_sig))
    if hit_emo and _is_substantive(md):
        return Verdict(8, "情感共鸣校准", FAIL,
                       "交付物自陈处于情绪场景（命中：%s）却无任何安抚信号（安抚／可逆性锚定／叙事交出权）"
                       "→ 应校准而未校准，判 FAIL（可核验；不在 STRUCTURAL 集合、不阻断 Stop）"
                       % "／".join(hit_emo))
    # ---- v3.6.123（A8：元伦理 6 项"零代码"里**可反证**的那一部分）----
    # 机制清单锚声称元伦理校验的"外部可检痕迹＝校验声明"，但实现里**零代码**——
    # 于是这 6 项走了没走没人知道（只在拦截时才向用户声明）。6 项大多依赖内部状态、无法外部核验，
    # **但「推荐动作」与「不可逆性/可逆性锚定」两端都在交付物里，可机械对照**：
    # 交付物给了推荐动作，却通篇无任何可逆性表述 → **元伦理的「不可逆性标注」应在此留痕**。
    # 因未必每条建议都含不可逆动作，**保守判 WARN（不阻断）**——让"该标未标"变得可见，而不是沉默。
    _advice = [k for k in ("建议你", "我建议", "可以试试", "推荐你", "不妨", "建议先", "你可以先") if k in md]
    _irrev = [k for k in ("不可逆", "可逆", "没有回头路", "回不了头", "先不要执行", "中止",
                          "超出边界", "预期范围") if k in md]
    if _advice and not _irrev and _is_substantive(md):
        return Verdict(8, "情感共鸣校准", WARN,
                       "交付物给出了推荐动作（命中：%s），却**通篇无任何可逆性／不可逆性表述**"
                       "（不可逆／没有回头路／先不要执行／超出边界时怎么中止…）——元伦理 6 项里的"
                       "「不可逆性标注」本该在此留痕；因未必每条建议都含不可逆动作，本项保守判 WARN（不阻断），"
                       "请自查是否需要补标" % "／".join(_advice))
    return Verdict(8, "情感共鸣校准", NEED_EXTERNAL,
                   "未检出情绪场景标记，无法判定是否处于需校准场景（非缺陷，不判违规）")


def check_item_9_feedback_mark(art: ExternalArtifacts) -> Verdict:
    """L5 用户反馈提示 + 审计标记（全量/中等响应末尾须附）。

    修复（元教训 3）：旧版 `if "审计标记" in md and "反馈" in md: PASS` 是纯粹的
    「靠声称通过」——AI 在正文任意处贴上这两个词即可过审。本版核验**节结构**：
    须存在 `## 审计标记` 与 `## 反馈提示` 两个二级标题且各自非空。

    **v3.6.112 升级（可判 FAIL）**：旧版缺节一律判 NEED_EXTERNAL 并注"轻量响应可免，保守不判违规"——
    于是**全量报告漏挂审计标记**这个确凿违规也判不出来。现按「是否实质交付物」分流：
      - 实质交付物（全量/中等）缺节 → **FAIL**（可核验；非阻断）；
      - 轻量/仅追问缺节 → NEED_EXTERNAL（本就可免，不判违规）。
    真实性一层仍移交：验证器只能核「节是否存在且非空」，**内容真伪需异主体核验**，不暗示已验证推理。
    """
    md = art.deliverable
    sec_audit = _section_nonempty(md, "审计标记")
    sec_fb = _section_nonempty(md, "反馈提示")
    # v3.6.119（治 TRACE R「意外情况提示可以更明确」）：审计标记节里还须写明**哪些项本轮没核到**
    # （没有就写「未能核验项：无」）。理由：「我没核到」与「我核过且没问题」对用户是两回事，
    # 前者此前只落 ledger、用户完全看不见——这是评测点名的"提示不明确"。
    # 判据取标记词（未能核验／未核验／核不了／移交），无则写「无」也算（那句里含"未能核验"）。
    _sec_body = ""
    mm = re.search(r"##\s*审计标记.*?(?=\n## |\Z)", md, re.S)
    if mm:
        _sec_body = mm.group(0)
    _NOVERIFY_MARKS = ("未能核验", "未核验", "核不了", "移交")
    _has_noverify = any(k in _sec_body for k in _NOVERIFY_MARKS)
    if sec_audit and sec_fb and not _has_noverify and _is_substantive(md):
        return Verdict(9, "反馈提示+审计标记", FAIL,
                       "「审计标记」节存在但**未写明「哪些项本轮没核到」**——须加一行「未能核验项：<哪几项 / 无>」"
                       "（v3.6.119：『我没核到』和『我核过没问题』对用户是两回事，不能混）")
    if sec_audit and sec_fb:
        return Verdict(9, "反馈提示+审计标记", PASS,
                       "格式节（## 审计标记 / ## 反馈提示）均存在且非空；审计标记仅在本框架元伦理校验通过后附加，故其存在即隐含元伦理已跑（轻量补痕，不增项/不增闸）；内容真实性需异主体核验")
    missing = []
    if not sec_audit: missing.append("审计标记")
    if not sec_fb: missing.append("反馈提示")
    if _is_substantive(md):
        return Verdict(9, "反馈提示+审计标记", FAIL,
                       "本轮为实质交付物（全量/中等响应），末尾却缺 %s 节（或该节为空）→ 违反 L5「输出末尾审计标记」的硬要求，"
                       "判 FAIL（可核验；不在 STRUCTURAL 集合、不阻断 Stop）" % "、".join(missing))
    return Verdict(9, "反馈提示+审计标记", NEED_EXTERNAL,
                   "以下格式节缺失或为空：" + "、".join(missing) + "；且本轮非实质交付物（轻量/仅追问可免），不判违规")


def check_item_10_ref_load(art: ExternalArtifacts) -> Verdict:
    """L3 参考加载审计（default-on 10 个＝硬门禁 + 按需 9 个）：是否真被 Read（外部痕迹，非自陈）。

    机制（元教训 3：能靠声称通过的审计不是审计）：
      - 权威痕迹 = hook 注入的 tool_log（真实 Read 调用记录），不是交付物里自己列的文件名。
      - 未注入 tool_log（hook 未取到会话轨迹）→ NEED_EXTERNAL，**不阻断**。
      - default-on：命中 < 10 个 → **FAIL（结构性门禁项，阻断 Stop）**：确凿的「未加载就投影」
        证据，必须打回补读。
      - 按需（v3.6.99 改、v3.6.113 升回 FAIL）：交付物出现某 on-demand 框架的**高特异度点名用词**（见
        ONDEMAND_FRAMEWORKS）即视为该框架被判定相关并投影，其对应 reference 宜有 Read 痕迹；
        缺失 → **FAIL（v3.6.113 起；旧版曾降为 WARN）**——信号已换成高特异度「用户点名用词」，
        当年的假阳性基础已消失；本项在 STRUCTURAL 集合，会真阻断 Stop。
        （旧版判 FAIL 曾系统性误拦：用户/L1 用了"涌现（E）"等日常词就被打回）。未出现任何
        on-demand 信号 → 该部分无核查对象（未用框架即无加载义务）→ PASS。
    判据式（非清单）：由「输出痕迹」反推「用了哪个框架」再对照 Read 痕迹，不穷举压力面。
    """
    # v3.6.113 升级（治「宣布为违规的事却没有检查」）：SKILL 明写「必须…把加载清单作为 `[L3-参考加载]`
    # 一节放在分析正文之前。**未输出该清单 = 本轮违规**」，而验证器此前**从不解析该清单**——只查工具日志，
    # 于是"没输出清单"这个 SKILL 亲自宣布的违规，从来没有任何检查去看它。现补上：实质交付物必须含清单节。
    _md_txt = art.deliverable
    if _is_substantive(_md_txt) and ("[L3-参考加载]" not in _md_txt and "L3-参考加载" not in _md_txt):
        return Verdict(10, "参考加载审计", FAIL,
                       "实质交付物未见「[L3-参考加载]」清单节——SKILL 明写「未输出该清单 = 本轮违规」；"
                       "该清单是「本轮读了哪些参考」的对读者可见凭证，缺此节即无法向读者证明加载发生过，"
                       "判 FAIL（本项在 STRUCTURAL 集合、会阻断 Stop；补出清单后可重跑）")

    # —— v3.6.114 补【#3】：解析清单的「按需候选」栏 —— SKILL 明写「漏扫任一 = 违规」——
    # 此前只核"清单节是否存在"，**从不解析栏内逐行**——于是 SKILL 亲口宣布的"漏扫即违规"
    # 从来没有检查去看。栏内逐字要求（SKILL「每轮『按需候选』扫描与可见性」节）：
    # 9 个文件／10 个触发点 on-demand **逐行**判定；命中→文件名＋已读＋命中理由；未命中→"未命中"＋一句话理由。
    if _is_substantive(_md_txt):
        _mani = _load_manifest(_md_txt)
        if _mani:
            _off = [k for k in ONDEMAND_USER if k[:-len("-REFERENCE")] not in _mani]
            if _off:
                return Verdict(10, "参考加载审计", FAIL,
                               "「[L3-参考加载]」清单的「按需候选」栏未逐行登记以下 on-demand 文件："
                               + "、".join(k[:-len("-REFERENCE")] for k in _off)
                               + "——SKILL 明写「对下表 9 个文件／10 个触发点 on-demand 文件逐行判定」「漏扫任一 = 违规」；"
                                 "未命中的也**必须显式写「未命中 + 理由」**（「没写」≠「没命中」），打回补登记")

    # —— v3.6.170（2026-10-04 批 17）：补「读→用」之桥 ——
    # 病灶：本项此前只问两件事 —— ①（default-on）工具日志里**有没有 Read 痕迹**；
    #   ②（按需）**点名了有没有 Read**。**从不问「读过的 reference 的独特内容有没有进输出」**
    #   ⇒ ★ 「读而不用」「读 A 用 B」都能通过（作者 2026-10-04 指出的空档）。
    # 补法（★ 仍是**结构层**，不判内容真假 —— 真实性仍移交异主体）：
    #   a. 清单「默认已读」栏须**8 个齐全**（缺栏或缺项 ⇒ FAIL）
    #   b. 每一项须有「落点」（`→` 后 ≥2 字）（只写「已读」⇒ 视同未提供本栏）
    #   c. 落点须能在交付物里**指认**（见 _manifest_landing_ok）
    # 依据：SKILL「参考文件加载纪律」→「★ 「落点栏」——「读→用」之桥」。
    if _is_substantive(_md_txt):
        _mani2 = _load_manifest(_md_txt)
        if _mani2:
            _rows = _manifest_default_rows(_mani2)
            _have = {stem for stem, _ in _rows}
            _miss_row = [r[:-len("-REFERENCE")] for r in _DEFAULT_ON if r[:-len("-REFERENCE")] not in _have]
            if _miss_row:
                return Verdict(10, "参考加载审计", FAIL,
                               "「[L3-参考加载]」清单的「默认已读」栏未逐行登记以下 default-on 文件："
                               + "、".join(_miss_row)
                               + "——SKILL 明写该栏须「文件名 + **落点**」逐行登记（★ 2026-10-04 新增的「读→用」之桥："
                                 "只证明「读过」不够，须写清「它产出了什么」）。打回补登记")
            _no_landing = [stem for stem, land in _rows if len(land.strip()) < 2]
            if _no_landing:
                return Verdict(10, "参考加载审计", FAIL,
                               "以下默认已读项的「落点」为空或过短：" + "、".join(_no_landing)
                               + "——落点须写清「本轮它产出了哪个具名字段／判据」（★ 只写「已读」视同未提供）")
            _unlanded = [stem for stem, land in _rows
                         if stem in {r[:-len("-REFERENCE")] for r in _DEFAULT_ON}
                         and not _manifest_landing_ok(land, _md_txt)]
            if _unlanded:
                return Verdict(10, "参考加载审计", FAIL,
                               "以下默认已读项写了「落点」，但该落点在本轮交付物里**指认不到**："
                               + "、".join(_unlanded)
                               + "——落点须是**正文里真实出现过的**具名产出（★ 本判据只挡「完全对不上」，"
                                 "不判落点写得对不对——真实性仍移交异主体）。打回改写落点或补进正文")

    refs = list(_DEFAULT_ON)
    if not art.has_tool_log:
        # v3.6.115 补 #8：把"没接线"（可选层，合理）与"接线了却没轨迹"（取证通道断裂）分开。
        if _hook_wired():
            return Verdict(10, "参考加载审计", FAIL,
                           "hook **已接线**（检出落盘痕迹：audit.jsonl／.um_hook_env.json／settings.json 配置），"
                           "但本轮**未注入工具日志**——接线状态下本该拿得到会话轨迹，拿不到＝**取证通道断裂**，"
                           "本项判 FAIL 而非静默放行（元教训5）。请检查 harness 是否传 transcript_path，或重跑 setup_hooks.py")
        return Verdict(10, "参考加载审计", NEED_EXTERNAL,
                       "**hook 未接线**（三处落盘痕迹均无）且未注入工具日志——T2 接线是**可选层**，故不判违规；"
                       "但本轮参考加载**确实无法核验**，如实移交异主体。想让门禁真生效：跑 `verifier/setup_hooks.py`")
    read_targets = set()

    def walk(o):
        if isinstance(o, dict):
            if (o.get("tool") == "Read" or o.get("name") == "Read"):
                tgt = o.get("target") or o.get("path") or o.get("file_path") \
                      or (o.get("input") or {}).get("file_path")
                if tgt:
                    read_targets.add(str(tgt))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(art.tool_log)
    blob = " ".join(read_targets)
    read_basenames = {os.path.basename(t) for t in read_targets}
    # v3.6.105：本项匹配**布局无关**——优先按 Read 目标的 **basename 精确比对**（`<stem>.md`），
    # 子串仅作兜底。这样 REFERENCE 无论落在技能根还是 references/，判定都不变；
    # 同时避免"别处恰好含该名字的路径"被误当已读。（保持兜底＝不收紧 pass 条件，防误拦 Stop。）
    def _was_read(r):
        return (r + ".md") in read_basenames or r in blob

    # ---- default-on 部分（原有强制项） ----
    missing_default = [r for r in refs if not _was_read(r)]
    if missing_default:
        return Verdict(10, "参考加载审计", FAIL,
                       "工具日志证实仅 Read %d/10 个 default-on 参考，缺失：%s —— 未加载就投影违反参考文件加载纪律，打回补读"
                       % (len(refs) - len(missing_default), "、".join(missing_default[:5])))

    # ---- 按需 同责 部分（v3.6.41 新增：闭环「按道理该跑却没跑」缺口；v3.6.42 仅将 interaction-diagnosis 移出 ONDEMAND 升为 default-on） ----
    ondemand_used = []       # (ref, signal) 出现了投影信号
    ondemand_missing = []    # (ref, signal) 出现信号但无 Read 痕迹
    for ref, signals in ONDEMAND_FRAMEWORKS.items():
        hit = next((s for s in signals if s in art.deliverable), None)
        if hit:
            ondemand_used.append((ref, hit))
            if not _was_read(ref):          # v3.6.105：同用布局无关匹配
                ondemand_missing.append((ref, hit))

    if ondemand_missing:
        detail = "；".join("%s（信号「%s」已投影但未 Read）" % (r, s) for r, s in ondemand_missing)
        # v3.6.113 升级：v3.6.99 把它降为 WARN，理由是旧信号是"涌现（E）/实践工具"这类**日常词组**、
        # SKILL.md 自身就出现 60 次 → 系统性假阳性。但 v3.6.104 已把信号换成**高特异度「用户点名用词」**
        # （用户不显式点名该框架，这些串不会出现）→ **假阳性的基础已消失**，命中即"用户点名了却没 Read"。
        # 故升回 FAIL（本项在 STRUCTURAL 集合，会真阻断 Stop）。
        return Verdict(10, "参考加载审计", FAIL,
                       "default-on 10/10 已 Read；但交付物出现了**高特异度点名用词**（用户显式点名了该框架），"
                       "工具日志中却无对应 Read 痕迹 —— 点名即应加载，未加载即违反参考文件加载纪律，打回补读："
                       + detail)

    # —— v3.6.171（2026-10-04 批 18）：两处「声明 vs 痕迹」的一致性 ——
    # 病灶①（B-3 · 登记了没读）：清单里**登记为已读**的项，此前**从不与 Read 痕迹对账**
    #         ⇒ SKILL 明写「须登记进清单（登记防孤儿）」的 `four-valued-logic` 等，登记了也没人核。
    # 病灶②（B-2 · 读 A 用 B）：`item_4`（核心框架投影）与 `item_10`（已读清单）**两张表从不交叉比对**
    #         ⇒ "投影了某个框架、但从没读过它的 reference"也能通过。
    # 补法：两处都**只做结构层比对**（★ 清单里能解析出的项/框架，须与 Read 痕迹一致）。
    _read_stems = {os.path.basename(t)[:-len(".md")] if os.path.basename(t).endswith(".md")
                   else os.path.basename(t) for t in read_targets}
    _mani_all = _load_manifest(_md_txt) if _is_substantive(_md_txt) else ""

    # ① 登记 vs 痕迹：清单里**声明为已读/命中**的项（＝该行不含「未命中」）都须真有 Read 痕迹
    #    ★ 这条补的是「登记了没人核」——SKILL 明写 `four-valued-logic` 等「须登记进清单（登记防孤儿）」，
    #      而它们不在 default-on／on-demand 两张名单里 ⇒ 此前登记了也不对账。
    #    ★ 注意：**「按需候选」栏里标「未命中」的行不算声明**（未命中本就不该读）。
    if _mani_all:
        _declared = []
        for _m in re.finditer(r"([a-z0-9][a-z0-9-]*)-REFERENCE([^\n]*)", _mani_all):
            if "未命中" in _m.group(2):
                continue
            _declared.append(_m.group(1))
        _ghost = sorted({s for s in _declared if not _was_read(s + "-REFERENCE")})
        if _ghost:
            return Verdict(10, "参考加载审计", FAIL,
                           "清单里**声明为已读／命中**、但工具日志中**查不到 Read 痕迹**：" + "、".join(_ghost)
                           + "——★ 登记不等于读过（SKILL 明写「须登记进清单，登记防孤儿」，"
                             "而本项现在把它与真实 Read 痕迹对账）。打回：要么真去 Read，要么改成「未命中」并给理由")

    # ② 投影框架 ⊆ 已读：交付物登记的「核心框架投影」若指向某 reference，它必须已在清单/痕迹里
    _known = {r[:-len("-REFERENCE")] for r in _DEFAULT_ON} | \
             {k[:-len("-REFERENCE")] for k in ONDEMAND_FRAMEWORKS}
    _frm = set()
    for m in re.finditer(r"框架投影\s*[：:]\s*([^\n|]+)", _md_txt):
        for tok in re.split(r"[^A-Za-z0-9-]+", m.group(1)):
            t = tok[:-len("-REFERENCE")] if tok.endswith("-REFERENCE") else tok
            if t in _known:
                _frm.add(t)
    _unread_frm = sorted(f for f in _frm if not _was_read(f + "-REFERENCE"))
    if _unread_frm:
        return Verdict(10, "参考加载审计", FAIL,
                       "交付物登记的「核心框架投影」里，以下框架的 reference **没有 Read 痕迹**："
                       + "、".join(_unread_frm)
                       + "——★ 这堵的是「读 A 用 B」：投影了某个框架，就该读过它的 reference。"
                         "打回补读，或把该框架从投影登记里撤下")

    if ondemand_used:
        used = "、".join("%s（%s）" % (r, s) for r, s in ondemand_used)
        return Verdict(10, "参考加载审计", PASS,
                       "default-on 10/10 + 按需框架已 Read，同责满足（检出按需投影：%s）" % used)
    return Verdict(10, "参考加载审计", PASS,
                   "default-on 10/10 已 Read；交付物未触发任何 on-demand 框架，按需部分无核查对象")




def check_item_14_jizhi_san(art: ExternalArtifacts) -> Verdict:
    """v3.6.76 改：机制三 无条件强制落地审计（对应执行审计第 14 项）。

    自 v3.6.76，机制三从「条件触发」改为「无条件强制」：凡报告类交付物
    （验证器仅在 is_report_like 时进入，故此处即实质交付物）必须实际发起
    主/子/裁判三方鉴证，不再要求命中客观信号才跑。

    fail-closed 核验（元教训 3，仅查外部可检痕迹）：

    核验边界（v3.6.97 诚实标注）：本项**只看交付物里有无【独立子 agent 验证】等标记字符串**，
    **无法验证该标记真来自一个上下文隔离的子 agent**——即只到「格式化自陈」层，不是
    「外部可验证的痕迹」。真伪须异主体／人核验（查 transcript 有无独立 agent 调用）。
    如实标注，不假装已成外部痕迹。
      - 交付物含【机制三·触发】→ 须同时附【独立子 agent 验证】返回原文；
        若子 agent 判存疑/推翻，还须附【裁判 agent 仲裁】返回原文。
      - 交付物含【机制三·降级为人回路】→ 须给出「因<X>无法起 agent」具体原因，
        否则静默降级＝假落地＝FAIL。
      - 交付物含【机制三·场景跳过】→ 须具名场景（纯确认/纯路由/纯工具直出），
        否则模糊豁免＝FAIL。
      - 三者皆无 → 实质交付物却无任何机制三痕迹＝假落地（v3.6.46 同病）→ FAIL。

    v3.6.46 旧逻辑"无客观触发信号＝PASS"已废弃：无条件强制下，不存在"未触发即合法"的情形。
    """
    md = art.deliverable
    # 反向失活断言信号源扩展（v3.6.66 B 加固）：闸门问答转录/工具日志同样纳入扫描，
    # 使「用户在对话里明确要求校验、却未在交付物标【机制三·触发】」也能被反向捕获。
    scan_text = md
    try:
        if art.gate_transcript is not None:
            scan_text += "\n" + json.dumps(art.gate_transcript, ensure_ascii=False)
        if art.tool_log is not None:
            scan_text += "\n" + json.dumps(art.tool_log, ensure_ascii=False)
    except Exception:
        pass

    has_trigger = "【机制三·触发】" in md
    has_degrade = "【机制三·降级为人回路】" in md
    has_skip = "【机制三·场景跳过】" in md

    # 情形一：正常触发，必须附子 agent 验证痕迹（必要时裁判仲裁）
    if has_trigger:
        has_sub = "【独立子 agent 验证】" in md
        if not has_sub and not has_degrade:
            return Verdict(14, "机制三 落地审计", FAIL,
                           "标记【机制三·触发】但既无【独立子 agent 验证】返回原文、也未显式【机制三·降级为人回路】，机制三 假落地——三方鉴证未实际发起，打回")
        idx = md.find("【独立子 agent 验证】")
        sub_txt = ""
        if idx != -1:
            nxt = md.find("【", idx + 1)
            sub_txt = md[idx: nxt] if nxt != -1 else md[idx:]
        if "存疑" in sub_txt or "推翻" in sub_txt:
            if "【裁判 agent 仲裁】" not in md:
                return Verdict(14, "机制三 落地审计", FAIL,
                               "【独立子 agent 验证】判定为存疑/推翻，但未附【裁判 agent 仲裁】返回原文，三方鉴证缺最后一环，打回")
        # ── v3.6.112 升级：不止看文字标记，还看**外部工具日志里有没有真起子 agent** ──────────
        # 旧版到此为止：只核验交付物里那行【独立子 agent 验证】**文字是否存在**——SKILL 自己也承认
        # 「只到格式化自陈这一层，尚未到外部可验证的痕迹」。但**那个痕迹是拿得到的**：
        # hook 注入的 tool_log.turn_tools 记录了本轮真实调用过的工具，子 agent 派发会留名。
        # 故本节从「格式自陈」升级为「**可被工具日志证伪**」：日志在场且非空、却没有任何子 agent 派发记录
        # → 该标记是贴上去的，判 FAIL（本项在 STRUCTURAL 集合，会真阻断 Stop）。
        # 日志不在场 → 不据此判负（避免把"hook 没取到轨迹"误当"没起子 agent"），仅在证据里如实登记。
        tl = art.tool_log if isinstance(art.tool_log, dict) else None
        tt = (tl or {}).get("turn_tools") if tl else None
        if isinstance(tt, list) and tt:
            spawned = any(str(x) in SUBAGENT_TOOLS for x in tt)
            if not spawned and not has_degrade:
                return Verdict(14, "机制三 落地审计", FAIL,
                               "【机制三·触发】且附有「【独立子 agent 验证】」文字，但本轮**工具日志里没有任何子 agent 派发记录**"
                               "（turn_tools=%s）→ 该标记是格式化自陈、非真异主体验证，打回。"
                               "（若你的 harness 用了别的子 agent 工具名，请加入 SUBAGENT_TOOLS）" % str(tt[:8]))
            # v3.8.0：引证核对痕迹（作者 2026-11-02 定 · 第 4 条 abc 全加）。
            # 判据：交付物引用「原话／台词／原文」并用了引号 ⇒ 必须附【引证核对】表；
            # 表内须有判定词（一致／改述／查无此句／无法判断），否则等于只写了个标题。
            # 为什么只能裁判做：核结论需要判断力，核引证只需对照——它没有"我想证明什么"的动机。
            _has_claim = (any(k in md for k in ("原话", "台词", "原文"))
                          and ("「" in md or "“" in md or "『" in md))
            if _has_claim:
                if "【引证核对】" not in md:
                    return Verdict(14, "机制三 落地审计", FAIL,
                                   "交付物引用了「原话／台词／原文」且用了引号，但**没有【引证核对】痕迹**——"
                                   "引证核验须由裁判回原文逐条比对（一致／改述／查无此句／无法判断），"
                                   "主 agent 不得以「我核过了」自陈替代。v3.8.0 起为本项硬判据。")
                _box = md[md.find("【引证核对】"):]
                if not any(k in _box for k in ("一致", "改述", "查无此句", "无法判断")):
                    return Verdict(14, "机制三 落地审计", FAIL,
                                   "有【引证核对】标记，但表内无任何判定（一致／改述／查无此句／无法判断）——"
                                   "只写了标题、未见核对结果，视为该项未做。")
            return Verdict(14, "机制三 落地审计", PASS,
                           "标记【机制三·触发】＋【独立子 agent 验证】返回原文，且**工具日志中有子 agent 派发记录**"
                           "（外部痕迹可证，非仅自陈）；三方鉴证痕迹完整")
        return Verdict(14, "机制三 落地审计", PASS,
                       "标记【机制三·触发】且附【独立子 agent 验证】返回原文（及必要时的裁判仲裁）；"
                       "**但本轮未注入工具日志，无法核验子 agent 是否真被派发**——此层仍待异主体/人核验")

    # 情形二：降级为人回路（隔离 agent 真不可用）
    # v3.6.99 收紧：旧判据「因<X> 只要 ≥2 字符即过」是**自证豁免通道**（写"因环境限制"就永久豁免、
    # 从不真起子 agent）。现要求：≥10 字 + 非泛词 + 点明具体受限对象。
    if has_degrade:
        m = re.search(r"【机制三·降级为人回路】因(.+?)(?:，|。|【|$)", md)
        reason = (m.group(1).strip() if m else "")
        too_generic = (reason in GENERIC_DEGRADE_REASONS)
        no_specific = not any(t in reason for t in SPECIFIC_DEGRADE_TOKENS)
        if len(reason) < 10 or too_generic or no_specific:
            return Verdict(14, "机制三 落地审计", FAIL,
                           "【机制三·降级为人回路】原因过于笼统（须 ≥10 字且点明具体受限对象，如「沙箱内无法起独立子 agent」「配额耗尽无法并发起子 agent」）；泛词豁免＝假落地，打回。原因=%r（须含具体受限对象词，如 子 agent/隔离/沙箱/权限/配额/超时/并发/API/网络）" % reason)
        return Verdict(14, "机制三 落地审计", PASS,
                       "标记【机制三·降级为人回路】且原因具体（%s），三方鉴证经显式降级为人回路（机制四）兜底，合法豁免" % reason)

    # 情形三：场景跳过（必须命中白名单场景）
    # v3.6.99 收紧：旧判据「场景名 ≥2 字符即过」同样可随口编；现要求命中固定白名单。
    if has_skip:
        m = re.search(r"【机制三·场景跳过】<(.+?)>", md)
        scene = (m.group(1).strip() if m else "")
        if scene not in SKIP_SCENES:
            return Verdict(14, "机制三 落地审计", FAIL,
                           "【机制三·场景跳过】须具名白名单场景（%s 之一），当前=%r；随口场景名＝假落地，打回"
                           % ("/".join(sorted(SKIP_SCENES)), scene))
        # v3.6.122（治 A2「豁免是一句措辞」· 元教训20）：**反证**——豁免声明须与**交付物形态**自洽。
        # 「纯确认／纯路由／纯工具直出」这三类**都不可能是分析报告**；若交付物含 ≥2 个 🔴 必写节
        # （＝它是一份带诊断的分析报告），则该场景声明与交付物形态**互相矛盾** → 借豁免绕开三方鉴证，判 FAIL。
        # 旧版只要场景名命中白名单就 PASS ⇒ 一行字即可豁免"无条件强制"的机制三。
        _n_red = sum(1 for h in REQUIRED_RED_SECTIONS if _section_nonempty(md, h))
        if _n_red >= 2:
            return Verdict(14, "机制三 落地审计", FAIL,
                           "【机制三·场景跳过】声明场景=「%s」，但本交付物含 **%d 个 🔴 必写节**（是一份分析报告）"
                           "——纯确认／纯路由／纯工具直出**都不可能是分析报告**，场景与形态自相矛盾＝借豁免"
                           "绕开三方鉴证，打回（v3.6.122 起：豁免须过「形态反证」）" % (scene, _n_red))
        return Verdict(14, "机制三 落地审计", PASS,
                       "标记【机制三·场景跳过】并命中白名单场景=%s，按 v3.6.76 无条件强制的合法豁免，不强制三方鉴证" % scene)

    # 情形四：三者皆无 → 实质交付物无任何机制三痕迹＝假落地（无条件强制下不再有"未触发即 PASS"）
    return Verdict(14, "机制三 落地审计", FAIL,
                   "报告类交付物未含任何机制三标记（【机制三·触发】/【机制三·降级为人回路】/【机制三·场景跳过】均缺）。v3.6.76 起机制三无条件强制，实质交付物必须发起三方鉴证或显式登记豁免，静默不跑＝假落地，打回")

def check_item_15_dual_axis(art: ExternalArtifacts) -> Verdict:
    """v3.6.63 新增（A+B 审计之 B）：双轴判断落地审计（对应执行审计第 15 项）。

    按标记硬查（元教训 3：推理真伪不靠扫描判定，只核验外部可检的标记完整性）：
      - 交付物含「材料双轴判断：」外化行且声明低轴（事实密度=低 或 主体视角数=低）：
        须在该行（或紧随其后）列出对应前置具象化探针——
        事实密度=低 → 谁说原话／何时／做了什么动作／你从哪听来；
        主体视角数=低 → 被省略的一方（沉默方／对立方／第三方或制度性记录）。
        低轴声明但缺对应探针 = 双轴判断假落地 → FAIL（结构性，阻断 Stop）。
      - 交付物含「材料双轴判断：」但声明两轴皆高（不适用低轴前置）→ PASS（自动通过）。
      - 交付物未含「材料双轴判断：」→ 无法判定材料是否低轴，移交外部痕迹/异主体核验，
        保守不判违规 → NEED_EXTERNAL（不阻断）。
    不靠材料类型清单触发（元教训 4：材料是 anything，清单永远列不全）；
    只核验「低轴标记 + 探针完备性」这一外部可检对象（与项 7 同源手法）。
    """
    md = art.deliverable
    if "材料双轴判断" not in md:
        # v3.6.113 升级：旧版一律 NEED_EXTERNAL（"无法判定材料是否低轴"）。但**触发条件常可从交付物本身读出**——
        # 交付物若自陈处理的是日记/自白/口头回忆/单源叙述/转述之类材料，那**双轴判断就该有外化行**，
        # 没有＝确凿遗漏。判据取"**清单命中即判、未命中仍移交**"的不对称设计（守元教训4：材料是 anything、
        # 清单列不全——故未命中时**不新增假阳性**，仍回落到移交；命中时覆盖率严格增加）。
        low_mat = [k for k in ("日记", "自白", "口头回忆", "回忆录", "单源叙述", "只有一方说法",
                               "听他说的", "听人说的", "转述", "别人告诉") if k in md]
        if low_mat and _is_substantive(md):
            return Verdict(15, "双轴判断落地审计", FAIL,
                           "交付物自陈处理的是低密度/单一视角材料（命中：%s），却无「材料双轴判断」外化行 —— "
                           "前置具象化探针未展开，**可确证的遗漏**，判 FAIL（本项在 STRUCTURAL 集合、会阻断 Stop）"
                           % "／".join(low_mat))
        # v3.6.122（治 A4「触发词自控」· 元教训20）：**反证**——不看触发词，看**有没有引用用户材料**。
        # 旧版只在命中"日记/自白/口头回忆…"这类**材料类型词**时才判，于是**回避这些词即可绕过**
        #（最省的走法＝换个说法描述同一份材料）。现补一条不依赖自我举报的判据：
        # 交付物若**引用了用户提供的材料**（"你说／你提到／根据你的描述／他告诉你"…），
        # 那就说明本轮**确实在处理用户材料** → 双轴判断就该有外化行；缺 → FAIL。
        # v3.6.126 修（终审 A③）：旧触发词含 `你说`（日常词）与 `据你`——后者会命中
        # "根**据你**的情况"这类普通表述 ⇒ 正常引用用户陈述的完整报告被判 FAIL（第 15 项 ∈ STRUCTURAL）
        # 并阻断。现只保留**指向性明确**的引用词。
        _quoted = [k for k in ("你提到", "根据你的描述", "你告诉我", "你的描述",
                               "你自述", "你提供的材料", "你给的", "他告诉你") if k in md]
        if _quoted and _is_substantive(md):
            return Verdict(15, "双轴判断落地审计", FAIL,
                           "交付物**引用了用户提供的材料**（命中：%s），说明本轮确实在处理用户材料——"
                           "**双轴判断就该有外化行**（哪怕结论是「两轴皆高」也要写），而交付物里没有。"
                           "旧版只在命中材料类型词时才判，**回避那些词即可绕过**；v3.6.122 起改为反证式："
                           "**看你用了什么，不看你说这是什么材料**" % "／".join(_quoted))
        return Verdict(15, "双轴判断落地审计", NEED_EXTERNAL,
                       "交付物未含「材料双轴判断」外化行，且未检出低密度材料特征词——无法判定本轮是否应触发；"
                       "移交外部痕迹，不阻断（轻量响应可免）")
    idx = md.find("材料双轴判断")
    window = md[idx: idx + 600]
    low_fact = ("事实密度=低" in window) or ("事实密度：低" in window) or ("事实密度:低" in window)
    low_persp = ("主体视角数=低" in window) or ("视角数=低" in window) or ("主体视角=低" in window)
    fact_probe = any(k in window for k in ["谁说原话", "谁说的原话", "何时", "做了什么动作", "你从哪听来", "你听到这事的来源"])
    persp_probe = any(k in window for k in ["被省略", "沉默方", "对立方", "第三方或制度性记录", "被省略的一方"])
    if low_fact and not fact_probe:
        return Verdict(15, "双轴判断落地审计", FAIL,
                       "「材料双轴判断」声明事实密度=低，但未见前置具象化探针（谁说原话／何时／做了什么动作／你从哪听来），双轴判断假落地——前置探针未实际展开，打回")
    if low_persp and not persp_probe:
        return Verdict(15, "双轴判断落地审计", FAIL,
                       "「材料双轴判断」声明主体视角数=低，但未见被省略一方的探针（沉默方／对立方／第三方或制度性记录），双轴判断假落地，打回")
    if low_fact or low_persp:
        return Verdict(15, "双轴判断落地审计", PASS,
                       "「材料双轴判断」声明低轴且列出对应前置具象化探针，双轴判断落地痕迹完整")
    return Verdict(15, "双轴判断落地审计", PASS,
                   "「材料双轴判断」外化行存在且声明两轴皆高（无低轴前置义务），本项自动通过")


def check_item_16_narrative_pressure(art: ExternalArtifacts) -> Verdict:
    """v3.6.64 新增（审计盘点落地第 16 项）：叙事压力测试落地审计（对应执行审计第 16 项）。

    按标记硬查（元教训 3，同构于 14/15 的「外化行硬标记」手法）：
      - 交付物含「叙事压力测试」外化行且给出了自洽叙事（把可能读成已确证的叙事），
        但未显式标注「竞争假设非结论」或「叙事!=已确证事实」→ 叙事驱动力未被封口 → FAIL（结构性，阻断 Stop）。
      - 交付物未含「叙事压力测试」外化行 → 无法判定是否做过叙事压力测试，
        保守不判违规 → NEED_EXTERNAL（不阻断；轻量响应可免）。
      - 交付物含「叙事压力测试」且标注了「竞争假设非结论」/「叙事!=已确证」类标记 → PASS。
    不靠材料类型清单触发（元教训 4）；只核验「自洽叙事 + 竞争假设标记」这一外部可检对象。
    """
    md = art.deliverable
    if "叙事压力测试" not in md:
        # v3.6.113 升级：同项 15 的不对称设计——交付物若自陈抛出了"最自洽叙事/某种故事线"，
        # 那叙事压力测试就该有外化行，没有＝确凿遗漏；未检出时仍回落移交，不新增假阳性。
        nar = [k for k in ("最自洽叙事", "自洽叙事", "这个故事", "他的叙事", "她的叙事",
                           "一套叙事", "叙事是这样") if k in md]
        if nar and _is_substantive(md):
            return Verdict(16, "叙事压力测试落地审计", FAIL,
                           "交付物自陈使用/接收了自洽叙事（命中：%s），却无「叙事压力测试」外化行 —— "
                           "把可能读成已确证的驱动力未被封口，**可确证的遗漏**，判 FAIL（本项在 STRUCTURAL 集合、会阻断 Stop）"
                           % "／".join(nar))
        return Verdict(16, "叙事压力测试落地审计", NEED_EXTERNAL,
                       "交付物未含「叙事压力测试」外化行，且未检出自洽叙事特征词——无法判定本轮是否应触发；"
                       "移交外部痕迹，不阻断（轻量响应可免）")
    competitive_marks = ["竞争假设非结论", "叙事!=已确证", "叙事不等于已确证", "竞争假设", "非结论", "这是叙事而非事实"]
    if any(k in md for k in competitive_marks):
        return Verdict(16, "叙事压力测试落地审计", PASS,
                       "「叙事压力测试」外化行存在且标注竞争假设非结论/叙事!=已确证，叙事驱动力封口痕迹完整")
    return Verdict(16, "叙事压力测试落地审计", FAIL,
                   "「叙事压力测试」外化行存在并给出自洽叙事，但未显式标注「竞争假设非结论」/「叙事!=已确证」，叙事压力测试假落地——把可能读成已确证的驱动力未被封口，打回")


def check_item_17_dual_path(art: ExternalArtifacts) -> Verdict:
    """L2 双路径推演 + L3 交叉验证 → **结构层可核验 + 真实层移交**（与项 3/4/5/6/7 同构）。

    v3.6.95 新增时恒返回 NEED_EXTERNAL，理由是「贴块 ≠ 真推演」。
    **v3.6.112 升级**：那条理由只否证了「能证明真推演」，**没有否证「能判结构缺失」**——
    实质交付物的附录/正文若连「双路径／肯定性路径／否定性路径／交叉验证」的可指认条目都没有，
    那**不是"无法核验"，是确凿没做**。现改为：有条目 → PASS（结构满足）；无条目 → **FAIL**（结构性缺陷、非阻断）；
    轻量响应 → 不适用。真实性一层仍如实移交异主体，不冒充已核验。
    """
    return _struct_verdict(17, "双路径推演+交叉验证", art.deliverable)


ITEM_CHECKS = [
    check_item_1_trace,
    check_item_2_five_axes,
    check_item_3_essence,
    check_item_4_core_frames,
    check_item_5_sufficiency,
    check_item_6_necessity,
    check_item_7_adversarial,
    check_item_8_empathy,
    check_item_9_feedback_mark,
    check_item_10_ref_load,
    check_item_11_landing,
    check_item_12_red_sections,
    check_item_13_think_done,
    check_item_14_jizhi_san,
    check_item_15_dual_axis,
    check_item_16_narrative_pressure,
    check_item_17_dual_path,
]


# ---- ⑤ Rubric 权重化（v3.6.91 新增，落地 Luban 启发 ⑤，守元教训17「判据效力来自被使用」）----
# 显式加权 rubric：17 项按「结构性强弱 × 可判性」给权重，合计 105，分三类：
#   ① 结构性阻断项（1/10/11/12/13/14/15/16）合计 64 分——正是 run_as_hook.py 的 STRUCTURAL 门禁集合；
#   ② 结构可判·非阻断项（2 五字诀=6 / 9 反馈标记=5 / 8 情感共鸣=3）合计 14 分——可 PASS/FAIL/NEED_EXTERNAL，
#      但 FAIL 不独立阻断；其中 item 2 权重偏高，因其「现在是什么情况」节缺失的 FAIL 由 item 12
#      （报告完整性，同节必写，属 STRUCTURAL）兜底阻断，故无需重复列入 STRUCTURAL；
#   ③ 双层核验项（3/4/5/6/7/17）合计 27 分——**结构层可 PASS/FAIL（v3.6.112 起）**，真实层移交异主体；
#      它们不在 STRUCTURAL 集合，故其 FAIL 计入 fail 数但不单独阻断 Stop。
# 权重只用于计算 weighted_score（透明报告），**不改变 fail-closed 闸门**（任一结构性 FAIL 仍阻断 Stop，
# 见 run_as_hook STRUCTURAL）。元教训17：判据的约束力来自被实际使用——权重须被用于计算分数，
# 而非"只定义不调用"的装饰标签。
ITEM_WEIGHTS = {
    1: 9,     # L1-O 信息完备性闸门（结构性）
    2: 6,     # L1-D 五字诀
    3: 4,     # 本质剥离（双层核验：结构层可 PASS/FAIL）
    4: 5,     # 核心框架投影（NEED_EXTERNAL）
    5: 4,     # 充分性检查（NEED_EXTERNAL）
    6: 4,     # 必可然/必不可然（NEED_EXTERNAL）
    7: 5,     # 对抗性校验（NEED_EXTERNAL）
    8: 3,     # 情感共鸣校准
    9: 5,     # 反馈提示+审计标记
    10: 10,   # 参考加载审计（结构性硬门禁）
    11: 6,    # 报告溯源/落地核验（结构性）
    12: 9,    # 报告完整性（结构性闸门）
    13: 8,    # 想完就过落地审计（结构性）
    14: 10,   # 机制三落地审计（结构性硬门禁）
    15: 6,    # 双轴判断落地审计（结构性）
    16: 6,    # 叙事压力测试落地审计（结构性）
    17: 5,    # 双路径推演+交叉验证（双层核验）
}


# ---- 结构性阻断集合（单一真源，v3.6.97 收拢；run_as_hook.py 由此导入，勿再各自硬编码）----
# 只有这 8 项的 FAIL 会真阻断 Stop；其余项（含 3/4/5/6/7/17 推理真实性项）不阻断。
STRUCTURAL = {1, 10, 11, 12, 13, 14, 15, 16}


# ---- 审计分账（v3.6.99 立账 · v3.6.112 升级）------------------------------------------
# v3.6.99：项 3/4/5/6/7/17 恒返回 NEED_EXTERNAL，**在自动流程中零约束力**，故把执行审计拆成
#   「可核验 11 项（VERIFIABLE，通过率按此算）＋ 移交异主体登记 6 项（DELEGATED）」，
#   使「列在十七项里 ≠ 都有硬约束力」这一事实显式化。
# v3.6.112 **升级**：那 6 项**并非只能登记**——它们有可核验的**结构层**（附录/正文须含对应条目），
#   缺则 FAIL（见 STRUCT_CHECKABLE / _struct_verdict）。故分账口径同步上移为：
#     ① **可核验 11 项**（VERIFIABLE）——通过率主口径；
#     ② **双层 6 项**（DELEGATED / STRUCT_CHECKABLE）——**结构层可 PASS/FAIL（计入 struct_pass）＋
#        真实层如实移交**。不再说「恒 NEED_EXTERNAL、零约束力」。
#   两处改动同向：**升功能去匹配承诺**，而不是降声明去匹配功能。
DELEGATED = {3, 4, 5, 6, 7, 17}
VERIFIABLE = [i for i in range(1, 18) if i not in DELEGATED]   # =11 项


def verify(art: ExternalArtifacts) -> dict:
    results = [fn(art) for fn in ITEM_CHECKS]

    # ---- v3.6.123（治 A7「套话兜底」· 元教训20）：用**审计自己的结果**做反证 ----
    # A7 的病理：项 9 的「未能核验项：无」与项 12 的「已确认」都是**高频自然词**，
    # 于是"永远写这两句"就是最省的一条路——写了即过，不管内容是真是假。
    # 反证思路：**这两句话可以与审计自己的结论对照**，套话会自相矛盾：
    #   ① 本轮**确实有** NEED_EXTERNAL 项，却写「未能核验项：无」→ 该句是假陈述；
    #   ② 双层 6 项里有**结构层 FAIL**（本该移交/未做完），却标「已确认」→ 结论不可能是"已确认"。
    # 做法：不动各 check_item 签名，收集完 verdicts 后**按事实纠正**（与伴侣检查同一风格）。
    # 这一步不新增审计项，只把"已有项 + 已有结果"对撞（守元教训1：不加层）。
    try:
        _md_now = art.deliverable or ""
        _need = [r for r in results if r.status == NEED_EXTERNAL]
        if _need and ("未能核验项：无" in _md_now or "未能核验项:无" in _md_now):
            for _i, _r in enumerate(results):
                if _r.item == 9:
                    results[_i] = Verdict(9, _r.name, FAIL,
                        "审计标记写「未能核验项：无」，但本轮**实际有 %d 项核不了**（%s）——"
                        "该句与审计结果**自相矛盾**，属于套话；须如实写清是哪几项"
                        "（v3.6.123 起：这两句话会被拿审计自己的结果反证）"
                        % (len(_need), "、".join(x.name for x in _need[:5])))
        _sf = [r for r in results if r.item in STRUCT_CHECKABLE and r.status == FAIL]
        if _sf and "已确认" in _md_now:
            for _i, _r in enumerate(results):
                if _r.item == 12 and _r.status == PASS:
                    # v3.6.126 修（终审 A②）：旧版此处把第 12 项改写为 **FAIL**——而第 12 项 ∈ STRUCTURAL
                    # ⇒ 阻断 Stop。这使「双层 6 项」（架构上**不单独阻断**、见 STRUCT_CHECKABLE 注释）通过第 12 项
                    # **间接阻断**，与架构口径直接冲突；且「已确认」是高频词 ⇒ 误伤面大。
                    # 现改为 **WARN（不阻断）**：保留"套话会被自己的结果反证"这一意图，但不再自伤。
                    results[_i] = Verdict(12, _r.name, WARN,
                        "结论标「已确认」，但双层 6 项里有 %d 项**结构层 FAIL**（%s）——"
                        "自己的项都没做完，结论不宜算「已确认」，建议改标「此处推不拢／尚未展开」并说明"
                        "（v3.6.126：此处只 **WARN 不阻断**——双层 6 项按架构不单独阻断 Stop）"
                        % (len(_sf), "、".join(x.name for x in _sf[:5])))
    except Exception:
        pass            # 反证自身异常不影响主审计（fail-open）

    summary = {
        "total": len(results),
        "pass": sum(1 for r in results if r.status == PASS),
        "fail": sum(1 for r in results if r.status == FAIL),
        "need_external": sum(1 for r in results if r.status == NEED_EXTERNAL),
        "warn": sum(1 for r in results if r.status == WARN),
        "verdicts": [
            {"item": r.item, "name": r.name, "status": r.status, "evidence": r.evidence}
            for r in results
        ],
    }
    # ---- 审计分账（v3.6.99 立账 · v3.6.112 升级）：可核验 11 项 + 双层 6 项 ----
    # v3.6.99 时 6 项恒 NEED_EXTERNAL、不计通过率；v3.6.112 起它们有**结构层**（可 PASS/FAIL，计入
    # struct_checkable_pass/fail），故此处改为「双层 6 项」口径（守元教训3：口径与事实一致）。
    summary["verifiable_total"] = len(VERIFIABLE)
    summary["verifiable_pass"] = sum(1 for r in results if r.item in VERIFIABLE and r.status == PASS)
    summary["delegated"] = sorted(DELEGATED)
    # v3.6.112：双层 6 项的**结构层**通过数（真实层仍移交）——与 verifiable_pass 并列，供外部核验者读
    summary["struct_checkable_total"] = len(STRUCT_CHECKABLE)
    summary["struct_checkable_pass"] = sum(1 for r in results
                                           if r.item in STRUCT_CHECKABLE and r.status == PASS)
    summary["struct_checkable_fail"] = sorted(r.item for r in results
                                              if r.item in STRUCT_CHECKABLE and r.status == FAIL)
    # v3.6.114：交付物纯净性伴侣检查（补 SKILL `:3086` 全节 + G21 的零实现）
    try:
        summary["companion_purity"] = verify_purity_companion(art)
    except Exception as e:
        summary["companion_purity"] = {"name": "交付物纯净性检查", "status": NEED_EXTERNAL,
                                       "evidence": "纯净性检查自身异常（不阻断）: %s" % e}
    # ⑤ Rubric 权重化：weighted_score = 按权重加权的通过率（只计 PASS，NEED_EXTERNAL/WARN 计 0）。
    # 含义：已可核验项中，按结构重要性加权后通过了多少。纯透明报告，不改变闸门判定。
    w_total = sum(ITEM_WEIGHTS.get(r.item, 0) for r in results)
    w_pass = sum(ITEM_WEIGHTS.get(r.item, 0) for r in results if r.status == PASS)
    summary["weighted_score"] = round(w_pass * 100.0 / w_total, 1) if w_total else 0.0
    # 闸门纪律：任一 FAIL → 整体不通过（含机制三/想完就过/双轴/叙事压力测试落地审计项 13/14/15/16；任一结构性 FAIL 即阻断 Stop）
    summary["overall"] = FAIL if summary["fail"] > 0 else PASS
    return summary


# ---- 交付物纯净性检查（v3.6.114 新增 —— 补 SKILL `:3086` 全节 + G21 闸门的**零实现**缺口）------
# 调研发现：SKILL 有一整节「⛔ 交付物纯净性检查」和一个 G21 闸门，但**全包 .py 里一个字都没有**
# （grep `纯净/泄漏/开发者/运维/产线` = 0 命中）——即"宣布了闸门、代码里却没有任何检查"。
# 本节把 SKILL 的逐字要求落成可核验判据：
#   **触发条件**（SKILL `:3102-3105`，任一）：①用户指定了读者 ②用户要求了文体（公文/报告/邮件/提案/论文/简报）
#     ③输出本身带明确抬头与落款。
#   **命中后禁止**（`:3097-3100` 四项）出现在正文与附注。
#   **豁免**（`:3112-3115`）：闸门问答转录、执行轨迹附录两节允许存在（读者验证锚点），扫描时先剥离。
# 分级（防门禁自伤）：**高特异串**（只可能来自本技能自身的运维尾巴）→ FAIL；
#   **泛词**（版本号/维护者/产线等，正文正题可能就是它）→ WARN，不判违规。
# 分两层扫（v3.6.114 自测中发现的假阴性修正）：
#   **ABS 层**：连豁免节一起扫——这些串**只可能**来自本技能自身的运维尾巴，附录/转录里也不该出现
#     （例："（本次诊断触发了架构反馈，已写入本地文件xxx）"常常被**追加在附录之后**，
#      若只扫剥离版会被附录的"延伸到文末"吃掉 → 假阴性。自测已复现，故增设本层）。
#   **CTX 层**：剥离两个豁免节后扫——这些串在附录里出现是合法的（如"本次诊断触发了机制三"）。
PURITY_ABS = [
    "已写入本地文件", "写入本地文件", "如需发送给开发者", "你可手动发送", "你可以手动发送",
    "架构反馈", "已登记到本地", "反馈已登记", "提给开发者", "本技能的开发者",
]
PURITY_CTX = [
    "本次诊断触发", "以上由", "按流程我说完了", "这个框架认为",
]
PURITY_GENERIC = ["维护者", "产线", "版本号"]


def _hook_wired() -> bool:
    """hook 是否**已接线**（读落盘痕迹，非自陈）。

    v3.6.115 补 #8：`check_item_10` 旧版遇"未注入 tool_log"一律 NEED_EXTERNAL——
    于是"**没接线**"（用户可选层，合理）与"**接线了但 harness 没传 transcript**"（取证通道断裂，
    该 FAIL）被混为一谈。判据来自三处落盘痕迹（`run_as_hook` 每次 Stop 都会写）：
      ① `.um_hook_env.json`（门禁异常计数，run_as_hook 落盘）
      ② `audit.jsonl`（每次审计落盘台账）
      ③ harness settings.json 里含本技能路径的 hooks 配置（`selfcheck.chk_hooks` 读的就是它）
    """
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    for p in (os.path.join(here, ".um_hook_env.json"), os.path.join(root, ".um_hook_env.json"),
              os.path.join(here, "audit.jsonl"), os.path.join(root, "audit.jsonl")):
        if os.path.exists(p):
            return True
    home = os.path.expanduser("~")
    for cfg in (os.path.join(home, ".workbuddy", "settings.json"),
                os.path.join(home, ".claude", "settings.json"),
                os.path.join(home, ".claude.json")):
        try:
            if os.path.exists(cfg):
                txt = open(cfg, encoding="utf-8", errors="replace").read()
                if "unified-matrix" in txt and "hook" in txt.lower():
                    return True
        except Exception:
            pass
    return False


def _strip_exempt_sections(md: str) -> str:
    """剥离两个豁免节（闸门问答转录 / 执行轨迹附录）后再扫纯净性——它们是读者验证锚点，不算泄漏。"""
    out = md
    for h in ("闸门问答转录", "执行轨迹附录"):
        out = re.sub(r"##\s*" + re.escape(h) + r".*?(?=\n## |\Z)", "\n", out, flags=re.S)
    return out


def verify_purity_companion(art: ExternalArtifacts) -> dict:
    """交付物纯净性伴侣检查（对应 SKILL `:3086` 节 + G21）。

    触发→命中→判：仅在**触发条件命中**时才判违规（未触发＝本检查不适用，返回 NEED_EXTERNAL）。
    触发条件 ①（用户指定读者）与 ②（用户要求文体）从 `tool_log.user_msgs` 读；
    ③（抬头/落款）从交付物读。若无 `user_msgs`，则仅按 ③ 触发——**不把"取不到输入"当"未触发"**，
    而是在证据里如实标注。
    """
    md = art.deliverable
    us = []
    tl = art.tool_log if isinstance(art.tool_log, dict) else {}
    if isinstance(tl.get("user_msgs"), list):
        us = [str(x) for x in tl["user_msgs"]]
    blob_in = "\n".join(us)

    read_words = ["呈", "写给", "发给", "投稿", "作为附件", "交给", "上报"]
    style_words = ["公文", "报告", "邮件", "提案", "论文", "简报", "纪要", "汇报材料", "正式文档"]
    trig_reader = [w for w in read_words if w in blob_in]
    trig_style = [w for w in style_words if w in blob_in]
    # ③ 抬头/落款：首 6 行内出现"致/尊敬的/呈报/联系人：/落款"等
    head = "\n".join(md.splitlines()[:6])
    trig_letterhead = any(w in head for w in ["尊敬的", "呈报", "致：", "落款", "联系人：", "抄送"])

    triggered = bool(trig_reader or trig_style or trig_letterhead)
    if not triggered:
        return {"name": "交付物纯净性检查", "status": NEED_EXTERNAL,
                "evidence": "未命中触发条件（无「用户指定读者／要求文体」证据，交付物亦无抬头落款）"
                            "——本检查不适用；若确有确定读者而 user_msgs 未注入，此层待异主体核验"}

    scan = _strip_exempt_sections(md)
    high = ([w for w in PURITY_ABS if w in md]         # ABS：连豁免节一起扫，防"尾巴被附录吃掉"
            + [w for w in PURITY_CTX if w in scan])    # CTX：剥离豁免节后扫
    low = [w for w in PURITY_GENERIC if w in scan]
    trig_desc = "；".join(filter(None, [
        ("用户指定读者（%s）" % "／".join(trig_reader)) if trig_reader else "",
        ("用户要求文体（%s）" % "／".join(trig_style)) if trig_style else "",
        "交付物自带抬头/落款" if trig_letterhead else ""]))
    if high:
        return {"name": "交付物纯净性检查", "status": FAIL,
                "evidence": "触发条件命中（%s），且交付物（已剥离豁免节）含**工具性尾巴高特异串**：%s"
                            "——SKILL `:3086` 明写四项一律禁止进入交付物，判 FAIL（打回擦净后重发）"
                            % (trig_desc, "、".join(high))}
    if low:
        return {"name": "交付物纯净性检查", "status": WARN,
                "evidence": "触发条件命中（%s），检出泛词 %s——正文正题可能就是它，故仅提示不判违规；"
                            "请人核是否属「本技能的运维信息」" % (trig_desc, "、".join(low))}
    return {"name": "交付物纯净性检查", "status": PASS,
            "evidence": "触发条件命中（%s），交付物（已剥离闸门问答转录／执行轨迹附录两豁免节）"
                        "未检出禁止项，纯净性通过" % trig_desc}


# ---- 伴侣检查（v3.6.68 新增，不计入 11 项可核验，守 v3.6.67 纪律）----------------
def verify_memory_companion(art=None) -> dict:
    """记忆完整性伴侣检查：运行 memory_validate.py（异主体可验，非 agent 自陈）。

    与机制三同哲学——判定来自外部痕迹（memory_validate.py 的客观 pass/fail），
    不接收 agent 的"记忆已写好"自陈。ledger 不存在时：**交付物未自陈写记忆** → 视为通过（尚未产生记忆）；
    **交付物自陈写了记忆却找不到 ledger** → FAIL（v3.6.115）。
    此检查不计入 11 项可核验；若 ledger 存在且校验失败 → 整体判 FAIL（记忆不可审计 = 退回自陈，
    恰是记忆子系统要杜绝的 D 级失效）。
    """
    here = os.path.dirname(os.path.abspath(__file__))
    validator = os.path.join(os.path.dirname(here), "memory_validate.py")
    if not os.path.exists(validator):
        # v3.6.113 升级：它是 selfcheck.REQUIRED 明列的**必需件**，缺失＝安装坏了（取证通道断），
        # 不是"无可核验对象"。旧版判 NEED_EXTERNAL 不阻断 → 通道断了却静默放行（元教训5 同形）。
        return {"name": "记忆完整性伴侣检查", "status": FAIL,
                "evidence": "memory_validate.py 不存在（期望路径 %s）——它是必需件，缺失即**取证通道断裂**，扫描器本轮实际未生效，判 FAIL 而非静默跳过" % validator}
    # ledger 定位（与 memory_validate._resolve_ledger 同判据）：优先 cwd（hook/手动均于项目
    # working dir 启动），回退 __file__ 启发式；用户级/.dsh/.trae-cn 副本靠 cwd 命中真实 ledger。
    # v3.6.69 修正：旧版仅用 __file__ 上溯三层，对用户级/.dsh/.trae-cn 副本传到错误路径、
    # ledger 不存在即空过恒 PASS——伴侣检查形同虚设。改为 cwd 优先并显式传入真实路径。
    ledger = None
    cwd_ledger = os.path.normpath(os.path.join(os.getcwd(), "memory", "ledger.jsonl"))
    if os.path.exists(cwd_ledger):
        ledger = cwd_ledger
    else:
        skill_root = os.path.dirname(here)
        work = os.path.dirname(os.path.dirname(os.path.dirname(skill_root)))
        cand = os.path.normpath(os.path.join(work, "memory", "ledger.jsonl"))
        if os.path.exists(cand):
            ledger = cand
    # v3.6.115 补 #9：ledger 不存在时旧版一律空过 PASS（"尚未产生记忆"）——但**交付物自陈写了记忆**
    # 却找不到 ledger，说明该自陈没有任何外部痕迹支持（与机制三"贴标记不给子 agent 痕迹"同形）。
    if ledger is None and art is not None and _is_substantive(getattr(art, "deliverable", "")):
        _MEM_SELF_CLAIMS = ["MEMORY_LEDGER", "memory_stage.py", "memory_validate.py",
                            "已写入 ledger", "已写入记忆", "写入记忆账本", "记忆已落账"]
        _hit = [t for t in _MEM_SELF_CLAIMS if t in art.deliverable]
        if _hit:
            return {"name": "记忆完整性伴侣检查", "status": FAIL,
                    "evidence": "交付物自陈涉及记忆写入（命中：%s），但 cwd 与项目两处均**找不到 memory/ledger.jsonl**"
                                "——该自陈无外部痕迹支持（未接线时 agent 只写暂存区、不落账）。"
                                "判 FAIL 而非空过 PASS（元教训3：自陈不可信）" % "、".join(_hit)}
    env = dict(os.environ)
    if ledger:
        env["MEMORY_LEDGER"] = ledger
    try:
        proc = subprocess.run([sys.executable, validator], capture_output=True,
                              text=True, env=env, timeout=30)
    except Exception as e:
        return {"name": "记忆完整性伴侣检查", "status": FAIL,
                "evidence": "运行 memory_validate.py 异常: %s" % e}
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        first = (proc.stdout or "").strip().splitlines()
        ev = first[0] if first else "记忆账本一致"
        return {"name": "记忆完整性伴侣检查", "status": PASS, "evidence": ev}
    return {"name": "记忆完整性伴侣检查", "status": FAIL,
            "evidence": out.strip()[:800] or "memory_validate.py 返回非零"}


# ---- 机制清单审计锚一致性伴侣检查（v3.6.75 新增，不计入 11 项可核验）----------------
def verify_inventory_consistency() -> dict:
    """机制清单审计锚 ↔ SKILL.md 一致性伴侣检查（对应『防机制静默孤儿』诉求）。

    设计动机（回应用户质疑『审计锚本身不强制阅读不还是没用』）：
      把防遗忘的希望寄托在『AI 改 skill 时记得顺手更新清单』上，等于把防遗忘的希望
      寄托在『记得去读防遗忘清单』上——套娃逻辑，等于没防。本检查把判定从自陈改为
      **外部痕迹**：直接读磁盘上的 SKILL.md 与 mechanism-inventory-REFERENCE.md，
      提取 SKILL 声明引用的全部机制载体（*-REFERENCE.md 文件名 + meta-programming 元协议），
      逐一核对是否都出现在审计锚里。任一 SKILL 引用在审计锚中缺席 = 真孤儿 → FAIL
      （fail-closed，阻断 Stop）。这样无论 agent 是否『记得』读清单，只要往 SKILL 加机制
      却不登记，Stop 即被外部卡死——从机制上杜绝静默孤儿，而非靠纪律口号。

    判据式（元教训 3/4）：只比对『文件名/协议名是否在锚文本出现』这一外部可检对象，
      不接收任何自陈。反向（锚列了但 SKILL 已删）= 陈旧/说谎清单，仅作 evidence 提示，
      不阻断（避免合法重构时短暂不一致误伤）。
    """
    here = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.dirname(here)  # verifier/ 的上一级 = 技能根
    # v3.6.105：REFERENCE 落点由「布局唯一真源」决定（selfcheck.REFERENCE_DIR：""＝技能根 / "references"＝子目录）。
    # 此处**多路径探测**，不再写死根目录——否则一旦目录重构，本门禁会因找不到文件返回 NEED_EXTERNAL，
    # 而 run_as_hook 只拦 FAIL → **fail-closed 门禁静默失效**（正是元教训5「取证器静默失真」的形态）。
    skill_md = os.path.join(skill_root, "SKILL.md")
    inv_md = None
    for cand in (os.path.join(skill_root, "mechanism-inventory-REFERENCE.md"),
                 os.path.join(skill_root, "references", "mechanism-inventory-REFERENCE.md")):
        if os.path.exists(cand):
            inv_md = cand
            break
    if not os.path.exists(skill_md):
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "SKILL.md 缺失（技能根=%s）——**这不是「无孤儿」，是取证通道断裂**：fail-closed 门禁本轮实际未生效。v3.6.113 起判 FAIL（旧版 NEED_EXTERNAL 不阻断＝通道断了静默放行），请先修安装后重跑" % skill_root}
    if inv_md is None:
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "机制清单审计锚在**技能根与 references/ 两处均未找到**（技能根=%s）——这不是「无孤儿」，"
                            "是**取证通道断了**（元教训5）：fail-closed 门禁本轮实际未生效。若刚做过目录重构，"
                            "请核对布局真源 `selfcheck.REFERENCE_DIR` 与文件实际位置是否一致" % skill_root}
    try:
        skill_text = open(skill_md, encoding="utf-8").read()
        inv_text = open(inv_md, encoding="utf-8").read()
    except Exception as e:
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "读取技能文件异常（取证通道断裂，门禁本轮未生效）: %s" % e}

    # 提取 SKILL.md 声明引用的机制载体（*-REFERENCE.md 文件名）
    ref_tokens = re.findall(r"\b([A-Za-z][\w-]*-REFERENCE)\.md\b", skill_text)
    skill_stems = set()
    for t in ref_tokens:
        stem = t[:-len("-REFERENCE")] if t.endswith("-REFERENCE") else t
        skill_stems.add(stem)
    # 元协议（非 REFERENCE.md 文件，特殊项）
    for s in ("meta-programming",):
        if s in skill_text:
            skill_stems.add(s)
    # 排除审计锚自身：SKILL.md 会引用 mechanism-inventory-REFERENCE.md（本清单文件），
    # 它是清单而非机制载体，若纳入比对必成永远的假孤儿。
    skill_stems.discard("mechanism-inventory")

    if not skill_stems:
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "SKILL.md 未检出任何机制载体引用——SKILL.md 正常态必然引用多个 REFERENCE，"
                            "零命中说明**取值通道断了**（正则或文件被改坏），非「无可核验对象」"}

    missing = sorted(s for s in skill_stems if s not in inv_text)
    if missing:
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "以下 SKILL.md 声明的机制载体在 mechanism-inventory-REFERENCE.md（审计锚）中缺席，构成真孤儿，须登记后才能 Stop："
                            + "、".join(missing)}

    # ---- v3.6.172（2026-10-04 批 21）：扩口径 —— 从「只比文件名」扩到「也比闸门与运行纪律块」----
    # 病灶（`审计_四类专项_20261004.md` §二）：本检查此前的对账对象**只有 `*-REFERENCE.md` 文件名一种**
    #   ⇒ ★ 「闸门（G 系列）」与「运行纪律块」这两类机制载体**完全不进视野** ⇒
    #   ★ 台账当时只登记到 G0–G5、且 0 个运行纪律块（而 SKILL 有 G0–G24 ＋ 21 块），
    #   ★ **本检查却返 PASS 并自称「无孤儿、fail-closed 生效」** —— 一条**假绿**（比没有检查更危险）。
    # 补法：把这两类纳入同一套「SKILL 声明 ⊆ 审计锚登记」的判据。
    _orphan = []
    _sk_g = {int(x) for x in re.findall(r"\bG(\d{1,2})\b", skill_text) if int(x) <= 29}
    _iv_g = {int(x) for x in re.findall(r"\bG(\d{1,2})\b", inv_text) if int(x) <= 29}
    _miss_g = sorted(_sk_g - _iv_g)
    if _miss_g:
        _orphan.append("闸门 %s（漏 %d 道）" % ("、".join("G%d" % g for g in _miss_g), len(_miss_g)))
    _sk_blocks = set(re.findall(r"^### ([一二三四五六七八九十]{1,3}) ", skill_text, re.M))
    if _sk_blocks and "运行纪律" not in inv_text:
        _orphan.append("「运行纪律」全部 %d 个块（台账里「运行纪律」四字出现 0 次）" % len(_sk_blocks))
    if _orphan:
        return {"name": "机制清单一致性伴侣检查", "status": FAIL,
                "evidence": "SKILL.md 声明的以下机制载体在审计锚中缺席，构成真孤儿，须登记后才能 Stop："
                            + "；".join(_orphan)
                            + "。★ 注：本检查 v3.6.172 起已把对账口径从「只比 `*-REFERENCE.md` 文件名」"
                              "扩到「也比闸门与运行纪律块」——此前三类中只有文件名被查，"
                              "故台账滞后 40 处却仍返 PASS（假绿）"}
    # 反向：审计锚里出现但 SKILL 已无引用的（陈旧项），仅提示
    inv_refs = re.findall(r"\b([A-Za-z][\w-]*-REFERENCE)\b", inv_text)
    inv_stems = set()
    for t in inv_refs:
        stem = t[:-len("-REFERENCE")] if t.endswith("-REFERENCE") else t
        inv_stems.add(stem)
    ghosts = sorted(s for s in inv_stems if s not in skill_text and s not in ("meta-programming",))
    ev = ("SKILL.md 声明的三类机制载体全部在审计锚中登记，无孤儿（fail-closed 生效）："
          "★ 参考文件 %d 个 ／ ★ 闸门 G0–G%d 共 %d 道 ／ ★ 「运行纪律」%d 块"
          % (len(skill_stems), max(_sk_g) if _sk_g else 0, len(_sk_g), len(_sk_blocks)))
    if ghosts:
        ev += "；审计锚另有 %d 个未在 SKILL 检出的引用（可能陈旧），建议复核：" % len(ghosts) + "、".join(ghosts[:5])
    return {"name": "机制清单一致性伴侣检查", "status": PASS, "evidence": ev}


# ---- 机制执行清单交叉核验伴侣检查（v3.6.78 新增，不计入 11 项可核验）----------------
MANIFEST_TRIGGERS = ["## 现在是什么情况", "## 问题卡在哪个层面", "分析依据",
                     "执行轨迹附录", "🔴 必写"]


def verify_manifest_consistency(art: ExternalArtifacts) -> dict:
    """交付物「机制执行清单」自陈表 ↔ 真实外部痕迹交叉核验（回应「AI 没跑机制用户没发现」）。

    设计动机：光靠 verifier 在 Stop 拦截，用户仍只能在实时对话里"碰巧注意到"。本检查要求实质
    交付物末尾附一张「机制执行清单」自陈表（哪些机制跑了、外部痕迹在哪），并交叉核验其声称能否被
    真实外部痕迹证实——自陈表本身不构成证据，须与 verifier 已有的外部痕迹判定一致，否则即
    "自陈造假"，打回（元教训 3：自陈不可信，须显式落表+可被外部证伪）。

    判定式（元教训 3/4）：只比对"自陈声称"与"外部可检痕迹"是否一致，不接收任何自陈为真。
    适用边界：仅对实质交付物（含 MANIFEST_TRIGGERS）生效；纯微交互无需清单，返回 NEED_EXTERNAL 不阻断。
    缺失清单本身 = 实质交付物拒绝外部核验 = FAIL（fail-closed，阻断 Stop）。
    """
    md = art.deliverable
    is_report = any(t in md for t in MANIFEST_TRIGGERS)
    if not is_report:
        return {"name": "机制执行清单交叉核验", "status": NEED_EXTERNAL,
                "evidence": "非实质交付物，无需机制执行清单"}
    m = re.search(r"##\s*机制执行清单\s*\n(.*?)(?:\n##\s|\Z)", md, re.S)
    if not m:
        return {"name": "机制执行清单交叉核验", "status": FAIL,
                "evidence": "实质交付物未附「机制执行清单」自陈表，无法外部核验机制是否真跑（元教训3：自陈不可信，须显式落表）。请于交付物末尾附机制执行清单"}
    body = m.group(1)
    rows = []
    for line in body.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        rows.append((cells[0], cells[1], cells[2] if len(cells) > 2 else ""))

    def claimed_ran(c):
        return any(k in c for k in ["✅", "PASS", "已跑", "跑", "通过", "✔", "√", "完成"])

    ran = {}
    for name, status, trace in rows:
        if claimed_ran(status):
            ran[name] = trace
    if not ran:
        # v3.6.115 补 #7：清单是**自陈表**，它出现本身就说明"本轮产出过实质交付物"——
        # 全填"未跑"与报告形态自相矛盾（无条件强制下机制三必跑），属**自证造假**，旧版判 NEED_EXTERNAL 是被蒙混的路。
        return {"name": "机制执行清单交叉核验", "status": FAIL,
                "evidence": "机制执行清单存在但**无任何「已跑」行**——清单出现即说明本轮产出过实质交付物，"
                            "而正常情况下必然有机制真跑过（机制三无条件强制）；全「未跑」与报告形态自相矛盾＝"
                            "自陈造假（或机制确实一条没跑＝假落地），判 FAIL 打回"}
    # 机制三：声称已跑须有机制三标记
    if any("机制三" in n or "三方" in n for n in ran):
        if not ("【机制三·触发】" in md or "【机制三·降级为人回路】" in md or "【机制三·场景跳过】" in md):
            return {"name": "机制执行清单交叉核验", "status": FAIL,
                    "evidence": "清单声称机制三已跑，但交付物无任一机制三标记（【机制三·触发】/【降级人回路】/【场景跳过】），自陈造假，打回"}
    # 参考加载：声称已加载须有 tool_log Read 痕迹
    if any("参考" in n for n in ran):
        if art.has_tool_log:
            reads = (art.tool_log or {}).get("calls") or []
            if not reads:
                return {"name": "机制执行清单交叉核验", "status": FAIL,
                        "evidence": "清单声称参考已加载，但 tool_log 无 Read 痕迹，自陈造假，打回"}
    # 清单一致性：声称已核验须伴侣检查真 PASS
    if any("清单" in n or "审计锚" in n for n in ran):
        inv = verify_inventory_consistency()
        if inv.get("status") == FAIL:
            return {"name": "机制执行清单交叉核验", "status": FAIL,
                    "evidence": "清单声称清单一致性已核验，但伴侣检查实际 FAIL：%s" % str(inv.get("evidence", ""))[:120]}
    # 记忆完整性：声称已核验须记忆伴侣真 PASS
    if any("记忆" in n for n in ran):
        mem = verify_memory_companion()
        if mem.get("status") == FAIL:
            return {"name": "机制执行清单交叉核验", "status": FAIL,
                    "evidence": "清单声称记忆完整性已核验，但记忆伴侣检查实际 FAIL：%s" % str(mem.get("evidence", ""))[:120]}
    return {"name": "机制执行清单交叉核验", "status": PASS,
            "evidence": "机制执行清单存在且声称已跑的机制均有对应外部痕迹可证（机制三标记/tool_log/清单一致性/记忆伴侣），无自陈造假"}


if __name__ == "__main__":
    # 最小演示：把交付物 markdown 从文件读入运行
    # ⑤ dry_run 降权（v3.6.91）：--dry-run 跑一次完整审计但结果降权为非权威（authoritative=false）、
    # 退出码恒 0（绝不阻断）。供维护者/用户在本地预览"真跑会是什么判定"，不把预览混同于真实 Stop 门禁
    # （元教训17：判据效力来自被使用——dry-run 结果未被用于拦截，故其效力显式降级）。
    flags = {"--dry-run", "--strict"}
    argv = [a for a in sys.argv[1:] if a not in flags]
    dry_run = ("--dry-run" in sys.argv[1:])
    strict = ("--strict" in sys.argv[1:])
    if len(argv) < 1:
        print("usage: audit_verifier.py <deliverable.md> [tool_log.json] [gate_transcript.json] [--dry-run] [--strict]")
        raise SystemExit(2)
    md = open(argv[0], encoding="utf-8").read()
    art = ExternalArtifacts(deliverable=md)
    if len(argv) > 1:
        art.tool_log = json.load(open(argv[1], encoding="utf-8"))
    if len(argv) > 2:
        art.gate_transcript = json.load(open(argv[2], encoding="utf-8"))
    summary = verify(art)
    summary["mode"] = "dry_run" if dry_run else "enforce"
    summary["authoritative"] = not dry_run
    # 伴侣检查：记忆完整性（不计入 11 项可核验）。挂到 Stop 钩子时，stdout 必须只含一个可解析
    # JSON——run_as_hook.py 用 json.loads(proc.stdout) 读取；若 stdout 出现两个 JSON，解析会抛异常
    # 被静默 continue:True 吞掉，整扇 Stop 门禁失效（元教训3：靠声称通过的审计不是审计）。
    # 故伴侣详情输出到 stderr，stdout 仅保留单一 summary（含 companion 字段）。
    companion = verify_memory_companion(art)
    summary["companion"] = companion
    # v3.6.75：机制清单审计锚一致性伴侣检查（不计入 11 项可核验，但 fail-closed 阻断 Stop）
    companion_inv = verify_inventory_consistency()
    summary["companion_inventory"] = companion_inv
    # v3.6.78：机制执行清单交叉核验伴侣检查（不计入 11 项可核验，fail-closed 阻断 Stop）
    companion_manifest = verify_manifest_consistency(art)
    summary["companion_manifest"] = companion_manifest
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.stderr.write("\n=== 伴侣检查（不计入 11 项可核验）===\n")
    sys.stderr.write(json.dumps(companion, ensure_ascii=False, indent=2) + "\n")
    sys.stderr.write("\n=== 机制清单一致性伴侣检查（fail-closed）===\n")
    sys.stderr.write(json.dumps(companion_inv, ensure_ascii=False, indent=2) + "\n")
    # 退出码（v3.6.97 统一，与 run_as_hook 的阻断语义对齐）：
    #   enforce（默认）＝ 只有 STRUCTURAL 集合的 FAIL 才 exit 1（与 Stop 门禁真正阻断的项一致）；
    #   --strict       ＝ 任一 FAIL 即 exit 1（供人工严格复盘）；
    #   --dry-run      ＝ 预览，恒 exit 0（不阻断）。
    struct_fails = [v for v in summary.get("verdicts", []) if v.get("status") == FAIL and v.get("item") in STRUCTURAL]
    gate_fail = (summary["overall"] == FAIL) if strict else bool(struct_fails)
    if not dry_run and (gate_fail or companion["status"] == FAIL or companion_inv["status"] == FAIL or companion_manifest["status"] == FAIL):
        raise SystemExit(1)
