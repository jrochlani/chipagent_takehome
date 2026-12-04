"""Step G: combine the parsers from steps C-F into one graph, save it, load it.

The graph is a NetworkX MultiDiGraph (several edges of different types may join the same two
nodes). Every node has a "type", every edge a "type" and a "source". Step G produces only
source="parsed" edges.

Run it:  python -m atlas.graph.store            (builds, validates, saves, prints counts)
"""
import json
import sys
from collections import Counter
from pathlib import Path

import networkx as nx

from atlas.graph.schema import validate
from atlas.ingest.common import REPO_ROOT
from atlas.ingest.regs_hjson import parse_regs
from atlas.ingest.rtl import parse_rtl
from atlas.ingest.sim_cfg import parse_sim_cfg
from atlas.ingest.testplans import parse_testplans

DEFAULT_OUT = REPO_ROOT / "results" / "rv_timer" / "graph.json"
RULES_FILE = REPO_ROOT / "results" / "rv_timer" / "rules.json"
LINKS_FILE = REPO_ROOT / "results" / "rv_timer" / "links.json"
SCHEMA_VERSION = 1


def _merge_tests(plan_nodes, sim_nodes):
    """Step D and step E both describe `test:<name>`. Combine them into one node each.

    D knows the name the plan promises; E knows whether the test is really defined.
      planned  - some testpoint lists this test            (from D)
      exists   - the sim config defines this test          (from E; False if only D knows it)
    """
    plan = {n["id"]: n for n in plan_nodes if n["type"] == "test"}
    sim = {n["id"]: n for n in sim_nodes if n["type"] == "test"}
    merged = []
    for tid in sorted(set(plan) | set(sim)):
        node = {}
        node.update(plan.get(tid, {}))
        node.update(sim.get(tid, {}))                   # facts from the real config win
        node["planned"] = tid in plan
        node["exists"] = tid in sim
        node.setdefault("unresolved_placeholder", False)
        merged.append(node)
    return merged


def collect():
    """Run the four parsers and return (nodes: dict id -> attrs, edges: list of attr dicts)."""
    regs, plans, sim, rtl = parse_regs(), parse_testplans(), parse_sim_cfg(), parse_rtl()

    nodes = {}
    sources = [("regs", regs["nodes"]), ("plans", [n for n in plans["nodes"] if n["type"] != "test"]),
               ("sim", [n for n in sim["nodes"] if n["type"] != "test"]), ("rtl", rtl["nodes"]),
               ("tests", _merge_tests(plans["nodes"], sim["nodes"]))]
    for origin, ns in sources:
        for n in ns:
            if n["id"] in nodes:
                raise ValueError(f"node id {n['id']!r} produced twice (second time by {origin})")
            nodes[n["id"]] = dict(n)

    edges = [dict(e) for g in (regs, plans, sim, rtl) for e in g["edges"]]
    return nodes, edges


def ai_layer():
    """The AI-made part of the graph, from rules.json and links.json: (rule nodes, ai edges).

    Only rules and links that passed their checks are in those files' `rules` / `links` lists, so
    everything returned here has verified evidence. Every edge is labelled source="ai": a suggestion
    with a confidence, never a fact.
    """
    nodes, edges = {}, []
    if not (RULES_FILE.exists() and LINKS_FILE.exists()):
        return nodes, edges
    for r in json.loads(RULES_FILE.read_text())["rules"]:
        nodes[f"rule:{r['id']}"] = {"id": f"rule:{r['id']}", "type": "rule", "name": r["id"], "text": r["text"],
                                    "quote": r["quote"], "source_file": r["source_file"], "line": r["line"],
                                    "kind": r["kind"]}
    for l in json.loads(LINKS_FILE.read_text())["links"]:
        edges.append({"src": f"rule:{l['rule_id']}", "dst": l["target"], "type": l["type"], "source": "ai",
                      "confidence": l["confidence"], "quote": l["quote"], "evidence_file": l["evidence_file"],
                      "evidence_line": l["evidence_line"], "why": l["why"], "verified": True})
    return nodes, edges


def build_graph(include_ai=True):
    """Return the validated NetworkX graph. Raises if anything violates the schema.

    include_ai=False gives the parsed-only graph of step G. By default the verified AI layer
    (rules.json, links.json) is added when those files exist.
    """
    nodes, edges = collect()
    problems = validate(nodes, edges)
    if problems:
        raise ValueError("graph violates the schema:\n  " + "\n  ".join(problems[:20]))
    non_parsed = [e for e in edges if e["source"] != "parsed"]
    if non_parsed:
        raise ValueError(f"the parsed layer must only contain parsed edges, found {len(non_parsed)} others")
    if include_ai:
        ai_nodes, ai_edges = ai_layer()
        nodes.update(ai_nodes)
        edges = edges + ai_edges
        problems = validate(nodes, edges)
        if problems:
            raise ValueError("graph violates the schema:\n  " + "\n  ".join(problems[:20]))

    g = nx.MultiDiGraph()
    for nid, attrs in sorted(nodes.items(), key=lambda kv: (kv[1]["type"], kv[0])):
        g.add_node(nid, **{k: v for k, v in attrs.items() if k != "id"})
    for e in edges:
        g.add_edge(e["src"], e["dst"], **{k: v for k, v in e.items() if k not in ("src", "dst")})
    return g


def save_graph(g, path=DEFAULT_OUT):
    """Write the graph as plain JSON: {"meta", "nodes", "edges"}. Same input gives the same file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "meta": {"schema_version": SCHEMA_VERSION, "ip": "rv_timer",
                 "node_counts": dict(sorted(Counter(d["type"] for _, d in g.nodes(data=True)).items())),
                 "edge_counts": dict(sorted(Counter(d["type"] for *_, d in g.edges(data=True)).items())),
                 "edge_counts_by_source": dict(sorted(Counter(d["source"] for *_, d in g.edges(data=True)).items()))},
        "nodes": [{"id": n, **d} for n, d in g.nodes(data=True)],
        "edges": [{"src": u, "dst": v, **d} for u, v, d in g.edges(data=True)],
    }
    path.write_text(json.dumps(doc, indent=1, sort_keys=False) + "\n")
    return path


def load_graph(path=DEFAULT_OUT):
    """Read a graph.json written by save_graph."""
    doc = json.loads(Path(path).read_text())
    g = nx.MultiDiGraph()
    for n in doc["nodes"]:
        g.add_node(n["id"], **{k: v for k, v in n.items() if k != "id"})
    for e in doc["edges"]:
        g.add_edge(e["src"], e["dst"], **{k: v for k, v in e.items() if k not in ("src", "dst")})
    return g


def summarize(g):
    """Print counts of each node and edge type, then what is and is not connected."""
    print("Nodes by type:")
    nc = Counter(d["type"] for _, d in g.nodes(data=True))
    for t, c in sorted(nc.items()):
        print(f"  {t:10s} {c:>4}")
    print(f"  {'TOTAL':10s} {sum(nc.values()):>4}")
    print("Edges by type:")
    ec = Counter((d["type"], d["source"]) for *_, d in g.edges(data=True))
    for (t, src), c in sorted(ec.items(), key=lambda kv: (kv[0][1] != "parsed", kv[0])):
        print(f"  {t:14s} {src:7s} {c:>4}")
    print(f"  {'TOTAL':14s} {'':7s} {sum(ec.values()):>4}"
          f"   ({sum(c for (_, s), c in ec.items() if s == 'parsed')} parsed, {sum(c for (_, s), c in ec.items() if s == 'ai')} ai)")

    tests = [d for _, d in g.nodes(data=True) if d["type"] == "test"]
    print(f"\nTests: {sum(d['exists'] for d in tests)} exist, {sum(not d['exists'] for d in tests)} do not; "
          f"{sum(d['planned'] for d in tests)} planned, {sum(not d['planned'] for d in tests)} unplanned")

    # What connects to what: the islands show where the AI links (steps I-J) will have to reach.
    comps = list(nx.weakly_connected_components(g))
    print(f"\nWeakly connected pieces: {len(comps)}")
    for comp in sorted(comps, key=len, reverse=True):
        types = Counter(g.nodes[n]["type"] for n in comp)
        if len(comp) > 1:
            print(f"  {len(comp):>3} nodes: " + ", ".join(f"{c} {t}" for t, c in sorted(types.items())))
    singles = Counter(g.nodes[next(iter(c))]["type"] for c in comps if len(c) == 1)
    if singles:
        print("  isolated single nodes: " + ", ".join(f"{c} {t}" for t, c in sorted(singles.items())))


def main(argv):
    out = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT
    g = build_graph()
    path = save_graph(g, out)
    summarize(g)
    print(f"\nSaved {path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path} "
          f"({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv)
