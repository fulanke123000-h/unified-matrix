# -*- coding: utf-8 -*-
"""setup_hooks.py — 跨 harness 的「Stop 门禁」接线助手（只生成配方 / 幂等写入，不含任何技能逻辑）。

为什么存在：
  WorkBuddy / CodeBuddy / Claude Code / TraeWork / DeepSeekHarness / 千问办公 / 灵犀 / Codex /
  Cursor / OpenClaw… 各家的 hook 配置文件位置与结构都不同，本技能无法穷举。于是把它做成
  「三层降级」：
    T0 — 只用 SKILL.md（任何能加载技能的 harness 都成立，无需任何接线）
    T1 — 手动核验：任何有 python + shell 的 harness，收尾前直接跑 core CLI
         `python verifier/audit_verifier.py <交付物.md> [tool_log.json]`
    T2 — 原生 hook：把 verifier/ 下的 run_as_hook.py / memory_hook.py / probe_hook.py 挂到
         harness 的「回合结束 / Stop」事件（WorkBuddy/CodeBuddy/Claude Code 同源契约）。

设计原则（可移植性）：
  - 命令一律用「运行本脚本的同一解释器」(sys.executable) + 本目录内脚本的绝对路径(__file__ 推导)，
    绝不写死任何用户名 / 绝对路径 —— 换机器 / 换 harness 都成立。
  - 默认只 **打印配方**，不写盘：未知 harness 的配置位置与结构无从假设，「打印」是通用出口。
  - --write 仅针对 Claude-Code 系 settings.json（先备份、幂等合并）；--uninstall 撤销。

用法：
  python setup_hooks.py                # 打印三层配方 + 可直接粘贴的 JSON 片段（默认）
  python setup_hooks.py --shell        # 只打印一行可粘贴的 shell 命令
  python setup_hooks.py --write <path> # 幂等合并进指定 settings.json（先备份）
  python setup_hooks.py --uninstall <path>
  python setup_hooks.py --where        # 打印探测到的常见 harness 配置路径是否存在
"""
import sys, os, json, argparse, datetime, shutil

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))          # .../unified-matrix/verifier
SKILL_ROOT = os.path.dirname(HERE)                          # .../unified-matrix
PY = sys.executable or "python3"
RUN_AS = os.path.join(HERE, "run_as_hook.py")
PROBE = os.path.join(HERE, "probe_hook.py")
MEM = os.path.join(HERE, "memory_hook.py")
CORE = os.path.join(HERE, "audit_verifier.py")
CHECK_UPDATE = os.path.join(HERE, "check_update.py")
SELFCHECK = os.path.join(HERE, "selfcheck.py")
# 自动触发（挂 UserPromptSubmit，每用户回合一次；两者都 fail-open、绝不阻断）：
#   更新检查——缓存 24h，有新版本才吭声；
#   安装自检——按安装指纹去重，健康则一次安装只跑一次，有问题才每 24h 提醒一次。
UPDATE_HOOK_ARGS = "--hook --cache-hours 24"
SELFCHECK_HOOK_ARGS = "--hook --cache-hours 24"

# 常见 harness 的 hook 配置候选路径（探测用；不作为「真理清单」，未知 harness 一律走 --print）
CANDIDATES = [
    ("WorkBuddy / CodeBuddy", os.path.join(os.path.expanduser("~"), ".workbuddy", "settings.json")),
    ("Claude Code",           os.path.join(os.path.expanduser("~"), ".claude", "settings.json")),
    ("Codex CLI",             os.path.join(os.path.expanduser("~"), ".codex", "config.json")),
    ("Cursor",                os.path.join(os.path.expanduser("~"), ".cursor", "settings.json")),
]


def _q(p):
    """含空格才加引号（与既有可用的未加引号写法保持一致）。"""
    return '"%s"' % p if " " in p else p


def _cmd(script, extra=""):
    base = "%s %s" % (_q(PY), _q(script))
    return (base + " " + extra).strip() if extra else base


def build_hooks():
    """返回 Claude-Code 系契约的 hooks 字典（其余同源 harness 可直接用）。"""
    return {
        "Stop": [
            {"hooks": [{"type": "command", "command": _cmd(RUN_AS)}]},
            {"hooks": [{"type": "command", "command": _cmd(PROBE)}]},
            {"hooks": [{"type": "command", "command": _cmd(MEM)}]},
        ],
        "PreToolUse": [{"hooks": [{"type": "command", "command": _cmd(PROBE)}]}],
        "PostToolUse": [{"hooks": [{"type": "command", "command": _cmd(PROBE)}]}],
        # UserPromptSubmit = 每用户回合自动跑一次 → 这里挂「自动更新检查 + 自动安装自检」。
        # 两者都自带缓存/去重与 fail-open，默认静默，仅在真有新版本 / 真有问题时才吭声。
        "UserPromptSubmit": [
            {"hooks": [{"type": "command", "command": _cmd(PROBE)}]},
            {"hooks": [{"type": "command", "command": _cmd(CHECK_UPDATE, UPDATE_HOOK_ARGS)}]},
            {"hooks": [{"type": "command", "command": _cmd(SELFCHECK, SELFCHECK_HOOK_ARGS)}]},
        ],
    }


def print_recipe():
    print("=" * 68)
    print("unified-matrix — Stop 门禁接线配方（跨 harness）")
    print("=" * 68)
    print("技能根目录 : %s" % SKILL_ROOT)
    print("解释器     : %s" % PY)
    print()
    print("【T0】无需接线。导入本 SKILL.md 即获得完整六层推理协议（任何 harness）。")
    print()
    print("【T1】手动核验（任何有 python+shell 的 harness，收尾前跑一次即可）")
    print("      %s %s <交付物.md> [tool_log.json]" % (_q(PY), _q(CORE)))
    print("      记忆账本自查： %s %s" % (_q(PY), _q(os.path.join(SKILL_ROOT, "memory_validate.py"))))
    print("      环境自检：     %s %s" % (_q(PY), _q(SELFCHECK)))
    print("      更新检查：     %s %s" % (_q(PY), _q(CHECK_UPDATE)))
    print()
    print("【T2】原生 hook（若你的 harness 支持「回合结束 / Stop」事件）")
    print("      逐条把下列命令挂上去（顺序无关；run_as_hook 是门禁，probe/memory 是旁路）：")
    print("        门禁(Stop)      : %s" % _cmd(RUN_AS))
    print("        探针(Stop 等)   : %s" % _cmd(PROBE))
    print("        记忆写入口(Stop): %s" % _cmd(MEM))
    print("  ── 自动触发（推荐，回应「用户不会主动查」）——挂「用户提交回合」事件（UserPromptSubmit）：")
    print("        自动更新检查    : %s" % _cmd(CHECK_UPDATE, UPDATE_HOOK_ARGS))
    print("        自动安装自检    : %s" % _cmd(SELFCHECK, SELFCHECK_HOOK_ARGS))
    print("      （两者自带缓存/去重：更新检查每机每天最多联网一次、有新版本才吭声；")
    print("        自检健康则一次安装只跑一次、只报 FAIL。关闭：环境变量 UM_NO_AUTOCHECK=1）")
    print()
    print("  可直接粘贴的 JSON 片段（Claude-Code 系契约；WorkBuddy/CodeBuddy/Claude Code 通用）：")
    print()
    print(json.dumps({"hooks": build_hooks()}, ensure_ascii=False, indent=2))
    print()
    print("  · Claude-Code 系可省事： %s --write <你的 settings.json 路径>" % _q(os.path.abspath(__file__)))
    print("  · 其他 harness：把上面的 JSON 按它的 schema 改写；改不了就走 T1（不接线也完全可用）。")
    print()
    print("提示：hook 全部 fail-open（清单一致性门禁的「真孤儿」会阻断，其自身异常亦为 fail-open），接得上就接、")
    print("      接不上不影响核心能力——本技能的核心价值在 SKILL.md，不在 hook。")


def _loader(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _touches_ours(cmd):
    if not isinstance(cmd, str):
        return False
    norm = cmd.replace("\\", "/")
    return HERE.replace("\\", "/") in norm


def _strip_ours(groups):
    """移除既有定义中指向本技能 verifier/ 的条目，返回（保留项, 移除数）。"""
    kept, removed = [], 0
    for g in groups if isinstance(groups, list) else []:
        hs = g.get("hooks", []) if isinstance(g, dict) else []
        if any(_touches_ours(h.get("command", "")) for h in hs):
            removed += 1
        else:
            kept.append(g)
    return kept, removed


def do_write(path):
    desired = build_hooks()
    existed = os.path.isfile(path)
    if existed:
        try:
            cfg = _loader(path)
        except Exception as e:
            print("✗ 目标不是合法 JSON，未改动：%s (%s)" % (path, e))
            sys.exit(1)
        bak = "%s.bak.%s" % (path, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copyfile(path, bak)
        print("已备份原文件 -> %s" % bak)
    else:
        cfg = {}
    hooks = cfg.get("hooks")
    if not isinstance(hooks, dict):
        hooks = {}
        cfg["hooks"] = hooks
    total_removed = 0
    for ev, groups in desired.items():
        kept, removed = _strip_ours(hooks.get(ev, []))
        total_removed += removed
        hooks[ev] = kept + groups
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已写入 %s（清理旧条目 %d 条、新增 %d 事件）" % (path, total_removed, len(desired)))


def do_uninstall(path):
    if not os.path.isfile(path):
        print("目标不存在，无需卸载：%s" % path)
        return
    cfg = _loader(path)
    hooks = cfg.get("hooks", {})
    removed = 0
    for ev in list(hooks.keys()):
        kept, r = _strip_ours(hooks.get(ev, []))
        removed += r
        if kept:
            hooks[ev] = kept
        else:
            del hooks[ev]
    bak = "%s.bak.%s" % (path, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copyfile(path, bak)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已卸载（移除 %d 条本技能 hook），备份 -> %s" % (removed, bak))


def do_where():
    print("探测到 / 未探测到的常见 harness 配置路径：")
    for name, p in CANDIDATES:
        print("  [%s] %-22s %s" % ("存在" if os.path.isfile(p) else "  - ", name, p))
    print("\n未列出你的 harness？用 --print 拿配方，按它的 schema 贴进去即可（或走 T1 手动核验）。")


def main():
    ap = argparse.ArgumentParser(description="unified-matrix 跨 harness 接线助手")
    ap.add_argument("--print", dest="print_only", action="store_true", help="打印配方（默认行为）")
    ap.add_argument("--shell", action="store_true", help="只打印一行可粘贴的 shell 命令")
    ap.add_argument("--where", action="store_true", help="探测常见 harness 配置路径")
    ap.add_argument("--write", metavar="PATH", help="幂等合并进指定 settings.json（先备份）")
    ap.add_argument("--uninstall", metavar="PATH", help="从指定 settings.json 移除本技能 hook")
    args = ap.parse_args()

    if args.print_only:          # 显式 --print：真的读它（否则该 flag 被解析却从不被读取＝死参数）
        print_recipe()
    elif args.shell:
        print(_cmd(RUN_AS))
    elif args.where:
        do_where()
    elif args.write:
        do_write(args.write)
    elif args.uninstall:
        do_uninstall(args.uninstall)
    else:                        # 未给任何参数 = 默认打印配方
        print_recipe()


if __name__ == "__main__":
    main()
