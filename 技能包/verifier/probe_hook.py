# -*- coding: utf-8 -*-
"""
probe_hook.py — 探针：记录每个触发的 hook 事件（v3.6.97 起只记事件名 + 顶层键名 + 各键长度，不记内容，守隐私），供实测哪些事件真在桌面版点火。
落盘到 env `UM_PROBE_LOG` ＞ `<cwd>/memory/probe_log.jsonl` ＞ 旧 `~/.workbuddy/verifier_probe_log.jsonl`（每行一条 JSON）。
永远 return continue:true，绝不拦截——只负责记录。

可挂到多个事件（PreToolUse / PostToolUse / UserPromptSubmit / Stop）以观察生命周期。
"""
import sys, os, json, datetime

# harness 中立：stdout 强制 UTF-8（中文 Windows cp936 下写 JSON 可能 UnicodeEncodeError）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _probe_log_path():
    """探针日志落点（harness 中立）：env UM_PROBE_LOG ＞ <cwd>/memory/probe_log.jsonl ＞ 旧 ~/.workbuddy/。"""
    env = os.environ.get("UM_PROBE_LOG")
    if env:
        return env
    cwd_mem = os.path.join(os.getcwd(), "memory")
    if os.path.isdir(cwd_mem):
        return os.path.join(cwd_mem, "probe_log.jsonl")
    return os.path.join(os.path.expanduser("~"), ".workbuddy", "verifier_probe_log.jsonl")


def main():
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except Exception:
        payload = {"_unparseable": raw[:1000]}
    event = (payload.get("hook_event_name") or payload.get("hookEventName")
             or payload.get("event") or "unknown")
    # v3.6.97 脱敏（守隐私）：不再落盘完整 payload（内含用户对话 / transcript 路径等隐私），
    # 只落「事件名 + 顶层键名 + 各键长度」——探针目的是实测哪些事件点火，键名 + 长度已足够。
    def _size(v):
        return len(v) if isinstance(v, (str, list, dict)) else None
    rec = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "keys": list(payload.keys()) if isinstance(payload, dict) else None,
        "sizes": {k: _size(v) for k, v in payload.items()} if isinstance(payload, dict) else None,
    }
    try:
        log = _probe_log_path()
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    print(json.dumps({"continue": True}))


if __name__ == "__main__":
    main()
