# -*- coding: utf-8 -*-
"""memory_stage.py — 把一条记忆候选 staged 到 <working_dir>/memory/_staging.jsonl。

agent 在会话中发现值得沉淀的 lesson/correction/preference/reflection/calibration/
prior/project_state 时调用本 CLI 暂存候选；Stop 时 memory_hook.py 会校验并 flush 到
ledger.jsonl（append-only）。本脚本只负责「暂存」（写入 staging 文件），绝不写 ledger——
写 ledger 的唯一**自动**入口是 Stop 上的 memory_hook（尊重「绝不接入每次会话自动写」纪律）。
（v3.6.127 更正：旧文写「唯一入口」**失实**——`memory_maintain.py` 作为维护 CLI 也会写入 ledger，
故限定为「唯一**自动**入口」。agent 侧的写入入口则只有本脚本，且只写 staging。）

用法：
  python memory_stage.py --type lesson --scope global \
      --payload "同文件多 Edit 并行存在竞态，须逐次编辑+Read 校验落盘" \
      --evidence "v3.6.78 五方同步收尾实测" [--source agent_staged] \
      [--confidence 0.8] [--status tentative] [--valid-until null]

staging 文件解析：memory_hook 逐行 json.loads；本脚本保证每行是单行合法 JSON（ensure_ascii=False）。
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

STAGING_NAME = "_staging.jsonl"
VALID_TYPES = {"correction", "reflection", "lesson", "preference",
               "project_state", "calibration", "prior"}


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


def main():
    ap = argparse.ArgumentParser(description="stage a memory candidate to _staging.jsonl")
    ap.add_argument("--type", required=True, choices=sorted(VALID_TYPES))
    ap.add_argument("--scope", required=True,
                    help="global / temp / domain:<非空> / project:<非空>")
    ap.add_argument("--payload", required=True, help="记忆内容正文")
    ap.add_argument("--evidence", default="", help="来源证据（可选）")
    ap.add_argument("--source", default="agent_staged",
                    help="provenance.source，默认 agent_staged")
    ap.add_argument("--confidence", type=float, default=0.8,
                    help="0.0-1.0，默认 0.8")
    ap.add_argument("--status", default="tentative",
                    choices=["tentative", "confirmed"])
    ap.add_argument("--valid-until", default=None,
                    help='ISO8601 或 event:ORG_CHANGE 或 null')
    ap.add_argument("--staging", default=None,
                    help="staging 文件路径（默认 <cwd>/memory/_staging.jsonl）")
    args = ap.parse_args()

    if not _valid_scope(args.scope):
        sys.stderr.write("ERROR: scope 非法（须为 global/temp/domain:<非空>/project:<非空>）：%r\n" % args.scope)
        sys.exit(2)
    if not (0.0 <= args.confidence <= 1.0):
        sys.stderr.write("ERROR: confidence 须 0.0-1.0\n")
        sys.exit(2)

    now = datetime.now(timezone.utc).astimezone().isoformat()
    cand = {
        "type": args.type,
        "scope": args.scope,
        "payload": args.payload,
        "provenance": {"source": args.source, "at": now, "evidence": args.evidence},
        "confidence": args.confidence,
        "status": args.status,
        # v3.6.126 修（终审 B①）：`--help` 允许传 `null`，但旧版把字符串 "null" 原样落进候选 →
        # ledger 得到 `"valid_until":"null"` → `memory_validate` 报「不可解析」→ **该 ledger 永久 FAIL**，
        # 并连带伴侣检查与 Stop 门禁（一条文档化的输入路径直接制造坏账）。现归一为 None（= 无期限）。
        "valid_until": (None if str(args.valid_until).strip().lower() in ("null", "none", "")
                        else args.valid_until),
        "evidence": args.evidence,
    }

    staging = args.staging or os.path.normpath(
        os.path.join(os.getcwd(), "memory", STAGING_NAME))
    os.makedirs(os.path.dirname(staging), exist_ok=True)
    with open(staging, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cand, ensure_ascii=False) + "\n")
    sys.stderr.write("staged -> %s\n" % staging)


if __name__ == "__main__":
    main()
