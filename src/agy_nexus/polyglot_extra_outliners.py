#!/usr/bin/env python3
"""agy_nexus.polyglot_extra_outliners — TOML, PowerShell, C/C++, and JS/TS-NS Outliners.

Extracts exact Lstart-Lend spans and 1-liner summaries for TOML, PowerShell
(.ps1/.psm1/.psd1), C/C++ (.c/.h/.cpp/.cc/.cxx/.hpp/.hh/.hxx), and
namespace-assigned JS/TS functions.
"""
from __future__ import annotations

import re
from typing import Any

from agy_nexus.polyglot_lang_outliners import (
    _clean_one_liner,
    _file_top_summary,
    _fmt_item_line,
    _leading_comment_summary,
)

_TOML_SECRET_KEY_RE = re.compile(r"(?:token|secret|password|key|pass|auth|credential|bearer)", re.I)
_TOML_SECRET_VAL_RE = re.compile(
    r"ghp_|gho_|github_pat_|sk-[A-Za-z0-9]{10,}|akia[0-9A-Z]{16}|aiza[0-9A-Za-z_-]{20,}"
    r"|eyJ[A-Za-z0-9_-]{8,}|://[^:\s]+:[^@\s]+@",
    re.I,
)
_JS_NS_PAT = re.compile(
    r"^(?:export\s+)?([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*"
    r"(?:(?:async\s+)?function\*?\b|(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*(?::[^=>{]+)?=>)"
)
_C_CTRL_WORDS = frozenset({
    "if", "for", "while", "switch", "catch", "else", "sizeof",
    "alignof", "decltype", "typeof", "return", "do", "try",
})
_C_DECL_KW = re.compile(
    r"^(?:template\s*<[^>]*>\s*)?(?:typedef\s+)?"
    r"(namespace|class|struct|enum(?:\s+class|\s+struct)?|union)\b"
    r"(?:\s+([A-Za-z_][A-Za-z0-9_:]*))?"
)
_C_INC_RE = re.compile(r'^\s*#\s*include\s+([<"][^>"]+[>"])')
_C_DEF_RE = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_PS_IMP_RE = re.compile(r"^\s*(?:using\s+(?:module|namespace)\s+|Import-Module\s+|#Requires\s+)", re.I)
_PS_SYM_RE = re.compile(
    r"^\s*(function|filter|workflow|class|enum)\s+([A-Za-z_][A-Za-z0-9_:-]*)(?:\s*[:({]|\s*$)",
    re.I,
)


def match_js_ns_symbol(stripped_line: str) -> tuple[str, str, str] | None:
    """Match namespace-assigned JS/TS functions (ns.fn = ..., exports.fn = ...)."""
    m = _JS_NS_PAT.match(stripped_line)
    if not m:
        return None
    return m.group(1), "function", stripped_line.split("{")[0].strip().rstrip(";")


def _strip_toml_line(line: str, ml_delim: str | None) -> tuple[str, str | None, int]:
    """Strip TOML comments and track multiline string delimiters and bracket balance."""
    out, i, n, delta, in_q = [], 0, len(line), 0, ""
    while i < n:
        if ml_delim:
            if line[i : i + 3] == ml_delim:
                ml_delim, i = None, i + 3
            else:
                i += 2 if (ml_delim == '"""' and line[i] == "\\" and i + 1 < n) else 1
            continue
        ch = line[i]
        if in_q:
            out.append(ch)
            if in_q == '"' and ch == "\\" and i + 1 < n:
                out.append(line[i + 1])
                i += 2
                continue
            if ch == in_q:
                in_q = ""
        elif line[i : i + 3] in ('"""', "'''"):
            ml_delim, i = line[i : i + 3], i + 3
            continue
        elif ch == "#":
            break
        elif ch in ('"', "'"):
            in_q = ch
            out.append(ch)
        else:
            delta += (ch in "[{") - (ch in "]}")
            out.append(ch)
        i += 1
    return "".join(out).strip(), ml_delim, delta


def outline_toml(lines: list[str]) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Extract TOML table sections and key entries with sensitive-value redaction."""
    entries: list[dict[str, Any]] = []
    ml_delim: str | None = None
    depth, cur_section, pending_idx = 0, None, None

    for idx, raw in enumerate(lines, 1):
        was_open = ml_delim is not None or depth > 0
        code, ml_delim, delta = _strip_toml_line(raw, ml_delim)
        depth = max(0, depth + delta)
        if pending_idx is not None and ml_delim is None and depth == 0:
            entries[pending_idx]["end"] = idx
            pending_idx = None
        if was_open or not code:
            continue
        if m_sec := (re.match(r"^\[\[(.+?)\]\]$", code) or re.match(r"^\[(.+?)\]$", code)):
            tname = m_sec.group(1).strip()
            cur_section = tname
            sig = f"[[{tname}]]" if code.startswith("[[") else f"[{tname}]"
            entries.append({
                "is_sec": True, "indent": 0, "name": tname, "kind": "toml_table",
                "start": idx, "end": idx, "sig": sig, "summary": _leading_comment_summary(lines, idx),
            })
        elif m_kv := re.match(r'^([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*|"[^"]+"|\'[^\']+\')\s*=\s*(.*)$', code):
            key, val = m_kv.group(1).strip(), m_kv.group(2).strip()
            if _TOML_SECRET_KEY_RE.search(key) or _TOML_SECRET_VAL_RE.search(val):
                disp = "[REDACTED]"
            else:
                disp = (val[:59].rstrip() + "…") if len(val) > 60 else val
            entries.append({
                "is_sec": False, "indent": 1 if cur_section is not None else 0,
                "name": key, "kind": "toml_key", "start": idx, "end": idx,
                "sig": f"{key} = {disp}" if disp else f"{key} =",
                "summary": _leading_comment_summary(lines, idx),
            })
            if ml_delim is not None or depth > 0:
                pending_idx = len(entries) - 1

    sec_idxs = [i for i, e in enumerate(entries) if e["is_sec"]]
    for pos, ei in enumerate(sec_idxs):
        st = entries[ei]["start"]
        end = entries[sec_idxs[pos + 1]]["start"] - 1 if pos + 1 < len(sec_idxs) else len(lines)
        while end > st and not lines[end - 1].strip():
            end -= 1
        entries[ei]["end"] = max(st, end)

    sym_items = [
        {"name": e["name"], "kind": e["kind"], "start_line": e["start"], "end_line": e["end"],
         "lines": e["end"] - e["start"] + 1, "signature": e["sig"], "summary": e["summary"]}
        for e in entries
    ]
    formatted = [_fmt_item_line(it, e["indent"]) for it, e in zip(sym_items, entries)]
    top_tables = [entries[i]["name"] for i in sec_idxs[:6]]
    tbl_desc = f"TOML tables: {', '.join(top_tables)}" if top_tables else ""
    top_comment = _file_top_summary(lines, "toml")
    summary = f"{top_comment} ({tbl_desc})" if (top_comment and tbl_desc) else (top_comment or tbl_desc)
    return summary, formatted, sym_items


def _ps_extract_synopsis(block_lines: list[str]) -> str:
    """Extract .SYNOPSIS or first meaningful line from a PowerShell <# ... #> block."""
    cleaned = [re.sub(r"<#|#>", "", ln).strip() for ln in block_lines]
    for i, ln in enumerate(cleaned):
        if ln.upper().startswith(".SYNOPSIS"):
            rest = ln[9:].strip()
            if rest:
                return _clean_one_liner(rest)
            for nxt in cleaned[i + 1 :]:
                if nxt.startswith("."):
                    break
                if nxt:
                    return _clean_one_liner(nxt)
    return _clean_one_liner("\n".join(cleaned))


def _ps_file_top_summary(lines: list[str]) -> str:
    """Extract PowerShell file-level summary from <# ... #> or # comments."""
    i, n = 0, min(len(lines), 30)
    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#!") or s.lower().startswith("#requires"):
            i += 1
            continue
        if s.startswith("<#"):
            blk = [s]
            while "#>" not in blk[-1] and i + 1 < len(lines) and len(blk) < 25:
                i += 1
                blk.append(lines[i].strip())
            return _ps_extract_synopsis(blk)
        if s.startswith("#"):
            if res := _clean_one_liner(s):
                return res
            i += 1
            continue
        break
    return ""


def _ps_leading_summary(lines: list[str], start_line: int, end_line: int) -> str:
    """Extract PowerShell # or <# .SYNOPSIS #> comment above or at start of symbol."""
    idx, steps, collected, in_blk = start_line - 2, 0, [], False
    while idx >= 0 and steps < 18:
        s, steps, idx = lines[idx].strip(), steps + 1, idx - 1
        if not s:
            if collected:
                break
            continue
        if not in_blk and not collected and s.startswith("[") and s.endswith("]"):
            continue
        if in_blk or "#>" in s:
            collected.append(s)
            if "<#" in s:
                return _ps_extract_synopsis(collected[::-1])
            in_blk = True
        elif s.startswith("#") and not s.startswith("#!") and not s.lower().startswith("#requires"):
            collected.append(s)
        else:
            break
    if collected:
        return _clean_one_liner("\n".join(collected[::-1]))
    for k in range(start_line, min(end_line, start_line + 12)):
        if (s := lines[k].strip()).startswith("<#"):
            blk, j = [s], k
            while "#>" not in blk[-1] and j + 1 < end_line and len(blk) < 20:
                j += 1
                blk.append(lines[j].strip())
            return _ps_extract_synopsis(blk)
        if s and not s.startswith("{"):
            break
    return ""


def _strip_ps_line(line: str, in_blk: bool, here_q: str | None) -> tuple[str, bool, str | None]:
    """Strip PowerShell comments and strings so brace matching stays exact."""
    out, i, n, in_q = [], 0, len(line), ""
    while i < n:
        if here_q:
            if i == 0 and line.startswith(f"{here_q}@"):
                here_q, i = None, i + 2
                continue
            return "".join(out), in_blk, here_q
        if in_blk:
            if line[i : i + 2] == "#>":
                in_blk, i = False, i + 2
            else:
                i += 1
            continue
        ch = line[i]
        if in_q:
            if in_q == '"' and ch == "`" and i + 1 < n:
                i += 2
            elif in_q == "'" and ch == "'" and line[i : i + 2] == "''":
                i += 2
            else:
                if ch == in_q:
                    in_q = ""
                i += 1
            continue
        if line[i : i + 2] == "<#":
            in_blk, i = True, i + 2
        elif line[i : i + 2] in ('@"', "@'") and not line[i + 2 :].strip():
            return "".join(out), in_blk, line[i + 1]
        elif ch == "#":
            break
        elif ch in ('"', "'"):
            in_q, i = ch, i + 1
        else:
            out.append(ch)
            i += 1
    return "".join(out), in_blk, here_q


def outline_powershell(lines: list[str]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Extract PowerShell functions, filters, workflows, classes, and enums."""
    imports: list[str] = []
    sym_items: list[dict[str, Any]] = []
    active: list[tuple[int, str, str, str, int, bool]] = []
    in_blk, here_q, cur_depth = False, None, 0

    for idx, raw in enumerate(lines, 1):
        s = raw.strip()
        if not in_blk and not here_q and len(imports) < 15 and _PS_IMP_RE.match(s):
            imports.append(f"L{idx:03d} {s[:100]}")
        code, in_blk, here_q = _strip_ps_line(raw, in_blk, here_q)
        code_s = code.strip()
        if code_s and (m := _PS_SYM_RE.match(code_s)):
            kw, name = m.group(1).lower(), m.group(2)
            kind = kw if kw in ("class", "enum") else "function"
            active.append((cur_depth, name, kind, s.split("{")[0].strip(), idx, "{" in code))
        elif active and not active[-1][5] and "{" in code:
            d, nm, kd, dec, st, _ = active.pop()
            active.append((d, nm, kd, dec, st, True))
        cur_depth += code.count("{") - code.count("}")
        for a_i in range(len(active) - 1, -1, -1):
            bd, nm, kd, bdecl, bs, has_b = active[a_i]
            if has_b and cur_depth <= bd:
                sym_items.append({
                    "name": nm, "kind": kd, "start_line": bs, "end_line": idx,
                    "lines": idx - bs + 1, "signature": bdecl,
                    "summary": _ps_leading_summary(lines, bs, idx),
                })
                active.pop(a_i)
    sym_items.sort(key=lambda x: x["start_line"])
    return imports, [_fmt_item_line(it, 0) for it in sym_items], sym_items


def _c_file_top_summary(lines: list[str]) -> str:
    """Extract top-of-file // or /* ... */ comment without mistaking #include for a comment."""
    for raw in lines[:18]:
        if not (s := raw.strip()):
            continue
        if not s.startswith(("//", "/*", "*")):
            break
        if res := re.sub(r"^[@\\]brief\s+", "", _clean_one_liner(s)):
            return res
    return ""


def _c_comment_summary(lines: list[str], start_line: int) -> str:
    """Extract leading /* ... */, /** ... */, //, or /// comment above start_line."""
    idx, steps, collected, in_blk = start_line - 2, 0, [], False
    while idx >= 0 and steps < 12:
        s, steps, idx = lines[idx].strip(), steps + 1, idx - 1
        if not s:
            if collected:
                break
        elif in_blk or s.endswith("*/"):
            collected.append(s)
            if "/*" in s:
                break
            in_blk = True
        elif s.startswith("//"):
            collected.append(s)
        else:
            break
    return re.sub(r"^[@\\]brief\s+", "", _clean_one_liner("\n".join(collected[::-1]))) if collected else ""


def _strip_c_line(line: str, in_blk: bool) -> tuple[str, bool]:
    """Strip C/C++ comments and string/char literals while preserving layout."""
    out, i, n, in_q = [], 0, len(line), ""
    while i < n:
        if in_blk:
            in_blk = line[i : i + 2] != "*/"
            i += 1 if in_blk else 2
            continue
        ch = line[i]
        if in_q:
            if ch == "\\" and i + 1 < n:
                i += 2
            else:
                if ch == in_q:
                    in_q = ""
                i += 1
        elif line[i : i + 2] == "/*":
            in_blk, i = True, i + 2
        elif line[i : i + 2] == "//":
            break
        elif ch in ('"', "'"):
            in_q, i = ch, i + 1
            out.append(" ")
        else:
            out.append(ch)
            i += 1
    return "".join(out), in_blk


def _skip_balanced(s: str, start: int, op: str, cl: str) -> int:
    """Return index right after balanced op...cl starting at s[start] == op, or -1."""
    d, j = 1, start + 1
    while j < len(s) and d > 0:
        d += (s[j] == op) - (s[j] == cl)
        j += 1
    return j if d == 0 else -1


def _extract_c_callable(stmt: str) -> tuple[str, str, str] | None:
    """Return (prefix_before_name, name, suffix_after_paren) for a C/C++ callable."""
    s = re.sub(r"\s+", " ", stmt).strip()
    if not s:
        return None
    idx = 0
    if s.startswith("template") and (lt := s.find("<")) != -1:
        idx = max(0, _skip_balanced(s, lt, "<", ">"))
    op_m = re.search(r"\boperator\s*(?:\(\)|\[[^\]]*\]|[^(\s]+)\s*\(", s[idx:])
    p_pos = (idx + op_m.end() - 1) if op_m else s.find("(", idx)
    head = s[:p_pos].strip() if p_pos != -1 else ""
    pat = r"([A-Za-z_~][A-Za-z0-9_:~]*::)?(operator\s*(?:\(\)|\[[^\]]*\]|[^(\s]+))$" if op_m else r"([A-Za-z_~][A-Za-z0-9_:~]*)$"
    name_m = re.search(pat, head) if head else None
    if not name_m:
        return None
    name = (name_m.group(1) or "") + re.sub(r"\s+", "", name_m.group(2)) if op_m else name_m.group(1)
    prefix = head[: name_m.start()].strip()
    base = name.split("::")[-1].lstrip("~")
    if base in _C_CTRL_WORDS or name in _C_CTRL_WORDS or (prefix and prefix.split()[0] in _C_CTRL_WORDS):
        return None
    if "=" in prefix and "operator" not in name:
        return None
    end_p = _skip_balanced(s, p_pos, "(", ")")
    return (prefix, name, s[end_p:].strip()) if end_p != -1 else None


def _parse_c_prototype(stmt: str, class_name: str | None) -> tuple[str, str] | None:
    """Identify a semicolon-terminated C/C++ function prototype."""
    if re.match(r"^(?:return|typedef|using|friend|static_assert|delete|throw|break|continue|goto)\b", stmt.strip()):
        return None
    parsed = _extract_c_callable(stmt)
    if not parsed:
        return None
    prefix, name, suffix = parsed
    if suffix and not re.match(
        r"^(?:const|volatile|noexcept(?:\([^)]*\))?|override|final|throw\([^)]*\)|->.*|=\s*(?:0|default|delete)|__attribute__\s*\(\(.*\)\)|\[[^\]]*\])(?:\s|$)",
        suffix,
    ):
        return None
    base = name.split("::")[-1].lstrip("~")
    return (name, "prototype") if (prefix or (class_name and base == class_name)) else None


def _parse_c_block_or_fn(stmt: str, class_name: str | None = None) -> tuple[str, str] | None:
    """Identify a C/C++ container block or brace-delimited function implementation."""
    s = re.sub(r"\s+", " ", stmt).strip()
    if re.match(r'^extern(?:\s+"[^"]*")?\s*$', s):
        return "extern", "extern"
    if m := _C_DECL_KW.match(s):
        if "=" in s[: m.start()] or re.search(r"=\s*$", s):
            return None
        raw_kw = m.group(1).split()[0]
        return m.group(2) or raw_kw, raw_kw
    parsed = _extract_c_callable(s)
    if not parsed:
        return None
    prefix, name, suffix = parsed
    base = name.split("::")[-1].lstrip("~")
    if not prefix and "::" not in name and not (class_name and base == class_name):
        return None
    if suffix and not re.match(
        r"^(?:const|volatile|noexcept(?:\([^)]*\))?|override|final|throw\([^)]*\)|->|:|\[\[|__attribute__)",
        suffix,
    ):
        return None
    return name, "function"


def _emit_c_sym(items: list[dict[str, Any]], lines: list[str], name: str, kind: str, st: int, en: int, sig: str) -> None:
    items.append({
        "name": name, "kind": kind, "start_line": st, "end_line": en,
        "lines": en - st + 1, "signature": sig, "summary": _c_comment_summary(lines, st),
    })


def outline_c_cpp(lines: list[str]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Extract C/C++ includes, #define macros, types, prototypes, and functions."""
    imports, sym_items, stmt_buf = [], [], []
    scope_stack: list[tuple[str, int, str, str] | None] = []
    in_blk, stmt_start, def_info = False, 0, None

    for idx, raw in enumerate(lines, 1):
        s = raw.strip()
        if def_info:
            if not raw.rstrip().endswith("\\"):
                _emit_c_sym(sym_items, lines, def_info[0], "macro", def_info[1], idx, def_info[2])
                def_info = None
            continue
        if not in_blk and s.startswith("#"):
            if len(imports) < 15 and (mi := _C_INC_RE.match(s)):
                imports.append(f"L{idx:03d} #include {mi.group(1)}")
            elif md := _C_DEF_RE.match(s):
                sig = s.rstrip("\\").strip()[:90]
                if raw.rstrip().endswith("\\"):
                    def_info = (md.group(1), idx, sig)
                else:
                    _emit_c_sym(sym_items, lines, md.group(1), "macro", idx, idx, sig)
            continue

        code, in_blk = _strip_c_line(raw, in_blk)
        i, n = 0, len(code)
        while i < n:
            ch = code[i]
            in_decl = all(sc is not None and sc[0] in ("namespace", "class", "struct", "extern") for sc in scope_stack)
            cls_nm = next((sc[2] for sc in reversed(scope_stack) if sc and sc[0] in ("class", "struct")), None)
            if ch in ";{}":
                full = " ".join(stmt_buf).strip()
                if ch == ";" and in_decl and full and (res := _parse_c_prototype(full, cls_nm)):
                    _emit_c_sym(sym_items, lines, res[0], res[1], stmt_start, idx, re.sub(r"\s+", " ", full)[:100])
                elif ch == "{":
                    res = _parse_c_block_or_fn(full, cls_nm) if (in_decl and full) else None
                    scope_stack.append((res[1], stmt_start or idx, res[0], re.sub(r"\s+", " ", full)[:100]) if res else None)
                elif ch == "}" and scope_stack and (top := scope_stack.pop()) and top[0] != "extern":
                    kd, st, nm, sig = top
                    if kd in ("struct", "union", "enum") and nm == kd:
                        if tail := re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*;", code[i + 1 :]):
                            nm = tail.group(1)
                    _emit_c_sym(sym_items, lines, nm, kd, st, idx, sig)
                stmt_buf.clear()
                stmt_start = 0
            elif not ch.isspace() and in_decl and (m_f := re.match(r"[^;{}]+", code[i:])):
                stmt_start = stmt_start or idx
                if frag := m_f.group(0).strip():
                    if cls_nm and not any("(" in p for p in stmt_buf) and re.match(
                        r"^(?:public|private|protected|signals|slots)(?:\s+slots)?\s*:$", frag
                    ):
                        stmt_buf.clear()
                        stmt_start = 0
                    else:
                        stmt_buf.append(frag)
                i += len(m_f.group(0)) - 1
            i += 1

    sym_items.sort(key=lambda x: x["start_line"])
    return imports, [_fmt_item_line(it, 0) for it in sym_items], sym_items
