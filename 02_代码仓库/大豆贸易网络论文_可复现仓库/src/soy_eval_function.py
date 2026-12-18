#!/usr/bin/env python3
"""
中国大豆进口格局评价函数（显式化）
================================================
目的：把"变好还是变差"这个价值判断拆成可审计的显式函数。
原则：
  1) 能算的维度用真实数据算；算不了的标 DATA_GAP，绝不静默填数。
  2) 权重是价值参数，不是数据结论——必须显式列出并做敏感性/翻转分析。
  3) 前提（美国是否恶意操纵方）是价值前提，做反转测试。
  4) 定价权 D 无数据，不进加总，作为硬约束（veto）单列。

输入：results/soy_analysis_results.json（上游 soy_analysis.py 产物）
输出：results/soy_eval_results.json
复现路径
    仓库根 ROOT = 本文件所在 src/ 的上一级目录；在项目根运行
    python3 src/soy_eval_function.py，脚本自定位，可在任意工作目录执行。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "results" / "soy_analysis_results.json"
OUT = ROOT / "results" / "soy_eval_results.json"

# ---- 价值前提 P1：把美国认定为"潜在恶意操纵方" ----
# 若设为 False，M 维度改测"来源分散度"（见 m_score）
PREMISE_US_ADVERSARIAL = True

# ---- 权重方案（价值参数，非数据结论）----
WEIGHT_SETS = {
    "E_equal":        {"P": 1/3, "M": 1/3, "C": 1/3},
    "S_physical":     {"P": 0.6,  "M": 0.2,  "C": 0.2},
    "A_anti_manip":   {"P": 0.2,  "M": 0.6,  "C": 0.2},
    "R_cost_first":   {"P": 0.2,  "M": 0.2,  "C": 0.6},
}


def load():
    return json.loads(SRC.read_text(encoding="utf-8"))["years"]


def extract(years, y):
    yy = years[y]
    ov = yy["overview"]
    imp = {s["id"]: s["share"] for s in ov["top_suppliers_to_CN"]}
    us = imp["842"]
    br = imp["76"]
    mx = max(imp.values())
    cut1 = next(s for s in yy["scenarios"] if "第一大来源" in s["name"])["delta"]
    return {
        "us_share": us,
        "br_share": br,
        "max_share": mx,
        "R_cut_largest": cut1["supply_ratio"],
        "dLanded_pct": cut1["dLanded_pct"],
    }


def dimensions(x, adversarial=True):
    """把原始值转成 0-1 得分，方向统一为'越高越好'。"""
    P = x["R_cut_largest"]                    # 物理韧性：切最大来源后的满足率
    if adversarial:
        M = 1 - x["us_share"]                 # 反操纵：对"潜在操纵方"敞口的反面
    else:
        M = 1 - x["max_share"]                # 善意前提：改测来源分散度
    C = 1 - min(x["dLanded_pct"] / 100, 1)    # 寻源成本韧性（代理成本，非真实价格）
    D = None                                   # 定价权：DATA_GAP
    return {"P": P, "M": M, "C": C, "D": D}


def weighted(d, w):
    return sum(w[k] * d[k] for k in ("P", "M", "C"))


def tipping(d16, d23):
    """解析翻转阈值：ΔV = Σ a_k w_k = 0, 令 wC = 1 - wP - wM。"""
    aP = d23["P"] - d16["P"]
    aM = d23["M"] - d16["M"]
    aC = d23["C"] - d16["C"]
    # ΔV = (aP-aC)wP + (aM-aC)wM + aC = 0
    den = aM - aC
    num0 = -aC
    slope = -(aP - aC) / den if den else None
    # 可行域上界：wM<=1-wP，求最大可翻转 wP
    # wC=0 时 ΔV = aM + (aP-aM)wP = 0
    wP_max_flip = aM / (aM - aP) if (aM - aP) else None
    return {
        "delta_P": aP, "delta_M": aM, "delta_C": aC,
        "wM_threshold_formula": "wM >= (-aC - (aP-aC)*wP) / (aM-aC)",
        "wM_at_wP_0": num0 / den if den else None,
        "wM_at_wP_1_3": (num0 - (aP - aC) * (1/3)) / den if den else None,
        "wM_at_wP_0_2": (num0 - (aP - aC) * 0.2) / den if den else None,
        "max_wP_that_can_flip": wP_max_flip,
        "note": "wP 超过 max_wP_that_can_flip 后，任何可行权重都无法让 2023 得分更高",
    }


def main():
    years = load()
    raw = {y: extract(years, y) for y in ("2016", "2023")}
    d16 = dimensions(raw["2016"], PREMISE_US_ADVERSARIAL)
    d23 = dimensions(raw["2023"], PREMISE_US_ADVERSARIAL)

    schemes = {}
    for name, w in WEIGHT_SETS.items():
        v16, v23 = weighted(d16, w), weighted(d23, w)
        schemes[name] = {
            "weights": w, "V_2016": v16, "V_2023": v23,
            "delta": v23 - v16,
            "verdict": "2023更好" if v23 > v16 else "2016更好",
        }

    tip = tipping(d16, d23)

    # 前提反转：美国善意 → M 改测分散度
    d16_b = dimensions(raw["2016"], False)
    d23_b = dimensions(raw["2023"], False)
    benign = {
        "dim_2016": d16_b, "dim_2023": d23_b,
        "verdict_all_positive_weights": "2016更好" if all(
            d16_b[k] >= d23_b[k] for k in ("P", "M", "C")
        ) else "依权重而定",
        "note": "善意前提下 P/M/C 三维全部指向 2016 更优，故任意非负权重下 2016 都更好",
    }

    result = {
        "meta": {
            "purpose": "显式化'中国大豆进口格局变好/变差'的价值判断",
            "premise_P1": "美国=潜在恶意操纵方" if PREMISE_US_ADVERSARIAL else "美国=善意伙伴",
            "score_direction": "所有维度统一为越高越好",
            "data_gap": ["D 定价权：边表无价格形成机制信息，不进加总，作为硬约束单列"],
            "cost_caveat": "C 用 cost(w)=1+ln(Wmax/w)/ln(Wmax/Wmin) 加权，是寻源集中度代理，非真实到岸价",
        },
        "raw_inputs": raw,
        "dimensions": {
            "2016": d16, "2023": d23,
            "definitions": {
                "P": "切第一大来源后的供给满足率 R（越高越好）",
                "M": "恶意前提：1−美国份额；善意前提：1−最大来源份额（越高越好）",
                "C": "1−切第一大来源后代理成本上升幅度（越高越好）",
                "D": "定价权——DATA_GAP，外部硬约束，不参与加权",
            },
        },
        "weight_schemes": schemes,
        "tipping_analysis": tip,
        "premise_reversal": benign,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 控制台报告 ----
    print("=" * 72)
    print("评价函数显式化  |  前提 P1 =", result["meta"]["premise_P1"])
    print("=" * 72)
    print("维度得分（0-1，越高越好；D=DATA_GAP 不进加总）")
    print(f"  {'维度':<4}{'2016':>10}{'2023':>10}{'Δ(23-16)':>12}  方向")
    for k in ("P", "M", "C"):
        print(f"  {k:<4}{d16[k]:>10.4f}{d23[k]:>10.4f}{d23[k]-d16[k]:>+12.4f}  "
              f"{'改善' if d23[k]>d16[k] else '恶化'}")
    print("  D   " + " " * 10 + "DATA_GAP".rjust(10) + " " * 12 + "  硬约束")
    print()
    print("权重方案敏感性")
    print(f"  {'方案':<16}{'wP':>7}{'wM':>7}{'wC':>7}{'V16':>9}{'V23':>9}{'ΔV':>10}  结论")
    for name, s in schemes.items():
        w = s["weights"]
        print(f"  {name:<16}{w['P']:>7.2f}{w['M']:>7.2f}{w['C']:>7.2f}"
              f"{s['V_2016']:>9.4f}{s['V_2023']:>9.4f}{s['delta']:>+10.4f}  {s['verdict']}")
    print()
    print("翻转阈值（ΔV=0）")
    print(f"  wP=0.00 时需 wM >= {tip['wM_at_wP_0']:.4f}")
    print(f"  wP=0.20 时需 wM >= {tip['wM_at_wP_0_2']:.4f}")
    print(f"  wP=0.333时需 wM >= {tip['wM_at_wP_1_3']:.4f}")
    print(f"  物理韧性权重 wP > {tip['max_wP_that_can_flip']:.4f} 后，任何权重都无法翻转")
    print()
    print("前提反转测试（美国=善意）")
    print(f"  三维方向：{benign['verdict_all_positive_weights']}")
    print(f"  P {d16_b['P']:.4f}->{d23_b['P']:.4f}   "
          f"M {d16_b['M']:.4f}->{d23_b['M']:.4f}   "
          f"C {d16_b['C']:.4f}->{d23_b['C']:.4f}")
    print()
    print(f"结果已写入 {OUT.name}")


if __name__ == "__main__":
    main()
