"""Step H: generate the BLANK hand-label template, eval/labels.csv.

Janvi fills in `is_correct_link` herself, before looking at any AI output. This script uses no AI:
candidates are picked by simple word overlap, so the labels are not biased toward what the AI
would suggest. Nothing here says which candidate is right.

How candidates are chosen (a heuristic for *surfacing look-alikes*, not a judgement of truth):
  - requirement = each `feature` node (name + description).
  - candidate testpoints: the 3 testpoints whose name + description share the most words with it.
  - candidate signals: the 2 signals of timer_core / rv_timer whose names share the most words.
  - candidates with zero shared words are skipped (never padded with arbitrary ones).
  - ties: timer_core signals first, then alphabetical.
  - rows are listed alphabetically by candidate, so the order does not reveal the ranking.

Run it:    python -m eval.make_labels            (refuses to overwrite an existing labels.csv)
Progress:  python -m eval.make_labels --check
"""
import csv
import re
import sys
from collections import Counter

from atlas.graph.store import load_graph
from atlas.ingest.common import REPO_ROOT

OUT = REPO_ROOT / "eval" / "labels.csv"
COLUMNS = ["row_id", "requirement_id", "requirement_text", "requirement_source", "link_type",
           "candidate_id", "candidate_text", "candidate_source", "is_correct_link", "reason"]
N_TESTPOINTS, N_SIGNALS = 3, 2

STOP = set("a an the of to is are with and in for on by it if as be or this that when at from all each "
           "than then its has have can into rv timer timers csr csrs register registers value values "
           "test tests verify check checks program random".split())
EXPAND = {"cfg": "config", "ctrl": "control", "cmp": "compare", "intr": "interrupt",
          "mtimecmp": "compare", "mtime": "counter", "tl": "bus", "intg": "integrity"}


def _tokens(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return {EXPAND.get(w.lower(), w.lower()) for w in re.split(r"[^a-zA-Z]+", text)
            if len(w) >= 3 and w.lower() not in STOP}


def _overlap(a, b):
    """How many words of `a` also appear in `b` (equal, or one is a prefix of the other, 4+ letters)."""
    n = 0
    for x in a:
        if any(x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))) for y in b):
            n += 1
    return n


def _src(node):
    line = node.get("line")
    return f"{node['source_file']}:{line}" if node.get("source_file") and line else (node.get("source_file") or "")


def build_rows(g):
    features = sorted((n, d) for n, d in g.nodes(data=True) if d["type"] == "feature")
    testpoints = [(n, d) for n, d in g.nodes(data=True) if d["type"] == "testpoint"]
    signals = [(n, d) for n, d in g.nodes(data=True)
               if d["type"] == "signal" and d["module"] in ("rv_timer", "timer_core")]

    rows = []
    for fid, f in features:
        short = f["name"].split("RV_TIMER.", 1)[-1].replace(".", " ")
        ftok = _tokens(short + " " + f["desc"])
        req = {"requirement_id": fid, "requirement_text": f"{f['name']}: {f['desc']}",
               "requirement_source": _src(f)}

        scored = sorted(((_overlap(ftok, _tokens(d["name"] + " " + d["desc"])), n) for n, d in testpoints),
                        key=lambda s: (-s[0], s[1]))
        picks = sorted(n for score, n in scored[:N_TESTPOINTS] if score > 0)
        for n in picks:
            d = g.nodes[n]
            rows.append({**req, "link_type": "checked_by", "candidate_id": n,
                         "candidate_text": f"[{d['stage']}] {d['name']}: {d['desc']}",
                         "candidate_source": _src(d)})

        scored = sorted(((_overlap(ftok, _tokens(d["name"])), d["module"] != "timer_core", n)
                         for n, d in signals), key=lambda s: (-s[0], s[1], s[2]))
        picks = sorted(n for score, _, n in scored[:N_SIGNALS] if score > 0)
        for n in picks:
            d = g.nodes[n]
            kind = {"struct_member": "register-interface wire"}.get(d["kind"], d["kind"])
            decl = " ".join(x for x in (d.get("data_type"), d.get("dims")) if x)
            rows.append({**req, "link_type": "realized_by", "candidate_id": n,
                         "candidate_text": f"{d['module']}.{d['name']} ({kind}{', ' + decl if decl else ''})",
                         "candidate_source": _src(d)})

    for i, r in enumerate(rows, 1):
        r["row_id"] = f"L{i:02d}"
        r["is_correct_link"] = ""
        r["reason"] = ""
    return rows


def write_template(rows):
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def check():
    """Report labeling progress and any value that is not yes / no / blank."""
    with open(OUT, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    vals = Counter((r["is_correct_link"] or "").strip().lower() for r in rows)
    bad = [r["row_id"] for r in rows if (r["is_correct_link"] or "").strip().lower() not in ("", "yes", "no")]
    ids = Counter(r["row_id"] for r in rows)
    dups = [k for k, c in ids.items() if c > 1]
    print(f"{len(rows)} rows: {vals.get('yes', 0)} yes, {vals.get('no', 0)} no, {vals.get('', 0)} still blank")
    if bad:
        print("  not yes/no/blank in rows:", ", ".join(bad))
    if dups:
        print("  duplicate row_id:", ", ".join(dups))
    return 1 if (bad or dups) else 0


def main(argv):
    if "--check" in argv:
        return check()
    if OUT.exists() and "--force" not in argv:
        print(f"{OUT.relative_to(REPO_ROOT)} already exists, so I did NOT overwrite it "
              f"(it may hold your labels). Use --force only if you want a fresh blank copy.")
        return 1
    rows = build_rows(load_graph())
    write_template(rows)
    per = Counter((r["requirement_id"].split(":", 1)[1], r["link_type"]) for r in rows)
    print(f"Wrote {OUT.relative_to(REPO_ROOT)}: {len(rows)} blank rows "
          f"({sum(r['link_type'] == 'checked_by' for r in rows)} testpoint, "
          f"{sum(r['link_type'] == 'realized_by' for r in rows)} signal)")
    for req in sorted({k[0] for k in per}):
        print(f"  {req:36s} {per.get((req, 'checked_by'), 0)} testpoint rows, {per.get((req, 'realized_by'), 0)} signal rows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
