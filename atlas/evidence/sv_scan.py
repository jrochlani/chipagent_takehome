"""Small, dependency-free helpers for scanning SystemVerilog text (step K).

These are deliberately simple text scanners, not a SystemVerilog parser. Each one states what it
approximates. All of them keep line numbers aligned with the original file (1 line in = 1 line out).
"""
import re


def strip_comments(text):
    """Return the file's lines with // and /* */ comments blanked out (string literals are kept)."""
    out, in_block = [], False
    for line in text.splitlines():
        res, i, in_str = [], 0, False
        while i < len(line):
            two = line[i:i + 2]
            if in_block:
                if two == "*/":
                    in_block = False; i += 2
                else:
                    i += 1
                continue
            ch = line[i]
            if in_str:
                res.append(ch)
                if ch == "\\" and i + 1 < len(line):
                    res.append(line[i + 1]); i += 2; continue
                if ch == '"':
                    in_str = False
                i += 1; continue
            if ch == '"':
                in_str = True; res.append(ch); i += 1
            elif two == "//":
                break
            elif two == "/*":
                in_block = True; i += 2
            else:
                res.append(ch); i += 1
        out.append("".join(res))
    return out


_TASK_START = re.compile(r"^\s*(?:(?:virtual|static|local|protected|automatic|extern|pure)\s+)*(task|function)\b")
_TASK_NAME = re.compile(r"\b(task|function)\b[^()]*?(\w+)\s*\(")
_TASK_NAME_NOPAREN = re.compile(r"\b(task|function)\b[^;]*?(\w+)\s*;")


def task_regions(lines):
    """[(name, first_line, last_line)] (1-based, inclusive) for every task/function body.

    Approximation: a region starts at a line beginning with task/function (plus qualifiers) and ends at
    the next endtask/endfunction. SystemVerilog does not nest tasks, so this holds for ordinary code.
    """
    regions, i, n = [], 0, len(lines)
    while i < n:
        if _TASK_START.match(lines[i]):
            head = " ".join(lines[i:i + 4])
            m = _TASK_NAME.search(head) or _TASK_NAME_NOPAREN.search(head)
            name = m.group(2) if m else None
            j = i
            while j < n and not re.match(r"\s*end(task|function)\b", lines[j]):
                j += 1
            if name:
                regions.append((name, i + 1, min(j, n - 1) + 1))
            i = j + 1
        else:
            i += 1
    return regions


_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")


def called_names(lines, first, last):
    """Names followed by '(' inside lines first..last (1-based). Includes keywords; callers filter."""
    names = set()
    for k in range(first - 1, last):
        names.update(_CALL.findall(lines[k]))
    return names


_ASSERT_START = re.compile(r"\b(?:assert|assume|cover)\s+property\b|\bassert\s*\(|`(?:ASSERT|ASSUME|COVER)\w*|^\s*(?:\w+\s*:\s*)?property\b")


def assertion_lines(lines):
    """Set of 1-based line numbers that belong to an assertion/assumption/cover statement or property.

    Approximation: a statement starts at the keyword or macro and runs until its parentheses balance and a
    ';' (or, for a `property`, 'endproperty') has been seen. Port lists, declarations and comments are not
    in any span, so naming a signal in a port list does not count as checking it.
    """
    spans, n, i = set(), len(lines), 0
    while i < n:
        if _ASSERT_START.search(lines[i]):
            is_prop = bool(re.match(r"\s*(?:\w+\s*:\s*)?property\b", lines[i]))
            is_macro = "`" in lines[i]
            depth, seen_paren, j = 0, False, i
            while j < n:
                for ch in lines[j]:
                    if ch == "(":
                        depth += 1; seen_paren = True
                    elif ch == ")":
                        depth -= 1
                spans.add(j + 1)
                if is_prop and "endproperty" in lines[j]:
                    break
                if not is_prop and seen_paren and depth <= 0 and (is_macro or ";" in lines[j]):
                    break
                j += 1
            i = j + 1
        else:
            i += 1
    return spans


_DECL = re.compile(r"^\s*(?:(?:local|protected|rand|randc|static|const|var)\s+)*"
                   r"(?:input|output|inout|parameter|localparam|logic|bit|byte|int|integer|uint\w*|string|"
                   r"uvm_reg\w*|virtual\s+\w+|covergroup|import|typedef)\b|\bwith\s+function\s+sample\b")


def is_declaration(line):
    """True for lines that only declare something (ports, variables, covergroup signatures)."""
    return bool(_DECL.match(line))


def register_patterns(reg_name):
    """Regexes that match how DV code names a register (lower-case `reg_name`, e.g. 'timer_v_lower0').

    Three spellings are accepted, because the rv_timer DV code uses all three:
      exact:      timer_v_lower0                      ral.cfg0.prescale
      formatted:  "timer_v_lower%0d", "compare_lower%0d_%0d"   (each digit run may be %d / %0d)
      glob:       "cfg*", "compare_lower*"            (a quoted prefix followed by *)
    Matches must not be glued to other identifier characters (so 'ctrl' does not match 'ctrl_rg').
    """
    edge_l, edge_r = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"
    parts = re.findall(r"\d+|\D+", reg_name)
    formatted = "".join(re.escape(p) if not p.isdigit() else rf"(?:{p}|%\d*d)" for p in parts)
    pats = [re.compile(edge_l + formatted + edge_r)]
    stem = re.sub(r"[\d_]+$", "", reg_name)
    if stem and stem != reg_name:
        pats.append(re.compile(r"[\"']" + re.escape(stem) + r"\*"))
    return pats


def word_pattern(word):
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])")
