"""Step K: the evidence checker. Deterministic, no AI.

The AI linker (step J) says "testpoint T checks rule R". This step asks the code whether that is plausible:
does the test's own code even TOUCH what the rule is about?

For each `checked_by` link:
  1. TERMS. The rule's `realized_by` signals are followed UPSTREAM through the parsed `drives`/`connects`
     edges to the register-interface wires that feed them, and those map (via `maps_to`) to registers and
     fields. Those register names are what the DV code must mention. (The terms come from the parsed graph;
     the AI only chose which signals the rule is about.)
  2. STIMULUS. For each test of the testpoint, follow test -> sequence class -> its parent classes. Search the
     code the test can REACH: the test's own classes, plus helper tasks they call (and sequences they start by
     name). Helper tasks that no reached code calls do not count.
  3. CHECKERS. Search the scoreboard and coverage code (declarations and comments excluded) and the sva/ and
     fpv/ files (only inside real assert/assume/cover statements) for the same terms.

Labels (each with the file and line found):
  evidenced     the test's reachable code names at least one of the rule's registers (touched).
                `strength` says whether a scoreboard/coverage/assertion also observes them:
                touched_and_observed | touched_only.
  unevidenced   the test's code never names any of them: covered on paper, not in code.
  unchecked     the search cannot decide:  no_terms (the rule's signals lead to no register), or
                generic_shared_test (the test only runs the shared library sequence, whose stimulus lives
                outside rv_timer's own files).

"Evidenced" means the code touches the register. It does not prove the test checks the rule's behavior,
and nothing is simulated. Matching is by name, so a register reached only through a variable would be missed.

Run it:  python -m atlas.evidence.checker       (writes results/rv_timer/evidence.json)
"""
import json
import re
import sys
from collections import Counter, defaultdict

import networkx as nx

from atlas.evidence import sv_scan as sv
from atlas.graph.store import build_graph
from atlas.ingest.common import IP_DIR, REPO_ROOT, rel
from atlas.ingest.sim_cfg import _find_class

OUT = REPO_ROOT / "results" / "rv_timer" / "evidence.json"
OBSERVE_FILES = [IP_DIR / "dv" / "env" / "rv_timer_scoreboard.sv", IP_DIR / "dv" / "env" / "rv_timer_env_cov.sv"]
ASSERT_FILES = sorted((IP_DIR / "dv" / "sva").rglob("*.sv")) + sorted((IP_DIR / "fpv").rglob("*.sv"))
GENERIC_CLASS = "rv_timer_common_vseq"
MAX_HITS_SHOWN = 6

_cache = {}


def load(path):
    """(original lines, comment-stripped lines) of a file, cached."""
    path = str(path)
    if path not in _cache:
        text = (REPO_ROOT / path if not path.startswith("/") else __import__("pathlib").Path(path)).read_text()
        _cache[path] = (text.splitlines(), sv.strip_comments(text))
    return _cache[path]


# ---- 1. terms ------------------------------------------------------------------------------------------

def rule_terms(g, flow, rule_node):
    """{register name (lower case): {fields}} for a rule, from the graph. Also returns the signals used."""
    signals = [v for _, v, d in g.out_edges(rule_node, data=True) if d["type"] == "realized_by"]
    cone = set(signals)
    for s in signals:
        if s in flow:
            cone |= nx.ancestors(flow, s)
    regs = defaultdict(set)
    for u, v, d in g.edges(data=True):
        if d["type"] == "maps_to" and v in cone:
            node = g.nodes[u]
            if node["type"] == "field":
                regs[node["register"].lower()].add(node["name"].lower())
            else:
                regs[node["name"].lower()]
    return dict(regs), signals


# ---- 2. stimulus ---------------------------------------------------------------------------------------

def sequence_chain(cls):
    """[{cls, file}] from `cls` up through its parents, as far as they are defined in rv_timer's own dv/."""
    out, seen = [], set()
    while cls and cls not in seen:
        seen.add(cls)
        found = _find_class(cls)
        if not found:
            break
        out.append({"cls": cls, "file": found[0]})
        cls = found[2]
    return out


def stimulus_hits(start_cls, reg_pats, done):
    """Register mentions in code reachable from sequence class `start_cls` (see module docstring)."""
    hits, queue = [], [start_cls]
    while queue:
        cls = queue.pop(0)
        if cls in done:
            continue
        done.add(cls)
        chain = sequence_chain(cls)
        if not chain:
            continue
        own = chain[:-1] if len(chain) > 1 else chain          # the last class is the shared base: library only
        defs, regions = defaultdict(list), {}
        for c in chain:
            clean = load(c["file"])[1]
            regions[c["cls"]] = sv.task_regions(clean)
            for name, a, b in regions[c["cls"]]:
                defs[name].append((c["cls"], a, b))
        reached = {(c["cls"], a, b) for c in own for _, a, b in regions[c["cls"]]}
        todo = list(reached)
        while todo:
            c, a, b = todo.pop()
            file = next(x["file"] for x in chain if x["cls"] == c)
            for name in sv.called_names(load(file)[1], a, b):
                for d in defs.get(name, []):
                    if d not in reached:
                        reached.add(d); todo.append(d)
        scan = defaultdict(set)                                  # class -> line numbers to search
        for c in own:
            in_task = {ln for _, a, b in regions[c["cls"]] for ln in range(a, b + 1)}
            scan[c["cls"]] |= {i + 1 for i in range(len(load(c["file"])[1]))} - in_task
        for c, a, b in reached:
            scan[c] |= set(range(a, b + 1))
        for c in chain:
            orig, clean = load(c["file"])
            for ln in sorted(scan.get(c["cls"], ())):
                text = clean[ln - 1]
                for m in re.findall(r'"(rv_timer_\w+_vseq)"', text):   # sequences started by name
                    queue.append(m)
                for reg, pats in reg_pats.items():
                    if any(p.search(text) for p in pats):
                        hits.append({"file": c["file"], "line": ln, "register": reg, "class": c["cls"],
                                     "snippet": " ".join(orig[ln - 1].split())[:110]})
    return hits


# ---- 3. checkers ---------------------------------------------------------------------------------------

def checker_hits(terms):
    """Register or field mentions in scoreboard/coverage (non-declaration lines) and in sva/fpv assertions."""
    pats = {reg: sv.register_patterns(reg) for reg in terms}
    pats.update({f"{reg}.{fld}": [sv.word_pattern(fld)] for reg, flds in terms.items() for fld in flds if len(fld) >= 4})
    hits = []
    for files, only_assertions in ((OBSERVE_FILES, False), (ASSERT_FILES, True)):
        for path in files:
            orig, clean = load(rel(path))
            ok = sv.assertion_lines(clean) if only_assertions else None
            for i, text in enumerate(clean, 1):
                if (only_assertions and i not in ok) or (not only_assertions and sv.is_declaration(text)):
                    continue
                for term, ps in pats.items():
                    if any(p.search(text) for p in ps):
                        hits.append({"file": rel(path), "line": i, "term": term,
                                     "snippet": " ".join(orig[i - 1].split())[:110],
                                     "kind": "assertion" if only_assertions else "scoreboard_or_coverage"})
    return hits


# ---- putting it together -------------------------------------------------------------------------------

def judge(terms, tests, test_classes, chk):
    """Label one (rule terms, testpoint tests) pair. Returns (fields to store, stimulus hits, generic tests)."""
    if not terms:
        return {"label": "unchecked", "reason": "no_terms"}, [], []
    reg_pats = {reg: sv.register_patterns(reg) for reg in terms}
    stim, generic = [], []
    for test in tests:
        classes = test_classes.get(f"test:{test}", [])
        done = set()
        hits = [dict(h, test=test) for c in classes for h in stimulus_hits(c, reg_pats, done)]
        if not hits and classes and set(classes) <= {GENERIC_CLASS}:
            generic.append(test)
        stim += hits
    if stim:
        verdict = {"label": "evidenced", "strength": "touched_and_observed" if chk else "touched_only"}
    elif generic and len(generic) == len(tests):
        verdict = {"label": "unchecked", "reason": "generic_shared_test"}
    else:
        verdict = {"label": "unevidenced", "reason": "no_stimulus"}
    return verdict, stim, generic


def check_all():
    g = build_graph()
    flow = nx.DiGraph([(u, v) for u, v, d in g.edges(data=True) if d["type"] in ("drives", "connects")])
    test_classes = {}
    for u, v, d in g.edges(data=True):
        if d["type"] == "runs_sequence":
            test_classes.setdefault(u, []).append(v.split(":", 1)[1])

    rule_cache, links = {}, []
    for rule, tp, d in sorted(g.edges(data=True), key=lambda e: (e[0], e[1])):
        if d["type"] != "checked_by":
            continue
        if rule not in rule_cache:
            terms, signals = rule_terms(g, flow, rule)
            rule_cache[rule] = (terms, signals, checker_hits(terms) if terms else [])
        terms, signals, chk = rule_cache[rule]
        entry = {"rule_id": g.nodes[rule]["name"], "testpoint": tp.split(":", 1)[1], "ai_confidence": d["confidence"],
                 "realized_by": [s.split(":", 1)[1] for s in signals], "terms": sorted(terms)}
        tp_node = g.nodes[tp]
        if not terms:
            entry.update(judge(terms, [], test_classes, [])[0], stimulus=[], checkers=[])
            links.append(entry); continue
        verdict, stim, generic = judge(terms, tp_node["tests"], test_classes, chk)
        entry.update(verdict)
        entry["tests"] = tp_node["tests"]
        entry["generic_tests"] = generic
        entry["n_stimulus_hits"] = len(stim)
        entry["n_checker_hits"] = len(chk)
        entry["stimulus"] = _sample(stim, key=lambda h: (h["file"], h["line"]))
        entry["checkers"] = _sample(chk, key=lambda h: (h["file"], h["line"]))
        links.append(entry)

    counts = Counter(l["label"] for l in links)
    doc = {"meta": {"links": len(links), "labels": dict(counts),
                    "unchecked_reasons": dict(Counter(l["reason"] for l in links if l["label"] == "unchecked")),
                    "strength": dict(Counter(l["strength"] for l in links if l["label"] == "evidenced")),
                    "assertion_hits_total": sum(1 for _, (_, _, c) in rule_cache.items() for h in c if h["kind"] == "assertion"),
                    "checker_files": [rel(p) for p in OBSERVE_FILES + ASSERT_FILES],
                    "limits": ["matching is by register name, in reachable code only; nothing is simulated",
                               "terms come from the AI's realized_by choice, followed through parsed wiring",
                               "generic shared-library tests cannot be searched from rv_timer's own files"]},
           "links": links}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def _sample(hits, key):
    """Distinct hits (by file+line+term), sorted; at most MAX_HITS_SHOWN shown, count kept elsewhere."""
    seen, out = set(), []
    for h in sorted(hits, key=key):
        k = (h["file"], h["line"], h.get("register") or h.get("term"))
        if k not in seen:
            seen.add(k); out.append(h)
    return out[:MAX_HITS_SHOWN]


def main(argv):
    doc = check_all()
    m = doc["meta"]
    print(f"{m['links']} checked_by links:  " + ",  ".join(f"{v} {k}" for k, v in sorted(m["labels"].items())))
    print("  evidenced strength:", m["strength"], "| unchecked reasons:", m["unchecked_reasons"])
    print(f"  assertion statements that mention any term, across sva/ and fpv/: {m['assertion_hits_total']}")
    print(f"\nSaved {rel(OUT)}")


if __name__ == "__main__":
    main(sys.argv)
