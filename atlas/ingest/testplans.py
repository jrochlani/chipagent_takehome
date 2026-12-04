"""Step D: parse the testplans (and everything they import) into graph nodes and edges.

Reads hjson files only, makes no AI calls. Every edge has source="parsed".

Nodes (plain dicts, all have: id, type, name):
  testpoint - one planned verification scenario (name, desc, stage, raw + resolved test names,
              source file and line, scope = "ip" for rv_timer's own files, "shared" for the
              common OpenTitan testplans under hw/dv/tools/dvsim/)
  test      - one simulation test name a testpoint says it is checked by.
              Whether that test really exists is decided in step E, so exists=None here.

Edges (plain dicts: src, dst, type, source):
  planned_by       testpoint -> test
  explicit_link    feature -> testpoint, ONLY if a testpoint carries a `features` list
                   (the shared OpenTitan tool allows one; rv_timer's plans do not use it)

Import rules (checked against how the files are written):
  - `import_testplans` paths such as "hw/dv/tools/dvsim/testplans/csr_testplan.hjson"
    are relative to the OpenTitan repo root.
  - A bare filename such as "rv_timer_sec_cm_testplan.hjson" is relative to the
    importing file's own folder.
  - Imports nest (tl_device_access_types imports tl_device_access_types_wo_intg),
    so they are followed recursively.
  - An import that cannot be found is reported in `unresolved_imports`, never skipped silently.

Test name templates: `{name}` -> the IP name (rv_timer), `{intf}` -> "" (rv_timer has one
bus interface; the shared test lists in hw/dv/tools/dvsim/tests/ use `{name}_...` with no
{intf}, so the two forms name the same test). Any other `{...}` placeholder is left as is
and the test is flagged `unresolved_placeholder`.

Run it:  python -m atlas.ingest.testplans
"""
import re
import sys
from pathlib import Path

import hjson

from atlas.ingest.common import IP_DIR, OPENTITAN, clean, find_line, rel
from atlas.ingest.regs_hjson import parse_regs

DEFAULT_TESTPLAN = IP_DIR / "data" / "rv_timer_testplan.hjson"


def _resolve_import(name, importer):
    """Find an imported file, or return None."""
    for candidate in (OPENTITAN / name, importer.parent / name):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _collect(top_path):
    """Load the top testplan and all imports, depth first.

    Returns (files, unresolved) where files is a list of
    {"path", "data", "text", "imported_by"} (top plan first) and unresolved is a list of
    {"import", "imported_by"}.
    """
    files, unresolved, seen = [], [], set()

    def visit(path, imported_by):
        if path in seen:
            return
        seen.add(path)
        text = path.read_text()
        data = hjson.loads(text)
        files.append({"path": path, "data": data, "text": text, "imported_by": imported_by})
        for name in data.get("import_testplans", []):
            found = _resolve_import(name, path)
            if found is None:
                unresolved.append({"import": name, "imported_by": rel(path)})
            else:
                visit(found, rel(path))

    visit(Path(top_path).resolve(), None)
    return files, unresolved


def _expand(template, ip_name):
    """Fill in {name} and {intf}. Returns (test_name, has_unresolved_placeholder)."""
    out = template.replace("{name}", ip_name).replace("{intf}", "")
    return out, bool(re.search(r"\{\w+\}", out))


def parse_testplans(top_path=DEFAULT_TESTPLAN):
    """Return {"nodes", "edges", "files", "unresolved_imports"} for a top-level testplan."""
    files, unresolved = _collect(top_path)
    ip_name = files[0]["data"]["name"]                      # "rv_timer"
    feature_ids = {n["name"]: n["id"] for n in parse_regs()["nodes"] if n["type"] == "feature"}

    nodes, edges, tests = [], [], {}
    for f in files:
        lines = f["text"].splitlines()
        src = rel(f["path"])
        for tp in f["data"].get("testpoints", []):
            tp_id = f"testpoint:{tp['name']}"
            if any(n["id"] == tp_id for n in nodes):
                raise ValueError(f"duplicate testpoint name {tp['name']!r} in {src}")
            resolved = []
            for template in tp.get("tests", []):
                name, bad = _expand(template, ip_name)
                resolved.append(name)
                if name not in tests:
                    tests[name] = {"id": f"test:{name}", "type": "test", "name": name,
                                   "exists": None, "unresolved_placeholder": bad}
                edges.append({"src": tp_id, "dst": f"test:{name}", "type": "planned_by", "source": "parsed"})
            nodes.append({
                "id": tp_id, "type": "testpoint", "name": tp["name"],
                "desc": clean(tp.get("desc", "")), "stage": tp.get("stage"),
                "tests_raw": list(tp.get("tests", [])), "tests": resolved,
                "scope": "ip" if f["path"].resolve().is_relative_to(IP_DIR.resolve()) else "shared",
                "source_file": src, "line": find_line(lines, tp["name"]),
            })
            for feat in tp.get("features", []):
                if feat in feature_ids:
                    edges.append({"src": feature_ids[feat], "dst": tp_id,
                                  "type": "explicit_link", "source": "parsed"})
                else:
                    edges.append({"src": f"feature:{feat}", "dst": tp_id, "type": "explicit_link",
                                  "source": "parsed", "note": "feature not found in register hjson"})

    nodes.extend(tests.values())
    return {"nodes": nodes, "edges": edges,
            "files": [{"path": rel(f["path"]), "imported_by": f["imported_by"],
                       "testpoints": len(f["data"].get("testpoints", []))} for f in files],
            "unresolved_imports": unresolved}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    graph = parse_testplans(Path(args[0]) if args else DEFAULT_TESTPLAN)
    nodes, edges = graph["nodes"], graph["edges"]
    tps = [n for n in nodes if n["type"] == "testpoint"]
    tests = [n for n in nodes if n["type"] == "test"]

    print("Testplan files read (top plan first):")
    for f in graph["files"]:
        by = f"imported by {f['imported_by']}" if f["imported_by"] else "top-level plan"
        print(f"  {f['testpoints']:>2} testpoints  {f['path']}   ({by})")
    for u in graph["unresolved_imports"]:
        print(f"  UNRESOLVED import {u['import']!r} in {u['imported_by']}")
    print()
    print(f"  testpoint nodes: {len(tps)}   test nodes: {len(tests)}")
    print(f"  planned_by edges: {sum(1 for e in edges if e['type'] == 'planned_by')}")
    print(f"  explicit feature -> testpoint links: {sum(1 for e in edges if e['type'] == 'explicit_link')}")
    print()
    print(f"{'stage':5s} {'scope':7s} {'testpoint':40s} tests")
    for tp in tps:
        print(f"{tp['stage']:5s} {tp['scope']:7s} {tp['name']:40s} {', '.join(tp['tests'])}")
    bad = [t["name"] for t in tests if t["unresolved_placeholder"]]
    if bad:
        print("\nTests with an unresolved {placeholder}:", bad)


if __name__ == "__main__":
    main(sys.argv)
