"""Step C: parse the register hjson (data/rv_timer.hjson) into graph nodes and edges.

Reads one file, makes no AI calls. Every edge it produces has source="parsed".

Nodes (plain dicts, all have: id, type, name, source_file, line):
  feature   - from `features` (kind="feature") and `countermeasures` (kind="countermeasure")
  register  - from `registers` (plus the implicit ALERT_TEST register, see below)
  field     - the bit fields inside each register

Edges (plain dicts: src, dst, type, source):
  has_field   register -> field

Run it:  python -m atlas.ingest.regs_hjson
"""
import json
import re
import sys
from pathlib import Path

import hjson

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_IP_DIR = REPO_ROOT / "opentitan" / "hw" / "ip" / "rv_timer"
DEFAULT_HJSON = DEFAULT_IP_DIR / "data" / "rv_timer.hjson"


def _find_line(lines, name, start=0):
    """1-based line number of the first `name: "<name>"` at or after index `start`.

    The hjson library does not report line numbers, so we search the text.
    Returns None if not found (we never guess).
    """
    pattern = re.compile(r'\bname:\s*"?' + re.escape(name) + r'"?(?=[\s,}]|$)')
    for i in range(start, len(lines)):
        if pattern.search(lines[i]):
            return i + 1
    return None


def _parse_bits(bits):
    """'11:0' -> (11, 0); '0' -> (0, 0)."""
    if ":" in bits:
        msb, lsb = bits.split(":")
        return int(msb), int(lsb)
    return int(bits), int(bits)


def _clean(text):
    """Collapse the multi-line descriptions hjson gives us into one line."""
    return " ".join(str(text).split())


def parse_regs(hjson_path=DEFAULT_HJSON):
    """Return {"nodes": [...], "edges": [...]} for one IP register hjson."""
    hjson_path = Path(hjson_path)
    text = hjson_path.read_text()
    lines = text.splitlines()
    data = hjson.loads(text)

    ip = data["name"]                       # "rv_timer"
    prefix = ip.upper()                     # "RV_TIMER"  (reggen prefixes countermeasure IDs with this)
    src_file = str(hjson_path.relative_to(REPO_ROOT)) if hjson_path.is_relative_to(REPO_ROOT) else str(hjson_path)
    params = {p["name"]: p.get("default") for p in data.get("param_list", [])}
    bytes_per_reg = int(data.get("regwidth", "32")) // 8

    nodes, edges = [], []

    # ---- features and countermeasures --------------------------------------
    for f in data.get("features", []):
        nodes.append({
            "id": f"feature:{f['name']}", "type": "feature", "kind": "feature",
            "name": f["name"], "desc": _clean(f.get("desc", "")),
            "source_file": src_file, "line": _find_line(lines, f["name"]),
        })
    for c in data.get("countermeasures", []):
        full = f"{prefix}.{c['name']}"      # the form used in doc/interfaces.md
        nodes.append({
            "id": f"feature:{full}", "type": "feature", "kind": "countermeasure",
            "name": full, "desc": _clean(c.get("desc", "")),
            "source_file": src_file, "line": _find_line(lines, c["name"]),
        })

    # ---- registers and fields ----------------------------------------------
    offset = 0

    def add_register(name, desc, swaccess, hwaccess, fields, line, extra=None):
        nonlocal offset
        reg_id = f"register:{name}"
        reg = {
            "id": reg_id, "type": "register", "name": name, "desc": _clean(desc),
            "offset": offset, "swaccess": swaccess, "hwaccess": hwaccess,
            "source_file": src_file, "line": line,
        }
        reg.update(extra or {})
        nodes.append(reg)
        search_from = (line - 1) if line else 0
        for fld in fields:
            msb, lsb = _parse_bits(fld["bits"])
            declared = fld.get("resval")
            if declared is not None:
                effective = declared
            elif reg.get("hwext") == "true":
                effective = "x"              # hardware-external register: no stored reset value
            else:
                effective = "0x0"            # reggen default when resval is not given
            fnode = {
                "id": f"field:{name}.{fld['name']}", "type": "field", "name": fld["name"],
                "register": name, "msb": msb, "lsb": lsb,
                "swaccess": fld.get("swaccess", swaccess),
                "resval": declared, "resval_effective": effective,
                "desc": _clean(fld.get("desc", "")),
                "source_file": src_file,
                "line": _find_line(lines, fld["name"], search_from) if "implicit" not in reg else None,
            }
            nodes.append(fnode)
            edges.append({"src": reg_id, "dst": fnode["id"], "type": "has_field", "source": "parsed"})
        offset += bytes_per_reg

    # reggen silently adds ALERT_TEST at offset 0 when the IP declares alerts.
    # It is not written in the hjson, so mark it as implicit and give it only
    # what the hjson tells us: one write-only bit per alert.
    alerts = data.get("alert_list", [])
    if alerts:
        alert_fields = [
            {"bits": str(i), "name": a["name"], "swaccess": "wo",
             "desc": "Write 1 to trigger one alert event of this kind."}
            for i, a in enumerate(alerts)
        ]
        add_register("ALERT_TEST", "Alert Test Register", "wo", "hro", alert_fields,
                     line=None, extra={"implicit": "added by reggen from alert_list"})

    for entry in data.get("registers", []):
        if "skipto" in entry:
            offset = int(entry["skipto"], 0)
            continue
        if "multireg" in entry:
            m = entry["multireg"]
            count = params.get(m["count"], m["count"])
            if int(count) != 1:
                raise NotImplementedError(f"{m['name']}: count {count} > 1 not supported yet")
            add_register(m["name"], m.get("desc", ""), m.get("swaccess"), m.get("hwaccess"),
                         m["fields"], _find_line(lines, m["name"]),
                         extra={"multireg_count": m["count"], "hwext": m.get("hwext"), "hwqe": m.get("hwqe")})
        else:
            add_register(entry["name"], entry.get("desc", ""), entry.get("swaccess"), entry.get("hwaccess"),
                         entry["fields"], _find_line(lines, entry["name"]),
                         extra={"hwext": entry.get("hwext"), "hwqe": entry.get("hwqe")})

    return {"nodes": nodes, "edges": edges}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    path = Path(args[0]) if args else DEFAULT_HJSON
    graph = parse_regs(path)
    nodes, edges = graph["nodes"], graph["edges"]

    print(f"Parsed {path.name}")
    for t in ("feature", "register", "field"):
        print(f"  {t:9s} nodes: {sum(1 for n in nodes if n['type'] == t)}")
    print(f"  has_field edges: {sum(1 for e in edges if e['type'] == 'has_field')}")
    print()
    print("Features:")
    for n in (n for n in nodes if n["type"] == "feature"):
        print(f"  line {n['line']:>3}  {n['kind']:13s} {n['name']}")
    print("Registers:")
    for n in (n for n in nodes if n["type"] == "register"):
        flag = "  (implicit)" if "implicit" in n else ""
        print(f"  {n['offset']:#06x}  {n['name']:18s} sw={n['swaccess']:5s} hw={n['hwaccess']:4s} line={n['line']}{flag}")
        for f in (f for f in nodes if f["type"] == "field" and f["register"] == n["name"]):
            print(f"            [{f['msb']}:{f['lsb']}] {f['name']:12s} {f['swaccess']:5s} reset={f['resval_effective']}")

    if "--json" in argv:
        print(json.dumps(graph, indent=2))


if __name__ == "__main__":
    main(sys.argv)
