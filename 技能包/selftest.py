#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unified-matrix 行为回归自测（作者侧，与 CHANGELOG.md 同处：源蒸馏包根，不进五方同步）。

## 为什么有它
第四轮审计的结论：**"改了实现没回头改说法"是本包最大的复发性缺陷**（37 处里 28 处同一根因）。
`selfcheck.py` 的 `chk_stale_claims()` 治"说法"，**本文件治"行为"**——每改一次 `verifier/`，
就跑一遍这里，确认**该拦的还拦得住、不该拦的没误伤**。

## 铁律（写进维护纪律）
**改版本前必过三关：① 机械体检（sync + selfcheck）② 说法同步（stale-claims 自检）③ 行为回归（本文件）。**
三关全绿才发版。

## 用法
    python selftest.py            # 正常跑，全过退 0，有失败退 1
    python selftest.py -v         # 逐步打印

零依赖、只读本包，不改任何文件。
"""
import os
import sys
import json
import tempfile
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))          # 源蒸馏包根（含 verifier/）
sys.path.insert(0, os.path.join(ROOT, "verifier"))
sys.path.insert(0, ROOT)

BASE = """# 测试报告

## 现在是什么情况
摘要先行：核心矛盾是 A（用 interaction-theory 框架投影看的）。

## 信息可靠性声明
用户自述为主。

## 问题卡在哪个层面
卡在 L3。

## 局中各自被什么驱动
你被认可需求驱动。

## 分析依据
| 报告章节 | 建立在什么之上 | 说明 |
|---|---|---|
| 现在是什么情况 | interaction-theory 框架 | 交互拓扑投影 |
| 信息可靠性声明 | 通用推理 | — |
| 问题卡在哪个层面 | 通用推理 | — |
| 局中各自被什么驱动 | 通用推理 | — |

【结论状态：已确认】核心矛盾是 A，建议方向为 B。

## 执行轨迹附录
| # | 项 | 判定 |
|---|---|---|
| 1 | L1-O 闸门 | PASS |
| 2 | 本质假设 | 假设：权力分配问题 |
| 3 | 核心框架投影 | 框架投影：interaction-theory |
| 4 | 充分性检查 | 充分性：方向收敛 PASS／盲区 PASS／矛盾 PASS |
| 5 | 必可然/必不可然 | 必可然 □(G→◇M)；必不可然 □(S→¬◇O) |
| 6 | 对抗性校验 | 如果诊断错了，最可能错在「对方安全感驱动」 |
| 7 | 双路径推演 | 肯定性路径：…；否定性路径：…；交叉验证：一致 |

[L3-参考加载]
按需候选：business-REFERENCE 未命中；meta-leap-REFERENCE 未命中；practice-toolkit-REFERENCE 未命中；youth-decision-guide-REFERENCE 未命中；today-bagua-REFERENCE 未命中；today-bagua-64gua-REFERENCE 未命中；cognitive-capability-REFERENCE 未命中。

## 审计标记
[本次分析：关键步骤已完成]
未能核验项：情感共鸣校准、双轴判断、叙事压力测试（本轮未触发，未核）
闸门问答转录：未发生

## 反馈提示
觉得哪里不对，直接说「帮我反馈」。

## 机制执行清单
| 机制 | 状态 | 外部痕迹 |
|---|---|---|
| 机制三 | 已跑 | 【机制三·触发】 |
"""


def _hook_blocks(text):
    """把一段文本喂给 Stop 门禁（`run_as_hook.py`），返回它是否**阻断**（continue == False）。

    用于验 v3.6.121 的 A1 堵法：**无标记的长结构化文本**也会被拦下（旧版只警示＝改标题即可绕开整扇门禁）。
    实现说明：**用子进程**跑，而不是进程内 mock stdout——门禁模块在导入时会做
    `sys.stdout.reconfigure(...)`，进程内被 StringIO 顶替会让它抛异常并被自己的 fail-open 兜住
    （表现为"静默放行"，正是本包要防的那种失真）。子进程方式同时更贴近真实调用路径。
    """
    import subprocess
    import tempfile as _tf
    hook = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verifier", "run_as_hook.py")
    if not os.path.exists(hook):
        return None
    try:
        r = subprocess.run([sys.executable, hook],
                           input=json.dumps({"last_assistant_message": text}),
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=_tf.gettempdir(), timeout=120)
    except Exception:
        return None
    out = (r.stdout or "").strip()
    if not out:
        return None
    try:
        return json.loads(out.split("\n")[0]).get("continue", True) is False
    except Exception:
        return None


def build_cases(av):
    """返回 [(用例名, 实际通过?)][……] —— 每条都在验一个"该拦/不该拦"的行为。"""
    C = []

    # 正向用例要带 tool_log：项 10 在「hook 已接线却没轨迹」时会正确判 FAIL（取证通道断裂），
    # 故正向样本必须给出"10 个 default-on 都 Read 过"的外部痕迹，才是在验行为而非验环境。
    DEFAULT_ON = ["cognitive-thinking", "interaction-theory", "meta-matrix", "civilization-crisis",
                  "love-ontology", "self-referential-dynamics", "social-finance", "vt-gaming",
                  "dialectical-realization", "interaction-diagnosis"]
    TL_OK = {"turn_tools": ["Skill", "Read"],
             "calls": [{"tool": "Read", "path": "references/%s-REFERENCE.md" % r} for r in DEFAULT_ON]}

    def V(md, tl=None):
        s = av.verify(av.ExternalArtifacts(deliverable=md, tool_log=tl))
        return {v["item"]: v["status"] for v in s["verdicts"]}

    g = V(BASE, TL_OK)
    C.append(("正向·6 项结构层应 PASS", all(g.get(i) == "PASS" for i in (3, 4, 5, 6, 7, 17))))
    C.append(("正向·项 1 不误判", g.get(1) != "FAIL"))
    C.append(("正向·项 9 不误判", g.get(9) != "FAIL"))
    C.append(("正向·项 10 不误判", g.get(10) != "FAIL"))
    C.append(("正向·项 11 不误判", g.get(11) != "FAIL"))
    C.append(("正向·项 13 不误判", g.get(13) != "FAIL"))

    C.append(("项 1·实质交付物缺「执行轨迹附录」→FAIL", V(BASE.replace("## 执行轨迹附录", "## 别的"))[1] == "FAIL"))
    C.append(("项 10·缺 [L3-参考加载] 清单节→FAIL",
              V(BASE.replace("[L3-参考加载]", "（无）"))[10] == "FAIL"))
    C.append(("项 10·清单「按需候选」栏漏登记→FAIL",
              V(BASE.replace("按需候选：business-REFERENCE 未命中；meta-leap-REFERENCE 未命中"
                             "；practice-toolkit-REFERENCE 未命中；youth-decision-guide-REFERENCE 未命中"
                             "；today-bagua-REFERENCE 未命中；today-bagua-64gua-REFERENCE 未命中"
                             "；cognitive-capability-REFERENCE 未命中。", "按需候选：已扫。"))[10] == "FAIL"))
    C.append(("项 11·缺「分析依据」整节→FAIL", V(BASE.replace("## 分析依据", "## 别节"))[11] == "FAIL"))
    C.append(("项 11·表未覆盖 🔴 必写节→FAIL",
              V(BASE.replace("| 局中各自被什么驱动 | 通用推理 | — |", "| 别的 | 通用推理 | — |"))[11] == "FAIL"))
    C.append(("项 11·申报框架但无 Read 痕迹（张冠李戴）→FAIL",
              V(BASE.replace("| 现在是什么情况 | 通用推理 | — |", "| 现在是什么情况 | interaction-theory 框架 | x |"),
                tl={"calls": [{"tool": "Read", "path": "z/cognitive-thinking-REFERENCE.md"}]})[11] == "FAIL"))
    C.append(("项 13·问责场景缺「事前验尸」→FAIL",
              V(BASE + "\n## 责任分析\n该追责，责任归属要明确。\n")[13] == "FAIL"))
    C.append(("项 15·低密度材料缺双轴外化行→FAIL",
              V(BASE + "\n## 材料\n以他的口头回忆与单源叙述为主。\n")[15] == "FAIL"))
    C.append(("项 16·自洽叙事缺压力测试行→FAIL",
              V(BASE + "\n## 分析\n这是一套自洽叙事：因为他重视家庭。\n")[16] == "FAIL"))
    C.append(("项 8·自陈情绪场景却无安抚信号→FAIL",
              V(BASE + "\n## 补充\n本轮情绪重，用户处于焦虑态。\n")[8] == "FAIL"))
    C.append(("项 9·实质交付物缺审计标记节→FAIL",
              V(BASE.replace("## 审计标记", "## X").replace("## 反馈提示", "## Y"))[9] == "FAIL"))
    # v3.6.119：审计标记节须写明「未能核验项」（"我没核到"≠"我核过没问题"）
    C.append(("项 9·审计标记未写「未能核验项」→FAIL",
              V(BASE.replace("未能核验项：情感共鸣校准、双轴判断、叙事压力测试（本轮未触发，未核）", "（略）"))[9] == "FAIL"))
    C.append(("项 9·写了「未能核验项」→不误判",
              V(BASE.replace("未能核验项：情感共鸣校准、双轴判断、叙事压力测试（本轮未触发，未核）",
                             "未能核验项：项 3 本质剥离（本轮无附录可证，已移交你自己判断）"))[9] != "FAIL"))
    # v3.6.123（A7：套话兜底）——「未能核验项：无」会被审计自己的结果反证
    C.append(("A7·明明有核不了的项却写「未能核验项：无」→FAIL（与审计结果自相矛盾）",
              V(BASE.replace("未能核验项：情感共鸣校准、双轴判断、叙事压力测试（本轮未触发，未核）",
                             "未能核验项：无"))[9] == "FAIL"))
    C.append(("A7·如实写出核不了的项→不误判", V(BASE)[9] != "FAIL"))
    C.append(("A7·结构层有 FAIL 却标「已确认」→WARN（不阻断——双层 6 项按架构不单独阻断，v3.6.126 修正）",
              V(BASE.replace("| 3 | 核心框架投影 | 框架投影：interaction-theory |",
                             "| 3 | 核心框架投影 | 框架投影：— |"))[12] == "WARN"))
    C.append(("终审·项 11 不再误伤「写真实来源名」（无「框架」二字也算申报，v3.6.126 修正）",
              V(BASE.replace("| 现在是什么情况 | interaction-theory 框架 | 交互拓扑投影 |",
                             "| 现在是什么情况 | interaction-theory | 交互拓扑投影 |"))[11] != "FAIL"))
    # v3.6.120：四值「结论状态」——完整报告缺标即缺陷；标「卡住」必须接动作
    C.append(("项 12·完整报告缺「结论状态」→FAIL",
              V(BASE.replace("【结论状态：已确认】核心矛盾是 A，建议方向为 B。", "（略）"))[12] == "FAIL"))
    C.append(("项 12·标了「结论状态」→不误判", V(BASE)[12] != "FAIL"))
    C.append(("项 13·标「卡住／推不拢」却无动作→FAIL",
              V(BASE.replace("【结论状态：已确认】核心矛盾是 A，建议方向为 B。",
                             "【结论状态：此处推不拢】两个判断互相咬住。"))[13] == "FAIL"))
    C.append(("项 13·标「卡住」并如实声明→不误判",
              V(BASE.replace("【结论状态：已确认】核心矛盾是 A，建议方向为 B。",
                             "【结论状态：此处推不拢】两个判断互相咬住——**如实声明未解决**，保留争议。"))[13] != "FAIL"))
    # v3.6.121（元教训20：低成本分支必被执行）——堵"最省的那条路"
    C.append(("项 12·缺「闸门问答转录」且未声明「未发生」→FAIL（旧版：不写即 PASS）",
              V(BASE.replace("闸门问答转录：未发生\n", ""))[12] == "FAIL"))
    C.append(("项 12·写了「闸门问答转录：未发生」→不误判",
              V(BASE)[12] != "FAIL"))
    C.append(("项 11·完整报告全填「通用推理」→FAIL（旧版：claimed=[] 直接放行）",
              V(BASE.replace("| 现在是什么情况 | interaction-theory 框架 | 交互拓扑投影 |",
                             "| 现在是什么情况 | 通用推理 | — |"))[11] == "FAIL"))
    C.append(("项 11·申报了框架→不误判", V(BASE)[11] != "FAIL"))
    # A1：无标记的长结构化文本 + 结构性 FAIL ⇒ hook 须阻断（旧版只警示）
    # 注意长度须 >1500 字（弱判据门槛），否则会被判成"普通对话"而不审计。
    _long = ("## 诊断结论\n" + "这是一段足够长的分析文字，用于验证弱判据门槛。" * 60 +
             "\n## 分析过程\n" + "推演过程说明。" * 60 +
             "\n## 结论\n" + "结论说明。" * 60 +
             "\n## 补充\n" + "补充说明。" * 60)
    C.append(("A1·无标记长文本 + 结构性 FAIL ⇒ hook 阻断（旧版：改标题即绕开整扇门禁）",
              _hook_blocks(_long)))
    C.append(("A1·普通短对话 ⇒ hook 不阻断（不误伤）", not _hook_blocks("好的，我明白了。")))
    # v3.6.122（元教训20 P2）——用"反证"替代"声明"
    C.append(("A2·含必写节却声明「场景跳过＝纯工具直出」→FAIL（形态与场景矛盾）",
              V(BASE.replace("| 机制三 | 已跑 | 【机制三·触发】 |",
                             "| 机制三 | 已跑 | 【机制三·场景跳过】<纯工具直出> |"))[14] == "FAIL"))
    C.append(("A4·引用用户材料却无双轴外化行→FAIL（不看触发词，看你用了什么）",
              V(BASE.replace("用户自述为主。", "你说「他总是不回我」，他告诉你那是忙。"))[15] == "FAIL"))
    C.append(("A5·附录条目贴占位（「框架投影：—」）→FAIL（结构层须有最小实质）",
              V(BASE.replace("| 3 | 核心框架投影 | 框架投影：interaction-theory |",
                             "| 3 | 核心框架投影 | 框架投影：— |"))[4] == "FAIL"))
    C.append(("A5·附录条目有实质内容→不误判", V(BASE)[4] != "FAIL"))
    # v3.6.123（A8：元伦理 6 项"零代码"里可反证的部分）——推荐动作 ↔ 不可逆性锚定
    C.append(("A8·给了推荐动作却无任何可逆性表述→WARN（不沉默、不阻断）",
              V(BASE.replace("【结论状态：已确认】核心矛盾是 A，建议方向为 B。",
                                     "【结论状态：已确认】核心矛盾是 A。建议你先找他谈一次。"))[8] == "WARN"))
    # v3.6.124：五处内容补充的**静态防误删**断言（作者侧回归——防后续编辑把它们删掉或改坏）
    _PINS = [
        ("civilization-crisis-REFERENCE.md", ["欲望的工程师", "系统的不可见性", "三者指向同一件事"]),
        ("dialectical-realization-REFERENCE.md", ["（癌变子系统", "正实现系统中的反实现子系统"]),
        ("vt-gaming-REFERENCE.md", ["四个临界点须同时满足", "失效临界点", "破局四条件", "尚未被行动坐实",
                                      "四种策略组合的收益结构", "各自选了更安全的那个策略"]),
        ("practice-toolkit-REFERENCE.md", ["最小杠杆干预四步法", "向上看", "向下看", "只归因、不拆解",
                                            "AI 协作六步循环法", "警惕平均", "抗改变恐惧四策略", "72 小时内可执行"]),
        ("social-finance-REFERENCE.md", ["平台使用数据", "社会高效运转", "社会崩溃"]),
        ("cognitive-thinking-REFERENCE.md", ["调度四问", "兜底的那一问"]),
        ("meta-matrix-REFERENCE.md", ["三个模型的分工", "什么时候切哪个核"]),
    ]
    _miss = []
    for _fn, _keys in _PINS:
        _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "references", _fn)
        try:
            _t = open(_p, encoding="utf-8", errors="replace").read()
        except Exception:
            _miss.append("%s(读不到)" % _fn)
            continue
        for _k in _keys:
            if _k not in _t:
                _miss.append("%s→缺「%s」" % (_fn, _k))
    _skillp = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "SKILL.md"), encoding="utf-8", errors="replace").read()
    _badlabels = [k for k in ("创造维度**（CEO", "治理维度**（CFO", "经营维度**（CTO") if k in _skillp]
    C.append(("v3.6.125·三模型视角标签不再错位（治理=CEO／经营=CFO／创造=CTO）", not _badlabels))
    if _badlabels:
        print("  [标签错位] " + "；".join(_badlabels))
    C.append(("v3.6.124-125·七处内容补充未被误删（静态防回归：齐杰拉三特征／退实现判据／VT 门槛与收益结构／破局条件／杠杆四步／AI 协作六步／抗改变四策略／注意力维度／制度×信用四象限／调度四问／三模型分工）",
              not _miss))
    if _miss:
        print("  [pin 缺失] " + "；".join(_miss))

    p = av.verify_purity_companion
    C.append(("纯净性·工具性尾巴→FAIL",
              p(av.ExternalArtifacts(
                  deliverable=BASE + "\n（本次诊断触发了架构反馈，已写入本地文件xxx）如需发送给开发者，你可手动发送。\n",
                  tool_log={"user_msgs": ["写个报告"]}))["status"] == "FAIL"))
    C.append(("纯净性·泛词→WARN（不误判为 FAIL）",
              p(av.ExternalArtifacts(
                  deliverable=BASE.replace("（用 interaction-theory 框架投影看的）。",
                                           "（用 interaction-theory 框架投影看的）。本文档版本号 v1。"),
                  tool_log={"user_msgs": ["写个报告"]}))["status"] == "WARN"))
    C.append(("纯净性·无触发条件→NEED_EXTERNAL（不判违规）",
              p(av.ExternalArtifacts(deliverable=BASE, tool_log={"user_msgs": ["随便聊聊"]}))["status"] == "NEED_EXTERNAL"))

    co = "续接：上一轮停在 D。\n" + BASE
    C.append(("续接轮·无 Skill 二次调用痕迹→FAIL",
              V(co, tl={"turn_tools": ["Read", "Bash"], "calls": []})[1] == "FAIL"))
    C.append(("续接轮·有 Skill 痕迹→不误判",
              V(co, tl={"turn_tools": ["Skill", "Read"], "calls": []})[1] != "FAIL"))
    C.append(("未声明续接→不受二次调用约束",
              V(BASE, tl={"turn_tools": ["Read"], "calls": []})[1] != "FAIL"))

    C.append(("机制清单·存在却零「已跑」行→FAIL",
              av.verify_manifest_consistency(av.ExternalArtifacts(
                  deliverable=BASE.replace("| 机制三 | 已跑 | 【机制三·触发】 |", "| 机制三 | 未跑 | — |"))
              ).get("status") == "FAIL"))
    C.append(("记忆伴侣·自陈写了记忆却无 ledger→FAIL",
              av.verify_memory_companion(av.ExternalArtifacts(
                  deliverable=BASE + "\nMEMORY_LEDGER 已落账。\n")).get("status") == "FAIL"))
    C.append(("记忆伴侣·未自陈记忆→不误判",
              av.verify_memory_companion(av.ExternalArtifacts(deliverable=BASE)).get("status") != "FAIL"))
    return C


def main():
    verbose = "-v" in sys.argv
    cwd = os.getcwd()
    os.chdir(tempfile.gettempdir())          # 落在 tmp，避免碰到真实 memory/ledger.jsonl
    try:
        import audit_verifier as av
    except Exception:
        print("❌ 无法导入 verifier/audit_verifier.py（本脚本须放在源蒸馏包根，与 verifier/ 同级）")
        print(traceback.format_exc())
        return 2
    try:
        cases = build_cases(av)
    except Exception:
        print("❌ 用例构造失败：")
        print(traceback.format_exc())
        return 2
    finally:
        os.chdir(cwd)

    bad = []
    for name, ok in cases:
        if verbose or not ok:
            print(("  ✅ " if ok else "  ❌ ") + name)
        if not ok:
            bad.append(name)
    print("-" * 64)
    print("行为回归：%d/%d 通过" % (len(cases) - len(bad), len(cases)))
    if bad:
        print("❌ 未通过（说明改动破坏了既有行为，禁止发版）：")
        for b in bad:
            print("   - " + b)
        return 1
    print("✅ 全部通过——该拦的拦得住、不该拦的没误伤")
    return 0


if __name__ == "__main__":
    sys.exit(main())
