"""Step E: parse the simulation config (dv/rv_timer_sim_cfg.hjson) and everything it imports.

This answers two questions with no AI:
  1. Which tests really exist (are defined in the sim config or its imports)?
  2. Which UVM sequence class does each test run, and in which file is that class?

Nodes (plain dicts, all have: id, type, name):
  test      - a test defined in a sim config file. exists=True. Same id as the test nodes
              from step D (`test:<name>`), so the two graphs merge in step G.
  sequence  - a UVM sequence class. exists=True if `class <name>` is found under dv/,
              else exists=False (we flag it, never guess a file).

Edges (plain dicts: src, dst, type, source, via):
  runs_sequence   test -> sequence      source="parsed"
                  via = "uvm_test_seq" (the test names it), "run_mode:<mode>" (via an enabled
                  run mode), "default" (the sim cfg's default), or "run_opts:+stress_seq"
                  (a sequence passed on the command line to the test).

Import rules: `import_cfgs` entries use {proj_root} (= opentitan/), {dv_root}
(= {proj_root}/hw/dv, as set in common_sim_cfg.hjson) and {tool} (= the cfg's `tool`).
Imports nest, so they are followed recursively. An import that cannot be resolved is
reported, never skipped silently.

Run it:  python -m atlas.ingest.sim_cfg
"""
import re
import sys
from pathlib import Path

import hjson

from atlas.ingest.common import IP_DIR, OPENTITAN, find_line, rel
from atlas.ingest.testplans import parse_testplans

DEFAULT_SIM_CFG = IP_DIR / "dv" / "rv_timer_sim_cfg.hjson"
DV_DIR = IP_DIR / "dv"


def _subst(text, ctx):
    """Fill in {proj_root} etc. Returns (text, has_unresolved_placeholder)."""
    for key, value in ctx.items():
        text = text.replace("{" + key + "}", str(value))
    return text, bool(re.search(r"\{\w+\}", text))


def _collect(top_path):
    """Load the top sim cfg and all imports, depth first. Returns (files, unresolved)."""
    top_path = Path(top_path).resolve()
    top = hjson.loads(top_path.read_text())
    ctx = {"proj_root": OPENTITAN, "dv_root": OPENTITAN / "hw" / "dv", "tool": top.get("tool", "vcs")}
    files, unresolved, seen = [], [], set()

    def visit(path, imported_by):
        if path in seen:
            return
        seen.add(path)
        text = path.read_text()
        data = hjson.loads(text)
        files.append({"path": path, "data": data, "text": text, "imported_by": imported_by})
        for entry in data.get("import_cfgs", []):
            name, bad = _subst(entry, ctx)
            target = Path(name)
            if bad or not target.is_file():
                unresolved.append({"import": entry, "imported_by": rel(path)})
            else:
                visit(target.resolve(), rel(path))

    visit(top_path, None)
    return files, unresolved


def _find_class(cls):
    """Find `class <cls>` under dv/. Returns (file, line, extends) or None."""
    pattern = re.compile(r"^\s*class\s+" + re.escape(cls) + r"\b(?:\s*#\([^)]*\))?\s*(?:extends\s+(\w+))?")
    for path in sorted(DV_DIR.rglob("*.sv")):
        for i, line in enumerate(path.read_text().splitlines()):
            m = pattern.match(line)
            if m:
                return rel(path), i + 1, m.group(1)
    return None


def parse_sim_cfg(top_path=DEFAULT_SIM_CFG):
    """Return {"nodes", "edges", "files", "unresolved_imports", "missing_referenced_files"}."""
    files, unresolved = _collect(top_path)
    top = files[0]["data"]
    ip_name = top["name"]                                   # "rv_timer"
    default_seq = top.get("uvm_test_seq")                   # "rv_timer_base_vseq"

    run_modes = {}
    for f in files:
        for rm in f["data"].get("run_modes", []):
            run_modes[rm["name"]] = rm

    nodes, edges, seqs = [], [], {}
    seen_tests = {}

    def seq_node(cls):
        if cls not in seqs:
            found = _find_class(cls)
            seqs[cls] = {"id": f"sequence:{cls}", "type": "sequence", "name": cls,
                         "exists": found is not None,
                         "source_file": found[0] if found else None,
                         "line": found[1] if found else None,
                         "extends": found[2] if found else None}
        return seqs[cls]["id"]

    for f in files:
        lines = f["text"].splitlines()
        for t in f["data"].get("tests", []):
            name = t["name"].replace("{name}", ip_name)
            if name in seen_tests:
                raise ValueError(f"test {name!r} defined twice: {seen_tests[name]} and {rel(f['path'])}")
            seen_tests[name] = rel(f["path"])

            # Which sequence class does this test run?
            via, seq = None, None
            if "uvm_test_seq" in t:
                seq, via = t["uvm_test_seq"], "uvm_test_seq"
            else:
                for mode in t.get("en_run_modes", []):
                    if "uvm_test_seq" in run_modes.get(mode, {}):
                        seq, via = run_modes[mode]["uvm_test_seq"], f"run_mode:{mode}"
                        break
                else:
                    seq, via = default_seq, "default"
            seq = seq.replace("{name}", ip_name)

            nodes.append({"id": f"test:{name}", "type": "test", "name": name, "exists": True,
                          "uvm_test_seq": seq, "run_opts": t.get("run_opts", []),
                          "reseed": t.get("reseed"),
                          "source_file": rel(f["path"]), "line": find_line(lines, t["name"])})
            edges.append({"src": f"test:{name}", "dst": seq_node(seq), "type": "runs_sequence",
                          "source": "parsed", "via": via})
            # A sequence can also be handed to the test on the command line.
            for opt in t.get("run_opts", []):
                m = re.match(r"\+stress_seq=(\S+)", opt)
                if m:
                    extra = m.group(1).replace("{name}", ip_name)
                    edges.append({"src": f"test:{name}", "dst": seq_node(extra), "type": "runs_sequence",
                                  "source": "parsed", "via": "run_opts:+stress_seq"})

    # Files the top cfg points at: report any that do not exist.
    ctx = {"proj_root": OPENTITAN, "self_dir": Path(top_path).resolve().parent}
    missing = []
    for key in ("testplan", "vplan", "ral_spec"):
        if key in top:
            path, _ = _subst(top[key], ctx)
            if not Path(path).resolve().is_file():
                missing.append({"key": key, "value": top[key]})

    nodes.extend(seqs.values())
    return {"nodes": nodes, "edges": edges,
            "files": [{"path": rel(f["path"]), "imported_by": f["imported_by"],
                       "tests": len(f["data"].get("tests", []))} for f in files],
            "unresolved_imports": unresolved, "missing_referenced_files": missing,
            "testplan_ref": top.get("testplan")}


def check_against_testplan(testplan_graph, sim_graph):
    """Compare what the testplans promise with the tests that exist.

    Returns {"planned_missing": {testpoint: [tests...]}, "orphan_testpoints": [...],
             "unplanned_tests": [...]}.
    """
    existing = {n["name"] for n in sim_graph["nodes"] if n["type"] == "test"}
    planned = set()
    planned_missing, orphans = {}, []
    for tp in (n for n in testplan_graph["nodes"] if n["type"] == "testpoint"):
        planned.update(tp["tests"])
        missing = [t for t in tp["tests"] if t not in existing]
        if missing:
            planned_missing[tp["name"]] = missing
        if tp["tests"] and len(missing) == len(tp["tests"]):
            orphans.append(tp["name"])
        if not tp["tests"]:
            orphans.append(tp["name"])
    return {"planned_missing": planned_missing, "orphan_testpoints": orphans,
            "unplanned_tests": sorted(existing - planned)}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    graph = parse_sim_cfg(Path(args[0]) if args else DEFAULT_SIM_CFG)
    nodes, edges = graph["nodes"], graph["edges"]
    tests = [n for n in nodes if n["type"] == "test"]
    seqs = [n for n in nodes if n["type"] == "sequence"]

    print("Sim config files read (top first):")
    for f in graph["files"]:
        by = f"imported by {f['imported_by']}" if f["imported_by"] else "top-level cfg"
        print(f"  {f['tests']:>2} tests  {f['path']}   ({by})")
    for u in graph["unresolved_imports"]:
        print(f"  UNRESOLVED import {u['import']!r} in {u['imported_by']}")
    print()
    print(f"  test nodes: {len(tests)}   sequence nodes: {len(seqs)}   runs_sequence edges: {len(edges)}")
    print()
    print(f"{'test':42s} {'sequence class':30s} via")
    for e in edges:
        print(f"{e['src'][5:]:42s} {e['dst'][9:]:30s} {e['via']}")
    print()
    print("Sequence classes -> file:")
    for s in seqs:
        where = f"{s['source_file']}:{s['line']}  extends {s['extends']}" if s["exists"] else "NOT FOUND under dv/"
        print(f"  {s['name']:30s} {where}")

    print()
    print("Files the sim cfg points at that do not exist:")
    for m in graph["missing_referenced_files"] or [None]:
        print(f"  {m['key']}: {m['value']}" if m else "  (none)")

    tp_graph = parse_testplans()
    ref = graph["testplan_ref"]
    if ref and not ref.replace("{proj_root}", str(OPENTITAN)).endswith("rv_timer/data/rv_timer_testplan.hjson"):
        print(f"\nWARNING: sim cfg points at a different testplan: {ref}")
    res = check_against_testplan(tp_graph, graph)
    n_planned = len({t for n in tp_graph["nodes"] if n["type"] == "testpoint" for t in n["tests"]})
    print(f"\nTestplan promises {n_planned} distinct tests; sim cfg defines {len(tests)}.")
    print(f"  Testpoints with a test that does not exist: {len(res['planned_missing'])}")
    for tp, miss in res["planned_missing"].items():
        print(f"    {tp}: {', '.join(miss)}")
    print(f"  Testpoints with no existing test at all: {res['orphan_testpoints'] or 'none'}")
    print(f"  Tests defined but in no testplan: {res['unplanned_tests'] or 'none'}")


if __name__ == "__main__":
    main(sys.argv)
