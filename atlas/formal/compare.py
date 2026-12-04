"""Compare two mutation runs (before / after) per bug and per property. Reads results/rv_timer/proofs/mutation_*.json.

Run it:  python -m atlas.formal.compare      (writes results/rv_timer/mutation_compare.md)
"""
import json

from atlas.ingest.common import REPO_ROOT

P = REPO_ROOT / "results" / "rv_timer" / "proofs"
OUT = REPO_ROOT / "results" / "rv_timer" / "mutation_compare.md"


def load(name):
    d = json.loads((P / name).read_text())
    return d, {(r["mutant"], r["gap_id"]): r for r in d["results"]}


def main():
    (bd, b), (ad, a) = load("mutation_before.json"), load("mutation.json")
    bugs = {m["name"]: m["bug"] for m in ad["mutants"]}
    props = sorted({k[1] for k in a})
    out = ["# Mutation check: before and after", "",
           "Each bug was put into a copy of the RTL. A property CATCHES a bug when its proof fails on it (a counterexample from reset).", "",
           "## Per bug: which properties catch it", "", "| Bug | Before | After |", "|---|---|---|"]
    for m in bugs:
        cb = sorted(g for (mm, g), r in b.items() if mm == m and r["killed"])
        ca = sorted(g for (mm, g), r in a.items() if mm == m and r["killed"])
        flag = "" if cb else " **(was missed)**"
        out.append(f"| `{m}`: {bugs[m]} | {', '.join(cb) or 'none'}{flag} | {', '.join(ca) or '**none**'} |")
    out += ["", f"Bugs caught by at least one property: before {sum(any(r['killed'] for (mm, _), r in b.items() if mm == m) for m in bugs if any(k[0] == m for k in b))}"
            f" of {len(bugs)}, after {sum(any(r['killed'] for (mm, _), r in a.items() if mm == m) for m in bugs)} of {len(bugs)}.",
            f"Property/bug runs that failed (caught): before {sum(r['killed'] for r in b.values())} of {len(b)}, after {sum(r['killed'] for r in a.values())} of {len(a)}.", "",
            "## Every property/bug pair that changed", "", "| Bug | Property | Before | After |", "|---|---|---|---|"]
    def st(r): return "no run" if r is None else ("caught" if r["killed"] else "survived")
    changed = 0
    for key in sorted(set(a) | set(b)):
        if st(b.get(key)) != st(a.get(key)):
            out.append(f"| `{key[0]}` | {key[1]} | {st(b.get(key))} | {st(a.get(key))} |"); changed += 1
    out += ["", f"{changed} pairs changed; every other pair has the same result as before.", "",
            "## Pairs still surviving", "",
            "A property is only meant to catch bugs it is about, so most survivors are unrelated pairs. For each, the cover result on the mutant shows",
            "whether the property's own situation (its guard) can still happen there.", "",
            "| Bug | Property | Cover on the bug |", "|---|---|---|"]
    for key in sorted(a):
        r = a[key]
        if not r["killed"]:
            out.append(f"| `{key[0]}` | {key[1]} | {'guard still reachable' if r['cover'] == 'reached' else 'guard unreachable (the bug removes the situation)'} |")
    OUT.write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
