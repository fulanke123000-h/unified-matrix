#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
元矩阵交互诊断盘  matrix_pan.py  v1.0.10
================================================================

面向「元矩阵交互理论」的非玄学诊断工具。

借用六爻纳甲「起卦 → 装卦 → 断卦」的工程骨架，但彻底替换其内核：

    六爻（玄学）              本工具（非玄学）
    -----------------------   ------------------------------------
    铜钱/时间/数字随机起卦  →  交互事实采集（6 项可观察输入）
    初→上六爻（时间序列）   →  六个尺度层级（尺度序列）
    阴爻/阳爻               →  断交互(0) / 建交互(1)
    纳甲（干支）            →  交互属性标注（主体-对象-介质-频率）
    五行                    →  交互群功能（木火土金水）
    六亲                    →  ✅ 以用神为参照的五行关系运算（生→促进 / 克→抑制 / 比和→同类，v1.0.7）
                               注：v1.0.3 删除的是编造的「交互角色」映射（元矩阵语料零命中，見 SKILL.md「禁止编造」专条）；
                               现行六亲是 五行 的合法关系演算，非编造角色，故保留。
    世应                    →  观测锚点 ↔ 干预靶点
    六神（青龙朱雀勾陈螣蛇白虎玄武）
                            →  ❌ 不进入计算（映射不合法，v1.0.2 判定删除，见 SKILL.md「六神不映射」专条）
                               六神是「事象性质/场域气氛」的双面分类符号，且按日干环形排布（与爻的实际状态无关）；
                               交互形式是「关系质量」的单向光谱且必须由观察举证。二者不同维度，强行映射不合法。
                               其「位置」功能由爻位序号承担，其「情态」功能不予继承。
                               仅以「六气↔六神」语义桥供熟悉六爻者参照，不构成映射、不参与任何运算。
    旺衰（月令生扶）        →  阻尼等级（临界/欠/过）
    用神                    →  杠杆点
    应期                    →  交互时间尺度
    断吉凶                  →  结构化诊断 + 可证伪的反证提示

两个引擎：
    pan    交互网络排盘      —— 结构层诊断（能量怎么流、在哪耗散、网络长什么样）
    phase  替代相位判定      —— 方向层诊断（现在该往哪去、这一刀该不该切）

    ⚠ 本工具不预测未来、不论吉凶、不涉任何神秘主义。
      所有输入必须来自可观察事实；所有输出必须可被证据复核或证伪。

用法：
    python matrix_pan.py guide
    python matrix_pan.py pan   --yao "1,0,1,1,0,1" [--phase ...] [--form ...] [--damp ...]
    python matrix_pan.py phase --paradox 1 --stuck 2 --energy 中 --time 高 --risk 高 --variation 1 --meta 1
    python matrix_pan.py demo
    python matrix_pan.py pan --yao "1,1,1,0,1,1" --json

纯 Python 实现，无第三方依赖，Python 3.7+
"""

import argparse
import json
import re
import sys

try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# =====================================================================
# 一、常量表：六爻层级（自下而上 = 尺度递增 = 五行相生环闭合）
# =====================================================================
# 设计说明：六爻不是时间序列，而是**尺度序列**——从最小功能单元到最大场域。
# 六个层级的默认行归属按五行相生顺序排列：水→木→火→土→金→水，恰好闭合一圈生环，
# 因此"初爻水 → 上爻水"构成一个可读的循环闭合点。

YAO_LAYER = [
    # (序号, 爻名, 层级名, 尺度含义, 默认行, 该层级的"断"意味着什么)
    (1, "初爻", "节点内", "最小功能单元的自洽性与内在储备", "水",
     "节点失去自我维持能力，元退化的最微观起点"),
    (2, "二爻", "节点间", "两个节点之间的直接通路与互信息", "木",
     "直接通路中断，互信息趋零，信息孤岛形成"),
    (3, "三爻", "群内", "交互群内部的协同密度", "火",
     "群内协同瓦解，高内聚退化为各自为战"),
    (4, "四爻", "群间", "跨群接口、协议与翻译机制", "土",
     "跨群翻译失效，群与群之间不可通约"),
    (5, "五爻", "网络", "整体拓扑定型与规则结构", "金",
     "网络级规则失效，拓扑解体，无统一协议"),
    (6, "上爻", "场", "外部生态位与更大尺度环境", "水",
     "生态位丧失，系统脱离其赖以存在的场"),
]

# 六爻精标映射（用于执行序列的尺度层还原，避免被压成三粗层丢失粒度）
YAO_FINE = {i: "%s·%s" % (y[1], y[2]) for i, y in enumerate(YAO_LAYER, 1)}
def fine_layer(yaos):
    """把交叉诊断的粗层 yaos（如 [1, 2]）还原为六爻精标串。"""
    if not yaos:
        return "—"
    return " / ".join(YAO_FINE[p] for p in yaos)

PHASE_FUNC = {
    "木": "创新力（生发 / 规划 / 扩张）",
    "火": "峰值输出（显现 / 连接 / 繁荣）",
    "土": "承载转化（平台 / 稳定 / 中转）",
    "金": "组织效率（收敛 / 结构化 / 规则）",
    "水": "储备潜能（涵藏 / 蛰伏 / 潜沉）",
}

# 促进（生）：正向资源流，为下一行提供能量与支撑
PROMOTE = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
# 抑制（克）：负反馈调节，防止下一行过度发展
INHIBIT = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}

PROMOTE_DESC = {
    ("木", "火"): "创新为显现提供燃料",
    ("火", "土"): "显现产出资源回馈平台",
    ("土", "金"): "平台为规则化提供操作面",
    ("金", "水"): "规则化把精华沉淀为储备",
    ("水", "木"): "储备为新一轮创新供能",
}
INHIBIT_DESC = {
    ("木", "土"): "创新疏通、防止平台僵化",
    ("土", "水"): "平台制约、防止储备泛滥",
    ("水", "火"): "储备冷却、防止输出过亢",
    ("火", "金"): "输出熔炼、防止规则过紧",
    ("金", "木"): "规则修剪、防止创新无序扩张",
}

# 反向索引：谁克制我 —— SUPPRESSOR[我] = 克制我的那一行
SUPPRESSOR = {v: k for k, v in INHIBIT.items()}

# 五行病理：交互群功能的四类实现路径（出处：元矩阵76.0）
# 生 → 促进 ｜ 克 → 抑制 ｜ 乘 → 过度抑制 ｜ 侮 → 反向抑制 ｜ 阴阳离决 → 递归链断裂
# 乘与侮不是两种「程度」，是两种**相反的方向**：
#   乘 = 克制方过亢 → 自上而下的暴政（压制超出正常调节范围）
#   侮 = 被克制方过亢 → 自下而上的反叛（生克关系颠倒）
# 二者干预方向完全相反，误判会让干预本身变成加重病情。
PATHOLOGY_PATHS = [
    ("合法实现", "生克制化",
     "促进与抑制的动态平衡",
     "维持。此时任何主动干预都是在给一个本来平衡的系统引入扰动。"),
    ("阳过旺型异化实现", "乘 → 过度抑制",
     "一方功能过亢，对其所克制的另一方施加远超正常调节范围的、破坏性的压制",
     "削弱过亢方 或 增强被压制方——二选一。同时动会一边削弱调节、一边放大执行。"),
    ("阴过旺型异化实现", "侮 → 反向抑制",
     "被克制的一方过亢，反过来压制了原本克制它的另一方，生克关系颠倒",
     "重整生克秩序（先把「谁该管谁」定清楚）。此时补任何一方都是在给对抗双方送弹药。"),
    ("阴阳离决型异化实现", "递归链断裂 / 交互群功能紊乱",
     "促进与抑制关系网络全面瓦解，功能单元不再构成递归循环，整体实现梯度塌陷",
     "系统级重构与重启，而非局部修补。离决状态下任何局部优化都会被失序结构吞掉。"),
]

# 交互形式四种（出处：元矩阵57.0）
# ⚠ 这是「每一爻独立采集的观察项」，不是任何玄学符号的译名。
#   六个爻位各自填四种之一、允许重复；取值只来自观察事实，不来自任何排布规则。
#   曾误将「六神」（6 位）映射到此，v1.0.2 已判定该映射不合法并删除——详见 SKILL.md。
# 交互形式四种（出处：元矩阵57.0，原文即为四种，勿自行增删）
FORM_SCORE = {"共创": 3, "对向": 2, "简单": 0, "消耗": -2}
FORM_DESC = {
    "共创": "共同创造出全新事物/价值/领域——最高质量的交互",
    "对向": "双向赋能、相互强化——健康的正和交互",
    "简单": "基础性的、一次性的等价交换——交易完成后关系无变化，不沉淀",
    "消耗": "一方获益以另一方损耗为代价——零和内耗",
}
# 净熵支权重（正=耗散，负=净摄入负熵）
FORM_ENTROPY = {"共创": -1.0, "对向": -0.6, "简单": 0.0, "消耗": 1.4}

# 系统势能（Capacity）：四大诊断维度之一，出处：元矩阵「态势力能场」术语体系
# 与交互阻尼严格区分——势能=「有多少本钱」（力量大小），阻尼=「响应有多快」（响应特性）。
# 二者正交：可旺而过阻尼（钱多但迟缓），亦可衰而欠阻尼（钱少但灵敏）。
CAPACITY_SCORE = {"高": 2, "中": 0, "低": -2}
CAPACITY_ENTROPY = {"高": -0.3, "中": 0.0, "低": 0.5}
CAPACITY_DESC = {
    "高": "势能充沛：本钱足、恢复力强、抗干扰，可支付替代的熵支",
    "中": "势能一般：维持现状尚可，无力承担额外的结构变动",
    "低": "势能枯竭：疲惫、僵化、易受打击——此时增能优先于调场",
}

DAMP_SCORE = {"临界": 2, "欠": 0, "过": -1}
DAMP_DESC = {
    "临界": "响应最快且无振荡——最优动力学状态",
    "欠": "响应快但反复振荡，能量在来回摆动中耗散",
    "过": "迟缓僵化，路径依赖，变革阻力极大",
}
DAMP_ENTROPY = {"临界": -0.5, "欠": 0.5, "过": 1.0}

# 状态：建交互(1) / 断交互(0)
STATE_SCORE = {1: 3, 0: 1}
STATE_ENTROPY = {1: 2.0, 0: 0.4}
STATE_NAME = {1: "建交互", 0: "断交互"}
STATE_YAO = {1: "━━━ (阳 / 1)", 0: "━ ━ (阴 / 0)"}

# 行功能状态判定阈值（按该行所有爻的平均得分）
PHASE_STATE_TH = {"突出": 8.0, "稳定": 4.0}

# 八卦：按自下而上的比特值索引（阳=1，初爻为最低位）
GUA_BY_VALUE = {0: "坤", 1: "震", 2: "坎", 3: "兑", 4: "艮", 5: "离", 6: "巽", 7: "乾"}

# 今天八卦：八个动力极点 —— 注意这是元矩阵的原创重释，不是传统卦义
POLE = {
    "乾": ("创造", "阳", "动", "恒常创造：系统持续产生新质的能力"),
    "震": ("启动", "阳", "动", "爆发启动：从静到动的临界一跃"),
    "坤": ("承载", "阴", "动", "绝对顺受：以接纳为方式的变化"),
    "坎": ("适应", "阴", "动", "险中求变：在约束与危险中寻找出路"),
    "离": ("桥接", "阳", "静", "翻译与嫁接：把高维理念降维给大众——唯一单极"),
    "巽": ("渗透", "阴", "静", "无形渗透：以柔性与长期作用改变结构"),
    "艮": ("止固", "阴", "静", "坚守界限：止住耗散，守住底线"),
    "兑": ("和谐/元编程", "中心", "中心", "自指、动态平衡与元编程的元点"),
}

QUADRANT = {
    ("阳", "动"): "Ⅰ 象限（主动·变化）",
    ("阴", "动"): "Ⅱ 象限（被动·变化）",
    ("阳", "静"): "Ⅲ 象限（主动·稳定）",
    ("阴", "静"): "Ⅳ 象限（被动·稳定）",
    ("中心", "中心"): "中心（元编程点）",
}

SCALE_TIME = {
    "个人": ("节点 — 群", "小时 ~ 天", "3 ~ 7 天后复检"),
    "团队": ("群 — 群间", "天 ~ 周", "2 ~ 4 周后复检"),
    "组织": ("群 — 网络", "周 ~ 季度", "1 ~ 3 个月后复检"),
    "社群": ("网络 — 场", "月 ~ 年", "3 ~ 12 个月后复检"),
    "文明": ("场", "年 ~ 代际", "1 年以上，按代际观察"),
}


# =====================================================================
# 一之二、今天八卦动力构型 · 六气术数 · 承接健康度 · 应期量化
# =====================================================================
# （v1.0.6 引入，来自《六爻映射元矩阵_五条未决问题工程化方案》）
# ⚠ 原子系数仍为「提案·待标定」：是元矩阵已有构造的组合，未引入吉凶神谕、
#    未发明新动力学；系数经真实案例回测后可能调整，当前为工程初值。
#    合法性判准零（需求思维）：每层新增字段都对应一个元矩阵诊断功能位，
#    不是为填六爻符号槽而加。
#    ◇ v1.0.8 起：「六层骨架稳定签名」（相位/潜在五行 profile + 六气签名）
#      已就「读书会/研学类」系统经 4 真实系统×3 独立运营主体回测提升为
#      标定默认（见一之三 CALIBRATED_BASELINE_RG，限定 genre，不覆盖其他类型）。

# —— 当位 γ_k：阳爻居阳位 / 阴爻居阴位 = 当位(+1)，否则不当位(-1) ——
# 六爻位之阴阳：初/三/五 = 阳位，二/四/上 = 阴位
DANGWEI_YANG_POS = {1, 3, 5}
DANGWEI_YIN_POS = {2, 4, 6}

def dangwei_of(pos, yao):
    """γ_k：当位 = +1，不当位 = -1。"""
    if yao == 1 and pos in DANGWEI_YANG_POS:
        return 1
    if yao == 0 and pos in DANGWEI_YIN_POS:
        return 1
    return -1

# —— 极点归属 π_k（重接术数 A1）：按该爻主导交互形式归类到今天八卦极点 ——
# 提案·待标定初版规则；后续以案例回测校准。
FORM_TO_POLE = {
    "共创": "乾",   # 共同创造 → 创造（阳-动）
    "对向": "离",   # 双向赋能 → 桥接（阳-静单极）
    "简单": "坤",   # 一次性等价交换 → 承载（阴-动）
    "消耗": "艮",   # 零和内耗 → 止固（阴-静）
}

# —— 六气术数：态势力能场四维 压成 两轴（充/虚 × 畅/塞）——
# 轴A 势能 = 系统势能（高/中/低）　轴B 流通·相干 = 阻尼 + 形式相干性
# 六气 = 充畅 / 充塞 / 虚畅 / 虚塞
LIUQI_TABLE = {
    "充畅": ("生发", "乾/震（阳-动）", "势能↑、流通↑ —— 健康，可承载让位的熵支"),
    "充塞": ("壅滞", "坤过旺/土滞（阴-动）", "势能↑、流通↓ —— 高势能+过阻尼即元危机画像"),
    "虚畅": ("灵动", "坎（阴-动）", "势能↓、流通↑ —— 灵活但脆弱，禁用高成本断裂"),
    "虚塞": ("枯竭", "艮/金过旺（阴-静）", "势能↓、流通↓ —— 危险，增能优先于调场"),
}

# 六气 ↔ 六神 对照：仅作熟悉六爻者的参照桥，**不构成映射**；
# 六神不进入引擎计算（v1.0.2 判定映射不合法并删除）；此桥仅为熟悉六爻者的语义参照，不构成映射。
LIUQI_SHEN_BRIDGE = {
    "充畅": "青龙（生发/吉顺）",
    "充塞": "勾陈（迟滞/土） / 白虎（肃杀/金）",
    "虚畅": "朱雀（桥接/言辞） / 螣蛇（缠绕）",
    "虚塞": "玄武（暗昧/水）",
}

# —— 今天八卦动力构型量化：P 向量 / 过旺(霸权) / 缺失(黑洞) / 实现效能 E ——
# 全部为提案·待标定阈值。
BAGUA_HEALTHY = {
    "over": 0.80,        # p_i > 此值 且 对内失衡 → 过旺（霸权）
    "miss": 0.15,        # p_i < 此值 → 缺失（黑洞）
    "pair_low": 0.40,    # intra-pair 比 下限
    "pair_high": 2.50,   # intra-pair 比 上限
    "li_low": 0.20, "li_high": 0.70,      # 离（单极）
    "dui_low": 0.30, "dui_high": 0.80,    # 兑（中心）
}
# 目标平衡剖面 p_i*（每对均衡、离适中、兑居中）——提案初值
BAGUA_TARGET = {
    "乾": 0.125, "震": 0.125, "坤": 0.125, "坎": 0.125,
    "艮": 0.125, "巽": 0.125, "离": 0.15, "兑": 0.10,
}

# —— 承接健康度 H_trans 判据矩阵（提案·待标定）——
# 输入：Σ=系统势能(高/中/低) D=阻尼(临界/欠/过) Δ=动爻(0/1) R=递归链连通(0/1)
TRANSITION_MATRIX = [
    ("元危机预警", "Σ=高 且 D=过 且 Δ=0",
     "困于自指循环、逼近哥德尔极限（准G→G），元退化风险高；有能量但锁死"),
    ("承接就绪", "Σ≥中 且 D=临界 且 Δ=1",
     "主动切断条件具备，涌现（E）可启动（必可然：路径必然存在）"),
    ("替代受阻", "Δ=1 但 动爻所在行形式为消耗/断交互",
     "变异点被压制，需 REDU 式干预，否则浮于表面"),
    ("解体风险", "R=断 且 Σ=低",
     "递归链彻底断裂，元解体（递归链完全断裂）"),
]

# —— 应期量化：六尺度 base 时间窗（提案·待标定）——
SCALE_BASE_WINDOW = {
    1: "即时 — 周", 2: "周 — 月", 3: "月 — 季",
    4: "季 — 半年", 5: "半年 — 年", 6: "年 — 数年",
}
# 旺相因子 W：以系统势能替代六爻旺衰（月建日辰）的元矩阵重接（提案）
# 高势能=旺 → 如期(×1.0)；中=相 → 略延(×1.2)；低=休囚死 → 延迟(×1.5~2.0)
YINGXIANG_W = {"高": 1.0, "中": 1.2, "低": 1.8}


# =====================================================================
# 一之三（前移·标定基准）、读书会/研学类 六层骨架稳定签名（CALIBRATED_BASELINE_RG）
#   v1.0.8 曾提升为「标定默认」；v1.0.9 复盘后**维持「提案·待标定」**：
#   原 ω（潜在五行）来源此前未显式化——它依赖分析师对「潜在/现实」的判读，
#   虽非「phase+1」直觉（已核对：旧 ω≠phase+1），但缺乏可复现的推导规则，
#   故「标定默认」为时过早。v1.0.9 落地 A1/A2 重接函数，把 ω 显式归为
#   「节点所属交互群功能五行基线（锚定2，可观察）」，并在 4 案例逐节点以
#   gfunc 字段标注其来源（见 rejie_harness / cross_case_calibration）。
#   六级气签名（充畅×4 + 充塞×2）由真实输入 capacity/damp/form 算出，仍可保留为待标定观察；
#   但 phase/omega profile 与边界错位方向不再作为已标定结论，待 A1/A2 实证复核后再定。
#   限定 genre：仅对读书会/研学类系统调用；不覆盖其他类型。
# =====================================================================

CALIBRATED_BASELINE_RG = {
    "genre": "读书会/研学类",
    "status": "提案·待标定（v1.0.9 降级：原 ω 为手填约定幻象，待 A1/A2 重推后复核）",
    "phase": ["水", "火", "土", "金", "金", "土"],
    "omega": ["火", "火", "土", "木", "金", "木"],
    "liuqi": ["充畅", "充畅", "充畅", "充塞", "充畅", "充塞"],
    # 边界层错位方向（索引→ω指向），用于区分「正常张力」与「真病态」
    "boundary_mismatch": {1: "火", 4: "木", 6: "木"},
    "evidence": (
        "v1.0.8：4 真实系统 × 3 独立运营主体回测；六气签名一致、错位恒在边界层。"
        "v1.0.9：复盘 ω 来源——原 ω 为分析师潜在判读（已核对 ≠ phase+1，但来源未显式化、"
        "不可复现），故基线维持提案级；已落地 A1/A2 重接函数并补标 gfunc，待实证复核。"
        "重推路径：ω = 交互群功能五行基线（锚定2，可观察），phase = ω⊙M(Σ势能,T时间场)。"
    ),
}


# 说明（v3.6.99）：本函数 + a1_omega / a2_phase 在 **unified-matrix 自身流程内无调用点**（其 CLI 只用
# pan/phase/field/ground 等），但它们是 `matrix_pan.py` 的**跨 skill 公共 API**——独立 skill
# `meta-matrix-interaction`（仍安装于本机）在其 SKILL.md「A1/A2 重接函数落地」节明确引用
# （GROUP_FUNCTION_WUXING / a1_omega / a2_phase），且 `meta-matrix-calibration` 专门校准这三个函数。
# 故**保留不删**（删除会使本副本与 meta-matrix-interaction 的 matrix_pan.py v1.0.10 产生漂移）。
# ⚠ a2_phase 的场调制 M 为「提案·待标定」占位（系数未经案例拟合）——**不得把其输出当作已标定结论**。
def check_baseline_deviation(nodes, genre="读书会/研学类", strict=False):
    """比对某系统六层骨架与 CALIBRATED_BASELINE_RG，输出逐层偏差报告。

    nodes：长度 6 的列表，每项为含 "phase"(现实五行) / "qi"(六气) 键的 dict；
           可选含 "omega"(潜在五行，由外部 harness 提供，pan() 不产出)。
    genre：仅当与基线 genre 一致时才做比对（默认 读书会/研学类；不符则返回未评估）。
    strict：False（默认）时，边界层 {1,4,6} 的 ω 指向符合 boundary_mismatch 即视为
            正常张力，不计入「真病态」；True 时逐位严格比对。

    返回 dict：{
      "evaluated": bool, "genre_match": bool,
      "layer_dev": [ {layer, phase_ok, omega_ok, liuqi_ok, omega_dir_ok, note}, ... ],
      "pathologic": [layer, ...],   # 真病态层（非边界错位）
      "summary": str
    }
    """
    if genre != CALIBRATED_BASELINE_RG["genre"]:
        return {"evaluated": False, "genre_match": False,
                "layer_dev": [], "pathologic": [],
                "summary": "genre=%s 与标定基准 %s 不符，未评估（标定默认仅覆盖读书会/研学类）。"
                           % (genre, CALIBRATED_BASELINE_RG["genre"])}

    base = CALIBRATED_BASELINE_RG
    layer_dev = []
    pathologic = []
    for i in range(6):
        n = nodes[i] if i < len(nodes) else {}
        ph = n.get("phase"); om = n.get("omega"); qi = n.get("qi")
        phase_ok = (ph == base["phase"][i])
        omega_ok = (om == base["omega"][i]) if om is not None else None
        liuqi_ok = (qi == base["liuqi"][i])
        omega_dir_ok = True
        note = ""
        if om is not None and not omega_ok:
            if i in base["boundary_mismatch"] and om == base["boundary_mismatch"][i]:
                omega_dir_ok = True
                note = "边界层 ω 指向符合标定错位方向（正常张力，非病态）"
            else:
                omega_dir_ok = False
                note = "非边界层 ω 错位（需警惕）" if i not in base["boundary_mismatch"] \
                       else "边界层 ω 指向偏离标定方向（需警惕）"
        elif om is None:
            note = "ω 未提供，跳过潜在五行比对"
        is_pathologic = ((not phase_ok) or (not liuqi_ok)
                         or (omega_dir_ok is False))
        if is_pathologic and not (note and note.startswith("边界层")):
            pathologic.append(i + 1)
        layer_dev.append({
            "layer": i + 1, "phase_ok": phase_ok,
            "omega_ok": (omega_ok if om is not None else "n/a"),
            "liuqi_ok": liuqi_ok, "omega_dir_ok": omega_dir_ok, "note": note,
        })

    n_path = len(pathologic)
    summary = ("读书会/研学类标定比对完成：%d 层真病态" % n_path
               + ("（层 %s）" % pathologic if n_path else "（整体符合标定骨架签名）")
               + "；边界层错位若不指向标定方向方为病态。")
    return {"evaluated": True, "genre_match": True,
            "layer_dev": layer_dev, "pathologic": pathologic, "summary": summary}


# =====================================================================
# 一之三、元基九柱（公理底座）与 态势力能场五字诀（MOL 数据类型）
# =====================================================================

# 元基九柱：所有元矩阵操作的元概念，自指性奠基时逐项自检
YUANJI = [
    ("系统", "存在的最小单位：由组分通过关系构成、具有边界与功能的整体",
     "我划定的系统边界是什么？边界之外是什么？这个边界是客观的还是我为了方便画的？"),
    ("信息", "降低不确定性的差异；系统感知与编码世界的方式",
     "系统靠什么信息维持自身？哪些信息进不来（盲区）？哪些信息是噪声？"),
    ("交互", "系统之间/内部的作用；一切实现的根本机制",
     "哪些交互在耗能、哪些在产能？有没有「假建交互」（有连接无实质流动）？"),
    ("熵", "无序度；系统维持存在必须持续支付的成本",
     "系统的净熵支是正还是负？它在摄入负熵，还是在靠吃老本苟活？"),
    ("潜在性", "尚未实现但可能实现的全部可能性之海",
     "系统还有哪些没被打开的可能性？这些可能性是被压制了，还是根本没被看见？"),
    ("实现", "潜在性向现实性坍缩的过程；元矩阵的元价值",
     "系统当前正在「实现」什么？这是它真正想要的，还是被诱导的？"),
    ("递归", "系统以自身为对象的自指操作；智慧与适应性的核心指标",
     "系统能审视自己吗？它的递归维数有多深？有没有「递归的递归」（元递归）？"),
    ("观测", "导致潜在性坍缩为现实性的行为；递归观测者即共同创造者",
     "谁在观测这个系统？观测行为本身是否已经在改变它？"),
    ("自指", "系统指向自身的能力；自指结构即「我」",
     "系统的自指结构是什么（它靠什么持续成为自己）？这个结构现在是否已成为枷锁？"),
]

# 态势力能场五字诀 = MOL 的 5 个 primitives
WUZIJUE = [
    ("态", "State", "系统在特定时刻的快照（复杂数据结构）",
     "现在到底是什么状况？请用可观察事实描述，不要用判断和感受。",
     "共识是什么 / 现状是什么"),
    ("势", "Potential", "高维向量场，定义所有可能的未来态及其概率分布",
     "接下来可能往哪走？列出至少 3 条可能路径，包括你不想看到的那条。",
     "趋势有哪些 / 可能性空间"),
    ("力", "Force", "有方向、有强度的向量，驱动态在势场中演变",
     "什么力量在推着它走？谁在推？方向一致还是相互抵消？",
     "斗争与博弈 / 驱动向量"),
    ("能", "Capacity", "标量，系统执行态转换、克服阻力的效率系数",
     "它有没有能力完成这个转换？缺的是能力还是意愿？",
     "信任资本 / 资源与能力储备"),
    ("场", "Field", "关系网络，定义了力与能如何传递的介质",
     "它嵌在什么环境里？环境允许什么、禁止什么？",
     "媒介生态与制度环境"),
]

# MOL 核心函数（生成性语言，非陈述性语言 → 核心命令是 COLLAPSE_TO_REALITY）
MOL_FUNCS = [
    ("DIAGNOSE(system_uri)", "State", "采集数据、映射为当前状态对象",
     "O 观测 / D 诊断"),
    ("MAP_POTENTIAL(state)", "Potential", "推演未来可能性景观，含肯定性与否定性两条吸引子路径",
     "D 推演"),
    ("CALCULATE_GRADIENT(field, target)", "Force", "计算从当前态指向目标态的实现梯度（所需力的向量）",
     "D 推演"),
    ("ASSESS_CAPACITY(state, force)", "Capacity", "评估系统是否有足够能力响应该力；不足则先调场增能",
     "D 推演 / I 干预"),
    ("INTERVENE(uri, force, type)", "New_State", "施加力，引导系统向目标态坍缩",
     "I 干预"),
]

MOL_INTERVENE_TYPES = [
    ("ADJUST_FIELD", "调场", "改变系统所处的场——修改规则、制度、接口、环境"),
    ("BOOST_CAPACITY", "增能", "增强系统自身的能力——培训、资源注入、工具、授权"),
    ("APPLY_FORCE", "用力", "直接施加推动力——政策、项目、强制性动作"),
]

# REDU 对外（他者）干预的三条伦理判据 —— 整套理论的红线
REDU_ETHICS = [
    ("合法性判据", "伦理优先",
     "我（我们）有权利对他者执行「切断」操作吗？",
     "必须严格审视动机：是出于真正的「赋能」（帮助他者实现其潜能），"
     "还是出于「控制」（让他者符合我的期望）？前者边界极窄，后者是绝对的禁区。"
     "通常，唯一可能的合法性来自于他者明确的、清醒的请求与授权。"),
    ("有效性判据", "能力评估",
     "即使动机纯正，我（我们）有能力承担干预的后果吗？",
     "必须评估你是否真正理解了对方的「哥德尔极限」，"
     "以及是否有足够的资源和智慧来承担切断之后的后果。"
     "鲁莽的干预比不作为的危害大得多。"),
    ("必要性判据", "最后手段",
     "这是唯一的选择吗？是否存在奥迭环等其他代价更小的路径？",
     "锐渡协议必须是「最后手段」。只有当对方的否定性路径将导致其必然的、"
     "灾难性的元解体，且所有其他温和干预均已失效时，"
     "外部锐渡协议才在伦理上具有一丝可辩性。"),
]

# 锐渡协议 REDU：**三步动作（R-E-D）＋ 一个标的（U）**——pan 执行序列内联、phase 行动步骤共用，单一事实源
REDU_PROTOCOL = [
    ("R 识别", "精准界定那个「哥德尔极限」究竟是什么，即自指结构的内在悖论点。"
                "写下来，不要用模糊的焦虑代替具体的悖论。"),
    ("E 评估", "冷静评估递归链断裂风险等级。此步直接决定战略意图——本盘意图定为「涌现（E）」。"),
    ("D 切断", "执行主动切断。这是主动的、需要勇气的认知手术，不是被动的崩溃。"
                "明确断什么、保留什么。"),
    ("U 替换（标的，不是第四步）",
     "**没有人「执行 U」**——U 是这条路走完时的标的：位置被新东西接走。"
     "**责任止于切断**：动手者只负责切断的正当性、不可逆性与代价；"
     "接上来的是谁、接不接得住，不由他决定。"),
]

# 锐渡的三个操作（侵入深度递增，优先级递减）——能②就不③，能③就不①
REDU_OPERATIONS = [
    ("② 切断自己与它的连接",
     "**最浅的一刀**：只切「我与它之间」的接口，不动它内部。保护性锐渡走这条路，"
     "**不落任何格**——产物是「自己没被拖进去」。"),
    ("③ 给它内部已经长出来的让路",
     "把资源／通路／合法性从旧占位挪给已经长出来的新东西。"),
    ("① 切断它内部的某部分",
     "**最深的一刀**：切它内部的旧占位。**催化性锐渡 ＝ ①＋③，必须两全**——"
     "切旧的那一刀，同时就是腾位的那一刀（**「切即是腾」**）。"
     "**只做①（切了没人接）⇒ 位置空着，落 S —— 那不是锐渡，是把一件事做了一半。**"),
]
REDU_OPERATION_RULE = (
    "**能②就不③，能③就不①。** 只要还有更浅的那一格没试过，默认答案是「不动刀」"
    "——这是「必要性」闸门的具体化。**注意：①③单独用在非元危机下是正当的**，"
    "它们本来就是 ODDIER 的两只手（①＝调场／③＝增能）。")
REDU_RESPONSIBILITY = (
    "**责任止于切断**：动手者负责切断的正当性、不可逆性与代价；**他不负责**"
    "接上来的是谁、长成什么样、能不能长住。凡涉动刀，须显式声明"
    "「我只负责到切断为止；接上来的是什么、接不接得住，不由我决定」。")


# =====================================================================
# 一之三、引擎零：自指性奠基（ground）与 五字诀扫描（field）
# =====================================================================

def build_ground(answers=None, question="", scale="组织"):
    """自指性奠基：一切实践的前提。按元基九柱逐项自检。

    answers: dict, key = 九柱名（系统/信息/交互/熵/潜在性/实现/递归/观测/自指）
             value = 该柱的自检陈述；未提供则视为未作答。
    """
    answers = answers or {}
    items = []
    answered = 0
    for name, meaning, probe in YUANJI:
        a = (answers.get(name) or "").strip()
        if a:
            answered += 1
        items.append({
            "pillar": name, "meaning": meaning, "probe": probe,
            "answer": a, "done": bool(a),
        })
    coverage = round(answered / len(YUANJI), 2)

    if coverage == 1.0:
        verdict = "自指性奠基完成——九柱全部作答，可以进入诊断。"
    elif coverage >= 0.6:
        verdict = "自指性奠基不完整（%d/%d）。可以进入诊断，但须意识到未作答的柱子就是你的盲区，"
        verdict = verdict % (answered, len(YUANJI))
    else:
        verdict = ("自指性奠基严重不足（%d/%d）。此时任何诊断与干预都应暂缓——"
                   "在不清醒认识自身状态、偏见与边界的情况下行动，"
                   "本身就是一种「异化实现」的风险。" % (answered, len(YUANJI)))

    return {
        "question": question, "scale": scale,
        "items": items, "coverage": coverage, "answered": answered, "verdict": verdict,
        "reminder": [
            "自指性奠基不是一次性动作，它贯穿整个工作流始终——"
            "每一次诊断之后、每一次干预之后，都要重新做一次。",
            "特别警惕：对自身自由能的系统性高估、对风险的系统性低估。"
            "这是自指结构最常见的自我保护性失真。",
            "若诊断对象是他人/他系统，须承认「位置距离」："
            "你永远无法完全理解另一个系统的困境，贸然的拯救往往是另一种暴力。"
            "正确的姿态是「递上工具」，而非替它做决定。",
        ],
    }


def build_field(answers=None, question="", scale="组织"):
    """态势力能场五字诀扫描 = MOL 的 5 个 primitives 采集。

    answers: dict, key = 态/势/力/能/场
    """
    answers = answers or {}
    items = []
    filled = 0
    for ch, en, meaning, probe, social in WUZIJUE:
        a = (answers.get(ch) or "").strip()
        if a:
            filled += 1
        items.append({
            "char": ch, "en": en, "meaning": meaning,
            "probe": probe, "social": social, "answer": a, "done": bool(a),
        })
    coverage = round(filled / len(WUZIJUE), 2)

    notes = []
    missing = [it["char"] for it in items if not it["done"]]
    if missing:
        notes.append("未采集：%s。缺失项将导致后续的 CALCULATE_GRADIENT（计算实现梯度）"
                     "没有完整输入——梯度算不出来，干预就成了拍脑袋。" % "、".join(missing))
    if not answers.get("势"):
        notes.append("「势」最常被跳过，却最关键：不列出可能路径（尤其是你不想看到的那条），"
                     "就会把「唯一可见的路」误当成「唯一的路」。")
    if not answers.get("场"):
        notes.append("「场」常被忽略：很多看似是「能」不足的问题（人不行、钱不够），"
                     "本质是「场」的问题（规则不允许、环境不接纳）。"
                     "判错这一条会导致 ADJUST_FIELD 与 BOOST_CAPACITY 用反——"
                     "该改规则时却去搞培训，白花自由能。")

    return {
        "question": question, "scale": scale,
        "items": items, "coverage": coverage, "filled": filled, "notes": notes,
        "mol_chain": [
            "① current_state = DIAGNOSE(system)          → 得到【态】",
            "② potential = MAP_POTENTIAL(current_state)  → 得到【势】（含肯定性/否定性双路径吸引子）",
            "③ force = CALCULATE_GRADIENT(potential, target) → 得到所需的【力】",
            "④ capacity = ASSESS_CAPACITY(current_state, force) → 检验【能】是否够",
            "⑤ 若 capacity < THRESHOLD，先 INTERVENE(..., ADJUST_FIELD) 调【场】",
            "   再 INTERVENE(..., BOOST_CAPACITY) 增【能】",
            "⑥ new_state = INTERVENE(system, force, APPLY_FORCE) → 引导坍缩至目标态",
        ],
        "intervene_types": MOL_INTERVENE_TYPES,
    }


# =====================================================================
# 二、引擎一：交互网络排盘（pan）
# =====================================================================

def parse_list(raw, n, cast, name):
    if raw is None:
        return None
    parts = [p.strip() for p in str(raw).replace("，", ",").split(",") if p.strip() != ""]
    if len(parts) != n:
        raise ValueError("%s 需要 %d 项（逗号分隔），实际收到 %d 项" % (name, n, len(parts)))
    return [cast(p) for p in parts]


def build_pan(yao, phases=None, forms=None, damps=None, dong=None,
              capacity=None, question="", scale="组织", subject="", target="",
              poles=None, woshen=None):
    """构建交互网络排盘。yao 为 6 个 0/1，索引 0 = 初爻。"""
    if len(yao) != 6:
        raise ValueError("--yao 需要 6 个 0/1")

    n = len(yao)
    if phases is None:
        phases = [YAO_LAYER[i][4] for i in range(n)]          # 默认按生环顺序
    if forms is None:
        # 断交互默认按"有序退实现"处理（简单：关系回到无变化状态）
        forms = ["对向" if y == 1 else "简单" for y in yao]
    if damps is None:
        damps = ["临界"] * n
    if capacity is None:
        # 默认「中」= 0 分，不改变既有评分，保证向后兼容
        capacity = ["中"] * n
    if dong is None:
        dong = []
    if poles is None:
        poles = [None] * n

    for p in phases:
        if p not in PHASE_FUNC:
            raise ValueError("未知的交互群功能：%s（应为 木/火/土/金/水）" % p)
    for pp in poles:
        if pp is not None and pp not in POLE:
            raise ValueError("未知的今天八卦极点：%s（应为 乾/震/坤/坎/离/巽/艮/兑）" % pp)
    for f in forms:
        if f not in FORM_SCORE:
            raise ValueError("未知的交互形式：%s（应为 共创/对向/简单/消耗）" % f)
    for d in damps:
        if d not in DAMP_SCORE:
            raise ValueError("未知的阻尼等级：%s（应为 临界/欠/过）" % d)
    for c in capacity:
        if c not in CAPACITY_SCORE:
            raise ValueError("未知的系统势能等级：%s（应为 高/中/低）" % c)

    rows = []
    for i in range(n):
        idx, yname, layer, meaning, _dphase, break_meaning = YAO_LAYER[i]
        y = yao[i]
        score = (STATE_SCORE[y] + DAMP_SCORE[damps[i]]
                 + FORM_SCORE[forms[i]] + CAPACITY_SCORE[capacity[i]])
        entropy = (STATE_ENTROPY[y] + DAMP_ENTROPY[damps[i]]
                   + FORM_ENTROPY[forms[i]] + CAPACITY_ENTROPY[capacity[i]])
        pole = assign_pole(forms[i], poles[i])
        dw = dangwei_of(idx, y)
        lq = compute_liuqi(capacity[i], damps[i], forms[i])
        rows.append({
            "pos": idx, "yao": yname, "layer": layer, "meaning": meaning,
            "state": y, "state_name": STATE_NAME[y],
            "phase": phases[i], "form": forms[i], "damp": damps[i],
            "capacity": capacity[i],
            "dong": (idx in dong),
            "score": score, "entropy": round(entropy, 2),
            "break_meaning": break_meaning,
            "pole": pole, "dangwei": dw,
            "liuqi": lq["qi"], "liuqi_axis": (lq["axis_a"], lq["axis_b"]),
        })

    # （v1.0.3 已删除「交互角色」：该概念为建 skill 时编造，元矩阵语料零命中，
    #   且原实现是按爻位硬编码的常量——与六神「按日干排布」同病，甚至更甚。
    #   不要以任何形式恢复，也不要为了填满六个爻位而新增任何未见于语料的字段。）

    pan = {
        "question": question, "scale": scale,
        "subject": subject or "（未指定：默认以决策主体为观测锚点）",
        "target": target or "（未指定：默认以最虚弱的功能行为靶点）",
        "rows": rows,
    }

    # ---- 内卦 / 外卦：下三爻=内部构型，上三爻=外部构型 ----
    nei_val = yao[0] * 1 + yao[1] * 2 + yao[2] * 4
    wai_val = yao[3] * 1 + yao[4] * 2 + yao[5] * 4
    nei_gua = GUA_BY_VALUE[nei_val]
    wai_gua = GUA_BY_VALUE[wai_val]
    pan["nei_gua"], pan["wai_gua"] = nei_gua, wai_gua
    pan["nei_val"], pan["wai_val"] = nei_val, wai_val
    pan["dominant"] = judge_dominant(nei_gua, wai_gua, yao)

    # ---- 五行功能强度 ----
    pan["phase_profile"] = calc_phase_profile(rows)

    # ---- 促进 / 抑制回路诊断（含 乘 / 侮 分型）----
    pan["circuit"] = diagnose_circuit(pan["phase_profile"], rows)

    # ---- 阴阳离决（递归链断裂）检测 ----
    pan["recursion_break"] = judge_recursion_break(pan["phase_profile"], rows)

    # ---- 层层传导机制（节点 → 群 → 网络 双向传导链）----
    pan["conduction"] = analyze_conduction(rows)
    pan["break_layer"] = judge_break_layer(rows, pan["conduction"])

    # ---- 三层面交叉诊断 ----
    pan["cross"] = cross_layer_diagnosis(rows, pan["phase_profile"], pan["circuit"],
                                         pan["conduction"], pan["break_layer"])

    # ---- 干预组合策略：打一点还是多管齐下 ----
    pan["strategy"] = judge_intervention_strategy(
        pan["phase_profile"], pan["circuit"], pan["conduction"],
        pan["cross"], pan["break_layer"], pan["recursion_break"])

    # ---- 拓扑类型 ----
    pan["topology"] = judge_topology(rows)

    # ---- 杠杆点 ----
    pan["levers"] = find_levers(rows, pan["phase_profile"])

    # ---- 杠杆点 ↔ 执行序列 双向交叉引用（Fix 3：两套排序逻辑互可溯）----
    _link_levers_steps(pan)

    # ---- 干预建议 ----
    pan["actions"] = gen_actions(rows, pan["phase_profile"])

    # ---- 净熵支 ----
    pan["total_entropy"] = round(sum(r["entropy"] for r in rows), 2)
    pan["avg_entropy"] = round(pan["total_entropy"] / n, 2)

    # ---- 交互时间尺度 ----
    pan["time_scale"] = SCALE_TIME.get(scale, SCALE_TIME["组织"])

    # ---- 可证伪性：反证提示 ----
    pan["falsification"] = gen_falsification(rows, pan)

    # ---- 今天八卦动力构型量化（P 向量 / 过旺缺失 / 实现效能 E）----
    pan["bagua_dynamics"] = diagnose_bagua_dynamics(rows)

    # ---- 承接健康度 H_trans（Σ / D / Δ / R）----
    pan["transition_health"] = diagnose_transition_health(pan)

    # ---- 交互时间尺度 · 应期量化 ----
    pan["temporal"] = diagnose_temporal(rows, scale)

    # ---- 六亲关系演算（以用神为参照的关系运算）----
    pan["liuqin"] = diagnose_liuqin(rows, woshen if woshen is not None else 5)

    return pan


# =====================================================================
# 二之一、今天八卦动力构型 · 六气术数 · 承接健康度 · 应期量化
# （v1.0.6，来自《六爻映射元矩阵_五条未决问题工程化方案》，系数为提案·待标定）
# =====================================================================

def assign_pole(form, pole_arg):
    """π_k：今天八卦极点归属。显式指定优先，否则按交互形式推导（提案初值）。"""
    if pole_arg and pole_arg in POLE:
        return pole_arg
    return FORM_TO_POLE.get(form, "坤")


# =====================================================================
# 二之零、A1/A2 重接函数（v1.0.9 落地）· 三类八卦「先天→后天」转换工程化
# ---------------------------------------------------------------------
# 体—用—变 链条：先天八卦(体/潜在性) → 后天八卦(用/现实性) → 今天八卦(变/动力学)。
# A1/A2 = 先天→后天 转换算法：ω(先天/潜在) 经场调制 M 显化为 phase(后天/现实)。
#
#   Φ_k = ( τ_k , γ_k , ω_k , π_k )        # A1 体层潜在性坐标
#   Ψ_k = Φ_k ⊙ M( Σ_k , T )               # A2 用层现实态
#     τ_k = 建/断（锚定1，dangwei_of 已落地）
#     γ_k = 当位（dangwei_of 已落地）
#     ω_k = 节点所属交互群功能五行基线（锚定2，可观察）—— A1 确定部分
#     π_k = 极点归属（assign_pole 已落地）
#     Σ_k = 尺度k 系统势能(高/中/低)；T = 时间场坐标
#     ⊙M  = 场把潜在显化为现实的调制运算（M 提案·待标定）
#
# 五行 ↔ 交互群功能（锚定2，可观察）：木=创新 火=输出 土=承载 金=规则 水=储备
# ⚠ ω 与 phase 是两个独立观察：ω=潜在性结构中的五行倾向（节点本来的潜力），
#   phase=被场调制后的现实功能。错位=ω≠phase 是重接要揭示的真信号，非 bug。
# =====================================================================

GROUP_FUNCTION_WUXING = {
    "创新": "木", "木": "木",
    "输出": "火", "火": "火",
    "承载": "土", "土": "土",
    "规则": "金", "金": "金",
    "储备": "水", "水": "水",
}


def a1_omega(group_function):
    """A1 体层：ω_k = 节点所属交互群功能五行基线（可观察，锚定2）。

    group_function 接受五行直称(木/火/土/金/水)或语义词(创新/输出/承载/规则/储备)，
    统一归一为五行。这是 ω 的唯一合法来源（取代传统干支查表，语义来自交互系统
    潜在性结构，属 C2 重接而非丢弃）。
    返回 (omega, ok)：ok=False 时 omega=None，调用方应告警（未提供可观察基线）。
    """
    if group_function is None:
        return None, False
    w = GROUP_FUNCTION_WUXING.get(str(group_function).strip(), None)
    return w, (w is not None)


# —— A2 场调制 M（提案·待标定）——
# 设计意图：ω(潜在) 经 系统势能 Σ(高/中/低) 与时间场 T(爻位尺度) 调制为 phase(现实)。
#   高势能 → 潜在充分显化，phase≈ω；低势能 → 潜在受抑，phase 偏移/虚。
#   边界层{1,4,6} 处 内部↔外部 界面，场/时间场作用最强 → 调制位移最大；
#   核心层{2,3,5} 调制弱 → phase≈ω。
# ⚠ 本实现为「可运行占位」，系数未经真实案例拟合，不得作为标定结论。
A2_FIELD_MODULATE = {
    "高": lambda w: (w, True),
    "中": lambda w: (w, True),
    "低": lambda w: (w, False),  # 待标定：低势能如何让 phase 偏移，需案例拟合
}


def a2_phase(omega, capacity, damp, form, pos):
    """A2 用层：phase_k = ω_k ⊙ M(Σ_k, T)（场调制，M 提案·待标定）。

    返回 dict：{phase, modulated, note}
      phase     : 预测现实五行（当前占位=ω，因 M 未拟合）
      modulated : True=调制规则已定义；False=该势能档调制待标定
      note      : 说明
    """
    if omega is None:
        return {"phase": None, "modulated": False, "note": "ω 缺失，A2 无法运行"}
    rule = A2_FIELD_MODULATE.get(capacity)
    if rule is None:
        return {"phase": omega, "modulated": False,
                "note": "势能档未知(%s)，A2 退回 ω" % capacity}
    ph, mod = rule(omega)
    return {"phase": ph, "modulated": mod,
            "note": "M 待标定：%s势能档调制%s" % (capacity, "已占位" if mod else "待拟合")}


def compute_liuqi(capacity, damp, form):
    """态势力能场四维 → 两轴 → 六气气质（元矩阵原生场气质，替代六神空位）。

    轴A 势能：充 / 虚（来自系统势能）
    轴B 流通·相干：畅 / 塞（阻尼 + 形式相干性）
    六气 = 充畅 / 充塞 / 虚畅 / 虚塞
    """
    axis_a = CAPACITY_SCORE[capacity]                       # 高=2, 中=0, 低=-2
    axis_b = DAMP_SCORE[damp] + FORM_SCORE[form] / 3.0      # 流通·相干
    chong = "充" if axis_a >= 0 else "虚"
    chang = "畅" if axis_b >= 1.0 else "塞"
    # Q2 守卫（v1.0.8）：消耗形式无论阻尼一律降塞，
    # 杜绝「消耗+临界→充畅」病理格（该格在 4 系统校准中从未出现，但属逻辑漏洞）
    if form == "消耗":
        chang = "塞"
    return {"qi": chong + chang, "axis_a": axis_a,
            "axis_b": round(axis_b, 2), "chong": chong, "chang": chang}


def diagnose_bagua_dynamics(rows):
    """今天八卦动力构型量化：八极点强度 P、过旺/缺失、实现效能 E。"""
    n = len(rows)
    counts = {k: 0 for k in POLE}
    for r in rows:
        counts[r["pole"]] = counts.get(r["pole"], 0) + 1
    mean_cap = sum(CAPACITY_SCORE[r["capacity"]] for r in rows) / n   # -2..2
    w = (mean_cap + 2) / 4                                            # 高=1.0, 中=0.5, 低=0.0
    p = {}
    for k in POLE:
        share = counts[k] / n
        p[k] = round(share * (0.5 + 0.5 * w), 3)

    over, miss = [], []
    for k in POLE:
        if p[k] > BAGUA_HEALTHY["over"]:
            over.append(k)
        if p[k] < BAGUA_HEALTHY["miss"]:
            miss.append(k)

    pair_imbalance = []
    for a, b in [("乾", "震"), ("坤", "坎"), ("艮", "巽")]:
        if p[a] > 0 and p[b] > 0:
            ratio = max(p[a], p[b]) / min(p[a], p[b])
            if ratio < BAGUA_HEALTHY["pair_low"] or ratio > BAGUA_HEALTHY["pair_high"]:
                pair_imbalance.append((a, b, round(ratio, 2)))

    dev = sum(abs(p[k] - BAGUA_TARGET[k]) for k in POLE)
    E = round(1 - dev / len(POLE), 3)

    return {"p": p, "counts": counts, "weight": round(w, 3),
            "over": over, "miss": miss, "pair_imbalance": pair_imbalance,
            "E": E}


def diagnose_transition_health(pan):
    """承接健康度 H_trans = f(Σ, D, Δ, R)。"""
    rows = pan["rows"]
    n = len(rows)
    mean_cap = sum(CAPACITY_SCORE[r["capacity"]] for r in rows) / n
    Sigma = "高" if mean_cap >= 1 else ("低" if mean_cap <= -1 else "中")

    dc = [r["damp"] for r in rows]
    c_cnt, q_cnt, g_cnt = dc.count("临界"), dc.count("欠"), dc.count("过")
    if g_cnt > c_cnt and g_cnt > q_cnt:
        D = "过"
    elif q_cnt > c_cnt and q_cnt > g_cnt:
        D = "欠"
    else:
        D = "临界"

    Delta = 1 if any(r["dong"] for r in rows) else 0
    R = 0 if pan.get("recursion_break") else 1

    level, reason = "稳态积累", "无动爻、阻尼未过、势能未枯竭 —— 走奥迭环日常优化"
    if R == 0 and Sigma == "低":
        level, reason = "解体风险", "递归链彻底断裂 且 系统势能低 —— 元解体前兆"
    elif Sigma == "高" and D == "过" and Delta == 0:
        level, reason = "元危机预警", "高势能 + 过阻尼 + 无动爻：能量在场却无法流动，困于自指循环"
    elif Delta == 1:
        dong_rows = [r for r in rows if r["dong"]]
        blocked = any(r["form"] == "消耗" or r["state"] == 0 for r in dong_rows)
        if blocked:
            level, reason = "替代受阻", "存在动爻，但动爻所在行形式为消耗或断交互 —— 变异点被压制"
        elif Sigma >= "中" and D == "临界":
            level, reason = "承接就绪", "Σ≥中 + 临界阻尼 + 动爻 —— 切断条件具备，可承接新系统"
        else:
            level, reason = "替代条件不足", "有动爻但势能/阻尼未达就绪条件"

    return {"Sigma": Sigma, "D": D, "Delta": Delta, "R": R,
            "level": level, "reason": reason}


def diagnose_temporal(rows, scale):
    """应期量化：六尺度 base 时间窗 × 旺相因子 W（以势能替代旺衰）。"""
    items = []
    for r in rows:
        base = SCALE_BASE_WINDOW[r["pos"]]
        W = YINGXIANG_W[r["capacity"]]
        if r["dong"]:
            tag = "★动爻"
        elif r["state"] == 1 and r["form"] in ("对向", "共创"):
            tag = "用神候选"
        else:
            tag = ""
        items.append({"pos": r["pos"], "yao": r["yao"], "layer": r["layer"],
                      "base": base, "W": W, "capacity": r["capacity"],
                      "yingqi": "%s ×%.1f" % (base, W), "tag": tag})

    focus = next((r for r in rows if r["dong"]), None)
    if focus is None:
        focus = min(rows, key=lambda r: CAPACITY_SCORE[r["capacity"]])
    base_focus = SCALE_BASE_WINDOW[focus["pos"]]
    W_focus = YINGXIANG_W[focus["capacity"]]
    return {"scale_window": SCALE_TIME.get(scale, SCALE_TIME["组织"]),
            "items": items, "focus_pos": focus["pos"],
            "focus_base": base_focus, "focus_W": W_focus,
            "yingqi": "%s ×%.1f" % (base_focus, W_focus)}


# =====================================================================
# 二之二、六亲关系演算（以用神为参照的关系运算，v1.0.7）
# （来自《六爻机制映射元矩阵_交互理论推演》§4.6 / §七：六亲 = 以 focal 节点（用神/杠杆点）
#  为参照，对其他节点的五行做生克分类。元矩阵译法：生 → 促进，克 → 抑制。
#  系数为提案·待标定；不输出吉凶，只输出关系结构。）
# =====================================================================

LIUQIN_DEF = {
    "生我": ("父母", "他人 / 他功能促进用神（生我者）——资源与支持的来源，用神赖以生长的根"),
    "我生": ("子孙", "用神促进他人 / 他功能（我生者）——用神向外输出的价值、孵化与赋能对象"),
    "克我": ("官鬼", "他人 / 他功能抑制用神（克我者）——压力、约束与对抗的来源，用神的阻力面"),
    "我克": ("妻财", "用神抑制他人 / 他功能（我克者）——用神可调控、支配或收敛的对象"),
    "比和": ("兄弟", "与用神同类（比和）——平行、竞争或镜像关系，既不生也不克"),
}


def diagnose_liuqin(rows, woshen_pos):
    """以用神（焦点「我」）所在爻位为参照，对每个爻位的五行做六亲分类。

    用神 = 本次问诊的杠杆点（六亲演算的「我」参照）。六亲本质是「从焦点节点出发的关系运算」：
    生我 / 我生 / 克我 / 我克 / 比和，对应元矩阵的 促进 / 抑制 / 同类 关系。
    """
    if woshen_pos < 1 or woshen_pos > 6:
        raise ValueError("用神爻位 --woshen 需为 1-6 的整数")
    w_row = next(r for r in rows if r["pos"] == woshen_pos)
    w = w_row["phase"]
    items, buckets = [], {"生我": [], "我生": [], "克我": [], "我克": [], "比和": []}
    for r in rows:
        e = r["phase"]
        if e == w:
            kind = "比和"
        elif PROMOTE.get(e) == w:       # e 生 w（e 促进 w）
            kind = "生我"
        elif PROMOTE.get(w) == e:       # w 生 e（w 促进 e）
            kind = "我生"
        elif INHIBIT.get(e) == w:       # e 克 w（e 抑制 w）
            kind = "克我"
        elif INHIBIT.get(w) == e:       # w 克 e（w 抑制 e）
            kind = "我克"
        else:
            kind = "比和"
        items.append({
            "pos": r["pos"], "yao": r["yao"], "layer": r["layer"],
            "phase": e, "liuqin": kind, "name": LIUQIN_DEF[kind][1],
        })
        buckets[kind].append("%d爻(%s)" % (r["pos"], e))
    return {
        "woshen_pos": woshen_pos, "woshen_phase": w,
        "woshen_yao": w_row["yao"], "woshen_layer": w_row["layer"],
        "items": items, "buckets": buckets,
    }


def judge_dominant(nei, wai, yao):
    """判定主导动力极点。规则透明、可复核。"""
    if nei == wai:
        return {
            "pole": nei, "reason": "内卦与外卦同为「%s」，内外构型高度一致，动力纯粹但缺乏张力——"
                                   "系统方向明确，也容易陷入路径依赖。" % nei,
            "pure": True,
        }

    n_name, n_yin, n_dong, _nd = POLE[nei]
    w_name, w_yin, w_dong, _wd = POLE[wai]

    reason_bits = []
    # 规则 1：中心极点（兑）优先——出现即说明系统存在自指/调和机制
    if nei == "兑" or wai == "兑":
        pole = "兑"
        reason_bits.append("内外卦出现「兑」（和谐/元编程），系统具备自指与调和能力")
    # 规则 2：动优先于静——今天八卦是动力学模型，动的极点驱动力更强
    elif n_dong != w_dong:
        pole = nei if n_dong == "动" else wai
        reason_bits.append("内外卦动静属性不同，取「动」的一方——动力构型中变化极驱动力强于稳定极")
    # 规则 3：同动静则取主动（阳）
    elif n_yin != w_yin:
        pole = nei if n_yin == "阳" else wai
        reason_bits.append("内外卦动静相同，取「主动（阳）」的一方")
    # 规则 4：完全相同则取外卦——外部构型决定系统走向
    else:
        pole = wai
        reason_bits.append("内外卦性质完全一致，取外卦——外部构型决定系统走向")

    # 补充规则：断交互过多 → 整体呈阻滞构型
    broken = yao.count(0)
    if broken >= 4:
        reason_bits.append("断交互达 %d/6，整体叠加「阻滞构型」倾向（艮-止固 / 坤-承载）" % broken)

    return {
        "pole": pole,
        "reason": "；".join(reason_bits) + "。",
        "pure": False,
        "nei_pole": "%s（%s）" % (nei, n_name),
        "wai_pole": "%s（%s）" % (wai, w_name),
    }


def calc_phase_profile(rows):
    """按交互群功能聚合，判定每行的 突出 / 稳定 / 虚弱。"""
    agg = {k: {"sum": 0.0, "n": 0, "yaos": []} for k in PHASE_FUNC}
    for r in rows:
        agg[r["phase"]]["sum"] += r["score"]
        agg[r["phase"]]["n"] += 1
        agg[r["phase"]]["yaos"].append(r["yao"])

    profile = {}
    for k in ["木", "火", "土", "金", "水"]:
        a = agg[k]
        if a["n"] == 0:
            profile[k] = {"avg": None, "state": "缺位", "n": 0,
                          "note": "本盘无任何爻承担此功能——功能缺位本身即是最强诊断信号"}
            continue
        avg = a["sum"] / a["n"]
        if avg >= PHASE_STATE_TH["突出"]:
            st = "突出"
        elif avg >= PHASE_STATE_TH["稳定"]:
            st = "稳定"
        else:
            st = "虚弱"
        profile[k] = {
            "avg": round(avg, 2), "state": st, "n": a["n"],
            "func": PHASE_FUNC[k],
            "note": {"突出": "活动水平高于当前需求，可能资源独占并压制其他功能",
                     "稳定": "处于动态平衡的最佳效能区间",
                     "虚弱": "活动水平不足，系统循环在此环节受阻"}[st],
        }
    return profile


def diagnose_circuit(profile, rows=None):
    """生克回路诊断 —— 按元矩阵76.0 的四类实现路径分型。

    完整转译：生 → 促进 ｜ 克 → 抑制 ｜ 乘 → 过度抑制 ｜ 侮 → 反向抑制
    乘（阳过旺）：克制方过亢，把被克制方压到调节范围之外。
    侮（阴过旺）：被克制方过亢，反过来压制了克制者，生克秩序颠倒。
    """
    issues = []
    for k in ["木", "火", "土", "金", "水"]:
        st = profile[k]["state"]

        if st == "缺位":
            issues.append({
                "type": "功能缺位", "level": "高", "path": "（生克环断开）",
                "text": "【%s行】在本盘中完全缺位，%s 这一功能无人承担。" % (k, PHASE_FUNC[k]),
                "advice": "补建一个承担 %s 的交互群或节点，否则生克环在此处断开。"
                          % PHASE_FUNC[k].split("（")[0],
            })
            continue

        tgt = INHIBIT[k]        # 我克制的对象
        ssr = SUPPRESSOR[k]     # 克制我的对象
        st_t = profile[tgt]["state"]
        st_s = profile[ssr]["state"]

        if st == "突出":
            # —— 乘：我克制的对象已被压到虚弱 = 压制超出正常调节范围
            if st_t in ("虚弱", "缺位"):
                issues.append({
                    "type": "过度抑制（乘）", "level": "高", "path": "阳过旺型异化实现",
                    "text": "【%s行】突出，而其克制对象【%s行】%s —— 这已不是抑制，是【%s乘%s】："
                            "过亢方把被克制方压到了正常调节范围之外（正常应为：%s）。"
                            % (k, tgt, st_t, k, tgt, INHIBIT_DESC[(k, tgt)]),
                    "advice": "削弱过亢方【%s行】或增强被压制方【%s行】——二选一，不要同时动。"
                              "同时动会一边削弱调节、一边放大执行。" % (k, tgt),
                })
            elif st_t == "突出":
                issues.append({
                    "type": "生克对抗（互亢）", "level": "高", "path": "乘侮未分 · 对抗态",
                    "text": "【%s行】与【%s行】双双突出，正面对抗。生克关系正在此处被双方消耗，"
                            "继续下去将分化为「乘」（一方压垮另一方）或「侮」（被克制方反转压制）。"
                            % (k, tgt),
                    "advice": "先定序、再定量：必须先把「谁管谁」的秩序定下来，再谈强弱。"
                              "秩序未定就调强弱，等于给对抗双方同时送弹药。",
                })
            else:
                issues.append({
                    "type": "抑制偏强", "level": "低", "path": "合法实现（临界）",
                    "text": "【%s行】突出，其克制对象【%s行】仍处稳定区间——抑制偏强但仍在调节范围内。"
                            % (k, tgt),
                    "advice": "观察即可。这是负反馈在工作，不是病。",
                })

            # —— 侮：本该管住我的那一行虚弱，我却突出 = 生克关系已颠倒
            if st_s in ("虚弱", "缺位"):
                issues.append({
                    "type": "反向抑制（侮）", "level": "高", "path": "阴过旺型异化实现",
                    "text": "【%s行】突出，而本应克制它的【%s行】%s —— 这是【%s侮%s】："
                            "被克制方过亢，反过来压制了克制者，生克关系在此处颠倒。"
                            % (k, ssr, st_s, k, ssr),
                    "advice": "重整生克秩序：先恢复【%s行】的调节能力（它本该管住【%s行】），"
                              "而不是削弱【%s行】本身——削弱被克制方只会让秩序更乱。" % (ssr, k, k),
                })

        elif st == "虚弱":
            nxt = PROMOTE[k]
            issues.append({
                "type": "促进链断裂", "level": "高", "path": "（上游供能不足）",
                "text": "【%s行】虚弱 → 其促进对象【%s行】供能不足（%s）。"
                        % (k, nxt, PROMOTE_DESC[(k, nxt)]),
                "advice": "优先补【%s行】：向该系统注入%s类资源，疏通上游而非硬拉下游。"
                          % (k, PHASE_FUNC[k].split("（")[0]),
            })
    return issues


def judge_recursion_break(profile, rows=None):
    """阴阳离决型异化实现检测。

    术语（元矩阵76.0）：
      递归链断裂       —— 机制：五行生克递归循环链彻底中断，系统失去自我维持能力
      交互群功能紊乱   —— 状态：递归链断裂后，各功能模块呈现出的混乱状态
    """
    order = ["木", "火", "土", "金", "水"]
    states = {k: profile[k]["state"] for k in order}
    dead = [k for k in order if states[k] in ("虚弱", "缺位")]
    nb = len(dead)

    trigger = None
    level = None
    if rows is not None and sum(r["state"] for r in rows) == 0:
        trigger = "六个层级全部为断交互——拓扑本身已经消失，不只是循环断裂。"
        level = "极高"
    elif nb >= 5:
        trigger = "五行无一能维持（%s）——递归循环上没有任何一环还在转动。" % "、".join(dead)
        level = "极高"
    elif nb >= 3:
        trigger = ("递归环上断裂点达 %d 处（%s）——生克循环已无法闭合，"
                   "剩下的行只是在空转，不再构成递归。") % (nb, "、".join(dead))
        level = "高"
    elif states["土"] in ("缺位",) or (states["土"] == "虚弱" and nb >= 2):
        trigger = ("【土行】%s —— 土是承载与转化，是递归环的枢纽。"
                   "土一崩，火生土、土生金两侧同时卡死，循环在此处停转"
                   "（这正是「土崩瓦解」一词的字面含义）。") % states["土"]
        level = "高"

    if trigger is None:
        return None
    return {
        "mech": "递归链断裂",
        "state_term": "交互群功能紊乱",
        "level": level,
        "trigger": trigger,
        "note": "递归链断裂是机制，交互群功能紊乱是它呈现出来的状态——两者同源。",
        "advice": "系统级重构与重启，而非局部修补。离决状态下任何局部优化都会被失序结构吞掉；"
                  "建议先停机、再重建递归环（补土行为优先，它是环的枢纽）。",
        "escalate": "⚠ 这与涌现（E）理论直接相连：递归链完全且不可逆的断裂 = 自指结构彻底湮灭（元解体），"
                    "且不产生自指距离。请运行 phase 子命令核对 --risk。",
    }


def cross_layer_diagnosis(rows, profile, circuit, conduction, break_layer):
    """三层面交叉诊断：把「结构层的断点」与「动力层的病理」对到同一张表上。

    交互节点 / 交互群 / 交互网络不是三个并列的分析对象，是同一条传导链上的三段。
    任何一处的问题都同时在三个层面留下痕迹——只看一层必然误诊。
    """
    LAYERS = [
        ("节点层", "初爻 · 二爻", [1, 2],
         "最小功能单元的自洽性，以及单元之间的直接通路"),
        ("群层", "三爻 · 四爻", [3, 4],
         "交互群内部的协同密度，以及跨群接口与协议"),
        ("网络场层", "五爻 · 六爻", [5, 6],
         "整体拓扑定型与网络级规则，以及外部生态位"),
    ]
    out = []
    for name, yaos, poss, desc in LAYERS:
        sub = [r for r in rows if r["pos"] in poss]
        built = sum(r["state"] for r in sub)
        phases = {}
        for r in sub:
            phases.setdefault(r["phase"], []).append(r["state"])
        bad_form = [r for r in sub if r["state"] == 1 and FORM_SCORE[r["form"]] <= 0]
        bad_damp = [r for r in sub if r["damp"] == "过"]

        hits = [c for c in circuit if any(("【%s行】" % k) in c["text"] for k in phases)]

        if built == 0:
            status, action = "断", "主动切断（REDU）"
            why = "该层两爻全断——不是阻塞，是通路消失。此处已无「场」可调，只能重建。"
        elif built == 1 or bad_form or bad_damp:
            status, action = "滞", "调场（ADJUST_FIELD）+ 降阻尼"
            why = "该层有通路但质量不足（半通 / 形式差 / 阻尼过）——能量在付，价值没出。"
        else:
            status, action = "通", "观察 / 增能（BOOST_CAPACITY）"
            why = "该层通路健康。若系统仍有问题，问题不在此层——往上或往下找。"

        # 即便本层「通」，若它被判为「维持旧循环的那一层」，刀仍须切在这里
        if break_layer and break_layer["layer"].replace("/", "").startswith(name[:2]):
            action = "★ 断裂优先层：%s" % break_layer["layer"]
            why += (" ⚠ 且本层被判定为「维持旧循环的那一层」——"
                    "刀必须切在这里，切别处会被上层拉回旧轨道。")

        out.append({
            "layer": name, "yaos": yaos, "poss": poss, "desc": desc,
            "built": "%d/2" % built, "status": status, "action": action, "why": why,
            "phases": {k: ("建" if 1 in v else "断") for k, v in phases.items()},
            "pathology_hits": [h["type"] for h in hits],
        })
    return out


def judge_topology(rows):
    """从六爻连通模式推断交互网络拓扑类型。"""
    yao = [r["state"] for r in rows]
    built = sum(yao)
    dong = [r["pos"] for r in rows if r["dong"]]
    y3, y4, y5 = yao[2], yao[3], yao[4]

    if built == 0:
        return {
            "type": "无连接 · 递归链断裂临界",
            "reason": "六个层级全部为断交互——这不是一种拓扑，而是拓扑的消失。",
            "feature": "系统已无法维持任何尺度的交互，自指结构失去赖以循环的通路。",
            "risk": "⚠ 这是元解体的直接前兆。按涌现（E）理论，递归链完全且不可逆的断裂 = 自指结构彻底湮灭。"
                   "请立即运行 phase 子命令，并重点核对递归链断裂风险（--risk）是否应判为「高」。",
            "suit": "（不适用——这是病理状态，不是结构选型）",
        }

    notes = []
    if dong and len(dong) >= 2:
        return {
            "type": "动态重组结构",
            "reason": "动爻数 = %d（≥2），网络无固定拓扑，交互群随任务临时组建与解散。" % len(dong),
            "feature": "极高场敏度，极高要求。对节点的认知带宽与建/断交互能力要求极高。",
            "risk": "风险在于不断「建交互」却无法深度「交互实现」，陷入议而不决的耗散。",
            "suit": "应急响应、项目制团队、创意生产",
        }
    if y3 == 1 and y4 == 0:
        return {
            "type": "分布式 / 细胞结构",
            "reason": "三爻（群内）建 且 四爻（群间）断 = 群内高内聚、群间低耦合 —— 这正是分布式结构的定义。",
            "feature": "终极韧性，scaling 友好。单个交互群失效不会导致网络崩溃。",
            "risk": "群间交互阻尼是主要优化点；过度低耦合会退化为各自为战。",
            "suit": "微服务架构、模块化产品、细胞型组织",
        }
    if built >= 5:
        return {
            "type": "网状结构",
            "reason": "建交互数 = %d/6（≥5），通路多、回路多。" % built,
            "feature": "高递归韧性，局部失效可通过并联通路绕过。",
            "risk": "缺乏核心实现梯度时易陷入内部循环与内耗（高净熵支、低实现效能）；维持大量通路本身耗能。",
            "suit": "创新生态系统、扁平化组织",
        }
    # 星型须先于链式判定：星型本身也是低连接度，但性质完全不同
    # （控制集中 vs 无中心流水线）
    if y5 == 1 and built <= 3:
        return {
            "type": "星型 / 轮辐结构",
            "reason": "五爻（网络层规则）建 但总建交互数仅 %d/6 —— 控制集中在网络层，边缘连接稀疏。" % built,
            "feature": "高控制、方向清晰；核心节点认知带宽决定全网吞吐量。",
            "risk": "核心节点净熵支极高且是单点故障；核心失效则实现过程中断，总净熵支飙升。",
            "suit": "科层制组织、中央集权系统",
        }
    if built <= 2:
        return {
            "type": "环形 / 链式结构",
            "reason": "建交互数 = %d/6（≤2），通路单薄、无冗余并联，且网络层（五爻）未建——无中心控制节点。" % built,
            "feature": "为实现特定态序高度优化，实现梯度明确——是一条高效流水线。",
            "risk": "任一节点的认知带宽瓶颈或失效都会阻塞整条链，典型木桶效应网络。",
            "suit": "供应链、顺序审批流程",
        }
    return {
        "type": "混合 / 过渡型结构",
        "reason": "建交互数 = %d/6，不典型命中任何一种标准拓扑，可能正处于结构重组期。" % built,
        "feature": "结构尚未定型，可塑性强。",
        "risk": "未定型意味着规则成本尚未摊销；应尽快明确目标拓扑，避免长期摇摆。",
        "suit": "转型期组织、新组建团队",
    }


# =====================================================================
# 二之二、层层传导机制（核心）
# =====================================================================
# 交互三层不是三个并列的分析对象，是一条**双向传导链**：
#   上行（根因→症状）：节点内 → 节点间 → 群内 → 群间 → 网络 → 场
#   下行（场→节点）：场 → 网络 → 群间 → 群内 → 节点间 → 节点内
#                    （下行传导正是涌现（E）理论的「外驱性自指结构蠕变」：
#                      微观组分参与宏观涌现（E）时被塑造）
#
# 关键诊断原则：**断点在哪一层，决定了完全不同的病**。
# 六爻里断的数量一样，病可以完全不同——这是纯排盘看不出来的。

# 下行传导：场/网络层如何塑造下层（外驱性蠕变的来源）
DOWNSTREAM_MEANING = {
    6: "场的生态位决定了整个系统能长成什么样——它向下设定了所有层级的可能性边界",
    5: "网络级规则向下强制：拓扑定型后，群与群必须按这套协议交互",
    4: "群间接口向下约束：跨群协议会反向塑造群内如何组织",
    3: "群内协同模式向下渗透：群文化会改变成员节点的交互习惯",
    2: "节点间通路向下塑造：连接模式会改变节点内部如何自组织",
    1: "（最底层，不再向下传导）",
}

# 断点层面的病理——同一数量断点，位置不同 = 完全不同的病
BREAK_LAYER_PATHOLOGY = {
    (1, 2): ("根基不牢型",
             "最微观层断了，但上层多数仍显示为「建」。"
             "⚠ 这是最危险的误诊源：上层的「建」是虚的——没有微观基础的协同只是仪式。"
             "系统看起来在运转，实际每一层都在空转。",
             "补底层（增能 + 降能垒）。不要去修上层——上层的问题是被底层拖的。"),
    (3, 4): ("枢纽阻塞型",
             "传导枢纽（群内 / 群间）断裂。微观有活力、宏观有框架，但中间传不过去。"
             "典型症状：一线在干、高层在想，中间接不上。",
             "疏通中层（调场：建跨群接口 / 降群间阻尼）。这是最常见也最可治的一类。"),
    (5, 6): ("失整合型",
             "微观各层都建着，但网络级规则或生态位断了。"
             "⚠ 反方向的误诊源：系统看起来「每个局部都在动」，实则一盘散沙、无生态位。"
             "常被误判为「人不行 / 资源不够」——其实是场不行。",
             "建网络级规则或换场（ADJUST_FIELD 优先于 BOOST_CAPACITY）。"
             "该改规则时去搞培训，是白花自由能。"),
}

# 三个层面 × 两种干预 = 六格干预矩阵
INTERVENTION_MATRIX = [
    ("节点层", "（初爻·二爻）",
     "降能垒、补认知带宽、换接口、简化单个节点的处理逻辑",
     "节点自指结构重构——换人 / 换职能 / 废除该节点的处理范式",
     "成本最低。风险：局部断裂容易被上层旧结构重新吸收，旧循环重新闭合。"),
    ("群层", "（三爻·四爻）",
     "调群内微规则、降群间阻尼、建跨群协调小组、统一协议",
     "解散并重组交互群——改变「谁和谁是一伙的」这个划分本身",
     "成本中等，最常见。这是大多数组织变革真正发生的层面。"),
    ("网络/场层", "（五爻·六爻）",
     "改拓扑、建并联通路、调生态位、修改网络级评价标准",
     "网络级范式切换——这已不是修复，是**涌现（E）**（创生新层级）",
     "成本最高、波及最广，会产生**层级距离**（整体与部分不可通约）。"
     "除非上层本身在维持旧循环，否则不要轻易在这一层动刀。"),
]


def analyze_conduction(rows):
    """层层传导分析。返回断点、传导完整度、上/下行传导链与病理判定。"""
    yao = [r["state"] for r in rows]
    breaks = [i + 1 for i, y in enumerate(yao) if y == 0]   # 1-based 爻位

    # 传导完整度：从初爻起连续建交互的最大区间
    run = 0
    for y in yao:
        if y == 1:
            run += 1
        else:
            break
    intact = list(range(1, run + 1))

    # 上行传导：最低断点之上的所有层，即使显示「建」也是无源之水
    upstream = []
    if breaks:
        lowest = min(breaks)
        for r in rows:
            if r["pos"] > lowest:
                upstream.append({
                    "pos": r["pos"], "yao": r["yao"], "layer": r["layer"],
                    "state": r["state_name"],
                    "note": ("名义上「建」，但下方第%d爻已断——此处的协同缺乏微观基础，是空转"
                             % lowest) if r["state"] == 1 else
                            "已断，与下方断点共同构成传导链的多处断裂",
                })

    # 下行传导：自最高断点向下，说明场/网络如何约束下层
    downstream = []
    if breaks:
        highest = max(breaks)
        downstream.append({
            "pos": highest, "yao": rows[highest - 1]["yao"],
            "layer": rows[highest - 1]["layer"],
            "note": "【下行约束的起点】" + DOWNSTREAM_MEANING[highest],
        })

    # 病理判定：按断点所属层面归类
    pathology = None
    if breaks:
        lowest = min(breaks)
        for (lo, hi), (name, desc, advice) in BREAK_LAYER_PATHOLOGY.items():
            if lo <= lowest <= hi:
                pathology = {"type": name, "desc": desc, "advice": advice,
                             "lowest_break": lowest}
                break
        if pathology is None:
            pathology = {"type": "多点断裂型", "lowest_break": lowest,
                         "desc": "传导链多处断裂，系统缺乏连续的能量通路。",
                         "advice": "先补最低的断点（自下而上修），不要同时修多处。"}
    else:
        pathology = {"type": "传导链完整", "lowest_break": None,
                     "desc": "六个层级全部连通，能量可以自下而上贯穿、场可以自上而下约束。"
                             "结构无阻塞——若系统仍有问题，问题不在交互结构，在动力格局或相位。",
                     "advice": "转 phase 判定相位，或看今天八卦动力构型是否失衡。"}

    return {
        "breaks": breaks,
        "intact_prefix": intact,
        "completeness": round(len(intact) / 6, 2),
        "upstream": upstream,
        "downstream": downstream,
        "pathology": pathology,
        "hub_note": ("三爻（群内）与四爻（群间）是传导枢纽——承上启下。"
                     "枢纽断 = 微观有活力、宏观有框架，但中间接不上，是最常见的一类阻塞。"),
    }


def judge_break_layer(rows, conduction):
    """该在哪个层面动刀？

    核心原则（来自锐渡协议「要切就切干净」）：
    断裂必须切在**维持旧循环的那一层**，而不一定是问题最明显的那一层。
    若上层（五爻网络 / 六爻场）仍在按旧逻辑运行，只切下层会被上层拉回去，
    旧循环重新闭合——这是锐渡协议「半切不切」最常见的失败模式。
    """
    yao = [r["state"] for r in rows]
    forms = {r["pos"]: r["form"] for r in rows}
    damps = {r["pos"]: r["damp"] for r in rows}

    # 上层是否在「维持旧循环」：五/六爻为建，且形式差或阻尼过
    upper_holding = []
    for pos in (5, 6):
        if yao[pos - 1] == 1 and (forms.get(pos) in ("消耗",)
                                  or damps.get(pos) == "过"):
            upper_holding.append(pos)

    lowest = conduction["pathology"].get("lowest_break")

    if upper_holding:
        layer = "网络/场层（五爻·六爻）"
        why = ("第%s爻仍在「建」，但形式或阻尼显示为旧结构在强行维系。"
               "此时若只切下层，上层会把下层拉回旧轨道——这是「半切不切」的典型失败模式。"
               "断裂必须切在维持旧循环的那一层。" % "、".join(str(p) for p in upper_holding))
        cost = "最高"
    elif lowest is None:
        layer = "无需断裂"
        why = "传导链完整，且上层未在强行维系旧结构。此时应走调场增能（奥迭环），不是断裂。"
        cost = "—"
    elif lowest <= 2:
        layer = "节点层（初爻·二爻）"
        why = ("最微观层断裂，且上层已松动（未强行维系）。"
               "在此层动刀成本最低，但须确认上层不会把下层拉回旧循环。")
        cost = "最低"
    elif lowest <= 4:
        layer = "群层（三爻·四爻）"
        why = "传导枢纽断裂，且上层未在强行维系旧结构。这是断裂成本与效果的最佳平衡点。"
        cost = "中等"
    else:
        layer = "网络/场层（五爻·六爻）"
        why = "断点在网络或场层——问题从来不在局部，而在整合规则或生态位本身。"
        cost = "最高"

    return {
        "layer": layer, "why": why, "cost": cost,
        "upper_holding": upper_holding,
        "principle": "断裂层面 ≠ 问题最明显的层面。切在维持旧循环的那一层，"
                     "否则旧循环会重新闭合——半切不切比不切更糟。",
    }


# 干预组合策略库：三个层面同时出问题时，先决定「怎么打」，再决定「打哪里」
STRATEGY_LIBRARY = {
    "无需结构干预": (
        "三段皆通，结构没有阻塞。若系统仍有问题，问题不在交互结构，"
        "而在动力格局（哪个动力占主导）或替代相位（该不该切）。转 phase 判定。",
        "不要因为「想做点什么」就去动一个本来就通的链路——那是把噪声引进去。"),
    "单点突破（杠杆点）": (
        "只有一段出问题。集中所有资源打这一点。",
        "分散投入会把有限的自由能摊薄，反而延长耗散期；"
        "也不要顺手去修没出问题的段落——那是给健康组织做手术。"),
    "序列推进（自下而上）": (
        "多段出问题，但**同源**：上游不通，下游的「堵」是被上游拖出来的。"
        "必须按自下而上的顺序逐段修，不能齐头并进。",
        "上游没通就先修下游，等于在没地基的地方盖楼——下游修好也会被上游拖垮，"
        "白付一次净熵支。"),
    "序列推进（自上而下解锁）": (
        "多段出问题，且**上层仍在按旧逻辑强行维系**。"
        "此时下层修得再好也会被上层拉回旧轨道，必须先在上层解锁。",
        "这是锐渡协议「半切不切」的典型失败模式：只切下层、上层照旧，"
        "旧循环会重新闭合。刀必须切在维持旧循环的那一层。"),
    "齐头并进（多管齐下）": (
        "多段出问题，但各段**病因独立**——涉及不同的功能行、不同的病理类型，"
        "彼此之间没有因果链。此时应同时开工，不应串行。",
        "无因果链却串行，只会把总耗散期拉长到各段之和；"
        "但须给每段指定独立责任人，避免同一批人同时打三场仗。"),
    "系统重构与重启": (
        "递归链已断裂——五行不再构成循环，只是在空转。"
        "这不是「修」能解决的，是停机重建。",
        "离决状态下的任何局部优化都会被失序结构吞掉。"
        "先停机、再重建递归环（补土行为优先，它是环的枢纽），而不是继续调优。"),
}

# 每层出问题时的默认手段（MOL 干预类型）
LAYER_MEANS = {
    "断": "主动切断（REDU）/ 重建通路（BOOST_CAPACITY）",
    "滞": "调场（ADJUST_FIELD）——降阻尼、升级交互形式",
    "通": "观察（不动）",
}


def judge_intervention_strategy(profile, circuit, conduction, cross,
                                break_layer, recursion_break):
    """干预组合策略：三个层面同时出问题时，是打一点还是多管齐下？

    判定的关键不是「有几段坏了」，而是「这些坏是同一个原因造成的，还是各自独立的」：
      · 同源 → 必须串行（上游不通，修下游白修）
      · 独立 → 应当并行（串行只会拉长耗散期）
      · 上层维系旧循环 → 顺序反转（自上而下解锁）
      · 递归链断裂 → 不是修，是停机重建
    """
    bad = [c for c in cross if c["status"] != "通"]
    layer_of = {1: "节点层", 2: "节点层", 3: "群层", 4: "群层",
                5: "网络场层", 6: "网络场层"}
    bad_layers = [c["layer"] for c in bad]

    # ---- 判定策略类型 ----
    if recursion_break:
        key = "系统重构与重启"
        why = ("递归链断裂检测已触发（%s）：%s"
               % (recursion_break["level"], recursion_break["trigger"]))
    elif not bad:
        key = "无需结构干预"
        why = "三段传导皆通，结构层面未检出阻塞。"
    elif len(bad) == 1:
        key = "单点突破（杠杆点）"
        why = "仅「%s」一段出问题（%s），其余两段通路健康。" % (bad[0]["layer"], bad[0]["status"])
    else:
        lowest = conduction["pathology"].get("lowest_break")
        upper_holding = break_layer.get("upper_holding") or []
        if upper_holding:
            key = "序列推进（自上而下解锁）"
            why = ("第 %s 爻仍在「建」，但形式或阻尼显示上层在强行维系旧结构。"
                   "下层修得再好也会被拉回旧轨道，必须先在上层解锁。"
                   % "、".join(str(x) for x in upper_holding))
        elif lowest is not None and len(conduction["breaks"]) >= 1:
            # 同源判据：所有坏段都位于最低断点所在的层或其之上 = 被同一个断点拖出来的
            lo_layer = layer_of[lowest]
            above = {"节点层": ["节点层", "群层", "网络场层"],
                     "群层": ["群层", "网络场层"],
                     "网络场层": ["网络场层"]}[lo_layer]
            if all(l in above for l in bad_layers):
                key = "序列推进（自下而上）"
                why = ("坏段为 %s，全部位于最低断点（第%d爻 · %s）所在层或其之上——"
                       "属同源：上游不通，下游的堵是被拖出来的。"
                       % ("、".join(bad_layers), lowest, lo_layer))
            else:
                key = "齐头并进（多管齐下）"
                why = ("坏段为 %s，分布在最低断点（第%d爻）两侧——不构成单一因果链，"
                       "各段病因相互独立。" % ("、".join(bad_layers), lowest))
        else:
            key = "齐头并进（多管齐下）"
            why = ("无明确断点，但 %s 存在质量型阻塞（滞）。"
                   "各段病因独立，无因果链。" % "、".join(bad_layers))

    if key not in STRATEGY_LIBRARY:
        raise KeyError(
            "STRATEGY_LIBRARY 未登记的策略键：%r —— 本函数内生成的 key 必须都在库中。"
            "改名时三处必须同步：STRATEGY_LIBRARY / STRATEGY_CUT / 各取值分支。" % key)
    desc, caution = STRATEGY_LIBRARY[key]

    # ---- 生成执行序列 ----
    steps = []
    seq = 0
    if key in ("序列推进（自下而上）", "序列推进（自上而下解锁）"):
        ordered = list(cross) if key == "序列推进（自下而上）" else list(reversed(cross))
        targets = [c for c in ordered if c["status"] != "通"]
        # 自上而下解锁时，先切上层
        if key == "序列推进（自上而下解锁）" and break_layer.get("upper_holding"):
            for pos in break_layer["upper_holding"]:
                seq += 1
                steps.append({
                    "step": seq, "layer": YAO_FINE.get(pos, "网络场层"), "pos": "第%d爻" % pos,
                    "means": "主动切断（REDU）",
                    "action": "先在维持旧循环的这一层解锁——停止按旧规则强行维系",
                    "why": "不解锁就修下层，旧循环会重新闭合。",
                    "gate": "须先过三判据：合法性 / 有效性 / 必要性",
                })
            targets = [c for c in ordered
                       if c["status"] != "通" and c["layer"] != "网络场层"]
        for c in targets:
            seq += 1
            steps.append({
                "step": seq, "layer": fine_layer(c["poss"]),
                "pos": "、".join("第%d爻" % p for p in c["poss"]),
                "means": LAYER_MEANS[c["status"]],
                "action": c["action"],
                "why": c["why"],
                "gate": "—",
            })
    elif key in ("齐头并进（多管齐下）", "单点突破（杠杆点）"):
        for c in cross:
            if c["status"] == "通":
                continue
            seq += 1
            steps.append({
                "step": seq, "layer": fine_layer(c["poss"]),
                "pos": "、".join("第%d爻" % p for p in c["poss"]),
                "means": LAYER_MEANS[c["status"]],
                "action": c["action"],
                "why": c["why"],
                "gate": "各段独立推进，须给每段指定独立责任人"
                        if key == "齐头并进（多管齐下）" else "—",
            })
    elif key == "系统重构与重启":
        seq += 1
        steps.append({"step": seq, "layer": "全盘", "pos": "六爻",
                      "means": "停机（停止局部优化投入）",
                      "action": "先止损，不再向失序结构注入资源",
                      "why": "离决状态下继续投入只是加速耗散。", "gate": "—"})
        seq += 1
        steps.append({"step": seq, "layer": "全盘", "pos": "六爻",
                      "means": "重建递归环（优先补土行）",
                      "action": "重建承载与转化这一环，让循环重新闭合",
                      "why": "土是递归环的枢纽，土崩则两侧同时卡死。", "gate": "—"})
        seq += 1
        steps.append({"step": seq, "layer": "全盘", "pos": "六爻",
                      "means": "重启后转 phase 判定",
                      "action": "重建完成后再判断该走调场增能还是锐渡",
                      "why": "重建期不是决策期。", "gate": "—"})

    # 内联锐渡协议 REDU 四步：凡手段含 REDU 的步骤，直接挂子步骤，
    # 使 pan 执行序列自包含（不再依赖回 phase 取 R-E-D-U 细节）
    for s in steps:
        if "REDU" in s.get("means", ""):
            s["substeps"] = [{"phase": p, "detail": d} for p, d in REDU_PROTOCOL]

    return {
        "strategy": key, "desc": desc, "why": why, "caution": caution,
        "bad_layers": bad_layers,
        "steps": steps,
        "note": "类型由「有几段坏 + 是否同源 + 上层是否在维系旧循环 + 递归链是否断裂」四项共同决定，"
                "不是由坏的段数单独决定。",
    }


def find_levers(rows, profile):
    """定位杠杆点：最小干预成本撬动最大系统变化的位置。"""
    levers = []

    # 1) 最虚弱但处于促进环上游的功能行
    weak = [k for k in ["木", "火", "土", "金", "水"] if profile[k]["state"] == "虚弱"]
    if weak:
        k = weak[0]
        levers.append({
            "rank": 1, "point": "【%s行】功能（%s）" % (k, PHASE_FUNC[k]),
            "why": "该行处于最虚弱状态，且位于促进环上游——补上游可一次性疏通下游整条链。",
            "op": "增能（注入资源）",
            "cost": "中",
        })

    # 2) 阻尼最差的爻（最易改造）
    worst = sorted(rows, key=lambda r: DAMP_SCORE[r["damp"]])[0]
    if worst["damp"] != "临界":
        levers.append({
            "rank": 2, "point": "第%d爻（%s · %s）的交互阻尼" % (worst["pos"], worst["yao"], worst["layer"]),
            "why": "阻尼为「%s」——%s。降阻尼通常比增能更省自由能。" % (worst["damp"], DAMP_DESC[worst["damp"]]),
            "op": "降阻尼至临界（简化接口 / 标准化协议 / 建立反馈回路）",
            "cost": "低",
        })

    # 3) 形式最差的「已建」爻（建了但质量差 = 白烧能量）
    built = [r for r in rows if r["state"] == 1]
    if built:
        bad = sorted(built, key=lambda r: FORM_SCORE[r["form"]])[0]
        if FORM_SCORE[bad["form"]] <= 0:
            levers.append({
                "rank": 3,
                "point": "第%d爻（%s · %s）的交互形式" % (bad["pos"], bad["yao"], bad["layer"]),
                "why": "该通路已建立，但形式是「%s」——%s。这是净熵支的主要漏点：能量在付，价值没出。"
                       % (bad["form"], FORM_DESC[bad["form"]]),
                "op": "升级为「对向」或「共创」；若无法升级，评估是否有序「断交互」止损",
                "cost": "中",
            })
    return levers


def _link_levers_steps(pan):
    """杠杆点（按最小净熵支排序）与执行序列（按因果依赖排序）是两套独立排序逻辑。
    此处做双向交叉引用，使两者在输出中互相可溯，而非并列两套重复清单。"""
    steps = pan.get("strategy", {}).get("steps", [])
    levers = pan.get("levers", [])
    def lever_pos(l):
        m = re.search(r"第(\d)爻", l["point"])
        return int(m.group(1)) if m else None
    def step_positions(s):
        return set(int(x) for x in re.findall(r"第(\d)爻", s.get("pos", "")))
    for l in levers:
        lp = lever_pos(l)
        if lp is None:
            continue
        for s in steps:
            if lp in step_positions(s):
                l["step_ref"] = s["step"]
                s.setdefault("lever_rank", l["rank"])
                break


def gen_actions(rows, profile):
    """生成逐爻干预建议。"""
    acts = []
    for r in rows:
        tips = []
        if r["state"] == 0:
            tips.append("当前为断交互（%s）" % r["break_meaning"])
            tips.append("若此为有意为之的退实现，保持即可；若非，评估建交互的能垒是否过高")
        else:
            if r["form"] == "消耗":
                tips.append("通路已建立但形式为「消耗」——%s。建议先升级形式，升级不成再考虑断交互。"
                            % FORM_DESC["消耗"])
            elif r["form"] == "简单":
                tips.append("形式是一次性等价交换——通路在，但关系不沉淀。"
                            "⚠ 须核实这是不是一条「名义通路」：有连接、无实质信息流。"
                            "若本意是长期协同，它比断开更危险（既付成本又无产出，还会被误判为健康）")
            else:
                tips.append("通路健康，维持并保护")

        if r["damp"] == "过":
            tips.append("阻尼过：降垒优先于增能（简化流程、减少审批层、提供现成工具）")
        elif r["damp"] == "欠":
            tips.append("阻尼欠：需要增加反馈回路与确认机制，避免来回振荡消耗")

        if r["capacity"] == "低":
            tips.append("势能低：本钱不足——此时增能（BOOST_CAPACITY）优先于调场，"
                        "先补本钱再谈结构改造，否则改造会在中途因自由能耗尽而失败")
        elif r["capacity"] == "高":
            tips.append("势能高：本钱充足——可以承载主动切断的熵支，"
                        "是少数有条件做结构级改造的位置")

        if r["damp"] == "过" and r["capacity"] == "高":
            tips.append("⚠ 高势能 + 过阻尼：有本钱但转不动。这类位置的病不在资源，"
                        "在响应机制——降阻尼的收益远大于继续投入资源")

        if r["dong"]:
            tips.append("★ 此爻正在变化中（动爻）——是当前最值得投入注意力的位置")

        acts.append({
            "pos": r["pos"], "yao": r["yao"], "layer": r["layer"],
            "state": r["state_name"], "form": r["form"], "damp": r["damp"],
            "entropy": r["entropy"], "tips": tips,
        })
    return acts


def gen_falsification(rows, pan):
    """可证伪性声明：如果本诊断错了，最可能错在哪。"""
    items = []
    built = sum(r["state"] for r in rows)

    items.append("本盘的结构判定完全依赖输入的 6 项观察事实。"
                 "只要任一爻的「建/断」判定与实际不符，内卦外卦即会改变，主导动力极点随之改变。"
                 "请以实际观察（而非印象或期望）复核每一爻。")

    if built >= 5:
        items.append("当前建交互数偏高（%d/6）。若实际上这些「已建」通路中有相当部分只是名义存在"
                     "（有连接无实质信息流 → 名义通路），则真实构型应从「网状高韧性」"
                     "翻转为「假性繁荣」。这是本盘最可能的误判来源。" % built)
    elif built <= 2:
        items.append("当前建交互数偏低（%d/6）。若系统实际存在未纳入观察的隐性通路"
                     "（私下的、非正式的、未记录的），则真实连接度被严重低估，"
                     "结论会从「链式脆弱」翻转为「隐性网状」。请核查非正式网络。" % built)

    items.append("五行功能强弱是本工具按「状态分+阻尼分+形式分+势能分」的加权结果，权重为设定值，"
                 "未经实证标定。它适合用来排序和找相对短板，不适合当作绝对测量值引用。")

    items.append("乘/侮的判定完全依赖「突出 / 虚弱」的阈值（%s），该阈值为设定值而非实证标定。"
                 "若你对某一行强弱的判断与本工具相反，乘与侮的结论会整体颠倒——"
                 "而两者的干预方向是相反的（一个要削弱过亢方，一个要恢复被压制方的调节能力）。"
                 "请务必以实际观察复核「最强的那一行」与「最弱的那一行」。"
                 % PHASE_STATE_TH)

    items.append("本工具不输出吉凶，也不预测未来。若你需要判断「该不该断」，"
                 "请运行 phase 子命令做替代相位判定——结构诊断只回答「能量怎么流」，"
                 "不回答「这一刀该不该切」。")
    return items


# =====================================================================
# 三、引擎二：替代相位判定（phase）
# =====================================================================
# 涌现（E）理论是方向层。没有它，交互诊断只有描述没有判据。
# 本引擎回答：系统现在处于哪个相位？该走奥迭环、调场增能、还是锐渡协议？

LEVEL3 = {"高": 2, "中": 1, "低": 0}
LEVEL3_TXT = {"高": "高", "中": "中", "低": "低"}


def build_phase(paradox, stuck, energy, time_pressure, risk, variation, meta,
                question="", scale="组织"):
    """替代相位判定。

    paradox     0/1  是否存在「用现有核心逻辑无法解释/解决的、反复出现的根本矛盾」（哥德尔极限信号）
    stuck       0-3  已反复尝试过多少轮「用旧办法解决旧问题」且失败（自指循环强度）
    energy      高/中/低  可用于变革的自由能储备（时间/钱/注意力/人力）
    time_pressure 高/中/低  剩余时间窗口压力
    risk        高/中/低  递归链断裂风险（核心能力/团队/现金流/关系是否已出现不可逆损伤）
    variation   0-3  系统内活跃的变异源数量（新想法/新人/新连接/跨界输入）
    meta        0/1  系统是否具备元认知（能否把自身结构当作对象审视）
    """
    for name, v in (("energy", energy), ("time", time_pressure), ("risk", risk)):
        if v not in LEVEL3:
            raise ValueError("--%s 应为 高/中/低" % name)

    # 替代就绪度粗评（用于分岔判断，非精确测量）
    # ★ 语义已改：不是「我有没有力气跳」，而是「旧守不守得住位 × 有没有东西接 ＋ 执行条件」
    #   · variation ×2 —— 有没有已经长出来的东西接：**没有可接的东西，动了刀也只是空位（落 S）**，故提为核心项
    #   · min(stuck,3) —— 旧守不住位的确证度（越是反复重试无效，越确证旧位守不住）
    #   · energy / time_pressure / risk —— 执行条件（撑不撑得住这一步）
    readiness = (LEVEL3[energy] * 2
                 + (2 - LEVEL3[time_pressure]) * 2      # 时间压力越低越有利
                 + variation * 2
                 + meta * 2
                 + min(stuck, 3)
                 - LEVEL3[risk] * 3)
    readiness_max = 2 * 2 + 2 * 2 + 3 * 2 + 2 + 3 - 0
    readiness_norm = round(max(0.0, min(1.0, readiness / readiness_max)), 2)

    result = {
        "question": question, "scale": scale,
        "inputs": {
            "哥德尔极限信号(根本矛盾)": "有" if paradox else "无",
            "自指循环强度(旧办法重试轮数)": "%d 轮" % stuck,
            "自由能储备": energy,
            "时间窗口压力": time_pressure,
            "递归链断裂风险": risk,
            "活跃变异源": "%d 个" % variation,
            "具备元认知": "是" if meta else "否",
        },
        "readiness_raw": readiness,
        "readiness": readiness_norm,
    }

    # ---------- 相位判定 ----------
    if risk == "高":
        # 止损优先于求胜：局部最优解应先于全局最优解
        result.update({
            "phase": "递归链断裂风险期",
            "protocol": "保护性锐渡（止损优先）",
            "judge": "检测到递归链断裂风险为「高」。此时第一要务不再是追求涌现（E），"
                     "而是不惜一切代价避免元解体。",
            "principle": "止损优先于求胜。局部最优解应先于全局最优解："
                         "活着，是未来进行任何一次替代的唯一前提。",
            "steps": [
                "① 立即切断导致递归链断裂的高熵交互——为系统建立「防火带」，"
                "哪怕代价是系统暂时不完整。",
                "② 接受「元退化」作为可选项：主动退到一种更简单但稳固的自指结构，"
                "优于在混乱中崩溃。这不是投降，是战略性撤退。",
                "③ 保存核心知识、文化 DNA 与资源（有管理的解体 = 程序性细胞死亡），"
                "使组分能在未来参与新的涌现（E）。",
                "④ 待风险回落至「中/低」后，再重新评估涌现（E）可行性。",
            ],
            "distance_warn": "此路径预期产生【结构距离】——系统会与过去的自己产生结构性鸿沟，"
                             "且是向下的。须有意识地哀悼与学习，避免归咎于个体。",
            "ethics": "元退化伦理：失败不等于「勇气不足」。若属认知锁死（路径根本不可见）、"
                      "能量耗竭、结构性暴力或价值悖论（替代＝身份自杀），则是结构性悲剧，"
                      "应转向悲剧智慧而非问责。",
        })
    elif paradox == 1:
        result["distance_warn"] = "此路径预期产生【结构距离】——替代完成之后，你将无法再完全理解" \
                                  "替代前的自己。回头路不是难走，而是逻辑上不可能。请确认你接受这个代价。"
        if readiness_norm >= 0.45:
            result.update({
                "phase": "哥德尔极限 · 元危机（具备替代条件）",
                "protocol": "锐渡协议 REDU（识别-评估-切断 ／ U 是标的，不是第四步）",
                "judge": "系统已触及自身逻辑的边界，且自由能、变异源、元认知等条件具备。"
                         "此时原地停留已不可能：G → ◇（D/C × I/S/A 或 E），停滞状态必然结束。",
                "principle": "必可然 □(G → ◇M)：绝境中，生路的可能性必然存在。"
                             "**注意——它说的对象是系统，不是旧结构**"
                             "（**旧结构触及哥德尔极限同样必死**）；"
                             "「可」不等于「必然发生」，是「可能性必然存在」。",
                "steps": [
                    "%s：%s" % (REDU_PROTOCOL[0][0], REDU_PROTOCOL[0][1]),
                    "%s：%s（本盘判定为「%s」）" % (REDU_PROTOCOL[1][0], REDU_PROTOCOL[1][1], risk),
                    "%s：%s" % (REDU_PROTOCOL[2][0], REDU_PROTOCOL[2][1]),
                    "%s：%s" % (REDU_PROTOCOL[3][0], REDU_PROTOCOL[3][1]),
                ],
                "warning": "锐渡协议是「最后手段」，不是常规工具。误用于普通问题将是灾难性的。"
                           "在启动前请再确认一次：所有代价更小的路径（奥迭环、调场增能）都已试过且失效了吗？",
            })
        else:
            result.update({
                "phase": "哥德尔极限 · 元危机（替代条件不足）",
                "protocol": "已入哥德尔极限 · 无替代条件（被动断裂）",
                "judge": "系统已触及逻辑边界。★ **只要进入哥德尔极限，旧结构就是非死不可的**；"
                         "而替代条件不足 ⇒ **新的东西没能长出来接住位置（无法 I）** ⇒ "
                         "结局只能是 **D 或 C 搭配 A 或 S** ——**这是最糟糕的结局**"
                         "（旧结构死、位置也未被新协议接走）。",
                "principle": "★ **这不因「积累」而改变**：□(G → ◇M) 说的是「实现的可能性必然存在」，"
                             "**但它说的对象是系统，不是旧结构**——**旧结构触及哥德尔极限必死**。"
                             "**二者不矛盾**：M 说的是「**好结果必然存在**」，"
                             "**不是「旧结构能活下来」**（把 M 读成「有救」是错误理解）。"
                             "⇒ **「非死不可」是结构性的**：**它不随时间与自由能的积累而转移**。"
                             "★★ **「积累」的适用范围要说清**：**积累对新结构适用**（为将来接住位置做准备），"
                             "**对旧结构是安慰剂**（旧结构必死，积累不改变这一点）——"
                             "**「先积累、等条件成熟，旧结构就能被救回来」才是安慰剂**。",
                "steps": [
                    "① **认清结局**：「暂不切断」不等于「还有救」——**旧结构已经非死不可**。",
                    "② 若尚不具备元认知（meta=否），须经历一次「被动断裂」——"
                    "理论指出：第一次切断必然来自外部，"
                    "系统在自指循环内无法产生否定自身根基的指令。",
                    "③ **不得再以「条件不足」为由延迟判定**：延迟不改变结局。",
                ],
                "note": "关于②：这不是缺陷而是机制。如同教孩子游泳——第一次下水必然是被外部抱入水中，"
                        "这次被动经历形成元认知，之后才可能主动跃入。",
            })
    elif stuck >= 2 or (variation == 0 and stuck >= 1):
        direction = "简单化（危险：滑向元退化）" if variation == 0 else "复杂化（健康）"
        result.update({
            "phase": "准哥德尔极限 · 自指结构蠕变期",
            "protocol": "调场增能（引导蠕变方向）",
            "judge": "系统尚未触及根本性悖论，但已持续承压、结构在发生不可逆的塑性形变。"
                     "这是量变积累期，也是决定最终命运的关键窗口。",
            "principle": "真正的智慧不在于如何英勇地动刀，而在于如何在准哥德尔极限期内，"
                         "通过调场增能来引导蠕变的方向。每一次微小调整，都在为最终命运投票。",
            "steps": [
                "① 判定蠕变类型：内生性（自身递归微调，如价值观缓慢漂移）"
                "还是外驱性（作为组分参与更宏大的涌现（E）而被塑造，如员工被团队重塑）。"
                "二者干预方式完全不同。",
                "② 判定蠕变方向：当前趋势为 %s。" % direction,
                "③ 若为简单化蠕变（加强官僚控制、收缩探索、路径依赖），立即调场扭转——"
                "这是滑向元退化的前兆。",
                "④ 引导复杂化蠕变：每一次微创新、每一个新连接都在为未来的主动切断积累势能。",
                "⑤ 持续监测：蠕变无单一触发点，它是对持续压力场的响应，"
                "因此需要定期复检而非等待危机信号。",
            ],
            "distance_warn": "蠕变虽非革命，同样产生【结构距离】——"
                             "你会发现系统已经回不到半年前的样子，却说不清具体是哪一天变的。",
        })
    else:
        result.update({
            "phase": "稳态期 · 复制与融合",
            "protocol": "奥迭环 ODDIER（日常优化）",
            "judge": "系统未触及根本性悖论，结构稳定，处于「存在的递归生产」的常规运行状态。",
            "principle": "此时不需要断裂，需要的是迭代。存在的递归生产 = 继承性复制 + 交互性融合 + 随机性变异，"
                         "三者缺一不可——尤其不要为了稳定而消灭变异源。",
            "steps": [
                "O 观测：持续采集交互事实。可用 field（五字诀）打底、pan（排盘）细化。"
                "       MOL → DIAGNOSE(system) 得到【态】",
                "D 诊断：定位阻尼高、形式差、功能虚的位置，找出生克回路的阻塞点。"
                "       对应元基九柱的「交互」与「熵」两柱。",
                "D 推演：列出可能路径（含你不想看到的那条），计算实现梯度。"
                "       MOL → MAP_POTENTIAL(态) 得【势】；CALCULATE_GRADIENT(势, 目标) 得所需【力】",
                "I 干预：先 ASSESS_CAPACITY 检验【能】够不够——"
                "       不够则先 ADJUST_FIELD（调场：改规则/接口/环境）"
                "       再 BOOST_CAPACITY（增能：培训/资源/工具），"
                "       最后才 APPLY_FORCE（用力）。顺序不能反：该改规则时去搞培训，白花自由能。",
                "E 评估：核验结果是否符合预期意图。注意评估的是「决策过程是否遵守了规范」，"
                "       而不只是「结果好不好」。",
                "R 递归：把本次干预本身作为下一轮诊断的对象——这是奥迭环的最后一步，"
                "       也是最容易被跳过的一步。跳过它，奥迭环就退化成普通的 PDCA。",
            ],
            "watch": "稳态不等于安全。需要警惕的是：若变异源数量归零、或开始出现"
                     "「用旧办法反复重试且失败」的模式，即已进入准哥德尔极限，须重新判定。",
        })

    # ---------- 对外干预伦理闸门（三判据）—— 涉及"对他者动刀"时必须过 ----------
    result["ethics_gate"] = []
    for name, kind, q, note in REDU_ETHICS:
        result["ethics_gate"].append({
            "判据": name, "性质": kind, "必须回答的问题": q, "说明": note,
        })
    result["ethics_gate_note"] = (
        "若本判定输出的动作指向【他人 / 他组织 / 他系统】，上一节三判据是强制闸门，"
        "不是可选项——三条全部通过才具备一丝伦理可辩性，任何一条不通过即应停止。"
        "应用于自身 =【自觉的涌现（E）】，是理性勇气与自由的体现；"
        "应用于他者 =【高风险的外部干预】，是潜在的致命武器。二者性质天壤之别，"
        "不可混为一谈。缺乏他者明确、清醒的授权时，默认答案是「不动刀」。"
    )

    # ---------- 三个操作 ＋ 责任止于切断（本轮新增：判据级，须进输出＝有痕迹） ----------
    result["operation_rule"] = REDU_OPERATION_RULE
    result["operations"] = [{"操作": n, "说明": d} for n, d in REDU_OPERATIONS]
    result["responsibility"] = REDU_RESPONSIBILITY

    # ---------- 自指性奠基提醒（一切实践的前提） ----------
    result["grounding"] = [
        "自指性奠基：在按本判定行动前，先确认你是否清醒认识到——"
        "你自身当前的状态、偏见、资源边界，以及你在更大系统中的位置。",
        "本判定的输入若来自你对自身的评估，须警惕系统性高估自由能、低估风险。",
        "若诊断对象是他人/他系统，须承认「位置距离」的存在："
        "你永远无法完全理解另一个系统的困境，贸然的拯救往往是另一种暴力。"
        "正确的姿态是「递上工具」，而非替它做决定。",
    ]

    result["falsification"] = [
        "「哥德尔极限信号」是本判定最关键也最容易误判的输入。"
        "真正的根本矛盾是「用现有核心逻辑无法解决」，而不是「很难解决」——"
        "后者大多只是资源不足或方法不当，走奥迭环即可，误判为元危机而启动锐渡协议将是灾难。",
        "「递归链断裂风险」若被低估，本判定会错误地鼓励动刀。"
        "请以最保守的方式评估：核心能力/团队/现金流/关系是否已出现不可逆损伤。",
        "本引擎的 readiness 是加权粗评，权重为设定值，未经实证标定。"
        "它用于辅助分岔决策，不构成对成败的概率预测。",
    ]
    return result


# =====================================================================
# 四、输出格式化
# =====================================================================

def hr(n=72, ch="─"):
    return ch * n


# 交互三级策略 → 是否涉及「切断」
STRATEGY_CUT = {
    "无需结构干预": False,
    "单点突破（杠杆点）": False,
    "序列推进（自下而上）": False,
    "齐头并进（多管齐下）": False,
    "序列推进（自上而下解锁）": True,    # 含 REDU 解锁步骤
    "系统重构与重启": True,              # 重建包含切断
}


def check_strategy_consistency(strategy_key, protocol):
    """交互三级的干预策略 × 替代相位的协议 —— 方向一致性校验。

    两套结论必须**同向**：结构诊断说"往哪动刀"，相位判定说"该不该动刀"。
    方向冲突时不能各说各话，必须启动自检并把冲突显式暴露给用户。

    冲突判据只按一条主轴：**切 / 不切**。
    """
    if strategy_key not in STRATEGY_CUT:
        return {"status": "未知策略", "detail": "未登记的策略类型：%s" % strategy_key}
    if protocol not in PROTOCOL_FRAME:
        return {"status": "未知协议", "detail": "未登记的协议类型：%s" % protocol}

    s_cut = STRATEGY_CUT[strategy_key]
    p_frame, p_cut, p_note = PROTOCOL_FRAME[protocol]

    out = {
        "strategy": strategy_key, "strategy_cut": s_cut,
        "protocol": protocol, "frame": p_frame, "protocol_cut": p_cut,
        "frame_note": p_note,
    }

    # ---- 硬冲突 H1：结构说"还能修"，相位说"必须切" ----
    if not s_cut and p_cut:
        out.update({
            "status": "⚠ 方向冲突（H1）",
            "conflict": "结构诊断判定的干预是「修」（调场增能类），但相位判定已进入「必须切断」。",
            "basis_a": "结构侧：%s——按当前排盘，能量通路仍可通过调整与增能疏通。" % strategy_key,
            "basis_b": "相位侧：%s——%s" % (protocol, p_note),
            "explanations": [
                "排盘偏乐观：某些「已建」的通路其实只是名义存在（形式为消耗，或有连接无实质信息流），"
                "真实结构应判为更差 → 复核 --form 与实际信息流",
                "要切的不是交互结构，而是别的东西（目标、范式、某段关系）"
                "——结构诊断不覆盖「该不该放弃这个目标」",
                "相位判定的 risk / paradox 输入偏高，需复核 --risk 与 --paradox 的依据",
            ],
            "arbitration": "**按相位执行（phase 优先）**——是否动刀由相位决定："
                           "锐渡不可逆、有保险栓，且「止损优先于求胜」；结构诊断只回答能量怎么流，不回答该不该切。",
            "recheck": [
                "复核排盘里形式最差的那个「已建」爻：它到底是通路还是假通路",
                "复核相位的 --risk 判定依据（是不可逆损失还是可逆损失）",
                "若两者都成立 → 接受「结构还能修，但仍必须切」：切断的是方向，不是通路",
            ],
            "forbidden": "冲突未澄清前，不得执行任何不可逆动作。",
        })
        return out

    # ---- 硬冲突 H2：结构说"必须切（解锁/重建）"，相位说"现在不能切" ----
    if s_cut and not p_cut:
        critical = (protocol == "已入哥德尔极限 · 无替代条件（被动断裂）")
        out.update({
            "status": "⚠ 方向冲突（H2%s）" % ("·高危" if critical else ""),
            "conflict": "结构诊断判定必须切断（%s），但相位判定当前「不切」。"
                        % strategy_key,
            "basis_a": "结构侧：%s——按当前排盘，不切断就会被旧循环拉回去。" % strategy_key,
            "basis_b": "相位侧：%s——%s" % (protocol, p_note),
            "explanations": [
                "上层确实在维系旧循环，但系统现在扛不住这一刀（能力/资源/时机不足）"
                "→ 结构性正确、时机性错误",
                "把「必须切」判重了：上层的形式未必是强行维系，可能只是正常的高阻尼"
                "→ 复核上层爻的 --form 与 --damp",
                "切断范围过大：真正要切的只是某一层，不是整个结构",
            ],
            "arbitration": "**按相位执行（phase 优先）**：现在不切。"
                           "但必须把结构侧的结论**降级登记为待执行项**，并写明触发条件——"
                           "条件满足时立即回到这里执行。不可因为「现在不切」就把结构问题当作不存在。",
            "recheck": [
                "把「自上而下解锁」暂降为「可控范围内的调场增能」，先降低对旧循环的依赖",
                "写明触发条件：满足什么可观察信号时，才启动切断（例：某指标连续 X 周恶化 / 某资源到位）",
                "复核上层爻：它的形式是「消耗」吗？还是只有连接没有实质信息流？阻尼是「过」吗？——这决定它是不是真在强行维系",
            ],
            "forbidden": "禁止以「结构要求」为由绕过相位判定提前动刀——"
                         "第一次切断必然来自外部，强行替代是元退化的主要来源。",
        })
        return out

    # ---- 同向：仍检查范围是否匹配 ----
    if s_cut and p_cut:
        if strategy_key == "系统重构与重启" and "保护性" not in protocol:
            out.update({
                "status": "△ 范围张力（S1）",
                "conflict": "两边都判「切」，但范围不一致：结构侧要停机重建，相位侧只判一次切断。",
                "basis_a": "结构侧：递归链已断裂，不是修能解决的。",
                "basis_b": "相位侧：%s" % protocol,
                "explanations": ["相位尚未识别到递归链断裂风险 → 用 phase --risk 高 重跑"],
                "arbitration": "结构侧范围更大。按更大范围预案，但执行时先做最小切断、边切边评估。",
                "recheck": ["用 phase --risk 高 重跑，看是否应判为保护性锐渡"],
                "forbidden": "不要在「是否切」上犹豫——两边都同意切，分歧只在切多大。",
            })
            return out
        return dict(out, status="✓ 方向一致",
                    detail="结构侧与相位侧都指向切断，范围一致。执行前仍须过三判据闸门。")

    # 都不切
    if strategy_key == "无需结构干预" and protocol != "奥迭环 ODDIER（日常优化）":
        return dict(out, status="△ 软张力（S2）",
                    conflict="结构侧说没问题，相位侧却认为需要调整。",
                    basis_a="结构侧：三段传导皆通，未检出阻塞。",
                    basis_b="相位侧：%s——%s" % (protocol, p_note),
                    explanations=["问题不在交互结构，在动力格局或方向本身——结构诊断的盲区正是这里"],
                    arbitration="**按相位执行**。结构没问题不代表系统没问题："
                                "去看今天八卦的动力构型、或重新审视目标本身。",
                    recheck=["跑一次今天八卦动力构型分析", "重新检查目标设定是否有问题"],
                    forbidden="不要因为「结构没问题」就判定系统健康。")
    return dict(out, status="✓ 方向一致",
                detail="结构侧与相位侧都指向调场增能类干预，方向一致。")


def fmt_align(a):
    out = []
    out.append(hr(72, "═"))
    out.append("策略方向一致性校验 · 交互三级 × 替代相位")
    out.append(hr(72, "═"))
    out.append("结构侧策略：%s（涉及切断：%s）" % (a["strategy"], "是" if a["strategy_cut"] else "否"))
    out.append("相位侧协议：%s" % a["protocol"])
    if "frame" in a:
        out.append("运行框架　：%s（涉及切断：%s）" % (a["frame"], "是" if a["protocol_cut"] else "否"))
        out.append("框架释义　：%s" % a["frame_note"])
    out.append("")
    out.append(hr())
    out.append("判定：%s" % a["status"])
    out.append(hr())

    if a["status"].startswith("✓"):
        out.append(a.get("detail", ""))
        out.append("")
        out.append("注：方向一致不等于可以动手。涉及切断时仍须过三判据闸门：")
        out.append("    合法性（是赋能还是控制）／有效性（有能力承担后果吗）／必要性（是最后手段吗）。")
        out.append("")
        out.append(hr(72, "═"))
        return "\n".join(out)

    if "detail" in a and "conflict" not in a:
        out.append(a.get("detail", ""))
        out.append("")
        out.append(hr(72, "═"))
        return "\n".join(out)

    out.append("【冲突点】%s" % a["conflict"])
    out.append("")
    out.append("两套判据各自的依据：")
    out.append("  · %s" % a["basis_a"])
    out.append("  · %s" % a["basis_b"])
    out.append("")
    out.append("可能的解释（按可能性排序）：")
    for i, e in enumerate(a["explanations"], 1):
        out.append("  %d. %s" % (i, e))
    out.append("")
    out.append("【仲裁】%s" % a["arbitration"])
    out.append("")
    out.append("【自检动作】冲突未澄清前必须做：")
    for i, rc in enumerate(a["recheck"], 1):
        out.append("  %d. %s" % (i, rc))
    out.append("")
    out.append("【禁止】%s" % a["forbidden"])
    out.append("")
    out.append(hr(72, "═"))
    out.append("两套结论必须同向。冲突未澄清 = 信息不足，回到采集，不要硬选一边。")
    return "\n".join(out)


def fmt_pan(p):
    out = []
    out.append(hr(72, "═"))
    out.append("元矩阵交互诊断盘 · 结构层")
    out.append(hr(72, "═"))
    out.append("议题：%s" % (p["question"] or "（未填写）"))
    out.append("尺度：%s    观测锚点（世）：%s" % (p["scale"], p["subject"]))
    out.append("干预靶点（应）：%s" % p["target"])
    out.append("")

    # 排盘表
    out.append(hr())
    out.append("【交互网络排盘】自下而上 = 尺度递增（非时间序列）")
    out.append(hr())
    out.append("%-6s %-14s %-5s %-7s %-5s %-5s %-5s %-7s %s"
               % ("爻位", "层级", "行", "状态", "形式", "阻尼", "势能", "净熵支", "动"))
    out.append(hr(76, "-"))
    for r in p["rows"]:
        out.append("%-6s %-14s %-5s %-7s %-5s %-5s %-5s %-7s %s"
                   % (r["yao"], r["layer"], r["phase"], r["state_name"],
                      r["form"], r["damp"], r["capacity"],
                      ("%+.2f" % r["entropy"]), "★" if r["dong"] else ""))
    out.append(hr(76, "-"))
    out.append("爻象：%s" % "  ".join(
        STATE_YAO[r["state"]].split(" ")[0] for r in reversed(p["rows"])))
    out.append("      （自左至右：上爻 → 初爻）")
    out.append("")

    # 今天八卦动力构型
    d = p["dominant"]
    pname, pyin, pdong, pdesc = POLE[d["pole"]]
    out.append(hr())
    out.append("【今天八卦动力构型】交互网络的「动力 DNA」")
    out.append(hr())
    out.append("内卦（节点-群层，下三爻）：%s" % (d.get("nei_pole") or "%s（%s）" % (p["nei_gua"], POLE[p["nei_gua"]][0])))
    out.append("外卦（网络-场层，上三爻）：%s" % (d.get("wai_pole") or "%s（%s）" % (p["wai_gua"], POLE[p["wai_gua"]][0])))
    out.append("")
    out.append("★ 主导动力极点：%s —— %s" % (d["pole"], pname))
    out.append("  象限：%s" % QUADRANT[(pyin, pdong)])
    out.append("  释义：%s" % pdesc)
    out.append("  判定依据：%s" % d["reason"])
    out.append("")
    out.append("  今天八卦不是预测工具，是「动力构型」分析：")
    out.append("  它回答的不是「这是什么状态」，而是「哪些性质的动力占主导、")
    out.append("  它们之间形成了怎样的辩证张力、系统将向哪个方向演化」。")
    out.append("")

    # 逐层动力极性 · 六气场气质
    out.append(hr())
    out.append("【逐层动力极性 · 六气场气质】（体-用-变：极点归属 π + 四维压两轴）")
    out.append(hr())
    out.append("%-6s %-14s %-8s %-7s %s"
               % ("爻位", "层级", "极点π", "六气", "轴(势能A / 流通B)"))
    out.append(hr(72, "-"))
    for r in p["rows"]:
        pn = POLE[r["pole"]][0]
        out.append("%-6s %-14s %-8s %-7s 轴A=%+d  轴B=%+.2f"
                   % (r["yao"], r["layer"], "%s(%s)" % (r["pole"], pn),
                      r["liuqi"], r["liuqi_axis"][0], r["liuqi_axis"][1]))
    out.append("")
    out.append("  六气 = 充/虚（系统势能）× 畅/塞（流通·相干）。语义：")
    for k in ("充畅", "充塞", "虚畅", "虚塞"):
        out.append("    · %s：%s" % (k, LIUQI_TABLE[k][0]))
    out.append("  注：六神不进入引擎计算（v1.0.2 判定映射不合法并删除），此桥仅为熟悉六爻者的语义参照，不构成映射；")
    out.append("       下方对照仅供熟悉六爻者参照，不构成映射。")
    for k in ("充畅", "充塞", "虚畅", "虚塞"):
        out.append("    · %s ↔ %s" % (k, LIUQI_SHEN_BRIDGE[k]))
    out.append("")

    # 今天八卦动力构型量化
    bd = p["bagua_dynamics"]
    out.append(hr())
    out.append("【今天八卦动力构型量化】动力 DNA 的八极点强度剖面（提案·待标定）")
    out.append(hr())
    out.append("八极点强度 P（强度 = 极点占比 × 系统势能加权）：")
    for k in ["乾", "震", "坤", "坎", "离", "巽", "艮", "兑"]:
        mark = ""
        if k in bd["over"]:
            mark = " ← 过旺(霸权)"
        elif k in bd["miss"]:
            mark = " ← 缺失(黑洞)"
        out.append("    %s（%s）：%.3f%s" % (k, POLE[k][0], bd["p"][k], mark))
    if bd["pair_imbalance"]:
        out.append("  ⚠ 对内失衡：%s"
                   % "；".join("%s:%s=%s" % (a, b, rt) for a, b, rt in bd["pair_imbalance"]))
    out.append("  实现效能 E = %.3f（1=接近先天和谐，越低越失衡；诊断量，非吉凶）"
               % bd["E"])
    out.append("  干预导航：过旺极做疏通/泄，缺失极做滋养；离偏低则加强桥接，兑偏离则修复自指中心。")
    out.append("")

    # 五行功能
    out.append(hr())
    out.append("【交互群功能】五行强弱（元矩阵译法：生→促进，克→抑制）")
    out.append(hr())
    out.append("%-6s %-8s %-8s  %s" % ("行", "状态", "强度", "职能"))
    out.append(hr(72, "-"))
    for k in ["木", "火", "土", "金", "水"]:
        v = p["phase_profile"][k]
        avg = "—" if v["avg"] is None else "%.2f" % v["avg"]
        out.append("%-6s %-8s %-8s  %s" % (k, v["state"], avg, PHASE_FUNC[k]))
        out.append("       └ %s" % v["note"])
    out.append("")

    # 六亲关系演算
    lq = p["liuqin"]
    out.append(hr())
    out.append("【六亲关系演算】以用神（焦点「我」）为参照的关系运算（生→促进，克→抑制）")
    out.append(hr())
    out.append("用神位：第%d爻 %s（%s，五行=%s）" % (lq["woshen_pos"], lq["woshen_yao"],
                                                    lq["woshen_layer"], lq["woshen_phase"]))
    out.append("（用神=本次问诊的杠杆点；未指定则默认五爻=网络层君位，应按实际焦点重设 --woshen）")
    out.append("")
    out.append("%-6s %-14s %-5s %-6s %s" % ("爻位", "层级", "五行", "六亲", "关系语义"))
    out.append(hr(72, "-"))
    for it in lq["items"]:
        mark = " ← 用神" if it["pos"] == lq["woshen_pos"] else ""
        out.append("%-6s %-14s %-5s %-6s %s%s"
                   % (it["yao"], it["layer"], it["phase"], it["liuqin"], it["name"], mark))
    out.append("")
    out.append("关系汇总（相对用神 %s）：" % lq["woshen_phase"])
    for k in ("生我", "我生", "克我", "我克", "比和"):
        nm = LIUQIN_DEF[k][0]
        members = "、".join(lq["buckets"][k]) if lq["buckets"][k] else "（无）"
        out.append("    · %s(%s)：%s" % (k, nm, members))
    out.append("  诊断提示：克我过多=用神受压；生我过多=用神过依赖外部；我克过多=用神控制面过强；")
    out.append("            比和过多=同质化、缺互补。本盘只算关系结构，不输出吉凶。")
    out.append("")

    # 回路
    if p["circuit"]:
        out.append(hr())
        out.append("【生克回路诊断】")
        out.append(hr())
        for i, c in enumerate(p["circuit"], 1):
            out.append("%d. [%s / %s] %s" % (i, c["type"], c["level"], c["text"]))
            out.append("   → %s" % c["advice"])
        out.append("")
    else:
        out.append("【生克回路诊断】五行均处于稳定区间，未见阻塞或过亢。")
        out.append("")

    # 五行病理分型
    hi = [c for c in p["circuit"] if c["level"] == "高"]
    if hi:
        out.append(hr())
        out.append("【五行病理分型】交互群功能的四类实现路径")
        out.append(hr())
        for name_, trad, desc_, adv in PATHOLOGY_PATHS:
            mark = "  ← 本盘命中" if any(c.get("path") == name_ for c in p["circuit"]) else ""
            out.append("· %s（%s）%s" % (name_, trad, mark))
            out.append("    机制：%s" % desc_)
            out.append("    治法：%s" % adv)
        out.append("")
        out.append("  注：乘与侮不是两种「程度」，是两种相反的方向——")
        out.append("      乘 = 克制方过亢（自上而下的暴政）；侮 = 被克制方过亢（自下而上的反叛）。")
        out.append("      二者干预方向相反，误判会让干预本身变成加重病情。")
        out.append("")

    # 递归链断裂
    rb = p.get("recursion_break")
    if rb:
        out.append(hr())
        out.append("【⚠ 递归链断裂检测】阴阳离决型异化实现")
        out.append(hr())
        out.append("机制术语：%s　｜　状态术语：%s"
                   % (rb["mech"], rb["state_term"]))
        out.append("危级：%s" % rb["level"])
        out.append("判据：%s" % rb["trigger"])
        out.append("说明：%s" % rb["note"])
        out.append("干预：%s" % rb["advice"])
        out.append("升级：%s" % rb["escalate"])
        out.append("")

    # 承接健康度
    th = p["transition_health"]
    out.append(hr())
    out.append("【承接健康度 H_trans】（Σ=势能 D=阻尼 Δ=动爻 R=递归链连通）")
    out.append(hr())
    out.append("Σ=%s  D=%s  Δ=%d  R=%d" % (th["Sigma"], th["D"], th["Delta"], th["R"]))
    out.append("★ 判定：%s" % th["level"])
    out.append("  依据：%s" % th["reason"])
    out.append("  判据矩阵（提案·待标定）：Σ高+D过+Δ0=元危机预警｜Σ≥中+D临界+Δ1=承接就绪｜")
    out.append("        Δ1但动爻被压制=替代受阻｜R断+Σ低=解体风险。")
    out.append("")

    # 层层传导
    cd = p["conduction"]
    out.append(hr())
    out.append("【层层传导分析】节点 → 群 → 网络 是一条双向传导链，不是三个并列对象")
    out.append(hr())
    brk_txt = "无" if not cd["breaks"] else "第 %s 爻" % "、".join(str(b) for b in cd["breaks"])
    out.append("断点：%s　｜　自下而上完整贯通：%d/6 层（完整度 %.0f%%）"
               % (brk_txt, len(cd["intact_prefix"]), cd["completeness"] * 100))
    out.append("病理类型：%s" % cd["pathology"]["type"])
    out.append("判读：%s" % cd["pathology"]["desc"])
    out.append("治法：%s" % cd["pathology"]["advice"])
    out.append("枢纽：%s" % cd["hub_note"])
    if cd["upstream"]:
        out.append("")
        out.append("  上行传导（根因 → 症状）：")
        for u in cd["upstream"]:
            out.append("    · 第%d爻 %s（%s）%s —— %s"
                       % (u["pos"], u["yao"], u["layer"], u["state"], u["note"]))
    if cd["downstream"]:
        out.append("")
        out.append("  下行传导（场 → 节点；这正是「外驱性自指结构蠕变」的来源）：")
        for d_ in cd["downstream"]:
            out.append("    · 第%d爻 %s（%s）—— %s" % (d_["pos"], d_["yao"], d_["layer"], d_["note"]))
    out.append("")

    # 三层面交叉
    out.append(hr())
    out.append("【三层面交叉诊断】同一条传导链上的三段，必须一起看")
    out.append(hr())
    out.append("%-10s %-12s %-8s %-6s  %s" % ("层面", "爻位", "建/断", "状态", "本层涉及的五行病理"))
    out.append(hr(72, "-"))
    for c in p["cross"]:
        out.append("%-10s %-12s %-8s %-6s  %s"
                   % (c["layer"], c["yaos"], c["built"], c["status"],
                      "、".join(c["pathology_hits"]) if c["pathology_hits"] else "—"))
        out.append("   干预方向：%s" % c["action"])
        out.append("   判读：%s" % c["why"])
    out.append("")

    # 拓扑
    t = p["topology"]
    out.append(hr())
    out.append("【交互网络拓扑类型】")
    out.append(hr())
    out.append("类型：%s" % t["type"])
    out.append("判据：%s" % t["reason"])
    out.append("特征：%s" % t["feature"])
    out.append("风险：%s" % t["risk"])
    out.append("适用：%s" % t["suit"])
    out.append("")

    # 断裂层面判定
    bl = p["break_layer"]
    out.append(hr())
    out.append("【断裂层面判定】该在哪一层动刀")
    out.append(hr())
    out.append("建议层面：%s（成本：%s）" % (bl["layer"], bl["cost"]))
    out.append("理由：%s" % bl["why"])
    out.append("原则：%s" % bl["principle"])
    out.append("")

    # 六格干预矩阵
    out.append(hr())
    out.append("【三层面 × 两种干预】六格干预矩阵")
    out.append(hr())
    for layer_, yaos_, adj_, brk_, cost_ in INTERVENTION_MATRIX:
        out.append("■ %s%s" % (layer_, yaos_))
        out.append("    调场 / 增能（奥迭环）    ：%s" % adj_)
        out.append("    主动切断（锐渡协议）   ：%s" % brk_)
        out.append("    成本与风险               ：%s" % cost_)
        out.append("")
    st_ = p["strategy"]
    out.append(hr())
    out.append("【干预组合策略】三段同时出问题，是打一点还是多管齐下")
    out.append(hr())
    out.append("★ 策略：%s" % st_["strategy"])
    out.append("  判据：%s" % st_["why"])
    out.append("  含义：%s" % st_["desc"])
    out.append("  禁忌：%s" % st_["caution"])
    if st_["steps"]:
        out.append("")
        out.append("  执行序列（顺序不可随意调换）：")
        for s in st_["steps"]:
            marker = "  ◆杠杆点#%d" % s["lever_rank"] if s.get("lever_rank") else ""
            out.append("    %d. [%s · %s] %s%s"
                       % (s["step"], s["layer"], s["pos"], s["means"], marker))
            out.append("       动作：%s" % s["action"])
            out.append("       理由：%s" % s["why"])
            if s.get("substeps"):
                out.append("       锐渡协议 REDU 四步（内联）：")
                for sub in s["substeps"]:
                    out.append("         · %s：%s" % (sub["phase"], sub["detail"]))
            if s["gate"] != "—":
                out.append("       前置：%s" % s["gate"])
    out.append("")
    out.append("  说明：%s" % st_["note"])
    out.append("")

    out.append("两类干预不可互换：调场增能假定递归链还在、只是流通不畅；")
    out.append("主动切断假定递归链本身在维持一个错误的循环。用错类别，两者都会加重病情。")
    out.append("顺序也不可颠倒：先调场（ADJUST_FIELD）、再增能（BOOST_CAPACITY）、最后才用力（APPLY_FORCE）。")
    out.append("")

    # 杠杆点
    out.append(hr())
    out.append("【杠杆点】以最小净熵支撬动最大系统变化")
    out.append(hr())
    if p["levers"]:
        for l in p["levers"]:
            out.append("%d. %s" % (l["rank"], l["point"]))
            out.append("   为什么：%s" % l["why"])
            out.append("   操作：%s（成本：%s）" % (l["op"], l["cost"]))
            if l.get("step_ref"):
                out.append("   对应执行序列：第 %d 步（因果依赖序）" % l["step_ref"])
            out.append("")
    else:
        out.append("未检出显著杠杆点——系统各爻均处于较优状态，维持即可。")
        out.append("")

    # 逐爻建议
    out.append(hr())
    out.append("【逐爻干预建议】")
    out.append(hr())
    for a in p["actions"]:
        out.append("第%d爻 %s · %s ｜ %s ｜ %s ｜ 阻尼%s ｜ 净熵支 %+.2f"
                   % (a["pos"], a["yao"], a["layer"], a["state"], a["form"],
                      a["damp"], a["entropy"]))
        for t_ in a["tips"]:
            out.append("    · %s" % t_)
    out.append("")

    # 时间尺度 + 应期量化
    out.append(hr())
    out.append("【交互时间尺度 · 应期量化】（对应传统「应期」，但不预测吉凶，只标定观测窗口）")
    out.append(hr())
    out.append("系统尺度：%s（%s）" % (p["scale"], p["time_scale"][0]))
    out.append("固有交互时间：%s" % p["time_scale"][1])
    out.append("建议复检：%s" % p["time_scale"][2])
    tm = p["temporal"]
    out.append("")
    out.append("六尺度 base 时间窗 与 旺相因子 W（以系统势能替代旺衰，提案·待标定）：")
    for it in tm["items"]:
        out.append("    %d爻 %s · %s：base=%s  W=×%.1f（%s）%s"
                   % (it["pos"], it["yao"], it["layer"], it["base"], it["W"],
                      it["capacity"], ("  " + it["tag"]) if it["tag"] else ""))
    out.append("  ★ 应期主窗口（动爻 / 最虚弱层）：%s" % tm["yingqi"])
    out.append("    说明：应期 = base(尺度层爻位) × W；势能低则 W 放大（延迟），势能高则如期。")
    out.append("总净熵支：%+.2f　（均值 %+.2f，负值为净摄入负熵）"
               % (p["total_entropy"], p["avg_entropy"]))
    out.append("")

    # 反证
    out.append(hr())
    out.append("【可证伪性声明】如果本诊断是错的，最可能错在哪")
    out.append(hr())
    for i, f in enumerate(p["falsification"], 1):
        out.append("%d. %s" % (i, f))
    out.append("")
    if p["strategy"]["strategy"] in ("序列推进（自上而下解锁）", "系统重构与重启"):
        out.append(hr())
        out.append("【方向对齐提醒】")
        out.append(hr())
        out.append("本盘的策略涉及「切断」，而结构诊断**不回答该不该切**——那是相位判定的职责。")
        out.append("请把本盘的策略名与 phase 输出的协议名一起，运行 align 子命令做一致性校验：")
        out.append("    matrix_pan.py align --strategy \"%s\" --protocol \"<phase 输出的协议名>\""
                   % p["strategy"]["strategy"])
        out.append("")
    out.append(hr(72, "═"))
    out.append("本工具不预测未来、不论吉凶。以上结论须由可观察证据复核。")
    return "\n".join(out)


def fmt_ground(g):
    out = []
    out.append(hr(72, "═"))
    out.append("自指性奠基 · 元基九柱自检（一切实践的前提）")
    out.append(hr(72, "═"))
    out.append("议题：%s    尺度：%s" % (g["question"] or "（未填写）", g["scale"]))
    out.append("")
    out.append(hr())
    out.append("【元基九柱】%d/%d 已作答" % (g["answered"], len(g["items"])))
    out.append(hr())
    for it in g["items"]:
        flag = "✓" if it["done"] else "✗ 未作答"
        out.append("［%s］%s   %s" % (it["pillar"], flag, it["meaning"]))
        out.append("    自检问：%s" % it["probe"])
        if it["done"]:
            out.append("    你的回答：%s" % it["answer"])
        out.append("")
    out.append(hr())
    out.append("结论：%s" % g["verdict"])
    out.append("")
    out.append(hr())
    out.append("【贯穿性提醒】")
    out.append(hr())
    for r in g["reminder"]:
        out.append("  · %s" % r)
    out.append("")
    out.append(hr(72, "═"))
    return "\n".join(out)


def fmt_field(f):
    out = []
    out.append(hr(72, "═"))
    out.append("态势力能场 · 五字诀扫描（MOL 的 5 个 primitives）")
    out.append(hr(72, "═"))
    out.append("议题：%s    尺度：%s" % (f["question"] or "（未填写）", f["scale"]))
    out.append("")
    out.append(hr())
    out.append("【五字诀】%d/%d 已采集" % (f["filled"], len(f["items"])))
    out.append(hr())
    for it in f["items"]:
        flag = "✓" if it["done"] else "✗ 未采集"
        out.append("［%s］%s (%s)   %s" % (it["char"], flag, it["en"], it["meaning"]))
        out.append("    采集问：%s" % it["probe"])
        out.append("    社会尺度对应：%s" % it["social"])
        if it["done"]:
            out.append("    你的回答：%s" % it["answer"])
        out.append("")
    if f["notes"]:
        out.append(hr())
        out.append("【采集质量提醒】")
        out.append(hr())
        for n in f["notes"]:
            out.append("  · %s" % n)
        out.append("")
    out.append(hr())
    out.append("【MOL 调用链】五字诀采集完后的标准流程")
    out.append(hr())
    for s in f["mol_chain"]:
        out.append("  %s" % s)
    out.append("")
    out.append(hr())
    out.append("【INTERVENE 的三种干预类型】顺序不可颠倒")
    out.append(hr())
    for en, cn, desc in f["intervene_types"]:
        out.append("  %-16s %-4s %s" % (en, cn, desc))
    out.append("")
    out.append(hr(72, "═"))
    return "\n".join(out)


# —— 协议层级澄清（元矩阵100.0）——
# 奥迭环（ODDIER）是**循环框架**，稳态期与准哥德尔期都在跑它：观测-诊断-推演-干预-评估-递归。
# 「调场增能」不是与奥迭环并列的另一套协议，而是**准哥德尔期在这个循环内采用的干预手段与战略意图**
#   ——原文：「在准哥德尔极限期内，通过调场增能来引导自指结构蠕变的方向」。
# 真正的分水岭只有一条：**切 / 不切**。
#   不切类三档：日常优化 → 调场增能 → 已入哥德尔极限·无替代条件（被动断裂）。
#     前两档可逆；第三档不可逆——旧结构必死、且没有东西接住位置。
#   锐渡类（切）    ：锐渡协议 / 保护性锐渡，单向不可逆，无第二次机会。
PROTOCOL_FRAME = {
    "奥迭环 ODDIER（日常优化）": (
        "奥迭环 ODDIER", False,
        "稳态期：低风险、可逆、迭代，专注量变积累与系统韧性建设"),
    "调场增能（引导蠕变方向）": (
        "奥迭环 ODDIER", False,
        "准哥德尔极限期：在**同一个循环**内引导蠕变走复杂化而非简单化，为将来可能的断裂积累势能"),
    "已入哥德尔极限 · 无替代条件（被动断裂）": (
        "奥迭环 ODDIER", False,
        "已到哥德尔极限但条件不足：**旧结构非死不可**，且无 I 的可能 ⇒ 结局只能是 **D/C × A/S**（最糟）——**「等条件成熟」是安慰剂**"),
    "锐渡协议 REDU（识别-评估-切断 ／ U 是标的，不是第四步）": (
        "锐渡协议 REDU", True,
        "哥德尔极限：单向不可逆，失败即协议对该系统失效，没有重来的机会"),
    "保护性锐渡（止损优先）": (
        "锐渡协议 REDU", True,
        "递归链断裂风险期：止损优先于求胜，哪怕主动选择元退化"),
}


def _warn_protocol_contract(protocol, detail=""):
    """契约告警：protocol 值未在 PROTOCOL_FRAME 中登记。"""
    import sys as _sys
    _sys.stderr.write(
        "[契约告警] protocol 值未在 PROTOCOL_FRAME 中登记：%s\n"
        "  ⇒ 改 protocol 文案时，必须同步改三处（缺一处即断）：\n"
        "     ① PROTOCOL_FRAME 的 key\n"
        "     ② check_strategy_consistency 里的匹配串\n"
        "     ③ 分支里的 protocol 赋值本身\n" % (detail or repr(protocol),))


def check_protocol_contract():
    """★ 契约自检（幂等 · 只读）：核本文件中所有被赋值的 protocol 串都在 PROTOCOL_FRAME 里。

    实测过的坑：protocol 由「先增能，推迟断裂（不要强行替代）」改成一段长句后，
    enrich_phase 静默取不到值、输出「未登记」——当时靠人眼才发现。
    本函数把这条隐式契约变成可自动执行的自检。
    """
    import re as _re
    import os as _os
    try:
        src = open(_os.path.abspath(__file__), encoding="utf-8").read()
    except Exception:
        return True, []
    found = set(_re.findall(r'"protocol":\s*"([^"]+)"', src))
    missing = sorted(p for p in found if p not in PROTOCOL_FRAME)
    return (not missing), missing


def enrich_phase(r):
    """给 phase 结果补上运行框架与「是否切断」标记。

    ★ 契约守卫：r["protocol"] 必须与 PROTOCOL_FRAME 的某个 key 精确相等。
    改文案而忘改 key 时，不再静默退成「未登记」，而是显式报到 stderr。
    """
    got = PROTOCOL_FRAME.get(r["protocol"])
    if got is None:
        _warn_protocol_contract(r["protocol"])
        frame, cut, note = "未登记", False, ""
    else:
        frame, cut, note = got
    r["frame"] = frame
    r["cut"] = cut
    r["frame_note"] = note
    return r


def check_strategy_contract():
    """★ 契约自检（幂等 · 只读）：核 STRATEGY_CUT 与 STRATEGY_LIBRARY 的键集合一致。

    两表**语义不同**（CUT 判"是否涉及切断"，LIBRARY 存"描述与告诫"），
    但**共用同一套键**（策略名）。改名时只改一侧 ⇒
    `STRATEGY_LIBRARY[key]` 会 KeyError、`STRATEGY_CUT[key]` 会静默走向「未知策略」。
    本函数把这条键一致性变成可自动执行的检查。
    """
    a, b = set(STRATEGY_CUT), set(STRATEGY_LIBRARY)
    only_a, only_b = sorted(a - b), sorted(b - a)
    return (not only_a and not only_b), only_a, only_b


# 导入即自检（只读、幂等）：契约破了就报到 stderr，不抛异常、不阻断运行。
_CONTRACT_OK, _CONTRACT_MISSING = check_protocol_contract()
if not _CONTRACT_OK:
    _warn_protocol_contract(None, detail="；".join(_CONTRACT_MISSING))

_SK_OK, _SK_ONLY_CUT, _SK_ONLY_LIB = check_strategy_contract()
if not _SK_OK:
    import sys as _sys2
    _sys2.stderr.write(
        "[契约告警] STRATEGY_CUT 与 STRATEGY_LIBRARY 的键集合不一致：\n"
        "     仅 CUT 有：%s\n     仅 LIBRARY 有：%s\n"
        "  ⇒ 改名时两侧必须同步（另见 check_strategy_consistency 的硬编码比较串）。\n"
        % (_SK_ONLY_CUT, _SK_ONLY_LIB))


def fmt_phase(r):
    out = []
    out.append(hr(72, "═"))
    out.append("元矩阵替代相位判定 · 方向层")
    out.append(hr(72, "═"))
    out.append("议题：%s" % (r["question"] or "（未填写）"))
    out.append("")

    out.append(hr())
    out.append("【输入】全部为可观察事实，不接受随机生成")
    out.append(hr())
    for k, v in r["inputs"].items():
        out.append("  %-28s %s" % (k, v))
    out.append("  替代就绪度粗评：%.2f（0~1，仅用于分岔判断，非概率预测）" % r["readiness"])
    out.append("")

    out.append(hr())
    out.append("★ 相位：%s" % r["phase"])
    out.append("★ 推荐协议：%s" % r["protocol"])
    if r.get("frame"):
        out.append("  运行框架：%s（%s）" % (r["frame"], "涉及切断 · 不可逆"
                                        if r.get("cut") else "不涉及切断 · 可逆"))
        out.append("  框架释义：%s" % r["frame_note"])
        out.append("")
        out.append("  ⚠ 奥迭环是**循环框架**，稳态期与准哥德尔期都在跑它；")
        out.append("     「调场增能」是该框架在准哥德尔期采用的**干预手段**，不是与它并列的另一套协议。")
        out.append("     真正的分水岭只有一条：切，还是不切。")
    out.append(hr())
    out.append("判定：%s" % r["judge"])
    out.append("")
    out.append("原则：%s" % r["principle"])
    out.append("")

    out.append(hr())
    out.append("【行动步骤】")
    out.append(hr())
    for s in r["steps"]:
        out.append("  %s" % s)
    out.append("")

    if r.get("warning"):
        out.append("⚠ %s" % r["warning"])
        out.append("")
    if r.get("note"):
        out.append("注：%s" % r["note"])
        out.append("")
    if r.get("distance_warn"):
        out.append(hr())
        out.append("【自指距离预警】")
        out.append(hr())
        out.append(r["distance_warn"])
        out.append("")
    if r.get("ethics"):
        out.append(hr())
        out.append("【伦理提醒】")
        out.append(hr())
        out.append(r["ethics"])
        out.append("")
    if r.get("watch"):
        out.append("监测要点：%s" % r["watch"])
        out.append("")

    if r.get("ethics_gate"):
        out.append(hr(72, "═"))
        out.append("⛔ 对外干预伦理闸门 —— 三条判据，全部通过才具备一丝可辩性")
        out.append(hr(72, "═"))
        for e in r["ethics_gate"]:
            out.append("【%s · %s】" % (e["判据"], e["性质"]))
            out.append("  问：%s" % e["必须回答的问题"])
            out.append("  解：%s" % e["说明"])
            out.append("")
        out.append(r["ethics_gate_note"])
        out.append("")

    out.append(hr())
    out.append("★ 三个操作（侵入深度递增，优先级递减）")
    out.append(hr())
    out.append(r["operation_rule"])
    out.append("")
    for o in r["operations"]:
        out.append("  %s —— %s" % (o["操作"], o["说明"]))
    out.append("")
    out.append(r["responsibility"])
    out.append("")

    out.append(hr())
    out.append("【自指性奠基】一切实践的前提")
    out.append(hr())
    for g in r["grounding"]:
        out.append("  · %s" % g)
    out.append("")

    out.append(hr())
    out.append("【可证伪性声明】")
    out.append(hr())
    for i, f in enumerate(r["falsification"], 1):
        out.append("%d. %s" % (i, f))
    out.append("")
    out.append(hr(72, "═"))
    out.append("本工具不预测未来、不论吉凶。方向判断须与实际观察持续对齐。")
    return "\n".join(out)


def _load_guide():
    """事实采集指南 —— ★ 唯一真源 ＝ 同目录 GUIDE.md（2026-10-03 批 13·甲2 自本文件移出）。

    此前该文本以常量形式内嵌于本脚本 ⇒ **运行时需要它，而任何 .md 里都没有**。
    现改为读同目录 GUIDE.md（★ 只取其中 ``` 围栏内的正文 ⇒ CLI 输出不带元信息头）；
    ★ **读不到时显式提示**（不静默给空）。
    """
    import os as _os
    _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "GUIDE.md")
    try:
        with open(_p, encoding="utf-8") as _f:
            _t = _f.read()
        _a = _t.find("```")
        if _a != -1:
            _b = _t.rfind("```")
            if _b > _a:
                return _t[_a + 3:_b].strip("\n")
        return _t
    except Exception as _e:
        return ("（未能读取 scripts/GUIDE.md：%s）\n"
                "★ 事实采集指南的唯一真源 ＝ scripts/GUIDE.md —— 请确认它随包分发。" % _e)





# =====================================================================
# 五、CLI
# =====================================================================

def bagua_naming_block(s_pole, c_pole, yao):
    # 64 重卦命名层：把 (S,C) 输入框架 + 六爻迹 命名成 64 重卦读法。
    # 守 L167：重卦是标签/坐标 + 解释层，不是第 7 个计算尺度。
    try:
        import os, sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import bagua64
    except Exception:
        return ("（64 重卦命名层需要 bagua64.py 与本文件同目录；"
                "或参见 references/system-mechanisms-REFERENCE.md 手动查表）")
    hit = bagua64.lookup_sc(s_pole, c_pole)
    if hit is None:
        return ("（未找到 (主体极 S=%s, 语境极 C=%s) 对应的重卦；"
                "两值须取自八极：乾/兑/离/震/巽/坎/艮/坤）" % (s_pole, c_pole))
    idx, name, s, c, desc = hit
    lines = []
    lines.append("── 64 重卦命名层（标签/坐标，守 L167，非第 7 计算尺度）──")
    lines.append("重卦：%s（#%d）   下(主体极 S)=%s  ·  上(语境极 C)=%s" % (name, idx, s, c))
    lines.append("释义：%s" % desc)
    if yao is not None:
        lines.append("六爻读法（本盘 6 尺度二值迹，第 1 项=初爻）：")
        for i, b in enumerate(yao):
            val = 1 if b in (1, "1", "建", "通") else 0
            lines.append("  %s: %s" % (bagua64.YAO_NAMES[i], "建(通)" if val else "断(塞)"))
    lines.append("（卦名/释义取自 references/system-mechanisms-REFERENCE.md；机械查表 bagua64.py）")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(
        description="元矩阵交互诊断盘（非玄学）—— 结构层 pan + 方向层 phase",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="子命令：guide / pan / phase / demo",
    )
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("guide", help="打印事实采集指南")

    p_g = sub.add_parser("ground", help="自指性奠基：元基九柱自检（一切实践的前提）")
    p_g.add_argument("--set", help='九柱作答，格式 "系统=xxx;信息=xxx;..."（分号分隔，可只填部分）')
    p_g.add_argument("--question", default="")
    p_g.add_argument("--scale", default="组织", choices=list(SCALE_TIME.keys()))
    p_g.add_argument("--json", action="store_true")

    p_f = sub.add_parser("field", help="态势力能场五字诀扫描（MOL primitives 采集）")
    p_f.add_argument("--set", help='五字作答，格式 "态=xxx;势=xxx;力=xxx;能=xxx;场=xxx"')
    p_f.add_argument("--question", default="")
    p_f.add_argument("--scale", default="组织", choices=list(SCALE_TIME.keys()))
    p_f.add_argument("--json", action="store_true")

    p_pan = sub.add_parser("pan", help="交互网络排盘（结构层）；可叠加 --bagua 64 重卦命名层")
    p_pan.add_argument("--yao", required=True, help="6 个 0/1，逗号分隔，第 1 项=初爻（最微观层）")
    p_pan.add_argument("--phase", help="6 个交互群功能：木/火/土/金/水")
    p_pan.add_argument("--form", help="6 个交互形式：共创/对向/简单/消耗（原文即为四种）")
    p_pan.add_argument("--damp", help="6 个阻尼等级：临界/欠/过（响应特性，非力量大小）")
    p_pan.add_argument("--capacity", help="6 个系统势能等级：高/中/低（力量大小，对应六爻旺衰）")
    p_pan.add_argument("--pole", help="6 个今天八卦极点（可选）：乾/震/坤/坎/离/巽/艮/兑；缺省按交互形式推导")
    p_pan.add_argument("--dong", help="动爻位号，如 3,5")
    p_pan.add_argument("--question", default="", help="诊断议题")
    p_pan.add_argument("--scale", default="组织", choices=list(SCALE_TIME.keys()))
    p_pan.add_argument("--subject", default="", help="观测锚点（世）")
    p_pan.add_argument("--target", default="", help="干预靶点（应）")
    p_pan.add_argument("--woshen", type=int, default=None,
                       help="用神（焦点「我」）所在爻位 1-6；六亲关系演算的参照点，默认五爻（网络层君位）")
    p_pan.add_argument("--json", action="store_true")
    p_pan.add_argument("--bagua", action="store_true",
                       help="64 重卦命名层（标签/坐标，守 L167，非第7计算尺度）：把本盘 (S,C) 框架 + 六爻迹 命名成 64 重卦读法，需同时给定 --s-pole 与 --c-pole")
    p_pan.add_argument("--s-pole", default=None, choices=["乾", "兑", "离", "震", "巽", "坎", "艮", "坤"],
                       help="主体极 S（下卦）：命名层输入框架维；八极取值 乾/兑/离/震/巽/坎/艮/坤")
    p_pan.add_argument("--c-pole", default=None, choices=["乾", "兑", "离", "震", "巽", "坎", "艮", "坤"],
                       help="语境极 C（上卦）：命名层输入框架维；八极取值 乾/兑/离/震/巽/坎/艮/坤")

    p_ph = sub.add_parser("phase", help="替代相位判定（方向层）")
    p_ph.add_argument("--paradox", type=int, required=True, choices=[0, 1])
    p_ph.add_argument("--stuck", type=int, default=0)
    p_ph.add_argument("--energy", default="中", choices=["高", "中", "低"])
    p_ph.add_argument("--time", default="中", choices=["高", "中", "低"])
    p_ph.add_argument("--risk", default="中", choices=["高", "中", "低"])
    p_ph.add_argument("--variation", type=int, default=1)
    p_ph.add_argument("--meta", type=int, default=0, choices=[0, 1])
    p_ph.add_argument("--question", default="")
    p_ph.add_argument("--scale", default="组织", choices=list(SCALE_TIME.keys()))
    p_ph.add_argument("--json", action="store_true")

    p_al = sub.add_parser("align", help="策略方向一致性校验：交互三级策略 × 替代相位协议")
    p_al.add_argument("--strategy", required=False,
                      help="pan 输出的策略名，如「齐头并进（多管齐下）」")
    p_al.add_argument("--protocol", required=False,
                      help="phase 输出的协议名，如「锐渡协议 REDU（识别-评估-切断 ／ U 是标的，不是第四步）」")
    p_al.add_argument("--list", action="store_true", help="列出所有合法取值")
    p_al.add_argument("--json", action="store_true", help="JSON 输出")

    sub.add_parser("demo", help="运行内置示例")

    args = ap.parse_args()

    if args.cmd == "guide" or args.cmd is None:
        print(_load_guide())
        if args.cmd is None:
            print("（未指定子命令，已打印采集指南。用 -h 查看全部命令）")
        return 0

    def parse_set(raw):
        d = {}
        if not raw:
            return d
        for seg in raw.replace("；", ";").split(";"):
            seg = seg.strip()
            if not seg:
                continue
            if "=" not in seg:
                raise ValueError('--set 每段必须是 "键=值"，收到：%s' % seg)
            k, v = seg.split("=", 1)
            d[k.strip()] = v.strip()
        # v3.8.0：分隔符错误检测 —— 警告但继续（不阻断）。
        # 背景：分段只认分号（；或 ;）。用句号/逗号时，整串会被当成**一个**值，
        # 其余维度静默丢失，引擎随后只打印流程、不给结论，且原先是**不报任何错**的。
        # 判据不用「缺几项」—— 因为 ground 的九柱、field 的五维**都支持部分作答**（合法）；
        # 真信号是「某个值里还藏着另一个已知键名=」。
        _KNOWN = ("态", "势", "力", "能", "场", "系统", "信息", "交互", "熵",
                  "潜在性", "实现", "递归", "观测", "自指")
        for _k, _v in d.items():
            _buried = [n for n in _KNOWN if n != _k and (n + "=") in _v]
            if _buried:
                print("⚠️ --set 分隔符可能有误：键「%s」的值里出现了「%s=」。"
                      % (_k, _buried[0]), file=sys.stderr)
                print("   分段必须用分号（；或 ;）；用句号／逗号会让其余维度被并进这一个值、静默丢失。",
                      file=sys.stderr)
                print("   仍继续执行 —— 但采集不全时，后续结论不可用。", file=sys.stderr)
                break
        return d

    try:
        if args.cmd == "ground":
            res = build_ground(parse_set(args.set), args.question, args.scale)
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else fmt_ground(res))

        elif args.cmd == "field":
            res = build_field(parse_set(args.set), args.question, args.scale)
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else fmt_field(res))

        elif args.cmd == "pan":
            yao = parse_list(args.yao, 6, lambda x: int(x), "--yao")
            for v in yao:
                if v not in (0, 1):
                    raise ValueError("--yao 每项只能是 0 或 1")
            phases = parse_list(args.phase, 6, str, "--phase") if args.phase else None
            forms = parse_list(args.form, 6, str, "--form") if args.form else None
            damps = parse_list(args.damp, 6, str, "--damp") if args.damp else None
            capacity = parse_list(args.capacity, 6, str, "--capacity") if args.capacity else None
            dong = parse_list(args.dong, len(args.dong.split(",")), int, "--dong") if args.dong else None
            poles = parse_list(args.pole, 6, str, "--pole") if args.pole else None
            res = build_pan(
                yao,
                phases=phases, forms=forms, damps=damps, dong=dong,
                capacity=capacity, question=args.question, scale=args.scale,
                subject=args.subject, target=args.target, poles=poles,
                woshen=args.woshen,
            )
            bagua_txt = None
            if args.bagua and not (args.s_pole and args.c_pole):
                print("输入错误：--bagua 需同时给定 --s-pole（主体极 S）与 --c-pole（语境极 C）", file=sys.stderr)
                return 2
            if args.s_pole and args.c_pole:
                bagua_txt = bagua_naming_block(args.s_pole, args.c_pole, yao)
            if args.json:
                if bagua_txt is not None:
                    res["bagua64_naming"] = bagua_txt
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                out = fmt_pan(res)
                if bagua_txt is not None:
                    out += "\n\n" + bagua_txt
                print(out)

        elif args.cmd == "align":
            if args.list:
                print("合法 --strategy 取值：")
                for k in STRATEGY_CUT:
                    print("  · %s（涉及切断：%s）" % (k, "是" if STRATEGY_CUT[k] else "否"))
                print("\n合法 --protocol 取值：")
                for k, (f, c, _n) in PROTOCOL_FRAME.items():
                    print("  · %s　→ 框架 %s（涉及切断：%s）" % (k, f, "是" if c else "否"))
                return
            if not (args.strategy and args.protocol):
                print("需要 --strategy 与 --protocol（用 --list 查看合法取值）", file=sys.stderr)
                return 2
            res = check_strategy_consistency(args.strategy.strip(), args.protocol.strip())
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else fmt_align(res))
            return

        elif args.cmd == "phase":
            res = enrich_phase(build_phase(args.paradox, args.stuck, args.energy, args.time,
                                           args.risk, args.variation, args.meta,
                                           args.question, args.scale))
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else fmt_phase(res))

        elif args.cmd == "demo":
            print("【示例 1】一家公司：群内协同好，跨群接口断，网络规则在，场域脱节")
            print("议题：公司增速放缓，内部都说是协作问题，但说不清问题在哪\n")
            r1 = build_pan(
                yao=[1, 1, 1, 0, 1, 0],
                phases=["水", "木", "火", "土", "金", "水"],
                forms=["对向", "对向", "共创", "简单", "对向", "简单"],
                damps=["临界", "临界", "过", "过", "临界", "欠"],
                capacity=["中", "高", "低", "中", "中", "低"],
                dong=[4],
                question="公司跨部门协作效率", scale="组织",
                subject="CEO / 决策层", target="跨部门接口（四爻）",
            )
            print(fmt_pan(r1))
            print("\n\n")
            print("【示例 2】同一家公司：现在该不该做组织变革？")
            r2 = build_phase(paradox=1, stuck=3, energy="中", time_pressure="高",
                             risk="中", variation=1, meta=0,
                             question="是否启动组织级变革", scale="组织")
            print(fmt_phase(r2))
    except ValueError as e:
        print("输入错误：%s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
