#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全球大豆贸易网络「拆桥实验」算法实现  |  数据年份 2023
================================================================
输入
    gephi_nodes_ready_2023.csv : Id, Label, Constraint
    gephi_edges_ready_2023.csv : Source, Target, Weight (primaryValue, USD)

口径（与上游 notebook 严格一致，已在 main() 中自检）
    - 有向加权图 G：出口国(reporter) -> 进口国(partner)，Weight = 出口额 USD
    - 无向投影 U：双向权重相加，仅用于连通性 / 聚类 / 路径 / 社区
    - 节点表 Constraint = nx.constraint(G)  【无权】；本模块额外计算加权版
    - 社区划分：基线图上 Louvain(seed=42, weight='w') 一次，之后全程固定

复现路径
    仓库根 ROOT = 本文件所在 src/ 的上一级目录；输入默认 ROOT/data/bridge/，
    可用环境变量 SOY_DATA_DIR 覆盖；输出固定写入 ROOT/results/bridge_results.json。
运行
    python3 src/bridge_experiment.py                 # 打印报告 + 写 results/bridge_results.json
    python3 src/bridge_experiment.py --cuts 76,156  # 自定义拆桥（多组用 ; 分隔）
依赖
    networkx >= 3.0，其余标准库。不需要 pandas / scipy。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import networkx as nx

# --------------------------------------------------------------------------
# 0. 配置（路径自洽：以仓库根为基准，不含任何个人绝对路径）
# --------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = os.environ.get("SOY_DATA_DIR", str(ROOT / "data" / "bridge"))
NODES_CSV = os.path.join(DATA_DIR, "gephi_nodes_ready_2023.csv")
EDGES_CSV = os.path.join(DATA_DIR, "gephi_edges_ready_2023.csv")
OUT_JSON = ROOT / "results" / "bridge_results.json"

TARGET = "156"          # 中国：默认受冲击评估对象
SEED = 42
COST_LOG_BASE = True    # 成本边权用对数规模惩罚，True = 用 log(Wmax/W)

# 上游 notebook 的字典（保留原义），补充 ISO 3166-1 numeric 推断映射。
# 注意：原始 comtrade_2023_raw.csv 的 reporterISO / partnerDesc 全为空，
#      因此下列「推断」项无法从本数据集内部证实，只用于界面显示，不参与计算。
LABEL_FIX = {
    "32": "阿根廷", "76": "巴西", "156": "中国", "842": "美国",
    "528": "荷兰", "600": "巴拉圭", "124": "加拿大", "643": "俄罗斯",
    "484": "墨西哥", "276": "德国", "380": "意大利", "724": "西班牙",
    "356": "印度", "392": "日本", "410": "韩国", "704": "越南",
    "764": "泰国", "360": "印尼", "818": "埃及", "364": "伊朗",
    "180": "刚果（金）", "800": "乌干达", "710": "南非", "40": "奥地利",
    "490": "中国台湾", "251": "法国", "784": "阿联酋", "699": "印度",
    # --- 推断映射（ISO 3166-1 numeric），按贸易额排序的高权重点 ---
    "792": "土耳其", "804": "乌克兰", "50": "孟加拉国", "12": "阿尔及利亚",
    "826": "英国", "858": "乌拉圭", "620": "葡萄牙", "368": "伊拉克",
    "458": "马来西亚", "788": "突尼斯", "682": "沙特阿拉伯", "838": "汤加",
    "566": "尼日利亚", "170": "哥伦比亚", "586": "巴基斯坦", "68": "玻利维亚",
    "56": "比利时", "579": "挪威", "642": "罗马尼亚", "348": "匈牙利",
    "188": "哥斯达黎加", "376": "以色列", "231": "埃塞俄比亚", "616": "波兰",
    "191": "克罗地亚", "604": "秘鲁", "508": "莫桑比克", "834": "坦桑尼亚",
    "204": "贝宁", "300": "希腊", "608": "菲律宾", "703": "斯洛伐克",
    "688": "塞尔维亚", "512": "阿曼", "768": "多哥", "422": "黎巴嫩",
    "862": "委内瑞拉", "152": "智利", "894": "赞比亚", "454": "马拉维",
    "203": "捷克", "498": "摩尔多瓦", "702": "新加坡", "288": "加纳",
    "4": "阿富汗", "398": "哈萨克斯坦", "834": "坦桑尼亚", "838": "汤加",
}
INFERRED = set(LABEL_FIX)  # 界面上统一标注「名称待核」

# 预警阈值（可调，见文档 §6）
TH = {
    "S_low": 0.05, "S_mid": 0.25,          # 冲击当量：5% / 25% 全网贸易额
    "R_low": 0.90, "R_mid": 0.60,          # 供给满足率：90% / 60%
    "dCw_low": 0.05, "dCw_mid": 0.20,      # 加权限制度突变
    "dH_low": 0.05, "dH_mid": 0.20,        # HHI 突变
    "Q_low": 0.02, "Q_mid": 0.05,          # 固定划分模块度突变
}


# --------------------------------------------------------------------------
# 1. 载入与自检
# --------------------------------------------------------------------------
def _read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load():
    nrows, erows = _read(NODES_CSV), _read(EDGES_CSV)
    labels, cons, orig_coded = {}, {}, set()
    for r in nrows:
        k = str(r["Id"]).strip()
        raw = str(r["Label"]).strip()
        if raw.startswith("代码_"):
            orig_coded.add(k)
        labels[k] = LABEL_FIX.get(k, raw)
        cons[k] = float(r["Constraint"])
    edges = [(str(r["Source"]).strip(), str(r["Target"]).strip(),
              float(r["Weight"])) for r in erows]
    audit = {
        "nodes": len(labels),
        "edges": len(edges),
        "unique_pairs": len({(a, b) for a, b, _ in edges}),
        "self_loops": sum(1 for a, b, _ in edges if a == b),
        "orphan_endpoints": sorted({x for a, b, _ in edges for x in (a, b)} - set(labels)),
        "weight_min": min(w for _, _, w in edges),
        "weight_max": max(w for _, _, w in edges),
        "weight_total": sum(w for _, _, w in edges),
        "originally_coded_labels": len(orig_coded),
        "inferred_labels": sum(1 for k in orig_coded if k in LABEL_FIX),
        "still_coded_labels": sum(1 for v in labels.values() if str(v).startswith("代码_")),
    }
    return labels, cons, edges, audit


def label_of(labels, k):
    return labels.get(k, k)


# --------------------------------------------------------------------------
# 2. 图构建
# --------------------------------------------------------------------------
class World:
    """持有基线常量（Wmax / Wmin / 社区划分），保证拆桥前后口径不漂移。"""

    def __init__(self, labels, cons, edges):
        self.labels, self.cons, self.edges = labels, cons, edges
        self.wmax = max(w for _, _, w in edges)
        self.wmin = min(w for _, _, w in edges)
        self.wtotal = sum(w for _, _, w in edges)
        self.G0 = self.build(())
        self.U0 = self.project(self.G0)
        self.comm = nx.community.louvain_communities(self.U0, weight="w", seed=SEED)
        self.cid = {n: i for i, c in enumerate(self.comm) for n in c}
        self.c_top = nx.constraint(self.G0)                      # 拓扑（无权）
        self.c_wgt = nx.constraint(self.G0, weight="weight")    # 量级（加权）
        self.eff = nx.effective_size(self.G0)
        self.ebc = nx.edge_betweenness_centrality(self.U0, weight="cost", normalized=True)
        self.nbc = nx.betweenness_centrality(self.U0, weight="cost", normalized=True)
        self.Q0 = nx.community.modularity(self.U0, self.comm, weight="w")
        self.base = self.metrics(self.G0, ())

    def cost(self, w):
        """每一跳成本 = 1（固定装卸/船期）+ 规模惩罚(0~1)。
        巨量主航线 cost=1，微量边 cost=2。取对数避免 10^4~10^10 跨度压垮尺度。"""
        if not COST_LOG_BASE:
            return 1.0 + math.sqrt(self.wmax / max(w, 1.0)) / 100.0
        return 1.0 + math.log(self.wmax / max(w, 1.0)) / math.log(self.wmax / self.wmin)

    def build(self, cuts=()):
        cut = {frozenset((a, b)) for a, b in cuts}
        G = nx.DiGraph()
        G.add_nodes_from(self.labels)
        for a, b, w in self.edges:
            if frozenset((a, b)) in cut:
                continue
            G.add_edge(a, b, weight=w)
        return G

    def project(self, G):
        U = nx.Graph()
        U.add_nodes_from(G.nodes())
        for a, b, d in G.edges(data=True):
            if U.has_edge(a, b):
                U[a][b]["w"] += d["weight"]
            else:
                U.add_edge(a, b, w=d["weight"])
        for _, _, d in U.edges(data=True):
            d["cost"] = self.cost(d["w"])
        return U

    def eb(self, a, b):
        return self.ebc.get((a, b), self.ebc.get((b, a), 0.0))

    # ----------------------------------------------------------------------
    # 3. 指标（四层）
    # ----------------------------------------------------------------------
    def metrics(self, G, cuts=()):
        U = self.project(G)
        simple = nx.Graph((a, b) for a, b in U.edges())
        comps = sorted((len(c) for c in nx.connected_components(U)), reverse=True)
        lcc = U.subgraph(max(nx.connected_components(U), key=len))
        L = nx.average_shortest_path_length(lcc) if lcc.number_of_nodes() > 1 else 0.0
        Lw = nx.average_shortest_path_length(lcc, weight="cost") if lcc.number_of_nodes() > 1 else 0.0
        Q = nx.community.modularity(U, self.comm, weight="w")  # 固定划分
        cross = sum(1 for a, b in U.edges() if self.cid[a] != self.cid[b])

        # 冲击当量按「基线」边权算（G 里这些边已被删除）。
        # build() 用 frozenset 拆桥，会把两个方向一起删掉，因此这里也要把双向权重都计入。
        cutset = {frozenset((a, b)) for a, b in cuts}
        shock = sum(w for a, b, w in self.edges if frozenset((a, b)) in cutset)
        ct = nx.constraint(G)
        cw = nx.constraint(G, weight="weight")

        def dep(node):
            ins = [d["weight"] for _, _, d in G.in_edges(node, data=True)]
            t = sum(ins)
            H = sum((x / t) ** 2 for x in ins) if t else 0.0
            land = sum((x / t) * self.cost(x) for x in ins) if t else 0.0
            return {
                "import_total": t,
                "hhi": H,
                "n_eff": (1.0 / H) if H else 0.0,
                "n_sources": len(ins),
                "landed_cost": land,
                "c_top": _num(ct.get(node)),
                "c_wgt": _num(cw.get(node)),
            }

        return {
            "shock_usd": shock,
            "S": shock / self.wtotal,
            "components": comps,
            "n_components": len(comps),
            "edges_U": U.number_of_edges(),
            "transitivity": nx.transitivity(simple),
            "C_avg": nx.average_clustering(simple),
            "Q_fixed": Q,
            "Q_delta": Q - self.Q0,
            "cross_edge_share": cross / U.number_of_edges(),
            "L_hops": L,
            "L_cost": Lw,
            "target": dep(TARGET),
            "cons_top": ct,
            "cons_wgt": cw,
        }

    def delta(self, cur):
        b = self.base
        t0, t1 = b["target"], cur["target"]
        return {
            "S": cur["S"],
            "dC_avg": cur["C_avg"] - b["C_avg"],
            "dT": cur["transitivity"] - b["transitivity"],
            "dQ_fixed": cur["Q_delta"],
            "dL_hops_pct": _pct(cur["L_hops"], b["L_hops"]),
            "dL_cost_pct": _pct(cur["L_cost"], b["L_cost"]),
            "dC_top_target": _d(t1["c_top"], t0["c_top"]),
            "dC_wgt_target": _d(t1["c_wgt"], t0["c_wgt"]),
            "dHHI": _d(t1["hhi"], t0["hhi"]),
            "dN_eff": _d(t1["n_eff"], t0["n_eff"]),
            "dLanded_pct": _pct(t1["landed_cost"], t0["landed_cost"]),
            "supply_ratio": (t1["import_total"] / t0["import_total"]) if t0["import_total"] else 0.0,
            "gap_usd": t0["import_total"] - t1["import_total"],
        }

    # ----------------------------------------------------------------------
    # 4. 反噬定位
    # ----------------------------------------------------------------------
    def backlash(self, cur, top=8):
        rows = []
        for n in self.G0.nodes():
            d_top = _d(_num(cur["cons_top"].get(n)), _num(self.c_top.get(n)))
            d_wgt = _d(_num(cur["cons_wgt"].get(n)), _num(self.c_wgt.get(n)))
            if d_top is None or d_wgt is None:
                continue
            rows.append({
                "id": n, "name": label_of(self.labels, n),
                "dC_top": d_top, "dC_wgt": d_wgt,
                "C_wgt_before": _num(self.c_wgt.get(n)),
                "C_wgt_after": _num(cur["cons_wgt"].get(n)),
            })
        up = sorted(rows, key=lambda x: -x["dC_wgt"])[:top]
        down = sorted(rows, key=lambda x: x["dC_wgt"])[:top]
        return {"top_up": up, "top_down": down}

    # ----------------------------------------------------------------------
    # 5. 跨界者（双轴：结构洞分 × 实物供给能力）
    # ----------------------------------------------------------------------
    def brokers(self):
        rows = []
        for n in self.G0.nodes():
            nbrs = list(self.U0.neighbors(n))
            ncomm = len({self.cid[x] for x in nbrs})
            to_t = self.G0.get_edge_data(n, TARGET, {}).get("weight", 0) if self.G0.has_edge(n, TARGET) else 0
            out = sum(d["weight"] for _, _, d in self.G0.out_edges(n, data=True))
            rows.append({
                "id": n, "name": label_of(self.labels, n),
                "C": _num(self.cons.get(n)), "eff": _num(self.eff.get(n)),
                "degree": len(nbrs), "n_comm": ncomm,
                "betweenness": _num(self.nbc.get(n)),
                "export_usd": out, "to_target_usd": to_t,
                "comm": self.cid[n],
            })
        # 百分位排名 -> 结构洞分 SH ∈ [0,1]
        keys = [("eff", .40), ("n_comm", .30), ("betweenness", .10)]
        pct = {}
        for k, _ in keys + [("C", .20)]:
            vals = sorted((r[k] if r[k] is not None else 0) for r in rows)
            lo, hi = vals[0], vals[-1]
            for r in rows:
                v = r[k] if r[k] is not None else 0
                pct.setdefault(k, {})[r["id"]] = (v - lo) / (hi - lo) if hi > lo else .5
        for r in rows:
            r["SH"] = (0.40 * pct["eff"][r["id"]] + 0.30 * pct["n_comm"][r["id"]]
                       + 0.10 * pct["betweenness"][r["id"]]
                       + 0.20 * (1 - pct["C"][r["id"]]))  # C 越低越好
            r["SH"] = round(r["SH"], 4)
        cap = max((r["to_target_usd"] for r in rows), default=1) or 1
        # 在位前两大来源属于「正在被多元化的对象」，不算破局候选
        incumbents = {x["id"] for x in sorted(rows, key=lambda z: -z["to_target_usd"])[:2]}
        for r in rows:
            r["CAP"] = round(r["to_target_usd"] / cap, 4)  # 对华供给能力（相对最大来源）
            r["incumbent"] = r["id"] in incumbents
            hs, hc = r["SH"] >= .35, r["CAP"] >= .10
            r["quadrant"] = ("在位主渠道" if r["incumbent"] else
                             "真替代" if hs and hc else
                             "拓扑跨界者" if hs else
                             "纯量级补充" if hc else "观察名单")
            r["candidate"] = (not r["incumbent"]) and (r["id"] != TARGET) and hs
        return sorted(rows, key=lambda x: -x["SH"])


def _num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _d(a, b):
    return None if a is None or b is None else a - b


def _pct(a, b):
    return 0.0 if not b else (a - b) / b * 100.0


# --------------------------------------------------------------------------
# 6. 预警分级
# --------------------------------------------------------------------------
def grade(d):
    if d["supply_ratio"] < TH["R_mid"] or d["S"] > TH["S_mid"]:
        return "重度撕裂"
    if (d["supply_ratio"] < TH["R_low"] or d["dC_wgt_target"] and d["dC_wgt_target"] > TH["dCw_mid"]
            or d["dQ_fixed"] > TH["Q_mid"]):
        return "隐性成本激增"
    if d["S"] > TH["S_low"] or (d["dC_wgt_target"] and d["dC_wgt_target"] > TH["dCw_low"]):
        return "局部依赖预警"
    return "冗余吸收"


# --------------------------------------------------------------------------
# 7. 主流程
# --------------------------------------------------------------------------
SCENARIOS = [
    ("基线", ()),
    ("切断 巴西→中国", (("76", "156"),)),
    ("切断 美国→中国", (("842", "156"),)),
    ("双断供 BR+US→CN", (("76", "156"), ("842", "156"))),
    ("拆除最高介数桥 德国↔美国", (("276", "842"),)),
    ("拆除中国二线来源 阿根廷→中国", (("32", "156"),)),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuts", default="", help="自定义拆桥，格式 76,156;842,156")
    ap.add_argument("--no-json", action="store_true")
    args = ap.parse_args()

    labels, cons, edges, audit = load()
    W = World(labels, cons, edges)
    print("=" * 78)
    print("数据自检")
    print("=" * 78)
    for k, v in audit.items():
        print(f"  {k:<26} {v}")
    print(f"  {'Louvain 社区数':<26} {len(W.comm)}   Q0={W.Q0:.4f}")
    c_re = nx.constraint(W.G0)
    diffs = [abs(c_re[k] - cons[k]) for k in cons
             if k in c_re and not math.isnan(c_re[k]) and not math.isnan(cons[k])]
    nan_cnt = sum(1 for k in cons if k not in c_re or math.isnan(c_re[k]))
    print(f"  {'基线 Constraint 复算':<26} n={len(diffs)} max|Δ|={max(diffs):.2e}  NaN/度<2节点={nan_cnt}")
    print(f"  {'加权 C(中国)':<26} {W.c_wgt[TARGET]:.4f}   拓扑 C(中国)={cons[TARGET]:.6f}")
    print(f"  {'基线 L / Lw':<26} {W.base['L_hops']:.4f} / {W.base['L_cost']:.4f}")
    print(f"  {'基线 C_avg / T':<26} {W.base['C_avg']:.4f} / {W.base['transitivity']:.4f}")

    scenarios = list(SCENARIOS)
    if args.cuts:
        pairs = tuple(tuple(x.split(",")) for x in args.cuts.split(";") if x.strip())
        scenarios.append(("自定义 " + args.cuts, pairs))

    print()
    print("=" * 78)
    print("拆桥实验：%-16s %7s %6s %8s %8s %8s %9s %9s" %
          ("场景", "S%", "分量", "ΔQ", "ΔCavg", "ΔLw%", "满足率%", "ΔCw(中)"))
    print("=" * 78)
    out = []
    for name, cuts in scenarios:
        G = W.build(cuts)
        cur = W.metrics(G, cuts)
        d = W.delta(cur)
        lvl = grade(d)
        print("%-16s %7.2f %6d %+8.4f %+8.4f %+8.2f %9.2f %+9.4f  %s" % (
            name[:16], 100 * d["S"], cur["n_components"], d["dQ_fixed"], d["dC_avg"],
            d["dL_cost_pct"], 100 * d["supply_ratio"], d["dC_wgt_target"] or 0, lvl))
        out.append({
            "name": name, "cuts": [list(c) for c in cuts], "level": lvl,
            "delta": d,
            "metrics": {k: v for k, v in cur.items() if k not in ("cons_top", "cons_wgt")},
            "backlash": W.backlash(cur),
        })

    print()
    print("=" * 78)
    print("跨界者：结构洞分 SH × 对华供给能力 CAP（真实 2023）")
    print("=" * 78)
    print("%-12s %8s %8s %6s %6s %8s %10s %10s  %s" %
          ("国家/地区", "C", "SH", "eff", "跨圈", "CAP", "出口B$", "对华B$", "象限"))
    brokers = W.brokers()
    for r in brokers[:18]:
        print("%-12s %8.4f %8.4f %6.1f %6d %8.4f %10.3f %10.3f  %s" % (
            r["name"][:11], r["C"] or 0, r["SH"], r["eff"] or 0, r["n_comm"],
            r["CAP"], r["export_usd"] / 1e9, r["to_target_usd"] / 1e9, r["quadrant"]))

    # 关键边
    key_edges = []
    for a, b, nm in [("76", "156", "巴西→中国"), ("842", "156", "美国→中国"),
                     ("32", "156", "阿根廷→中国"), ("124", "156", "加拿大→中国")]:
        w = W.G0.get_edge_data(a, b, {}).get("weight")
        if w:
            key_edges.append({"a": a, "b": b, "name": nm, "usd": w,
                              "share": w / W.wtotal, "betweenness": W.eb(a, b)})
    top_bridge = sorted(
        [{"a": a, "b": b, "usd": d["w"], "betweenness": W.eb(a, b),
          "cross": W.cid[a] != W.cid[b]}
         for a, b, d in W.U0.edges(data=True)],
        key=lambda x: -x["betweenness"])[:20]

    # 供前端沙盘实时重算用的完整图（指标一律在全量边上算，绘制时只取主干）
    graph = {
        "nodes": [{"id": n, "name": label_of(labels, n), "C": W.cons.get(n),
                   "eff": _num(W.eff.get(n)), "deg": W.U0.degree(n),
                   "ncomm": len({W.cid[x] for x in W.U0.neighbors(n)}),
                   "comm": W.cid[n],
                   "out": sum(d["weight"] for _, _, d in W.G0.out_edges(n, data=True)),
                   "toCN": W.G0.get_edge_data(n, TARGET, {}).get("weight", 0)
                   if W.G0.has_edge(n, TARGET) else 0}
                  for n in W.G0.nodes()],
        # wab / wba 保留方向信息：前端算「对华进口额 / HHI / 供给满足率」需要。
        # n_dir = 有向边条数（1 或 2），无权 Burt 的 mutual weight = Σ1 = n_dir。
        "edges": [{"s": a, "b": b, "w": d["w"], "btw": W.eb(a, b),
                   "cross": W.cid[a] != W.cid[b],
                   "wab": W.G0.get_edge_data(a, b, {}).get("weight", 0),
                   "wba": W.G0.get_edge_data(b, a, {}).get("weight", 0),
                   "n_dir": (1 if W.G0.has_edge(a, b) else 0)
                            + (1 if W.G0.has_edge(b, a) else 0)}
                  for a, b, d in W.U0.edges(data=True)],
        "cid": W.cid,
        "broker_index": {r["id"]: {"SH": r["SH"], "CAP": r["CAP"],
                                   "quadrant": r["quadrant"], "candidate": r["candidate"]}
                         for r in brokers},
    }

    payload = {
        "meta": {
            "year": 2023, "source": DATA_DIR, "seed": SEED,
            "weight_unit": "USD (primaryValue, HS1201, 出口口径)",
            "constraint_note": "节点表 Constraint = nx.constraint(DiGraph) 无权；本模块另算加权版",
            "label_note": "原始 ISO/Desc 字段为空；LABEL_FIX 为 notebook 字典 + ISO numeric 推断，仅供显示",
        },
        "audit": audit, "thresholds": TH,
        "baseline": {k: v for k, v in W.base.items() if k not in ("cons_top", "cons_wgt")},
        "Q0": W.Q0, "communities": len(W.comm),
        "wmax": W.wmax, "wmin": W.wmin, "wtotal": W.wtotal,
        "scenarios": out, "brokers": brokers,
        "key_edges": key_edges, "top_bridges": top_bridge,
        "graph": graph,
    }
    if not args.no_json:
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1, default=_jsonable)
        print(f"\n✅ 结果已写出：{OUT_JSON}")
    return payload


def _jsonable(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(str(type(o)))


if __name__ == "__main__":
    main()
