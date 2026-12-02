from __future__ import annotations

import re
import json
from pathlib import Path

from .fsio import atomic_write_text

HEADER = re.compile(r"^> \[!(contradiction|gap)\](?:\s+(.+))?$", re.I)
FIELD = re.compile(r"^>\s*(claim|sources|status|owner|review):\s*(.*)$", re.I)


def parse_callouts(page: str, text: str) -> list[dict]:
    found = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = HEADER.match(line)
        if not match:
            continue
        fields = {"claim": "", "sources": "", "status": "open", "owner": "", "review": ""}
        cursor = index + 1
        while cursor < len(lines) and lines[cursor].startswith(">"):
            field = FIELD.match(lines[cursor])
            if field:
                fields[field.group(1).lower()] = field.group(2).strip()
            cursor += 1
        found.append({"kind": match.group(1).lower(), "title": match.group(2) or "Untitled",
                      "page": page, "line": index + 1, **fields})
    return found


def scan(vault: Path) -> list[dict]:
    found = []
    for path in (vault / "wiki").rglob("*.md"):
        if path.name == "contradictions.md": continue
        found.extend(parse_callouts(path.relative_to(vault).as_posix(), path.read_text(encoding="utf-8", errors="replace")))
    return found


def index_callouts(con, page, text):
    con.execute("DELETE FROM open_callouts WHERE origin=?", (page,))
    if not page.startswith("wiki/") or page.endswith("/contradictions.md"):
        return
    for item in parse_callouts(page, text):
        if item["status"].casefold() != "open" or not item["claim"]:
            continue
        links = []
        for link in re.findall(r"\[\[([^\]]+)\]\]", item["sources"]):
            target = link.split("|")[0].split("#")[0].strip().replace("\\", "/")
            if target:
                links.append(target if target.casefold().endswith(".md") else target + ".md")
        item["source_paths"] = list(dict.fromkeys(links))
        con.executemany("INSERT INTO open_callouts VALUES (?,?,?,?)",
                        [(page, item["line"], target, json.dumps(item))
                         for target in dict.fromkeys([page, *links])])


def attach_callouts(con, manifest, query, stopwords):
    def terms(text):
        return {w for w in re.findall(r"[^\W_]+(?:[-_][^\W_]+)*", text.casefold())
                if len(w) > 2 and w not in stopwords}
    query_terms = terms(query)
    warnings = {}
    for row in manifest:
        matches = []
        evidence = terms(" ".join(e["text"] for e in row["excerpts"]))
        for (value,) in con.execute("SELECT payload FROM open_callouts WHERE target=? ORDER BY origin,line",
                                    (row["path"],)):
            item = json.loads(value)
            shared = terms(item["claim"] + " " + item["title"]) & query_terms & evidence
            if shared and (len(shared) >= 2 or shared == query_terms or any(any(c.isdigit() for c in t) for t in shared)):
                matches.append(item)
                warnings[item["page"], item["line"]] = item
        if matches:
            row["uncertainties"] = matches
    return list(warnings.values())


def compile_registry(vault: Path) -> Path:
    items = scan(vault)
    lines = ["# Contradictions and evidence gaps", "", "Generated from source-linked callouts.", "", "## Open", ""]
    open_items = [item for item in items if item["status"] == "open"]
    if not open_items: lines.append("_no open items_")
    for item in open_items:
        lines += [f"### {item['title']}", "", f"- Type: `{item['kind']}`",
                  f"- Claim: {item['claim']}", f"- Sources: {item['sources']}",
                  f"- Origin: [[{item['page'][:-3]}]] line {item['line']}",
                  f"- Owner: {item['owner'] or '_unassigned_'}",
                  f"- Review: {item['review'] or '_unscheduled_'}", ""]
    output = vault / "wiki" / "contradictions.md"
    atomic_write_text(output, "\n".join(lines) + "\n")
    return output
