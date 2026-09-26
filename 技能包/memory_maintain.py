#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
memory_maintain.py — 记忆子系统生命周期维护 CLI（Phase 2/3）

设计判据（元教训3）：validator 永远只读（外部可检），维护动作的写入由本 CLI 承担，
二者分离——维护 agent / 手动跑本 CLI，validator 只负责事后核验，不写账本。
本 CLI 由「隔离维护 agent」(P10) 或人工触发；绝不接入每次会话自动写。

账本纪律：append-only。所有状态变更＝追加新行（archived 墓碑 + supersedes），旧行永不改。
唯一的例外是 kill switch `wipe`：用户显式「遗忘全部」＝导出备份后清空（带强防御标志）。

子命令：
  report                                     只读汇总（live/冲突/30d+派生/待维护），不写账本
  attenuate [--dry-run] [--threshold-days 90]    90d 物理归档（追加 archived 墓碑）
  resolve [--dry-run]                          冲突消解（同域取新/多确认；跨域最具体胜）
  invalidate --event ORG_CHANGE [--dry-run]     事件触发作废
  wipe --export <备份目录> --i-understand       kill switch（遗忘全部）

ledger 定位优先级：MEMORY_LEDGER env > cwd/memory/ledger.jsonl > __file__ 启发式（v3.6.69 修正）。
"""
import argparse
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone

# 墓碑 archive_reason 枚举（与 memory_validate.py 的 ARCHIVE_REASONS 保持一致）
ARCHIVE_REASONS = {"attenuation_90d", "conflict_resolved", "event:ORG_CHANGE", "manual_wipe"}
EVENT_ANCHORS = {"event:ORG_CHANGE"}


def _now():
    return datetime.now(timezone.utc)


def _now_iso():
    return _now().isoformat()


def _parse_iso(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def _resolve_ledger():
    """解析 ledger 路径（优先级：env 显式 > 运行期 cwd > __file__ 启发式）。
    与 memory_validate.py 同源同判据（v3.6.69 修正：cwd 优先）。"""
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
    return None


def load_ledger(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        lines = [ln for ln in f.read().splitlines() if ln.strip()]
    entries = []
    for ln in lines:
        try:
            entries.append(json.loads(ln))
        except Exception:
            # 损坏行不参与逻辑，但保留；维护 agent 不擅自删
            entries.append({"_corrupt": ln})
    return entries


def append_entries(path, new_entries):
    """仅追加，不回写已有行（append-only 纪律）。"""
    parent = os.path.dirname(path)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for e in new_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def _next_id(entries, used):
    maxseq = 0
    pat = re.compile(r"^mem_\d{8}_(\d+)$")
    for o in entries:
        m = pat.match(str(o.get("id", "")))
        if m:
            maxseq = max(maxseq, int(m.group(1)))
    for u in used:
        m = pat.match(str(u))
        if m:
            maxseq = max(maxseq, int(m.group(1)))
    maxseq += 1
    return "mem_%s_%03d" % (_now().strftime("%Y%m%d"), maxseq)


def scope_rank(scope):
    """冲突消解最具体胜：project:→2 > domain:→1 > global→0 > temp→-1。"""
    s = str(scope) if scope is not None else ""
    if s.startswith("project:"):
        return 2
    if s.startswith("domain:"):
        return 1
    if s == "global":
        return 0
    if s == "temp":
        return -1
    return 0


def superseded_ids(entries):
    return {o.get("supersedes") for o in entries if o.get("supersedes") not in (None, "")}


def is_live(o, sup_ids):
    return o.get("status") != "archived" and o.get("id") not in sup_ids


def build_tombstone(target, reason, new_id):
    now_iso = _now_iso()
    return {
        "id": new_id,
        "type": target.get("type"),
        "scope": target.get("scope"),
        "payload": "ARCHIVED/%s: %s" % (reason, str(target.get("payload", ""))[:40]),
        "provenance": {
            "source": "memory_maintain",
            "at": now_iso,
            "evidence": "reason=%s supersedes=%s" % (reason, target.get("id")),
        },
        "confidence": None,
        "confirmations": 0,
        "status": "archived",
        "created_at": now_iso,
        "last_used_at": None,
        "valid_until": None,
        "supersedes": target.get("id"),
        "archive_reason": reason,
    }


def _key(o):
    return (o.get("scope"), o.get("type"), str(o.get("payload", ""))[:40])


def _key_xscope(o):
    return (o.get("type"), str(o.get("payload", ""))[:40])


def _pick_winner(grp):
    def score(o):
        conf = o.get("confirmations", 0) or 0
        dt = _parse_iso(o.get("created_at")) or _now()
        return (conf, dt.timestamp())
    return max(grp, key=score)


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def cmd_report(args):
    path = _resolve_ledger()
    if path is None:
        print("[memory_maintain] report: ledger 不存在，无记忆。")
        return 0
    entries = [e for e in load_ledger(path) if "_corrupt" not in e]
    sup = superseded_ids(entries)
    live = [e for e in entries if is_live(e, sup)]
    # 同 namespace 冲突
    same_ns = defaultdict(list)
    for o in live:
        same_ns[_key(o)].append(o)
    conflicts = {k: v for k, v in same_ns.items() if len(v) > 1}
    # 跨域 bleed
    xscope = defaultdict(list)
    for o in live:
        xscope[_key_xscope(o)].append(o)
    bleeds = {k: v for k, v in xscope.items() if len(v) > 1}
    # 30d+ 派生降级候选
    now = _now()
    aged = []
    for o in live:
        ref = o.get("last_used_at") or o.get("created_at")
        dt = _parse_iso(ref)
        if dt is not None and (now - dt).days > 30:
            aged.append(o.get("id"))
    print("[memory_maintain] report @ %s" % path)
    print("  总条目: %d | live: %d | 墓碑: %d" % (len(entries), len(live), len(entries) - len(live)))
    print("  同域冲突: %d 组 | 跨域 bleed: %d 组" % (len(conflicts), len(bleeds)))
    for k, v in conflicts.items():
        print("    冲突 %s: %s" % (k, [x.get("id") for x in v]))
    for k, v in bleeds.items():
        print("    bleed %s: %s" % (k, [x.get("id") for x in v]))
    print("  30d+ 派生降级(live): %d 条 -> %s" % (len(aged), aged))
    return 0


def cmd_attenuate(args):
    path = _resolve_ledger()
    if path is None:
        print("[memory_maintain] attenuate: ledger 不存在，无操作。")
        return 0
    entries = [e for e in load_ledger(path) if "_corrupt" not in e]
    sup = superseded_ids(entries)
    live = [e for e in entries if is_live(e, sup)]
    now = _now()
    threshold = args.threshold_days
    to_archive = []
    for o in live:
        ref = o.get("last_used_at") or o.get("created_at")
        dt = _parse_iso(ref)
        if dt is not None and (now - dt).days > threshold:
            to_archive.append(o)
    if not to_archive:
        print("[memory_maintain] attenuate: 无超过 %d 天未用的 live 条目。" % threshold)
        return 0
    used = []
    news = []
    for o in to_archive:
        nid = _next_id(entries, used)
        used.append(nid)
        news.append(build_tombstone(o, "attenuation_90d", nid))
    if args.dry_run:
        print("[memory_maintain] attenuate --dry-run: 将归档 %d 条:" % len(news))
        for o in to_archive:
            print("    %s (last_used/created: %s)" % (o.get("id"), o.get("last_used_at") or o.get("created_at")))
        return 0
    append_entries(path, news)
    print("[memory_maintain] attenuate: 已追加 %d 条 archived 墓碑(attenuation_90d)。" % len(news))
    return 0


def cmd_resolve(args):
    path = _resolve_ledger()
    if path is None:
        print("[memory_maintain] resolve: ledger 不存在，无操作。")
        return 0
    entries = [e for e in load_ledger(path) if "_corrupt" not in e]
    sup = superseded_ids(entries)
    live = [e for e in entries if is_live(e, sup)]
    to_tomb = {}  # id -> reason
    # 1) 同 namespace 冲突：取 winner（确认多/新建），其余 tombstone
    same_ns = defaultdict(list)
    for o in live:
        same_ns[_key(o)].append(o)
    for k, grp in same_ns.items():
        if len(grp) > 1:
            winner = _pick_winner(grp)
            for o in grp:
                if o.get("id") != winner.get("id"):
                    to_tomb[o.get("id")] = "conflict_resolved"
    # 2) 跨域 bleed（scope 不同但 type+key 同）→ 最具体胜，其余 tombstone
    xscope = defaultdict(list)
    for o in live:
        if o.get("id") in to_tomb:
            continue
        xscope[_key_xscope(o)].append(o)
    for k, grp in xscope.items():
        if len(grp) > 1:
            max_rank = max(scope_rank(o.get("scope")) for o in grp)
            for o in grp:
                if scope_rank(o.get("scope")) < max_rank:
                    to_tomb[o.get("id")] = "conflict_resolved"
    if not to_tomb:
        print("[memory_maintain] resolve: 无冲突需消解。")
        return 0
    used = []
    news = []
    for o in live:
        if o.get("id") in to_tomb:
            nid = _next_id(entries, used)
            used.append(nid)
            news.append(build_tombstone(o, to_tomb[o.get("id")], nid))
    if args.dry_run:
        print("[memory_maintain] resolve --dry-run: 将消解 %d 条:" % len(news))
        for o in news:
            print("    %s <- supersedes %s (%s)" % (o.get("id"), o.get("supersedes"), o.get("archive_reason")))
        return 0
    append_entries(path, news)
    print("[memory_maintain] resolve: 已追加 %d 条 archived 墓碑(conflict_resolved)。" % len(news))
    return 0


def cmd_invalidate(args):
    ev = args.event
    if ev not in EVENT_ANCHORS:
        cand = ("event:" + ev) if not str(ev).startswith("event:") else ev
        if cand in EVENT_ANCHORS:
            ev = cand
        else:
            print("[memory_maintain] invalidate: 未知 event anchor: %s" % args.event)
            return 2
    path = _resolve_ledger()
    if path is None:
        print("[memory_maintain] invalidate: ledger 不存在，无操作。")
        return 0
    entries = [e for e in load_ledger(path) if "_corrupt" not in e]
    sup = superseded_ids(entries)
    live = [e for e in entries if is_live(e, sup)]
    to_archive = [o for o in live if o.get("valid_until") == ev]
    if not to_archive:
        print("[memory_maintain] invalidate --event %s: 无匹配 live 条目。" % ev)
        return 0
    used = []
    news = []
    for o in to_archive:
        nid = _next_id(entries, used)
        used.append(nid)
        news.append(build_tombstone(o, ev, nid))
    if args.dry_run:
        print("[memory_maintain] invalidate --dry-run --event %s: 将作废 %d 条:" % (ev, len(news)))
        for o in to_archive:
            print("    %s (valid_until=%s)" % (o.get("id"), o.get("valid_until")))
        return 0
    append_entries(path, news)
    print("[memory_maintain] invalidate --event %s: 已追加 %d 条 archived 墓碑(%s)。" % (ev, len(news), ev))
    return 0


def cmd_wipe(args):
    if not args.i_understand:
        print("[memory_maintain] wipe 需要显式 --i-understand（防御误触）。已拒绝。")
        return 2
    if not args.export:
        print("[memory_maintain] wipe 必须指定 --export <备份目录>（无备份拒绝清空）。已拒绝。")
        return 2
    export_dir = args.export
    if not os.path.isdir(export_dir):
        os.makedirs(export_dir, exist_ok=True)
    path = _resolve_ledger()
    utc = _now().strftime("%Y%m%dT%H%M%SZ")
    if path and os.path.exists(path) and os.path.getsize(path) > 0:
        backup = os.path.join(export_dir, "ledger_backup_%s.jsonl" % utc)
        shutil.copyfile(path, backup)
        open(path, "w", encoding="utf-8").close()  # 清空（kill switch 唯一例外）
        print("[memory_maintain] wipe: 已备份至 %s 并清空 ledger。" % backup)
    else:
        if path is None:
            path = os.path.normpath(os.path.join(os.getcwd(), "memory", "ledger.jsonl"))
        parent = os.path.dirname(path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        open(path, "w", encoding="utf-8").close()
        backup = "(无现存 ledger，无备份)"
        print("[memory_maintain] wipe: 无现存 ledger，已建空 ledger。")
    idx = os.path.join(os.path.dirname(path), "index.md")
    with open(idx, "a", encoding="utf-8") as f:
        f.write("\n## 遗忘全部 @ %s（备份：%s）\n" % (utc, backup))
    print("[memory_maintain] wipe: 已在 index.md 标记遗忘全部 @ %s。" % utc)
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="记忆子系统生命周期维护 CLI")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("report", help="只读汇总，不写账本")

    pa = sub.add_parser("attenuate", help="90d 物理归档（追加 archived 墓碑）")
    pa.add_argument("--dry-run", action="store_true")
    pa.add_argument("--threshold-days", type=int, default=90)

    pr = sub.add_parser("resolve", help="冲突消解")
    pr.add_argument("--dry-run", action="store_true")

    pi = sub.add_parser("invalidate", help="事件触发作废")
    pi.add_argument("--event", required=True)
    pi.add_argument("--dry-run", action="store_true")

    pw = sub.add_parser("wipe", help="kill switch：遗忘全部")
    pw.add_argument("--export", required=True)
    pw.add_argument("--i-understand", action="store_true")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.cmd is None or args.cmd == "report":
        return cmd_report(args)
    if args.cmd == "attenuate":
        return cmd_attenuate(args)
    if args.cmd == "resolve":
        return cmd_resolve(args)
    if args.cmd == "invalidate":
        return cmd_invalidate(args)
    if args.cmd == "wipe":
        return cmd_wipe(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
