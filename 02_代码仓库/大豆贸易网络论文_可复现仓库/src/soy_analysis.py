#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全球大豆贸易网络 2016 vs 2023 —— 统一口径分析
================================================================
产出学术论文所需的全部可复现数字：
  1. 两期网络特征（规模 / 密度 / 路径 / 聚类 / 模块度 / 中心性 / 结构洞）
  2. 社区分区统计（沿用第四周节点表 Community 列，固定划分）
  3. 拆桥实验（四场景：一线断供 / 二线断供 / 双断供 / 最高介数桥）
  4. 跨界者识别（结构洞分 SH × 对华供给能力 CAP 双轴）

口径（两期完全一致，改口径必留痕）：
  - 边：cleaned_edges_YYYY.csv（有向，reporter→partner，primaryValue=美元）
  - 建图：有向图 G0 保留贸易方向；无向投影 U0 用于全局拓扑指标
  - 社区：gephi_nodes_YYYY.csv 的 Community 列，基线算一次全程固定
  - 边成本：cost(w)=1+ln(Wmax/w)/ln(Wmax/Wmin)，巨量边=1，微量边=2
  - 限制度双轨：拓扑 C_topo（无权）+ 加权 C_wgt（原始美元额）
  - 国名：LABEL_FIX（notebook 字典 + ISO numeric 推断），仅显示不参与计算
输出：results/soy_analysis_results.json
复现路径
    仓库根 ROOT = 本文件所在 src/ 的上一级目录；输入 ROOT/data/community/，
    输出 ROOT/results/soy_analysis_results.json；在项目根运行 python3 src/soy_analysis.py，
    脚本自定位，可在任意工作目录执行。
"""
import csv, json, math, os, sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_experiment import LABEL_FIX

D4 = ROOT / "data" / "community"
OUT = ROOT / "results" / "soy_analysis_results.json"
TARGET = "156"          # 中国
SEED = 42
NAME_OVERRIDE = {"842": "美国(C)"}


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


def grade(s, d):
    if d["supply_ratio"] < 0.60 or d["S"] > 0.25:
        return "重度撕裂"
    if d["supply_ratio"] < 0.90 or (d["dC_wgt"] or 0) > 0.20 or d["dQ"] > 0.05:
        return "隐性成本激增"
    if d["S"] > 0.05 or (d["dC_wgt"] or 0) > 0.05:
        return "局部依赖预警"
    return "冗余吸收"


class Network:
    def __init__(self, year):
        self.year = year
        nrows = list(csv.DictReader(open(f"{D4}/gephi_nodes_{year}.csv", encoding="utf-8-sig")))
        erows = list(csv.DictReader(open(f"{D4}/cleaned_edges_{year}.csv", encoding="utf-8-sig")))

        self.labels, self.comm, self.cons_table = {}, {}, {}
        for r in nrows:
            k = str(r["Id"]).strip()
            raw = str(r["Label"]).strip()
            self.labels[k] = NAME_OVERRIDE.get(k) or (LABEL_FIX.get(k) if raw.isdigit() else raw) or raw
            self.comm[k] = str(r["Community"]).strip()
            self.cons_table[k] = _num(r["Constraint"])

        self.edges = [(str(r["reporterCode"]).strip(), str(r["partnerCode"]).strip(),
                       float(r["primaryValue"])) for r in erows
                      if str(r["reporterCode"]).strip() != str(r["partnerCode"]).strip()]
        self.wmax = max(w for _, _, w in self.edges)
        self.wmin = min(w for _, _, w in self.edges)
        self.wtotal = sum(w for _, _, w in self.edges)

        # 社区编号按规模降序重排，保证"社区_1=最大圈"跨年可比
        sizes = Counter(self.comm.values())
        order = [c for c, _ in sorted(sizes.items(), key=lambda x: -x[1])]
        self.comm_order = order
        self.cid = {c: i for i, c in enumerate(order)}
        self.comm_sets = [{n for n in self.comm if self.comm[n] == c} for c in order]

        self.G0 = self.build(())
        self.U0 = self.project(self.G0)
        self.Q0 = nx.community.modularity(self.U0, self.comm_sets, weight="logw")

        # 双轨限制度（基线）
        self.c_topo0 = nx.constraint(self.G0)
        self.c_wgt0 = nx.constraint(self.G0, weight="weight")
        # 节点表口径复算（无向图 + log1p 权重），用于校验节点表 Constraint
        Ug = nx.Graph()
        for a, b, w in self.edges:
            if Ug.has_edge(a, b):
                Ug[a][b]["v"] += w
            else:
                Ug.add_edge(a, b, v=w)
        for _, _, d in Ug.edges(data=True):
            d["log_w"] = math.log1p(d["v"])
        self.c_log0 = nx.constraint(Ug, weight="log_w")

        self.eff0 = nx.effective_size(self.G0)
        self.ebc = nx.edge_betweenness_centrality(self.U0, weight="cost", normalized=True)
        self.nbc = nx.betweenness_centrality(self.U0, weight="cost", normalized=True)
        self.n_deg = nx.degree_centrality(self.G0)
        self.n_close = nx.closeness_centrality(self.U0, distance="cost")

        self.base = self.metrics(())

    def cost(self, w):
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
            d["logw"] = math.log1p(d["w"])  # 与社区发现同源权重，算 Q 必须用这个
        return U

    def eb(self, a, b):
        return self.ebc.get((a, b), self.ebc.get((b, a), 0.0))

    def metrics(self, cuts=()):
        G = self.build(cuts)
        U = self.project(G)
        simple = nx.Graph((a, b) for a, b in U.edges())
        comps = sorted((len(c) for c in nx.connected_components(U)), reverse=True)
        lcc = U.subgraph(max(nx.connected_components(U), key=len))
        L = nx.average_shortest_path_length(lcc) if lcc.number_of_nodes() > 1 else 0.0
        Lw = nx.average_shortest_path_length(lcc, weight="cost") if lcc.number_of_nodes() > 1 else 0.0
        Q = nx.community.modularity(U, self.comm_sets, weight="logw")
        cross = sum(1 for a, b in U.edges() if self.cid[self.comm[a]] != self.cid[self.comm[b]])

        cutset = {frozenset((a, b)) for a, b in cuts}
        shock = sum(w for a, b, w in self.edges if frozenset((a, b)) in cutset)
        ct = nx.constraint(G)
        cw = nx.constraint(G, weight="weight")

        ins = [d["weight"] for _, _, d in G.in_edges(TARGET, data=True)]
        t = sum(ins)
        H = sum((x / t) ** 2 for x in ins) if t else 0.0
        dep = {
            "import_total": t, "hhi": H, "n_eff": 1.0 / H if H else 0.0,
            "n_sources": len(ins),
            "landed_cost": sum((x / t) * self.cost(x) for x in ins) if t else 0.0,
            "c_topo": _num(ct.get(TARGET)), "c_wgt": _num(cw.get(TARGET)),
        }
        return {
            "shock_usd": shock, "S": shock / self.wtotal,
            "n_components": len(comps), "lcc": comps[0] if comps else 0,
            "edges_U": U.number_of_edges(),
            "transitivity": nx.transitivity(simple),
            "C_avg": nx.average_clustering(simple),
            "Q_fixed": Q, "Q_delta": Q - self.Q0,
            "cross_edge_share": cross / U.number_of_edges() if U.number_of_edges() else 0,
            "L_hops": L, "L_cost": Lw, "target": dep,
            "cons_topo": ct, "cons_wgt": cw,
        }

    def delta(self, cur):
        b, t0, t1 = self.base, self.base["target"], cur["target"]
        return {
            "S": cur["S"],
            "dC_avg": cur["C_avg"] - b["C_avg"],
            "dT": cur["transitivity"] - b["transitivity"],
            "dQ": cur["Q_delta"],
            "dL_hops_pct": _pct(cur["L_hops"], b["L_hops"]),
            "dL_cost_pct": _pct(cur["L_cost"], b["L_cost"]),
            "dC_topo": _d(t1["c_topo"], t0["c_topo"]),
            "dC_wgt": _d(t1["c_wgt"], t0["c_wgt"]),
            "dHHI": _d(t1["hhi"], t0["hhi"]),
            "dN_eff": _d(t1["n_eff"], t0["n_eff"]),
            "dLanded_pct": _pct(t1["landed_cost"], t0["landed_cost"]),
            "supply_ratio": t1["import_total"] / t0["import_total"] if t0["import_total"] else 0.0,
            "gap_usd": t0["import_total"] - t1["import_total"],
        }

    def top_suppliers(self, n=8):
        vals = defaultdict(float)
        for a, b, w in self.edges:
            if b == TARGET:
                vals[a] += w
        t = sum(vals.values())
        return [{"id": k, "name": self.labels[k], "usd": v, "share": v / t}
                for k, v in sorted(vals.items(), key=lambda x: -x[1])[:n]]

    def brokers(self):
        """跨界者双轴：SH(结构洞分) × CAP(对华供给能力)。"""
        rows = []
        for n in self.G0.nodes():
            nbrs = list(self.U0.neighbors(n))
            ncomm = len({self.cid[self.comm[x]] for x in nbrs})
            to_t = self.G0.get_edge_data(n, TARGET, {}).get("weight", 0) if self.G0.has_edge(n, TARGET) else 0
            out = sum(d["weight"] for _, _, d in self.G0.out_edges(n, data=True))
            rows.append({
                "id": n, "name": self.labels[n],
                "C": _num(self.cons_table.get(n)),
                "C_log": _num(self.c_log0.get(n)),
                "eff": _num(self.eff0.get(n)),
                "degree": len(nbrs), "n_comm": ncomm,
                "betweenness": _num(self.nbc.get(n)),
                "export_usd": out, "to_target_usd": to_t,
                "comm": self.cid[self.comm[n]],
            })
        keys = [("eff", .40), ("n_comm", .30), ("betweenness", .10), ("C", .20)]
        pct = {}
        for k, _ in keys:
            vals = sorted((r[k] if r[k] is not None else 0) for r in rows)
            lo, hi = vals[0], vals[-1]
            for r in rows:
                v = r[k] if r[k] is not None else 0
                pct.setdefault(k, {})[r["id"]] = (v - lo) / (hi - lo) if hi > lo else .5
        for r in rows:
            r["SH"] = round(0.40 * pct["eff"][r["id"]] + 0.30 * pct["n_comm"][r["id"]]
                            + 0.10 * pct["betweenness"][r["id"]]
                            + 0.20 * (1 - pct["C"][r["id"]]), 4)
        cap = max((r["to_target_usd"] for r in rows), default=1) or 1
        incumbents = {x["id"] for x in sorted(rows, key=lambda z: -z["to_target_usd"])[:2]}
        for r in rows:
            r["CAP"] = round(r["to_target_usd"] / cap, 4)
            r["incumbent"] = r["id"] in incumbents
            hs, hc = r["SH"] >= .35, r["CAP"] >= .10
            r["quadrant"] = ("在位主渠道" if r["incumbent"] else "真替代" if hs and hc
                             else "拓扑跨界者" if hs else "纯量级补充" if hc else "观察名单")
            r["candidate"] = (not r["incumbent"]) and (r["id"] != TARGET) and hs
        return sorted(rows, key=lambda x: -x["SH"])


def audit(net):
    """数据自检 + 限制度口径复算校验"""
    cons_diffs = [abs(net.c_log0[k] - net.cons_table[k]) for k in net.cons_table
                  if k in net.c_log0 and net.cons_table[k] is not None and net.c_log0[k] is not None]
    return {
        "nodes": len(net.labels), "edges_directed": len(net.edges),
        "edges_undirected": net.U0.number_of_edges(),
        "weight_min": net.wmin, "weight_max": net.wmax, "weight_total": net.wtotal,
        "cons_table_vs_log_recompute_maxdiff": max(cons_diffs) if cons_diffs else None,
        "n_cons_nan": sum(1 for v in net.cons_table.values() if v is None),
    }


def overview(net):
    """网络特征总览"""
    b = net.base
    deg = sorted(((n, net.U0.degree(n)) for n in net.U0), key=lambda x: -x[1])
    btw = sorted(((n, net.nbc[n]) for n in net.nbc), key=lambda x: -x[1])
    cons_sorted = sorted(((n, net.c_topo0[n]) for n in net.c_topo0
                          if net.c_topo0[n] is not None and not math.isnan(net.c_topo0[n])),
                         key=lambda x: x[1])
    return {
        "n_nodes": net.U0.number_of_nodes(),
        "n_edges_directed": len(net.edges),
        "n_edges_undirected": net.U0.number_of_edges(),
        "density": nx.density(net.U0),
        "avg_degree": 2 * net.U0.number_of_edges() / net.U0.number_of_nodes(),
        "total_trade_usd": net.wtotal,
        "C_avg": b["C_avg"], "transitivity": b["transitivity"],
        "L_hops": b["L_hops"], "L_cost": b["L_cost"],
        "Q_fixed": net.Q0, "n_communities": len(net.comm_sets),
        "community_sizes": [len(c) for c in net.comm_sets],
        "cross_edge_share": b["cross_edge_share"],
        "top_degree": [{"name": net.labels[n], "deg": d} for n, d in deg[:8]],
        "top_betweenness": [{"name": net.labels[n], "btw": v} for n, v in btw[:8]],
        "top_structural_holes": [{"name": net.labels[n], "C_topo": v} for n, v in cons_sorted[:8]],
        "top_suppliers_to_CN": net.top_suppliers(8),
    }


def community_stats(net):
    out = []
    for i, c in enumerate(net.comm_sets):
        inner = sum(w for a, b, w in net.edges if a in c and b in c)
        tot = sum(w for a, b, w in net.edges if a in c or b in c)
        named = sorted((net.labels[n] for n in c if not n.isdigit() or n in LABEL_FIX), key=str)
        out.append({
            "cid": i, "size": len(c),
            "inner_trade_usd": inner, "inner_share_of_global": inner / net.wtotal,
            "inner_share_of_community": inner / tot if tot else 0,
            "named_members": named[:12],
        })
    return out


def key_bridges(net, n=10):
    out = []
    for (a, b), v in sorted(net.ebc.items(), key=lambda x: -x[1])[:n]:
        w = net.U0[a][b]["w"]
        out.append({
            "a": net.labels[a], "b": net.labels[b],
            "edge_betweenness": v, "weight_usd": w,
            "weight_share": w / net.wtotal,
            "cross_comm": net.cid[net.comm[a]] != net.cid[net.comm[b]],
        })
    return out


def run_scenarios(net):
    sup = net.top_suppliers(6)
    br, us = sup[0]["id"], next((x["id"] for x in sup if x["id"] == "842"), None)
    arg = next((x["id"] for x in sup if x["id"] == "32"), None)
    top_e = max(net.ebc, key=net.ebc.get)
    scenarios = [("基线", ())]
    if br:
        scenarios.append((f"切断第一大来源→中国（{net.labels[br]}）", ((br, TARGET),)))
    if us and us != br:
        scenarios.append((f"切断美国→中国", ((us, TARGET),)))
    if br and us and us != br:
        scenarios.append((f"双断供（{net.labels[br]}+美国→中国）", ((br, TARGET), (us, TARGET))))
    if arg and arg != br:
        scenarios.append((f"切断二线来源→中国（{net.labels[arg]}）", ((arg, TARGET),)))
    scenarios.append(("拆除最高介数桥", (top_e,)))
    out = []
    for name, cuts in scenarios:
        m = net.metrics(cuts)
        d = net.delta(m)
        d["grade"] = grade(m, d)
        d["cuts"] = [[a, b] for a, b in cuts]
        # 反噬：限制度上升/下降 top（加权）
        rows = []
        for n in net.G0.nodes():
            x = _d(_num(m["cons_wgt"].get(n)), _num(net.c_wgt0.get(n)))
            if x is not None:
                rows.append({"name": net.labels[n], "dC_wgt": x})
        rows.sort(key=lambda x: -x["dC_wgt"])
        out.append({
            "name": name, "delta": d,
            "metrics": {k: m[k] for k in ("n_components", "lcc", "L_hops", "L_cost", "C_avg",
                                          "Q_fixed", "cross_edge_share", "S")},
            "backlash_up": rows[:5], "backlash_down": rows[-5:][::-1],
        })
    return out


def main():
    result = {"meta": {
        "target": TARGET, "seed": SEED,
        "edge_rule": "有向贸易流；无向投影算全局拓扑；双向合并仅用于投影",
        "comm_rule": "第四周 gephi_nodes_*.csv 的 Community 列，基线固定不重算；模块度 Q 用社区发现同源权重 log1p(美元额)",
        "cost_rule": "cost(w)=1+ln(Wmax/w)/ln(Wmax/Wmin)",
        "cons_rule": "双轨：拓扑 C_topo(无权) + 加权 C_wgt(美元额)；另复算 log1p 口径校验节点表",
        "name_rule": "LABEL_FIX 仅显示用，不参与计算",
    }, "years": {}}
    for y in ("2016", "2023"):
        net = Network(y)
        a = audit(net)
        ov = overview(net)
        result["years"][y] = {
            "audit": a, "overview": ov,
            "communities": community_stats(net),
            "key_bridges": key_bridges(net, 10),
            "scenarios": run_scenarios(net),
            "brokers": net.brokers(),
        }
        print(f"\n{'='*70}\n{y}: 节点={a['nodes']} 有向边={a['edges_directed']} 无向边={a['edges_undirected']} "
              f"总额={a['weight_total']/1e9:.1f}B$ 社区={a['n_communities'] if 'n_communities' in a else ov['n_communities']}")
        print(f"  C_avg={ov['C_avg']:.4f} T={ov['transitivity']:.4f} L={ov['L_hops']:.4f} "
              f"Lw={ov['L_cost']:.4f} Q={ov['Q_fixed']:.4f} 密度={ov['density']:.4f}")
        print(f"  节点表Constraint复算最大差={a['cons_table_vs_log_recompute_maxdiff']:.2e} "
              f"(NaN={a['n_cons_nan']})")
        top5 = ", ".join("%s(%.1f%%)" % (x["name"], x["share"]*100) for x in ov["top_suppliers_to_CN"][:5])
        print("  对华Top5: " + top5)
        print("  拆桥场景:")
        for s in result["years"][y]["scenarios"]:
            d = s["delta"]
            print(f"    {s['name']:<32} S={d['S']*100:5.1f}% 满足率={d['supply_ratio']*100:6.1f}% "
                  f"ΔHHI={d['dHHI']:+.4f} ΔCw={d['dC_wgt'] or 0:+.4f} ΔQ={d['dQ']:+.4f} "
                  f"ΔLw={d['dL_cost_pct']:+.2f}% {d['grade']}")
        bc = [b for b in result["years"][y]["brokers"] if b["candidate"]][:6]
        bc_s = ", ".join("%s(SH=%.2f,CAP=%.2f)" % (x["name"], x["SH"], x["CAP"]) for x in bc)
        print("  跨界者候选(SH≥.35且非在位): " + (bc_s or "0个"))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"\n导出 {OUT} ({os.path.getsize(OUT)/1024:.1f} KB)")


if __name__ == "__main__":
    main()
