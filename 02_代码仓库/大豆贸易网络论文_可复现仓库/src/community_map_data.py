#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大豆国际贸易社区分区图 —— 数据准备
口径（锁死，与第四周 W4D3.ipynb 一致）：
  - 边：cleaned_edges_YYYY.csv，reporterCode/partnerCode/primaryValue(美元)
  - 图：无向投影，去自环，同国对双向合并求和
  - 社区：严格沿用 gephi_nodes_YYYY.csv 的 Community 列（不重算）
      · 2016 = notebook 里 Louvain(log1p权重, seed=42) 的结果，100% 可复现
      · 2023 = 同一算法结果经人工语义微调（114/164 节点被挪动），不可算法复现
  - 国名：LABEL_FIX（notebook 字典 + ISO numeric 推断），仅显示用，不参与计算
输出：results/community_map_data.json，供可视化 HTML 内嵌。
复现路径
    仓库根 ROOT = 本文件所在 src/ 的上一级目录；输入 ROOT/data/community/，
    输出 ROOT/results/community_map_data.json；在项目根运行 python3 src/community_map_data.py。
"""
import csv, json, math, os, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "community"
OUT = ROOT / "results" / "community_map_data.json"

# 复用已校验映射表（从同目录 bridge_experiment.py 载入，避免二次维护）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_experiment import LABEL_FIX

# 节点表里 notebook 已具名的，优先用节点表原名（保留"美国(C)"等原义）
NAME_OVERRIDE = {"842": "美国(C)"}


def load(year):
    nodes = list(csv.DictReader(open(f"{DATA_DIR}/gephi_nodes_{year}.csv", encoding="utf-8-sig")))
    edges = list(csv.DictReader(open(f"{DATA_DIR}/cleaned_edges_{year}.csv", encoding="utf-8-sig")))

    ids, comm, label = [], {}, {}
    for r in nodes:
        k = str(r["Id"]).strip()
        ids.append(k)
        comm[k] = str(r["Community"]).strip()
        lab = str(r["Label"]).strip()
        label[k] = NAME_OVERRIDE.get(k) or (LABEL_FIX.get(k) if lab.isdigit() else lab) or lab

    # 无向投影，聚合同国对双向贸易额
    w = defaultdict(float)
    for r in edges:
        a, b = str(r["reporterCode"]).strip(), str(r["partnerCode"]).strip()
        if a == b:
            continue
        w[tuple(sorted((a, b)))] += float(r["primaryValue"])

    el = []
    for (a, b), val in w.items():
        el.append({"s": a, "t": b, "w": round(val, 1)})
    total = sum(w.values())

    # 社区统计
    comm_ids = sorted(set(comm.values()), key=lambda c: -sum(1 for v in comm.values() if v == c))
    members = {c: [n for n in ids if comm[n] == c] for c in comm_ids}
    stats = []
    for c in comm_ids:
        ms = set(members[c])
        inner = sum(v for (a, b), v in w.items() if a in ms and b in ms)
        out = sum(v for (a, b), v in w.items() if (a in ms) ^ (b in ms))
        strength = defaultdict(float)
        for (a, b), v in w.items():
            strength[a] += v
            strength[b] += v
        top = sorted(ms, key=lambda n: -strength[n])[:8]
        stats.append({
            "id": c,
            "size": len(ms),
            "inner_usd": round(inner, 1),
            "inner_share": round(inner / total, 4) if total else 0,
            "out_usd": round(out, 1),
            "top": [{"id": n, "name": label[n], "usd": round(strength[n], 1)} for n in top],
        })

    g = {"year": year, "nodes": [], "edges": el, "communities": stats,
         "total_usd": round(total, 1), "n_nodes": len(ids), "n_edges": len(el)}
    for n in ids:
        deg = sum(1 for (a, b) in w if a == n or b == n)
        st = sum(v for (a, b), v in w.items() if a == n or b == n)
        g["nodes"].append({"id": n, "name": label[n], "c": comm[n], "deg": deg, "strength": round(st, 1),
                           "named": not str(nodes[ids.index(n)]["Label"]).strip().isdigit()})
    return g


def main():
    data = {"years": {}, "meta": {
        "source": "大豆数据/第四周 cleaned_edges_*.csv + gephi_nodes_*.csv",
        "comm_rule": "社区着色严格取自节点表 Community 列，与 W4D3.ipynb / Gephi 图一致",
        "edge_rule": "无向投影、去自环、双向合并；权重=美元贸易额；布局按 log(1+额)",
        "name_rule": "国名为 notebook 字典 + ISO numeric 推断，仅显示用，不参与任何计算",
    }}
    for y in ("2016", "2023"):
        data["years"][y] = load(y)
        g = data["years"][y]
        print(f"[{y}] 节点 {g['n_nodes']} 边 {g['n_edges']} 贸易额 {g['total_usd']/1e9:.1f}B$ "
              f"社区 {[s['size'] for s in g['communities']]}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("导出", OUT, "size", round(os.path.getsize(OUT) / 1024, 1), "KB")


if __name__ == "__main__":
    main()
