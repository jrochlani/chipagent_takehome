"""Step F: parse the RTL with pyslang into modules, ports, signals and instances.

Reads rtl/rv_timer.sv and rtl/timer_core.sv (full detail), and the generated
rtl/rv_timer_reg_top.sv and rtl/rv_timer_reg_pkg.sv (only to map register fields to RTL
signals). No AI; every edge is source="parsed".

We read the *syntax tree* (what the code says), not a full elaboration. rv_timer pulls in
dozens of OpenTitan library modules (prim_*, tlul_*) that we do not need, and the syntax
tree needs none of them. Macros and `include are expanded; the library folder is added as an
include path.

Nodes (plain dicts, all have: id, type, name):
  module   - a module in the rv_timer RTL, or a library module it instantiates
             (external=True, we do not parse inside those)
  signal   - a port (kind="input"/"output"), an internal signal (kind="internal"), or a
             register-interface leaf such as reg2hw.cfg0.step.q (kind="struct_member")
             Widths are kept as the source text ("[11:0]"), never evaluated.

Edges (plain dicts: src, dst, type, source, plus evidence file/line):
  has_signal    module -> signal
  instantiates  module -> module   (instance name, generate scope, port connections)
  connects      signal -> signal   across an instance port (direction follows the port)
  drives        signal -> signal   from a continuous `assign` statement (RHS -> LHS), in rv_timer.sv
                and timer_core.sv
  maps_to       register field (from step C) <-> RTL struct leaf; read from the generated
                reg_top.sv, where each register cell is wired to reg2hw/hw2reg

Not covered (deliberately): data flow through always_ff/always_comb blocks, and anything
inside library modules. `drives` therefore only covers `assign` statements.

Run it:  python -m atlas.ingest.rtl
"""
import re
import sys
from pathlib import Path

import pyslang
from pyslang.syntax import SyntaxTree

from atlas.ingest.common import IP_DIR, OPENTITAN, rel
from atlas.ingest.regs_hjson import parse_regs

RTL_DIR = IP_DIR / "rtl"
PRIM_RTL = OPENTITAN / "hw" / "ip" / "prim" / "rtl"
DETAIL_FILES = ["rv_timer.sv", "timer_core.sv"]          # modules parsed in full
REG_TOP = "rv_timer_reg_top.sv"
REG_PKG = "rv_timer_reg_pkg.sv"


def _kind(node):
    return type(node).__name__


_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def _text(node):
    """Source text of a syntax node, with comments removed."""
    return _COMMENT.sub("", str(node)).strip() if node is not None else ""


def _squash(text):
    return " ".join(text.split())


def _items(seq):
    """Items of a comma-separated syntax list, without the comma tokens."""
    return [x for x in seq if _kind(x) != "Token"]


class _Source:
    """One parsed file: syntax tree plus line-number lookup."""

    def __init__(self, path):
        self.path = Path(path)
        self.sm = pyslang.SourceManager()
        self.sm.addUserDirectories(str(PRIM_RTL))
        self.tree = SyntaxTree.fromFile(str(self.path), self.sm)
        self.rel = rel(self.path)

    def line(self, node):
        return self.sm.getLineNumber(node.sourceRange.start)

    @property
    def modules(self):
        return [m for m in self.tree.root.members if _kind(m) == "ModuleDeclarationSyntax"]


def _walk_members(members, scope=""):
    """Yield (scope, member) for module members, descending into generate blocks."""
    for m in members:
        k = _kind(m)
        if k == "LoopGenerateSyntax":
            blk = m.block
            label = blk.beginName.name.valueText if getattr(blk, "beginName", None) else ""
            yield from _walk_members(blk.members if k and _kind(blk) == "GenerateBlockSyntax" else [blk], label)
        elif k == "GenerateBlockSyntax":
            yield from _walk_members(m.members, scope)
        elif k == "IfGenerateSyntax":
            for blk in (m.block, getattr(m, "elseClause", None) and m.elseClause.clause):
                if blk is not None and _kind(blk) == "GenerateBlockSyntax":
                    yield from _walk_members(blk.members, scope)
        else:
            yield scope, m


def _ports(mod):
    """[(name, direction, type_text, dims_text, node)] for an ANSI port list."""
    out, direction = [], None
    for p in _items(mod.header.ports.ports) if mod.header.ports is not None else []:
        if _kind(p) not in ("ImplicitAnsiPortSyntax", "ExplicitAnsiPortSyntax"):
            continue                                        # commas
        if _kind(p) == "ImplicitAnsiPortSyntax":
            hdr = p.header
            if hdr is not None and _kind(hdr) == "VariablePortHeaderSyntax":
                if hdr.direction is not None and hdr.direction.valueText:
                    direction = hdr.direction.valueText
                dtype = _squash(_text(hdr.dataType))
            else:
                dtype = ""
            decl = p.declarator
            out.append((decl.name.valueText, direction, dtype,
                        _squash("".join(_text(d) for d in decl.dimensions)), p))
    return out


def _declared(m):
    """[(name, type_text, dims_text, node)] for a data/net declaration member."""
    out = []
    for d in _items(m.declarators):
        out.append((d.name.valueText, _squash(_text(m.type)),
                    _squash("".join(_text(x) for x in d.dimensions)), d))
    return out


def _connections(inst, src):
    """[(port, expr_text, line)] for one instance. expr_text '' means left unconnected."""
    out = []
    for c in _items(inst.connections):
        k = _kind(c)
        if k == "NamedPortConnectionSyntax":
            if c.openParen is None or not c.openParen.valueText:      # `.clk_i` shorthand
                out.append((c.name.valueText, c.name.valueText, src.line(c)))
            else:
                out.append((c.name.valueText, _squash(_text(c.expr)), src.line(c)))
        elif k == "OrderedPortConnectionSyntax":
            out.append((None, _squash(_text(c.expr)), src.line(c)))
        elif k == "WildcardPortConnectionSyntax":
            out.append((".*", ".*", src.line(c)))
    return out


def _parse_module(src, mod, full):
    """Return a dict describing one module (see parse_rtl)."""
    name = mod.header.name.valueText
    info = {"name": name, "file": src.rel, "line": src.line(mod), "params": [], "ports": [],
            "signals": [], "instances": [], "assigns": []}
    if mod.header.parameters is not None:
        for p in _items(mod.header.parameters.declarations):
            if _kind(p) == "ParameterDeclarationSyntax":
                for d in _items(p.declarators):
                    info["params"].append({"name": d.name.valueText, "line": src.line(d)})
    for pname, direction, dtype, dims, node in _ports(mod):
        info["ports"].append({"name": pname, "direction": direction, "type": dtype,
                              "dims": dims, "line": src.line(node)})
    info["wiring_only"] = not full
    for scope, m in _walk_members(mod.members):
        k = _kind(m)
        if k in ("DataDeclarationSyntax", "NetDeclarationSyntax") and full:
            for sname, stype, dims, node in _declared(m):
                info["signals"].append({"name": sname, "type": stype, "dims": dims,
                                        "line": src.line(node), "scope": scope})
        elif k == "HierarchyInstantiationSyntax":
            for inst in _items(m.instances):
                info["instances"].append({"name": inst.decl.name.valueText, "module": m.type.valueText,
                                          "scope": scope, "line": src.line(inst),
                                          "connections": _connections(inst, src)})
        elif k == "ContinuousAssignSyntax":
            for a in _items(m.assignments):
                info["assigns"].append({"lhs": _squash(_text(a.left)), "rhs": _squash(_text(a.right)),
                                        "line": src.line(a)})
    return info


# ---- the generated register package: which reg2hw/hw2reg paths exist ---------------------

def _struct_tables(pkg_src):
    """{typedef name: {member: type name or nested struct table}} from the register package."""
    typedefs = {}
    for m in pkg_src.tree.root.members[0].members:
        if _kind(m) == "TypedefDeclarationSyntax" and _kind(m.type) == "StructUnionTypeSyntax":
            typedefs[m.name.valueText] = m.type

    def members(st):
        table = {}
        for mem in _items(st.members):
            t = mem.type
            sub = members(t) if _kind(t) == "StructUnionTypeSyntax" else t.getFirstToken().valueText
            for d in _items(mem.declarators):
                table[d.name.valueText] = sub
        return table

    return {name: members(st) for name, st in typedefs.items()}


def _path_exists(tables, root_type, path):
    """True if reg2hw-style member path (e.g. ['cfg0', 'step', 'q']) exists in the struct."""
    table = tables.get(root_type)
    for seg in path:
        if not isinstance(table, dict) or seg not in table:
            return False
        nxt = table[seg]
        table = tables.get(nxt, nxt) if isinstance(nxt, str) else nxt
    return True


_STRUCT_REF = re.compile(r"\b(reg2hw|hw2reg)((?:\s*\[[^\]]*\]|\s*\.\s*\w+)+)")


def _struct_refs(text):
    """Find reg2hw/hw2reg member paths in an expression: [(root, [segments])]."""
    refs = []
    for m in _STRUCT_REF.finditer(text):
        segs = re.findall(r"\.\s*(\w+)", m.group(2))
        refs.append((m.group(1), segs, m.group(0)))
    return refs


def _idents(text, known):
    """Declared signal names used in an expression (after removing struct paths)."""
    text = _STRUCT_REF.sub(" ", text)
    return sorted({w for w in re.findall(r"\b[A-Za-z_]\w*\b", text) if w in known})


def _root(text):
    m = re.match(r"\s*([A-Za-z_]\w*)", text)
    return m.group(1) if m else None


def parse_rtl():
    """Return {"nodes", "edges", "notes", "unmapped"} for the rv_timer RTL."""
    nodes, edges, notes = {}, [], []
    srcs = {f: _Source(RTL_DIR / f) for f in DETAIL_FILES + [REG_TOP, REG_PKG]}
    for f, s in srcs.items():
        for d in s.tree.diagnostics:
            notes.append(f"{s.rel}:{s.sm.getLineNumber(d.location)}: slang note {d.code}")

    def add(node):
        nodes.setdefault(node["id"], node)
        return node["id"]

    def sig_id(mod, name):
        return f"signal:{mod}.{name}"

    # ---- modules, ports, signals ----------------------------------------------------------
    modules = {}
    for f in DETAIL_FILES + [REG_TOP]:
        for m in srcs[f].modules:
            info = _parse_module(srcs[f], m, full=(f in DETAIL_FILES))   # reg_top: ports + wiring only
            modules[info["name"]] = info
            add({"id": f"module:{info['name']}", "type": "module", "name": info["name"],
                 "external": False, "params": [p["name"] for p in info["params"]],
                 "source_file": info["file"], "line": info["line"]})
            for p in info["ports"]:
                sid = add({"id": sig_id(info["name"], p["name"]), "type": "signal", "name": p["name"],
                           "module": info["name"], "kind": p["direction"], "data_type": p["type"],
                           "dims": p["dims"], "source_file": info["file"], "line": p["line"]})
                edges.append({"src": f"module:{info['name']}", "dst": sid, "type": "has_signal", "source": "parsed"})
            for s in info["signals"]:
                sid = add({"id": sig_id(info["name"], s["name"]), "type": "signal", "name": s["name"],
                           "module": info["name"], "kind": "internal", "data_type": s["type"],
                           "dims": s["dims"], "source_file": info["file"], "line": s["line"]})
                edges.append({"src": f"module:{info['name']}", "dst": sid, "type": "has_signal", "source": "parsed"})

    # ---- instantiations and port connections (rv_timer.sv and timer_core.sv) --------------
    for mname, info in modules.items():
        if info["wiring_only"]:              # reg_top internals are only used for the field mapping below
            continue
        for inst in info["instances"]:
            child = inst["module"]
            if child not in modules:
                add({"id": f"module:{child}", "type": "module", "name": child, "external": True,
                     "params": [], "source_file": None, "line": None})
            edges.append({"src": f"module:{mname}", "dst": f"module:{child}", "type": "instantiates",
                          "source": "parsed", "instance": inst["name"], "scope": inst["scope"],
                          "source_file": info["file"], "line": inst["line"],
                          "connections": [{"port": p, "expr": e, "line": ln} for p, e, ln in inst["connections"]]})
            if child in modules:
                child_ports = {p["name"]: p for p in modules[child]["ports"]}
                known = {s["name"] for s in info["signals"]} | {p["name"] for p in info["ports"]}
                for port, expr, conn_line in inst["connections"]:
                    if port not in child_ports or not expr:
                        continue
                    for ident in _idents(expr, known):
                        a, b = sig_id(mname, ident), sig_id(child, port)
                        if child_ports[port]["direction"] == "output":
                            a, b = b, a
                        edges.append({"src": a, "dst": b, "type": "connects", "source": "parsed",
                                      "instance": inst["name"], "source_file": info["file"], "line": conn_line})

    # ---- struct leaves + `drives` from assign statements in rv_timer.sv -------------------
    tables = _struct_tables(srcs[REG_PKG])
    root_type = {"reg2hw": "rv_timer_reg2hw_t", "hw2reg": "rv_timer_hw2reg_t"}

    def leaf(root, segs, line):
        if not _path_exists(tables, root_type[root], segs):
            notes.append(f"{srcs['rv_timer.sv'].rel}:{line}: path {root}.{'.'.join(segs)} not in the register package")
            return None
        name = f"{root}.{'.'.join(segs)}"
        return add({"id": sig_id("rv_timer", name), "type": "signal", "name": name, "module": "rv_timer",
                    "kind": "struct_member", "data_type": "", "dims": "",
                    "source_file": srcs[REG_PKG].rel, "line": None})

    for mname, info in modules.items():
        if info["wiring_only"]:
            continue
        known = {s["name"] for s in info["signals"]} | {p["name"] for p in info["ports"]}

        def refs_of(text, line):
            out = [sig_id(mname, i) for i in _idents(text, known)]
            if mname == "rv_timer":               # only the top module uses reg2hw/hw2reg
                for root, segs, _ in _struct_refs(text):
                    lid = leaf(root, segs, line)
                    if lid:
                        out.append(lid)
            return out

        for a in info["assigns"]:
            lhs = refs_of(a["lhs"], a["line"])
            if not lhs:
                lhs_root = _root(a["lhs"])
                lhs = [sig_id(mname, lhs_root)] if lhs_root in known else []
            for src_id in refs_of(a["rhs"], a["line"]):
                for dst_id in lhs[:1]:
                    edges.append({"src": src_id, "dst": dst_id, "type": "drives", "source": "parsed",
                                  "source_file": info["file"], "line": a["line"],
                                  "text": f"assign {a['lhs']} = {a['rhs']}"})

    # ---- register field -> RTL signal, from reg_top ---------------------------------------
    graph_regs = parse_regs()
    regs = {n["name"].lower(): n for n in graph_regs["nodes"] if n["type"] == "register"}
    fields = {}
    for n in graph_regs["nodes"]:
        if n["type"] == "field":
            fields.setdefault(n["register"].lower(), {})[n["name"].lower()] = n
    rt = modules[REG_TOP[:-3]]
    unmapped = []

    def map_leaf(text, line, via):
        for root, segs, _ in _struct_refs(text):
            if len(segs) < 2 or segs[-1] not in ("q", "qe", "d", "de"):
                continue
            reg, middle, member = segs[0], segs[1:-1], segs[-1]
            lid = leaf(root, segs, line)
            if lid is None or reg not in regs:
                unmapped.append((f"{root}.{'.'.join(segs)}", "register not found in hjson"))
                continue
            if regs[reg].get("implicit"):                 # ALERT_TEST: map to the register itself
                src_node, level = regs[reg]["id"], "register"
            elif middle and middle[0] in fields[reg]:
                src_node, level = fields[reg][middle[0]]["id"], "field"
            elif not middle and len(fields[reg]) == 1:
                src_node, level = next(iter(fields[reg].values()))["id"], "field"
            else:
                unmapped.append((f"{root}.{'.'.join(segs)}", "cannot tell which field")); continue
            edges.append({"src": src_node, "dst": lid, "type": "maps_to", "source": "parsed",
                          "level": level, "member": member,
                          "direction": "reg_to_hw" if root == "reg2hw" else "hw_to_reg",
                          "source_file": rt["file"], "line": line, "via": via})

    for inst in rt["instances"]:
        for port, expr, conn_line in inst["connections"]:
            if port in ("q", "qe", "d", "de") and expr:
                map_leaf(expr, conn_line, f"reg_top instance {inst['name']} port .{port}")
    for a in rt["assigns"]:
        map_leaf(a["lhs"], a["line"], f"reg_top: assign {a['lhs']} = {a['rhs']}")

    # de-duplicate maps_to edges (an instance can list q and qs, etc.)
    seen, uniq = set(), []
    for e in edges:
        key = (e["src"], e["dst"], e["type"], e.get("line"))
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return {"nodes": list(nodes.values()), "edges": uniq, "notes": notes, "unmapped": unmapped}


def main(argv):
    g = parse_rtl()
    nodes, edges = g["nodes"], g["edges"]
    by = lambda t, k: sum(1 for x in (nodes if k == "n" else edges) if x["type"] == t)
    mods = [n for n in nodes if n["type"] == "module"]
    print(f"module nodes: {len(mods)} ({sum(1 for m in mods if m['external'])} external library modules)")
    print(f"signal nodes: {by('signal', 'n')}  "
          f"(ports {sum(1 for n in nodes if n['type'] == 'signal' and n['kind'] in ('input', 'output'))}, "
          f"internal {sum(1 for n in nodes if n['type'] == 'signal' and n['kind'] == 'internal')}, "
          f"register-interface leaves {sum(1 for n in nodes if n['type'] == 'signal' and n['kind'] == 'struct_member')})")
    for t in ("has_signal", "instantiates", "connects", "drives", "maps_to"):
        print(f"  {t:13s} edges: {by(t, 'e')}")

    print("\nInstantiations:")
    for e in (e for e in edges if e["type"] == "instantiates"):
        scope = f" in generate '{e['scope']}'" if e["scope"] else ""
        print(f"  {e['src'][7:]:14s} -> {e['dst'][7:]:24s} as {e['instance']}{scope}  ({e['source_file'].split('/')[-1]}:{e['line']})")

    print("\nRegister field -> RTL signal (from reg_top):")
    for e in (e for e in edges if e["type"] == "maps_to"):
        print(f"  {e['src'].split(':', 1)[1]:26s} {e['direction']:9s} {e['dst'].split('.', 1)[1]:36s} {e['source_file'].split('/')[-1]}:{e['line']}")

    print("\nHow register values reach timer_core (drives, from assigns in rv_timer.sv):")
    for e in (e for e in edges if e["type"] == "drives"
              and (e["src"].startswith("signal:rv_timer.reg2hw") or e["dst"].startswith("signal:rv_timer.hw2reg"))):
        print(f"  line {e['line']:>3}  {e['src'].split(':', 1)[1]:34s} -> {e['dst'].split(':', 1)[1]}")
    if g["unmapped"]:
        print("\nNOT MAPPED:", g["unmapped"])
    if g["notes"]:
        print("\nParser notes:")
        for n in g["notes"]:
            print("  ", n)


if __name__ == "__main__":
    main(sys.argv)
