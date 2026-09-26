# -*- coding: utf-8 -*-
"""
run_as_hook.py — Stop 门禁「适配器」：把 audit_verifier 接到任意 harness 的「回合结束」事件。

分层（v3.6.80 harness 中立）：
  - T1（任意 harness，含无 hook 的）：core 就是 `audit_verifier.py`，可直接当 CLI 用——
    `python audit_verifier.py <交付物.md> [tool_log.json]`（本文件只是 T2 适配器）。
  - T2（harness 原生支持 hook）：把本文件挂到「停止/回合结束」事件。命令必须用**运行本
    hook 的同一解释器**与**本文件绝对路径**，不得写死用户路径——用 `verifier/setup_hooks.py`
    生成配方。WorkBuddy/CodeBuddy/Claude Code 三者为 hooks.Stop 同源契约；其余 harness
    若无可挂 hook，返回 T1 手动核验。

协议：从 stdin 读 hook payload（JSON）。对于 Stop 事件，payload 含 last_assistant_message
（最终回复全文）。我们把该文本当作交付物，写入临时 .md；若 payload 含 transcript_path，
则从会话轨迹抽取真实 Read 调用记录作为 tool_log，一并发给 audit_verifier 做外部痕迹核验
（参考加载审计依赖此痕迹——元教训 3：以工具日志为权威，不靠自陈）。最后按 WorkBuddy hook
协议向 stdout 返回 JSON：
  - 通过（无结构性 FAIL）：{"continue": true}
  - 结构性 FAIL（项 1/10/11/12/13/14/15/16 任一 FAIL，即 STRUCTURAL 集合）：{"continue": false, "reason": "..."}
      阻断 Stop，把原因回给 Agent 让其补全后重发（对应契约「交付物不得发送」）。
      项 10 = 参考加载审计：工具日志证实 default-on 参考未全被 Read，或按需框架已投影却未 Read 对应 reference（L2099 同责），即打回补读。
  - 非结构性 FAIL（项 2/8/9 及双层项 3/4/5/6/7/17 的结构层）：不阻断，仅把审计结论作为 systemMessage 提示。

安全纪律：任何脚本自身异常一律 return continue:true，绝不因本脚本出错而卡死会话——
「机制清单一致性门禁」（safe_inventory_check）的**真孤儿**（FAIL）会阻断 Stop；
但**门禁自身异常**（ENV_ERROR，verifier 未载入/输出不可解析）**已改 fail-open + 显式告警 + 落台账**
（v3.6.99；治"环境异常锁死"）。v3.6.77 曾定为 fail-closed，v3.6.99 回退为可见的放行。
如需把门禁升级为「任一 FAIL 即阻断」，把下方 BLOCK_ON_ANY_FAIL 改为 True。
"""
import sys, os, re, json, tempfile, subprocess, datetime
# harness 中立：stdout/stderr 强制 UTF-8。中文 Windows 上 hook 的 stdout 若为 cp936，
# 输出含 emoji/特殊符号的 systemMessage 会 UnicodeEncodeError 导致无 JSON 输出——统一重配。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import audit_verifier as _av
except Exception:
    _av = None

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFIER = os.path.join(HERE, "audit_verifier.py")
# v3.6.80 harness 中立：绝不硬编码解释器路径。用当前运行 hook 的解释器本身（任何
# harness 调用本脚本时都是一个 python 进程），换机器/换 harness 都不再因路径不存在而静默失效。
PY = sys.executable or "python3"


def _audit_ledger_path():
    """审计台账落点（harness 中立）：env UM_AUDIT_LEDGER ＞ <cwd>/memory/audit.jsonl ＞ 旧 ~/.workbuddy/。"""
    env = os.environ.get("UM_AUDIT_LEDGER")
    if env:
        return env
    cwd_mem = os.path.join(os.getcwd(), "memory")
    if os.path.isdir(cwd_mem):
        return os.path.join(cwd_mem, "audit.jsonl")
    return os.path.join(os.path.expanduser("~"), ".workbuddy", "unified_matrix_audit.jsonl")

# 结构性门禁项（缺失即阻断发送）。其余项仅提示。
# v3.6.40：项 10（参考加载审计）纳入结构性——default-on 参考未真被 Read 即打回补读，
# 闭环「参考压根没被调用」根因（元教训 3：以工具日志为权威痕迹，非自陈）。
# v3.6.97：从 audit_verifier 导入（单一真源），避免两处硬编码漂移；_av 不可用时回退硬编码。
STRUCTURAL = getattr(_av, "STRUCTURAL", None) or {1, 11, 12, 10, 14, 13, 15, 16}
# v3.6.46：项 14（机制三 落地一致性审计）纳入结构性——标记【机制三·触发】却无【独立子 agent 验证】
# 痕迹即机制三 假落地，打回补做三方鉴证（元教训 3：三方鉴证须有外部可检的 agent 返回原文，非自陈）。
# 初版保守：仅结构性项阻断。改为 True 则任一 FAIL 均阻断。
BLOCK_ON_ANY_FAIL = False

REPORT_MARKERS = [
    "## 现在是什么情况", "## 问题卡在哪个层面", "分析依据",
    "执行轨迹附录", "🔴 必写",
]


def extract_text(payload):
    """Stop 事件的「最终回复全文」。v3.6.80 harness 中立：不同 harness 字段名不同，
    逐个尝试已知命名（WorkBuddy/CodeBuddy=last_assistant_message，Claude Code 同源，
    其余 harness 常见 message/response/text/output/content）。取不到就返回 ""，
    下游按「非报告」放行——绝不因字段名不符而误拦。"""
    if not isinstance(payload, dict):
        return ""
    for k in ("last_assistant_message", "lastAssistantMessage", "assistant_message",
              "assistantMessage", "message", "response", "text", "output", "content"):
        v = payload.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def extract_tool_log(payload):
    """从会话轨迹（transcript_path）抽取外部痕迹，作为审计权威依据。

    抽两类（v3.6.85 起）：
      ① calls      —— 全部 Read 调用记录（供审计项 10 核验参考文件是否真被读）；
      ② turn_tools —— **本轮**（最后一条 user 消息之后）调用过的工具名 + user_msgs 计数，
                      供审计项 1 核验 v3.6.58 主铁律「续接轮须二次调用 Skill」。
                      这是**外部痕迹**，不是 agent 自陈——正是 v3.6.83 复盘所指「D 链声称闭合
                      却无产物」的补法：把可核验的部分真正核起来。

    仅当 payload 提供 transcript_path 且文件可读时返回 tool_log；否则返回 None
    （audit_verifier 据此走 NEED_EXTERNAL 分支，不阻断）。任何异常都返回 None——
    安全纪律：绝不因抽取失败而误拦或卡死。
    """
    tp = payload.get("transcript_path")
    if not tp or not os.path.exists(tp):
        return None
    reads = []
    turn_tools = []
    user_msgs = 0

    def walk(o):
        if isinstance(o, dict):
            if (o.get("name") == "Read" or o.get("tool") == "Read"):
                # v3.6.85 修复：本 harness 的轨迹把工具入参放在 **arguments**（不是 input）。
                # 旧实现只找 input/file_path → **从来抓不到任何 Read 痕迹**（实测 0 条），
                # 致审计项 10「参考加载硬门禁」自 v3.6.40 起从未真正生效（恒走 NEED_EXTERNAL）。
                inp = o.get("arguments") or o.get("input") or {}
                if isinstance(inp, str):
                    try:
                        inp = json.loads(inp)
                    except Exception:
                        inp = {}
                if not isinstance(inp, dict):
                    inp = {}
                fp = (inp.get("file_path") or inp.get("path") or inp.get("target")
                      or o.get("file_path") or o.get("path"))
                if fp:
                    reads.append(str(fp))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    try:
        with open(tp, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                # 预筛：无关行直接跳过，不 json.loads（轨迹可达百 MB，显著降耗）
                if ('"function_call"' not in line and '"role"' not in line
                        and '"Read"' not in line):
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                msg = rec.get("message")
                role = rec.get("role") or (msg.get("role") if isinstance(msg, dict) else None)
                if role == "user":
                    user_msgs += 1
                    turn_tools = []          # 新用户消息 = 新一轮开始（v3.6.85：为本轮切分）
                if rec.get("type") == "function_call":
                    nm = rec.get("name")
                    if nm:
                        turn_tools.append(nm)
                if '"Read"' in line:
                    walk(rec)
    except Exception:
        return None
    if not reads and not turn_tools:
        return None
    return {"calls": [{"name": "Read", "file_path": p} for p in reads],
            "turn_tools": turn_tools, "user_msgs": user_msgs}


def classify_text(text):
    """v3.6.97：区分「报告类」判据的强弱，修正「不写标记就绕开整扇门禁」的结构性漏洞（守元教训 3）。
    返回 (kind, how)：kind ∈ {'report','chat'}；how ∈ {'marker','heuristic',None}。
      - marker   ：命中 REPORT_MARKERS → **强判据**，审计出结构性 FAIL 时**可阻断**；
      - heuristic：无标记但「长文本 ≥1500 字 + ≥3 个二级标题 + 含分析关键词」→ **弱判据**，
                   仍审计但**只警示不阻断**（防「长对话被误判为报告而误拦」）；
      - chat     ：普通对话，不审计。"""
    if any(m in text for m in REPORT_MARKERS):
        return "report", "marker"
    # v3.6.121：小标题计数改用**行首锚定**——旧版 `text.count("\n## ")` 会漏掉**开头就是 `## `**
    # 的那一节（少算一个），使"长报告"更容易掉进"不审计"档＝又一条便宜的旁路（守元教训20）。
    _n_h2 = len(re.findall(r"(?m)^##\s", text))
    if (len(text) >= 1500 and _n_h2 >= 3
            and any(h in text for h in ("诊断", "分析依据", "本质假设", "推演", "结论"))):
        return "report", "heuristic"
    return "chat", None


def is_report_like(text):
    return classify_text(text)[0] == "report"


def safe_inventory_check():
    """机制清单审计锚一致性门禁（每次 Stop 必跑）。

    读磁盘上的 SKILL.md 与 mechanism-inventory-REFERENCE.md，核对两者机制声明一致；
    任一 SKILL 引用在锚中缺席 = **真孤儿 → FAIL（fail-closed，阻断 Stop）**。
    v3.6.99 修订（治「门禁自伤」）：**本门禁自身跑不起来**（audit_verifier 未载入 / 运行异常）
    → 返回 **ENV_ERROR**（不阻断），由 main 统一 fail-open + 显式告警 + 落台账。
    理由：v3.6.77 曾把「门禁自身坏」也判 FAIL 阻断——但那会让用户环境一旦异常（Python 版本错 /
    文件被改坏 / REFERENCE 改名）就**每轮 Stop 全阻断**，且报错藏在内部 JSON、用户无从修。
    「可见的放行」优于「不可修的阻断」（守元教训6：门禁不得自伤）；异常仍显式暴露，非静默。
    """
    if _av is None:
        return {"status": "ENV_ERROR",
                "evidence": "清单一致性门禁自身无法运行：audit_verifier 未载入（请检查 verifier 模块是否可导入）"}
    try:
        return _av.verify_inventory_consistency()
    except Exception as e:
        return {"status": "ENV_ERROR",
                "evidence": "清单一致性门禁运行异常：%s" % e}


def write_audit_ledger(text, inv, result, is_report, env_error=None):
    """v3.6.78：每次 Stop 把各强制机制+外部痕迹状态追加写入持久审计台账（用户可回溯查看哪些机制真跑了）。

    判定来自 verifier 的外部痕迹（17 项 verdicts / 伴侣检查），非 agent 自陈。
    仅当（报告类）或（任一 FAIL）或（门禁自身异常）才落盘，避免普通对话噪音。
    v3.6.99：增 env_error 字段——门禁自身异常的轮次也落盘（异常可见、可回溯，弥补 fail-open 的"放行"）。
    安全纪律：绝不抛异常、绝不阻断 Stop（纯记录，门禁逻辑在别处）。
    """
    try:
        rec = {
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "is_report_like": bool(is_report),
            "deliverable_head": (text or "")[:120],
            "inventory": inv.get("status") if isinstance(inv, dict) else None,
            "memory": None,
            "manifest": None,
            "jizhi_san": None,
            "ref_load": None,
            "overall": None,
            "env_error": env_error,
        }
        if isinstance(result, dict):
            rec["memory"] = (result.get("companion") or {}).get("status")
            rec["manifest"] = (result.get("companion_manifest") or {}).get("status")
            rec["overall"] = "FAIL" if result.get("fail", 0) > 0 else "PASS"
            for v in result.get("verdicts", []):
                if v.get("item") == 14:
                    rec["jizhi_san"] = v.get("status")
                if v.get("item") == 10:
                    rec["ref_load"] = v.get("status")
        if is_report or rec["inventory"] == "FAIL" or rec["manifest"] == "FAIL" or rec["overall"] == "FAIL" or env_error:
            p = _audit_ledger_path()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


# v3.6.119：把「下一步怎么修」变成提示的一部分。
# 缘起（TRACE 评测 R 异常处理/稳定性 双 4.5：「偶尔遇到意外情况时提示可以再明确一点」）：
# 旧版 `fmt` 只给「项N 名称 [FAIL]」——用户知道**哪项没过**、却不知道**要改什么**。
# 下面给每项一句**可操作修法**（人话）；未列出的项回落到通用提示。
FIX_HINTS = {
    1: "补齐「执行轨迹附录」🔴 必写节（首行须是闸门判定行，不能拿工序清单顶替）",
    2: "补「现在是什么情况」节——五字诀诊断要有落点",
    3: "在附录里显式写出「本质假设」一句话",
    4: "在附录登记本轮投影的框架，并确保每个框架都有非空产出",
    5: "补充分性三条件的逐项判定（方向收敛／盲区互盖／矛盾可解释）",
    6: "补必可然/必不可然的判定记录（□(G→◇M) 与 □(S→¬◇O)）",
    7: "补一句「如果诊断错了，最可能错在<某假设>」",
    8: "补安抚／可逆性锚定（先接住感受，再给判断）",
    9: "补 `## 审计标记` 与 `## 反馈提示` 两节；有核不了的项时，在审计标记里写明是哪几项",
    10: "补 `[L3-参考加载]` 清单（10 个 default-on + 7 个按需候选逐行登记），并真的去 Read",
    11: "补「分析依据」表：覆盖 4 个常驻必写节，且表里申报的框架要和真读过的参考对得上",
    12: "补 4 个常驻 🔴 必写节（每一节都要能指认在正文第几节）",
    13: "补「事前验尸」≥3 条死因段（问责场景必做）",
    14: "按机制三起子 agent 并附返回原文；起不了就显式写降级原因（≥10 字且点明受限对象）",
    15: "补「材料双轴判断」外化行，以及配套的前置具象化探针",
    16: "补「叙事压力测试」行 + 「竞争假设非结论」标注",
    17: "补双路径推演与交叉验证的可指认记录",
    "manifest": "让清单里的「已跑」行与真实痕迹对得上（或补回真跑过的机制）",
    "purity": "擦掉交付物里的工具性尾巴（「已写入本地文件」「如需发送给开发者」那一类）",
}
_GENERIC_FIX = "按该项证据里的「打回…」提示改，改完重跑"


def fmt(v):
    it = v.get("item")
    hint = FIX_HINTS.get(it) or _GENERIC_FIX
    return "项%s %s [%s] → **怎么修**：%s" % (it, v.get("name"), v.get("status"), hint)


def _env_streak_path():
    """门禁自身异常的连续轮次计数落点（fail-open，绝不抛异常）。"""
    cwd_mem = os.path.join(os.getcwd(), "memory")
    base = cwd_mem if os.path.isdir(cwd_mem) else os.path.expanduser("~")
    return os.path.join(base, ".um_hook_env.json")


def _env_bump_and_msg(reason):
    """v3.6.99：门禁自身异常时的 fail-open 收口——计数连续异常轮次，返回用户可见告警（绝不阻断）。

    「可见的放行」优于「不可修的阻断」：异常轮照常放行，但每轮显式告警；连续 ≥3 轮时升级提示体检。
    """
    streak = 0
    p = _env_streak_path()
    try:
        if os.path.isfile(p):
            streak = int(json.load(open(p, encoding="utf-8")).get("streak", 0))
    except Exception:
        streak = 0
    streak += 1
    try:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"streak": streak,
                       "last": datetime.datetime.now().isoformat(timespec="seconds"),
                       "reason": str(reason)[:200]}, f, ensure_ascii=False)
    except Exception:
        pass
    msg = "⚠️ unified-matrix 门禁自身异常，本轮已放行（非内容 FAIL）：%s" % reason
    # v3.6.119（治 TRACE R「意外情况提示可以更明确」）：第 1 轮就给出**可操作的两条出路**，
    # 而不是只说"异常了"。用户不必懂门禁是什么，也能自己决定下一步。
    msg += ("；这不影响你这次的使用，你只需要选一个：① **继续用**（多数情况够了）；"
            "② 想修的话跑 `python verifier/selfcheck.py` 体检（照提示做即可）")
    if streak >= 3:
        msg += "；已连续 %d 轮异常——**建议现在就跑上面②那条命令**，照它的提示修；修不了也不影响核心功能" % streak
    return msg


def main():
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except Exception:
        print(json.dumps({"continue": True}))
        return
    text = extract_text(payload)
    # v3.6.75 起：机制清单审计锚一致性门禁（每次 Stop 必跑，先于交付物形态判定）
    # v3.6.99：拆两态——真孤儿（FAIL）仍硬阻断；门禁自身异常（ENV_ERROR）改 fail-open + 告警（治门禁自伤）
    env_bad = None
    inv = safe_inventory_check()
    if inv.get("status") == "FAIL":
        print(json.dumps({"continue": False,
                          "reason": "unified-matrix 机制清单一致性门禁未通过（fail-closed，SKILL 引用在锚中缺席＝真孤儿）：%s" % str(inv.get("evidence", ""))[:400]}))
        return
    if inv.get("status") == "ENV_ERROR":
        env_bad = str(inv.get("evidence", ""))[:300]
    kind, how = classify_text(text) if text else ("chat", None)
    if kind != "report":
        # 普通对话回复，不是结构化报告，不门禁
        write_audit_ledger(text, inv, None, False, env_error=env_bad)
        print(json.dumps({"continue": True, **({"systemMessage": _env_bump_and_msg(env_bad)} if env_bad else {})}))
        return
    tmp = None
    tl_tmp = None
    try:
        tf = tempfile.NamedTemporaryFile(suffix=".md", delete=False)
        tf.write(text.encode("utf-8"))
        tf.close()
        tmp = tf.name
        # 抽取真实 Read 痕迹作为 tool_log（无则 None，审计走 NEED_EXTERNAL 不阻断）
        tool_log = extract_tool_log(payload)
        verifier_args = [PY, VERIFIER, tmp]
        if tool_log is not None:
            tlf = tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w", encoding="utf-8")
            json.dump(tool_log, tlf, ensure_ascii=False)
            tlf.close()
            tl_tmp = tlf.name
            verifier_args.append(tl_tmp)
        proc = subprocess.run(verifier_args, capture_output=True, text=True, timeout=30)
        # stdout 已约定为单一 JSON（伴侣详情走 stderr）。解析失败＝验证器契约破坏。
        # v3.6.99：改判 ENV_ERROR（fail-open + 告警 + 落台账）——旧版 fail-closed 会在环境异常时
        # 每轮阻断且用户无从修；「可见的放行」优于「不可修的阻断」（守元教训6）。
        try:
            result = json.loads(proc.stdout)
        except Exception as e:
            reason = "验证器输出不可解析（可能环境异常）：%s" % e
            write_audit_ledger(text, inv, None, True, env_error=reason)
            print(json.dumps({"continue": True, "systemMessage": _env_bump_and_msg(reason)}))
            return
    except Exception as e:
        print(json.dumps({"continue": True, "systemMessage": "verifier 运行异常：%s" % e}))
        return
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except Exception:
                pass
        if tl_tmp and os.path.exists(tl_tmp):
            try:
                os.unlink(tl_tmp)
            except Exception:
                pass

    verdicts = result.get("verdicts", [])
    fails = [v for v in verdicts if v.get("status") == "FAIL"]
    warns = [v for v in verdicts if v.get("status") == "WARN"]
    block_set = fails if BLOCK_ON_ANY_FAIL else [v for v in fails if v.get("item") in STRUCTURAL]
    # v3.6.78：机制执行清单交叉核验（伴侣）FAIL 也阻断 Stop（元教训3：防自陈造假）
    manifest_inv = (result.get("companion_manifest") or {})
    if manifest_inv.get("status") == "FAIL":
        block_set.append({"item": "manifest", "name": "机制执行清单交叉核验", "status": "FAIL"})
    # v3.6.114：交付物纯净性检查 FAIL 也阻断 Stop——SKILL `:3086` 是 ⛔ 闸门（G21）：
    # 正文扎实但末尾带"（本次诊断触发了架构反馈，已写入本地文件…）"，前面几百字质量会被这一句全抵消。
    # 高特异串才判 FAIL（泛词只 WARN），误伤面窄，故按闸门处理。
    purity_inv = (result.get("companion_purity") or {})
    if purity_inv.get("status") == "FAIL":
        block_set.append({"item": "purity", "name": "交付物纯净性检查", "status": "FAIL"})
    # v3.6.97：只有「强判据」（命中报告标记）才阻断；「弱判据」（长结构化文本、无标记）只警示不阻断——
    # 防「长对话被误判为报告而误拦」（守元教训6：门禁自伤）。
    if block_set and how == "marker":
        reason = ("unified-matrix 外部审计未通过，交付物暂不发送，请回执行审计自检补全："
                 + "；".join(fmt(v) for v in block_set))
        write_audit_ledger(text, inv, result, True, env_error=env_bad)
        print(json.dumps({"continue": False, "reason": reason}))
        return
    # v3.6.121（治元教训20「低成本分支必被执行」之 A1）：
    # 旧版只在 how=="marker" 时阻断 → **"不写那 5 个标记串"就成了最省的一条路，
    # 而它恰好落在门禁覆盖面之外**（改标题/换措辞即可让整扇门失效）。
    # 现改为：**弱判据（长结构化文本、无标记）且存在结构性 FAIL 时也阻断**，但阻断语给出一条
    # **更便宜的正路**——「这其实是对话」一句话即可放行。这样"不写标记"不再是便宜路：
    # 要么补标记（走正路），要么显式声明这是对话（可审计的、留痕的）。
    if block_set and how == "heuristic":
        reason = ("unified-matrix：本回合文本**看起来是报告**（≥1500 字 + ≥3 个二级标题 + 含分析词），"
                  "但**没有固定标记**，因此无法用强判据核验；同时检出结构性 FAIL："
                  + "；".join(fmt(v) for v in block_set)
                  + "。请二选一——① **补上报告固定标记后重发**（`## 现在是什么情况`／`## 问题卡在哪个层面`／"
                    "`## 分析依据`／`## 执行轨迹附录`／含「🔴 必写」的节）；"
                    "② **若这确实不是报告**（只是长对话／说明文字），回一句「这是对话」即可放行。")
        write_audit_ledger(text, inv, result, True, env_error=env_bad)
        print(json.dumps({"continue": False, "reason": reason}))
        return

    # 伴侣检查（记忆完整性，不计入 11 项可核验）：FAIL 不阻断，但须在提示中显式暴露，
    # 避免「审计完整却没人看见账本已腐」的盲区（与元教训3 同源）。
    companion = result.get("companion") or {}
    note = "unified-matrix 外部审计：PASS %d / FAIL %d / NEED_EXTERNAL %d / WARN %d" % (
        result.get("pass", 0), result.get("fail", 0), result.get("need_external", 0), result.get("warn", 0))
    if fails:
        note += "（建议补全：" + "；".join(fmt(v) for v in fails) + "）"
    if warns:
        note += "；ℹ️ 启发式提示（不阻断）：" + "；".join(fmt(v) for v in warns)
    # v3.6.119：把「核不了的项」摊给用户看。
    # 此前 NEED_EXTERNAL 只落 ledger，用户**完全看不见**"这一轮有哪几项没核到"——
    # 而这恰恰是用户该知道的信息（"我没核到" ≠ "我核过且没问题"）。治 TRACE R 的提示不明确。
    need_items = [v for v in verdicts if v.get("status") == "NEED_EXTERNAL"]
    if need_items:
        note += ("；ℹ️ 另有 %d 项**我核不了**（不是没做，是本轮没有外部痕迹可证 → 如实移交你自己判断）：%s"
                 "。想把它们也变成可核验，按各项「怎么修」补齐后再跑一次即可"
                 % (len(need_items), "、".join(str(v.get("name")) for v in need_items[:6])))
    # v3.6.121：原「弱判据只警示不阻断」分支已上移为**阻断**（A1 堵法）。
    # v3.6.128 修（终审 A⑩）：此处原有一段 `if block_set and how is None:` —— **不可达**：
    # `kind != "report"`（chat）在上文已 return（`how` 为 None 时 kind 必为 chat），故为死代码。
    # 死代码会误导读者以为该路径存在，删除之（注释保留，说明为何这里什么都不做）。

    if env_bad:
        note += "；" + _env_bump_and_msg(env_bad)
    if companion.get("status") == "FAIL":
        note += "；⚠️ 记忆伴侣检查 FAIL（不阻断）：" + str(companion.get("evidence", ""))[:200]                 + " —— 请运行 memory_maintain report 自查 ledger。"
    if inv.get("status") == "FAIL":
        note += "；⚠️ 机制清单一致性 FAIL（已阻断）：" + str(inv.get("evidence", ""))[:200]
    elif inv.get("status") == "PASS":
        note += "；机制清单一致性：PASS（%s）" % str(inv.get("evidence", ""))[:120]
    manifest_st = (result.get("companion_manifest") or {}).get("status")
    if manifest_st == "FAIL":
        note += "；⚠️ 机制执行清单交叉核验 FAIL（已阻断）：" + str((result.get("companion_manifest") or {}).get("evidence", ""))[:200]
    elif manifest_st == "PASS":
        note += "；机制执行清单：PASS（自陈与真实外部痕迹一致）"
    purity_st = (result.get("companion_purity") or {}).get("status")
    if purity_st == "FAIL":
        note += "；⚠️ 交付物纯净性 FAIL（已阻断）：" + str((result.get("companion_purity") or {}).get("evidence", ""))[:220]
    elif purity_st == "WARN":
        note += "；交付物纯净性 WARN（不阻断）：" + str((result.get("companion_purity") or {}).get("evidence", ""))[:180]
    write_audit_ledger(text, inv, result, is_report_like(text), env_error=env_bad)
    print(json.dumps({"continue": True, "systemMessage": note}))


if __name__ == "__main__":
    main()
