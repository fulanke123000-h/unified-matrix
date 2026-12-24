# -*- coding: utf-8 -*-
"""memory_hook.py — unified-matrix 记忆子系统「写入口」（Stop 触发）。

设计判据（守元教训 / 「绝不接入每次会话自动写」纪律）：
- 本 hook 不自动生成记忆；只 flush agent 在会话中**显式 staged** 的候选
  （agent 用 Write/Edit 把合规 JSON 行追加到 <working_dir>/memory/_staging.jsonl）。
- 仅当 staging 文件存在且非空时才写 ledger；空 staging＝本会话无记忆候选＝**不写**，
  尊重「绝不自动写」纪律（写与否由 agent 的显式 staging 决定，而非每轮自动）。
- 每条候选经字段校验（type/scope/status 合法、必填齐全）后才 append；非法行跳过并记入系统消息。
- 写失败/异常一律 fail-open：向 stdout 输出 {"continue": true}，绝不阻塞 Stop
  （记忆是旁路，门禁在 run_as_hook；记忆 hook 崩了也不能卡死会话）。

接线（任意 harness 的「回合结束/Stop」事件，与 run_as_hook/probe 并列；配方由 verifier/setup_hooks.py 生成）：
  { "type": "command",
    "command": "<运行本 hook 的同一解释器> <本文件绝对路径>" }
  WorkBuddy/CodeBuddy/Claude Code 为 hooks.Stop 同源契约；无 hook 的 harness 走 T1——
  agent 在收尾前直接运行 `python memory_validate.py` 自查账本，不依赖 hook。

协议：从 stdin 读 hook payload（忽略），向 stdout 输出 {"continue": true}（可带 systemMessage）。
"""
import sys, os, json
from datetime import datetime, timezone

# harness 中立：stdout 强制 UTF-8（中文 Windows cp936 下 systemMessage 含非 GBK 字符会 UnicodeEncodeError）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STAGING_NAME = "_staging.jsonl"
VALID_TYPES = {"correction", "reflection", "lesson", "preference",
               "project_state", "calibration", "prior"}
VALID_STATUS = {"tentative", "confirmed", "archived"}
# 分析派生 type：升 confirmed 必须带机制三裁决引用（与 memory_validate 同判据）
DERIVED_TYPES = {"reflection", "calibration", "prior"}


def _valid_scope(sc):
    if not isinstance(sc, str):
        return False
    if sc in ("global", "temp"):
        return True
    if sc.startswith("domain:") and len(sc) > len("domain:"):
        return True
    if sc.startswith("project:") and len(sc) > len("project:"):
        return True
    return False


def _now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat()


def _resolve_ledger():
    """解析 ledger 目标路径（注意：返回目标路径，即使文件尚不存在也行——

    flush 时会用 append 模式创建它）。与 memory_validate._resolve_ledger 不同：
    验证器把「ledger 不存在」视为「尚未产生记忆=通过」，故要求文件存在才返回；
    本 hook 是「写入口」，首次 flush 时 ledger 还不存在，必须能解析出目标路径并创建。
    """
    env = os.environ.get("MEMORY_LEDGER")
    if env:
        return env  # 显式 env 即目标路径，不论是否存在
    cwd_ledger = os.path.normpath(os.path.join(os.getcwd(), "memory", "ledger.jsonl"))
    if os.path.isdir(os.path.join(os.getcwd(), "memory")):
        return cwd_ledger  # memory 目录存在即作为目标路径（flush 时创建文件）
    here = os.path.dirname(os.path.abspath(__file__))
    work = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    cand = os.path.normpath(os.path.join(work, "memory", "ledger.jsonl"))
    if os.path.isdir(os.path.join(work, "memory")):
        return cand
    return cwd_ledger  # 兜底：仍返回目标路径


def _resolve_staging():
    env = os.environ.get("MEMORY_STAGING")
    if env:
        return env
    return os.path.normpath(os.path.join(os.getcwd(), "memory", STAGING_NAME))


def _next_seq(ledger, ymd):
    n = 0
    if ledger and os.path.exists(ledger):
        with open(ledger, "r", encoding="utf-8") as f:
            for ln in f.read().splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    o = json.loads(ln)
                except Exception:
                    continue
                mid = o.get("id", "")
                if mid.startswith("mem_%s_" % ymd):
                    try:
                        n = max(n, int(mid.split("_")[-1]))
                    except Exception:
                        pass
    return n + 1


def _emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


def main():
    # 消费 stdin（hook 协议要求），但内容本 hook 不依赖
    try:
        sys.stdin.read()
    except Exception:
        pass
    try:
        ledger = _resolve_ledger()
        staging = _resolve_staging()
        if not (ledger and os.path.exists(staging)):
            _emit({"continue": True})
            return
        with open(staging, "r", encoding="utf-8") as f:
            raw_lines = [ln for ln in f.read().splitlines() if ln.strip()]
        if not raw_lines:
            _emit({"continue": True})
            return

        now = _now_iso()
        ymd = datetime.now().strftime("%Y%m%d")
        seq = _next_seq(ledger, ymd)
        written, skipped, downgraded, autofilled = 0, 0, 0, 0
        os.makedirs(os.path.dirname(ledger), exist_ok=True)
        with open(ledger, "a", encoding="utf-8", newline="\n") as lf:
            for ln in raw_lines:
                try:
                    c = json.loads(ln)
                except Exception:
                    skipped += 1
                    continue
                t = c.get("type")
                sc = c.get("scope")
                st = c.get("status", "tentative")
                if t not in VALID_TYPES or not _valid_scope(sc) or st not in VALID_STATUS:
                    skipped += 1
                    continue
                # 分析派生 type 升 confirmed 必须带机制三裁决引用，否则降级为 tentative 落盘
                if st == "confirmed" and t in DERIVED_TYPES:
                    blob = json.dumps(c.get("provenance") or {}, ensure_ascii=False)
                    if "mechanism3" not in blob and "裁决" not in blob:
                        st = "tentative"
                        # v3.6.128 修（终审 B⑦）：旧版**静默降级**——回执只报 flush/跳过数，
                        # 不报"有几条被降级"，agent 无从得知自己的 confirmed 主张被打折。
                        # 本包取向是"让静默可见"，故记账并在回执里说出来。
                        downgraded += 1
                mid = "mem_%s_%03d" % (ymd, seq)
                seq += 1
                # 时空坐标必填（user 2026-09-28 定调）——缺则由本 hook 兜底补齐，并报数
                stz = c.get("spatiotemporal")
                if not isinstance(stz, dict) or not stz.get("at"):
                    stz = {"at": now,
                           "place": {"province": "unknown", "city": "unknown", "county": "unknown"},
                           "_auto_filled": True}
                    autofilled += 1
                entry = {
                    "id": mid,
                    "type": t,
                    "scope": sc,
                    "payload": c.get("payload", ""),
                    "provenance": c.get("provenance",
                                        {"source": "agent_staged", "at": now,
                                         "evidence": c.get("evidence", "")}),
                    "confidence": c.get("confidence", 0.8),
                    "confirmations": 1 if st == "confirmed" else 0,
                    "status": st,
                    "spatiotemporal": stz,
                    "created_at": now,
                    "last_used_at": None,
                    "valid_until": c.get("valid_until"),
                    "supersedes": None,
                }
                lf.write(json.dumps(entry, ensure_ascii=False) + "\n")
                written += 1

        # flush 完成，清空 staging（避免重复写入；旁路异常也不阻断）
        try:
            os.remove(staging)
        except Exception:
            pass

        msg = "unified-matrix 记忆 hook：本会话 flush %d 条候选入 ledger" % written
        if skipped:
            msg += "（跳过 %d 条非法候选）" % skipped
        if downgraded:      # v3.6.128 修（终审 B⑦）：降级也要报出来，不静默
            msg += "（其中 %d 条因缺机制三裁决引用、已降级为 tentative）" % downgraded
        if autofilled:      # 时空坐标兜底同样报出来，不静默
            msg += "（其中 %d 条缺时空坐标，已用落盘时刻＋unknown 补齐）" % autofilled
        _emit({"continue": True, "systemMessage": msg})
    except Exception as e:
        # fail-open：记忆旁路异常绝不阻塞 Stop
        _emit({"continue": True, "systemMessage": "记忆 hook 异常（未阻断 Stop）：%s" % e})


if __name__ == "__main__":
    main()
