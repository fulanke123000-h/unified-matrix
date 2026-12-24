#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
memory_validate.py — 记忆子系统外部验证器（异主体可验，非 agent 自陈）

设计判据：把"能靠声称通过的审计"变成"必须指向外部可检对象"的审计（元教训3）。
由 audit_verifier.py 作为伴侣检查调用（不计入 11 项可核验）。

检查项：
  1. 每行合法 JSON；append-only 痕迹（ID 唯一、无重复）
  2. 必填字段齐全；type/scope/status 取值合法
  3. confirmed 条目须有 confirmations>=1 或显式 provenance；分析派生 confirmed 须带机制三裁决引用
  4. valid_until 可解析且未过期（或事件锚合法）
  5. 同 scope+type+key 无两条冲突的 live 条目（墓碑取代的视为已消解）
  6. 墓碑语义：带 supersedes 须 status=archived 且 archive_reason∈枚举（不再要求目标 archived）

返回：stdout 打印错误列表；exit code 0 = 通过，1 = 有错。
ledger 不存在时（尚未产生记忆）：视为通过（exit 0），不阻断。
"""
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone

VALID_TYPES = {"correction", "reflection", "lesson", "preference",
               "project_state", "calibration", "prior"}
# scope 为参数化族（元教训4 给判据不给清单）：global / temp / domain:<任意非空> / project:<任意非空>。
# 旧版硬编码用户专属 scope 名，既与 memory_maintain.py 的 scope_rank 开放口径矛盾，也不适用于通用分发。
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
VALID_STATUS = {"tentative", "confirmed", "archived"}
# 分析派生 type：升 confirmed 必须过机制三
DERIVED_TYPES = {"reflection", "calibration", "prior"}

EVENT_ANCHORS = {"event:ORG_CHANGE"}

# 墓碑 archive_reason 枚举（与 memory_maintain.py 保持一致，v3.6.70 新增）
ARCHIVE_REASONS = {"attenuation_90d", "conflict_resolved", "event:ORG_CHANGE", "manual_wipe"}


def _now():
    return datetime.now(timezone.utc)


def _parse_iso(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def validate(ledger_path):
    errors = []
    if not os.path.exists(ledger_path):
        print("[memory_validate] ledger 不存在，视为通过（尚未产生记忆）。")
        return errors

    with open(ledger_path, "r", encoding="utf-8") as f:
        lines = [ln for ln in f.read().splitlines() if ln.strip()]

    seen_ids = set()
    entries = []
    for i, ln in enumerate(lines, 1):
        try:
            obj = json.loads(ln)
        except Exception as e:
            errors.append("行 %d 非法 JSON: %s" % (i, e))
            continue
        entries.append((i, obj))

        # 字段
        mid = obj.get("id")
        if not mid:
            errors.append("行 %d 缺 id" % i)
        elif mid in seen_ids:
            errors.append("行 %d id 重复: %s" % (i, mid))
        else:
            seen_ids.add(mid)

        t = obj.get("type")
        if t not in VALID_TYPES:
            errors.append("行 %d type 非法: %r" % (i, t))

        sc = obj.get("scope")
        if not _valid_scope(sc):
            errors.append("行 %d scope 非法（须为 global/temp/domain:<非空>/project:<非空>）: %r" % (i, sc))

        st = obj.get("status")
        if st not in VALID_STATUS:
            errors.append("行 %d status 非法: %r" % (i, st))

        # confirmed 要求
        if st == "confirmed":
            conf = obj.get("confirmations", 0)
            prov = (obj.get("provenance") or {}).get("source", "")
            if not (isinstance(conf, int) and conf >= 1) and not prov:
                errors.append("行 %d confirmed 但无 confirmations>=1 且无 provenance: %s"
                              % (i, mid))
            if t in DERIVED_TYPES:
                prov_full = json.dumps(obj.get("provenance") or {}, ensure_ascii=False)
                if "mechanism3" not in prov_full and "裁决" not in prov_full:
                    errors.append("行 %d 分析派生(%s) confirmed 但缺机制三裁决引用: %s"
                                  % (i, t, mid))

        # valid_until
        vu = obj.get("valid_until")
        if vu is not None:
            if vu in EVENT_ANCHORS:
                pass
            elif isinstance(vu, str) and vu != "":
                dt = _parse_iso(vu)
                if dt is None:
                    errors.append("行 %d valid_until 不可解析: %r" % (i, vu))
                elif dt < _now():
                    errors.append("行 %d valid_until 已过期未归档: %s" % (i, mid))
            else:
                errors.append("行 %d valid_until 非法值: %r" % (i, vu))

        # supersedes
        sup = obj.get("supersedes")
        if sup not in (None, ""):
            if sup not in seen_ids and sup not in {e[1].get("id") for e in entries}:
                errors.append("行 %d supersedes 指向不存在: %s -> %s"
                              % (i, mid, sup))

    # --- 墓碑语义：被取代的 id 集合（解决 append-only × 校验器 矛盾，Plan 子 agent 校正）---
    sup_ids = {obj.get("supersedes") for i, obj in entries
               if obj.get("supersedes") not in (None, "")}

    def _live(o):
        return o.get("status") != "archived" and o.get("id") not in sup_ids

    # #5 冲突检测：仅统计 live 条目（非 archived 且未被任何墓碑取代）
    active = {}
    for i, obj in entries:
        if not _live(obj):
            continue
        key = (obj.get("scope"), obj.get("type"), obj.get("payload", "")[:40])
        if key in active:
            errors.append("冲突 active 条目 同 scope+type+key: %s 与 %s"
                          % (active[key], obj.get("id")))
        else:
            active[key] = obj.get("id")

    # #6 墓碑语义（append-only 友好）：带 supersedes 须 archived + 合法 archive_reason，
    # 不再要求目标 archived（旧约束与 append-only 矛盾——旧行 status 不可改）。
    # 双 tombstone（同一目标被多条墓碑取代）视为 FAIL。
    sup_counts = Counter(obj.get("supersedes") for i, obj in entries
                         if obj.get("supersedes") not in (None, ""))
    for i, obj in entries:
        sup = obj.get("supersedes")
        if sup in (None, ""):
            continue
        if obj.get("status") != "archived":
            errors.append("行 %s 带 supersedes 但 status 非 archived" % obj.get("id"))
        ar = obj.get("archive_reason")
        if ar not in ARCHIVE_REASONS:
            errors.append("行 %s archived 墓碑缺/错 archive_reason: %r" % (obj.get("id"), ar))
        if sup_counts[sup] > 1:
            errors.append("行 %s 双 tombstone: 目标 %s 被 %d 条墓碑取代"
                          % (obj.get("id"), sup, sup_counts[sup]))

    # 30d 派生降级（仅 NOTICE，不进 errors、exit 仍 0）
    # 口径：last_used_at 缺失回退 created_at；仅对 live 统计；只影响读取时优先级，不写账本、不 FAIL。
    aged = 0
    for i, obj in entries:
        if not _live(obj):
            continue
        ref = obj.get("last_used_at") or obj.get("created_at")
        dt = _parse_iso(ref) if ref else None
        if dt is not None and (_now() - dt).days > 30:
            aged += 1
    if aged:
        print("[memory_validate] NOTICE: %d 条 live 条目超过 30d 未用（派生降级，不阻断）。" % aged)

    return errors


def _resolve_ledger():
    """解析 ledger 路径（优先级：env 显式 > 运行期 cwd > __file__ 启发式）。

    判据（非清单，元教训 4）：记忆子系统的 ledger 落在「项目 working dir 的 memory/」，
    而 skill 可能被装在任意路径（用户级 ~/.workbuddy/skills、工作区 .workbuddy/skills、
    源蒸馏、.dsh、.trae-cn）。运行期（hook 或手动）均在项目 working dir 内启动，
    故 cwd 是最可靠的定位源；__file__ 启发式仅作 work/distill 副本的回退。
    v3.6.69 修正：旧版仅用 __file__ 上溯三层，对用户级/.dsh/.trae-cn 副本落到错误路径、
    ledger 不存在即空过恒 PASS——伴侣检查形同虚设。改为 cwd 优先。
    """
    env = os.environ.get("MEMORY_LEDGER")
    if env and os.path.exists(env):
        return env
    cwd_ledger = os.path.normpath(os.path.join(os.getcwd(), "memory", "ledger.jsonl"))
    if os.path.exists(cwd_ledger):
        return cwd_ledger
    here = os.path.dirname(os.path.abspath(__file__))
    work = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    heuristic = os.path.normpath(os.path.join(work, "memory", "ledger.jsonl"))
    if os.path.exists(heuristic):
        return heuristic
    # 全部不存在：返回 None（调用方按「尚未产生记忆」处理）
    return None


def main():
    ledger = _resolve_ledger()
    if ledger is None:
        # 【v3.6.142 修】旧版此处报「ledger 不存在，视为通过」——把「找不到账本」与
        # 「确实尚未产生记忆」混为一谈，属**取证器静默失真**（元教训 5）：cwd 不对时
        # 本校验静默 PASS，形同虚设。改为**显式 WARN，不再声称「通过」**。
        # 来源：2026-09-30 元测试——专家团查出「缺一维时系统自己发不出信号」，
        # 按「跨形态回灌」规程回查 skill，确认同类问题在此，故修。
        print("[memory_validate] WARN：未在任何已知位置找到 ledger —— 本项**未生效**。")
        print("  两种可能：① 确实尚未产生记忆（正常）；② 当前位置不是项目 working dir。")
        print("  ⇒ 无法在本地区分二者，故不判「通过」，只报 WARN（不阻断）。")
        print("  若已产生记忆，请到项目目录重跑，或用 MEMORY_LEDGER 显式指定路径。")
        sys.exit(0)
    errors = validate(ledger)
    if errors:
        print("=== memory_validate FAIL ===")
        for e in errors:
            print("  - " + e)
        sys.exit(1)
    print("[memory_validate] PASS：账本一致、无冲突、confirmed 合规。")
    sys.exit(0)


if __name__ == "__main__":
    main()
