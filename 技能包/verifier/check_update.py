# -*- coding: utf-8 -*-
"""check_update.py — 检查 skillhub 上的发布产物是否比本机安装的更新。

为什么「不看版本号」：
  hub 的发布版本号（如 v1.0.47）与包内开发版本号（v3.6.x）是**两套独立编号**，而且维护者
  并非每次迭代都上传——hub 版本号更新频率远低于包内迭代。两套编号不可比对，比了会误报。
  所以本检查只问一个问题：**远端那个包，是否还等于本机这份包所对应的发布产物？**
  → 只比对**发布产物身份（ETag / Last-Modified）**，与版本号无关，对「上传频率低」免疫。

实现（零依赖、省流量）：
  GET <download_api>，带 `Range: bytes=0-0` 只读响应头（不下载整包），取 ETag / Last-Modified，
  与 verifier/skill_meta.json 的基线比较：一致＝远端未变；不同＝远端已更新，建议重新安装。
  发布新版本后，维护者运行 `--remember` 把当前远端身份记为新基线。

用法：
  python check_update.py                    # 检查并打印（人读）
  python check_update.py --json             # 机器可读
  python check_update.py --remember         # 把当前远端身份记为基线（发布后维护者用）
  python check_update.py --deep             # 额外下载远端包读取其 SKILL.md 版本（较重）
  python check_update.py --quiet --cache-hours 24   # 静默：N 小时内查过不联网，只在有新版时输出一行
  python check_update.py --hook --cache-hours 24    # 自动触发入口（挂 harness 的 UserPromptSubmit）

自动触发（回应「用户不会主动查」）：
  「用户不会主动跑检查」是常态，故本脚本提供 --hook 模式挂到 harness 的 UserPromptSubmit 事件——
  每个用户回合自动跑一次，用 --cache-hours 24 把网络压到「每台机每天最多一次」，其余走本地状态文件；
  **仅当发现新版本、且该版本尚未提示过时才输出 systemMessage**（notified_etag 记忆已提示版本），
  其余一律静默 `{"continue": true}`。无 hook 的 harness 则由 SKILL.md 指令让 agent 代跑同一命令。
  彻底关闭：设环境变量 `UM_NO_UPDATE_CHECK=1`（合规/离线环境）。
退出码恒为 0：网络失败等一律优雅降级，绝不因检查而阻断。
"""
import sys, os, json, re, argparse, datetime, urllib.request, urllib.error

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
META = os.path.join(HERE, "skill_meta.json")
SKILL = os.path.join(SKILL_ROOT, "SKILL.md")
UA = {"User-Agent": "Mozilla/5.0 (compatible; unified-matrix-update-check)"}


def _load_meta():
    with open(META, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_meta(meta):
    with open(META, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _extract_version(head):
    """从 SKILL.md 头部提取包内版本号。优先 frontmatter 的 version: 字段（v3.6.97 起＝单一真源）；
    回退旧版 description 内的 vX.Y.Z（兼容未加 version 字段的旧包）。"""
    m = re.search(r"^version:\s*v?(\d+(?:\.\d+)+)", head, re.M)
    if m:
        return "v" + m.group(1)
    m = re.search(r"description:\s*v(\d+(?:\.\d+)+)", head)
    if m:
        return "v" + m.group(1)
    return None


def internal_version():
    """包内开发版本号（读 SKILL.md frontmatter 的 version 字段，单一真源；回退 description）。"""
    try:
        with open(SKILL, "r", encoding="utf-8") as f:
            head = f.read(4000)
        v = _extract_version(head)
        if v:
            return v
    except Exception:
        pass
    return "未知"


def _cache_path():
    """更新检查缓存落点。

    v3.6.128 修（终审 B③）：旧版**仅当 `<cwd>/memory` 已存在**才返回路径 ⇒ 目录不存在时恒 None
    ⇒ **缓存永不生效** ⇒ 每次 UserPromptSubmit 都联网（与 README「每台机器每天最多联网一次」不符），
    且**无任何提示**（静默失效）。现改为两级回落：
      ① `<cwd>/memory`（若已存在——尊重 v3.6.107「不擅自替用户建目录」的约定）；
      ② `<home>/.unified-matrix`（技能自有状态目录，v3.6.107 已立此约定，**按需创建**）。
    """
    cwd_mem = os.path.join(os.getcwd(), "memory")
    if os.path.isdir(cwd_mem):
        return os.path.join(cwd_mem, ".update_check.json")
    fallback = os.path.join(os.path.expanduser("~"), ".unified-matrix")
    try:
        os.makedirs(fallback, exist_ok=True)
        return os.path.join(fallback, ".update_check.json")
    except Exception:
        return None


def _cache_fresh(hours):
    p = _cache_path()
    if not p or not os.path.isfile(p):
        return None
    try:
        d = json.load(open(p, encoding="utf-8"))
        t = datetime.datetime.fromisoformat(d["checked_at"])
        if (datetime.datetime.now() - t).total_seconds() < hours * 3600:
            return d
    except Exception:
        pass
    return None


def _state_read():
    p = _cache_path()
    if not p or not os.path.isfile(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def _cache_write(rec):
    """合并写（保留 notified_etag 等既有键），不整体覆盖——否则「已提示过」会被清掉、每轮重复提示。"""
    p = _cache_path()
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


def fetch_remote(api, timeout=15):
    """只读响应头（Range: bytes=0-0），返回 dict；失败返回 {'error': ...}。"""
    try:
        req = urllib.request.Request(api, headers=dict(UA, Range="bytes=0-0"))
        with urllib.request.urlopen(req, timeout=timeout) as r:
            h = r.headers
            return {
                "status": r.status,
                "etag": h.get("ETag"),
                "last_modified": h.get("Last-Modified"),
                "content_length": h.get("Content-Length"),
                "content_type": h.get("Content-Type"),
            }
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, e)}


def _norm_etag(e):
    return (e or "").strip().strip('"').replace("W/", "")


def verdict(meta, remote):
    """返回 ('same'|'changed'|'unknown'|'no_baseline', 说明)。"""
    base = meta.get("published_etag")
    if not base:
        return "no_baseline", "本包未记录发布基线（skill_meta.json 缺 published_etag）"
    if remote.get("etag"):
        if _norm_etag(remote["etag"]) == _norm_etag(base):
            return "same", "远端 ETag 与本包基线一致"
        return "changed", "远端 ETag 已变（%s → %s）" % (_norm_etag(base)[:12], _norm_etag(remote["etag"])[:12])
    if remote.get("last_modified") and meta.get("published_last_modified"):
        if remote["last_modified"] == meta["published_last_modified"]:
            return "same", "远端 Last-Modified 与基线一致（ETag 不可用，退化比对）"
        return "changed", "远端 Last-Modified 已变（%s → %s）" % (
            meta["published_last_modified"], remote["last_modified"])
    return "unknown", "远端未返回可比对的 ETag/Last-Modified"


def deep_version(api):
    """下载远端包、读出其 SKILL.md 的版本号（重型，仅 --deep）。"""
    import tempfile, zipfile
    try:
        req = urllib.request.Request(api, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tf:
            tf.write(data); tmp = tf.name
        try:
            with zipfile.ZipFile(tmp) as z:
                name = next((n for n in z.namelist() if n.endswith("SKILL.md")), None)
                if not name:
                    return None
                head = z.read(name)[:4000].decode("utf-8", "replace")
                return _extract_version(head)
        finally:
            try: os.unlink(tmp)
            except Exception: pass
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description="unified-matrix 更新检查（基于发布产物身份，不比版本号）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--remember", action="store_true", help="把当前远端身份记为新基线（维护者发布后用）")
    ap.add_argument("--cache-hours", type=float, default=0.0, help="N 小时内查过则跳过网络")
    ap.add_argument("--deep", action="store_true", help="额外下载远端包读取其版本号")
    ap.add_argument("--quiet", action="store_true", help="仅在发现更新时输出（供静默调用）")
    ap.add_argument("--hook", action="store_true",
                    help='hook 模式：输出 harness 契约 JSON（{"continue": true}）；发现新版本才附 systemMessage，绝不阻断')
    args = ap.parse_args()

    # kill switch：用户可彻底关掉自动更新检查（合规/离线环境用）
    if os.environ.get("UM_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes", "on"):
        if args.hook:
            print(json.dumps({"continue": True}))
        elif not args.quiet:
            print("· 更新检查已由环境变量 UM_NO_UPDATE_CHECK 关闭。")
        return

    meta = _load_meta()
    api = meta["download_api"]
    local_v = internal_version()

    if args.remember:
        remote = fetch_remote(api)
        if remote.get("error"):
            print("无法联网，基线未更新：%s" % remote["error"])
            return
        meta["published_etag"] = remote.get("etag")
        meta["published_last_modified"] = remote.get("last_modified")
        try:
            meta["published_bytes"] = int(remote.get("content_length") or 0)
        except Exception:
            pass
        meta["baseline_recorded_at"] = datetime.date.today().isoformat()
        _save_meta(meta)
        print("已记住新基线：ETag=%s  Last-Modified=%s" % (remote.get("etag"), remote.get("last_modified")))
        return

    cached = _cache_fresh(args.cache_hours) if args.cache_hours > 0 else None
    if cached:
        remote = {"etag": cached.get("remote_etag"), "last_modified": cached.get("remote_last_modified")}
        used_cache = True
    else:
        remote = fetch_remote(api)
        used_cache = False

    if remote.get("error"):
        if args.hook:
            print(json.dumps({"continue": True}))   # 网络不可用：静默放行，绝不阻断
            return
        out = {"ok": False, "reason": "network", "detail": remote["error"], "local_version": local_v}
        if args.json:
            print(json.dumps(out, ensure_ascii=False))
        elif not args.quiet:
            print("· 更新检查：无法联网（%s）——不影响使用，跳过。" % remote["error"])
        return  # exit 0，绝不阻断

    st, why = verdict(meta, remote)
    prev = _state_read()
    _cache_write({"checked_at": datetime.datetime.now().isoformat(),
                  "state": st, "remote_etag": remote.get("etag"),
                  "remote_last_modified": remote.get("last_modified"),
                  "baseline_etag": meta.get("published_etag")})

    # ── hook 模式：自动触发入口。仅当「发现新版本 且 该版本尚未提示过」才吭声，其余一律静默。
    #    这样既可自动告知用户，又不会每轮重复打扰（notified_etag 记忆已提示过的版本）。
    if args.hook:
        fresh = _norm_etag(prev.get("notified_etag") or "") != _norm_etag(remote.get("etag") or "")
        if st == "changed" and fresh:
            _cache_write({"notified_etag": remote.get("etag")})
            msg = ("unified-matrix 有新版本了（远端更新于 %s）——重新下载安装即可：%s"
                   % (remote.get("last_modified") or "?", meta.get("hub_url")))
            print(json.dumps({"continue": True, "systemMessage": msg}, ensure_ascii=False))
        else:
            print(json.dumps({"continue": True}))
        return

    dv = deep_version(api) if args.deep else None
    out = {
        "ok": True, "state": st, "why": why,
        "local_internal_version": local_v,
        "remote_etag": remote.get("etag"),
        "remote_last_modified": remote.get("last_modified"),
        "baseline_etag": meta.get("published_etag"),
        "baseline_last_modified": meta.get("published_last_modified"),
        "remote_deep_version": dv,
        "hub_url": meta.get("hub_url"),
        "used_cache": used_cache,
    }

    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return

    if args.quiet:
        if st == "changed":
            print("🔔 unified-matrix 有新版本（远端更新于 %s）→ %s"
                  % (remote.get("last_modified") or "?", meta.get("hub_url")))
        return

    print("unified-matrix 更新检查（依据：发布产物身份，不比版本号）")
    print("  包内开发版本 : %s" % local_v)
    print("  远端最后更新 : %s" % (remote.get("last_modified") or "?"))
    print("  本包基线     : %s" % (meta.get("published_last_modified") or "?"))
    if st == "same":
        print("  ✅ 结论：远端与你的安装一致，无需更新。")
    elif st == "changed":
        print("  🔔 结论：远端已有更新版本，建议重新安装（%s）。" % meta.get("hub_url"))
        print("     %s" % why)
    elif st == "no_baseline":
        print("  · 本包未记录发布基线——无法比对（%s）。" % why)
    else:
        print("  · 无法判定（%s）。" % why)
    if dv:
        print("  远端包内版本 : %s（--deep 下载读取）" % (dv or "未读到"))


if __name__ == "__main__":
    main()
