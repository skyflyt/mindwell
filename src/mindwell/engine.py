from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import urllib.request
from bisect import bisect_left
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .config import DEFAULT_CONFIG, index_path, load_config
from .fsio import file_signature, io_path
from .uncertainty import attach_callouts, index_callouts
from .guidance import ollama_unreachable_guidance


class OllamaUnavailable(RuntimeError):
    """Raised when Ollama cannot be reached for embedding.

    Carries the resolved URL so callers can build vault-specific guidance
    (native install steps, MINDWELL_OLLAMA_URL) without embed() needing to
    know the vault path.
    """

    def __init__(self, url: str, detail: str):
        self.url = url
        super().__init__(f"Ollama at {url} is not reachable: {detail}")


EVIDENCE_STOPWORDS = {
    "about", "after", "again", "against", "also", "does", "from", "have",
    "into", "local", "must", "only", "should", "that", "their", "there",
    "these", "this", "vault", "what", "when", "where", "which", "while",
    "with", "work", "would", "your",
}


@dataclass
class Chunk:
    id: str
    path: str
    ordinal: int
    heading: str
    body: str
    prefix: str
    start_line: int

    @property
    def text(self):
        return f"{self.prefix}\n\n{self.body}"


def connect(vault: Path) -> sqlite3.Connection:
    con = sqlite3.connect(index_path(vault))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS meta(path TEXT PRIMARY KEY, sha256 TEXT, model TEXT)")
    con.execute("""CREATE TABLE IF NOT EXISTS chunks(
        id TEXT PRIMARY KEY,path TEXT,ordinal INTEGER,heading TEXT,body TEXT,prefix TEXT,
        source_class TEXT,status TEXT,updated TEXT,authority INTEGER,dim INTEGER,vec BLOB)""")
    con.execute("CREATE INDEX IF NOT EXISTS chunk_path ON chunks(path)")
    con.execute("CREATE TABLE IF NOT EXISTS chunk_locations(id TEXT PRIMARY KEY, start_line INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS open_callouts(origin TEXT, line INTEGER, target TEXT, payload TEXT, "
                "PRIMARY KEY(origin,line,target))")
    con.execute("CREATE INDEX IF NOT EXISTS callout_target ON open_callouts(target)")
    con.execute("CREATE TRIGGER IF NOT EXISTS remove_chunk_location AFTER DELETE ON chunks "
                "BEGIN DELETE FROM chunk_locations WHERE id=old.id; END")
    con.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
        id UNINDEXED,path UNINDEXED,heading,text,tokenize='porter unicode61')""")
    return con


def frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        return {}, text
    end = text.find("\n---\n", 4)
    data = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line[0].isspace():
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip("'\"")
    return data, text[end + 5:]


def classify(path: str, meta: dict, config: dict | None = None) -> tuple[str, int]:
    config = DEFAULT_CONFIG if config is None else config
    path = PurePosixPath(path.replace("\\", "/")).as_posix()
    low = path.lower()
    if path in {PurePosixPath(p.replace("\\", "/")).as_posix()
                for p in config.get("core_paths", DEFAULT_CONFIG["core_paths"])}:
        return "core", 5
    if path in {PurePosixPath(p.replace("\\", "/")).as_posix()
                for p in config.get("current_paths", DEFAULT_CONFIG["current_paths"])}:
        return "current", 5
    if low.startswith("projects/active/"):
        return "project", 5
    if low.startswith("wiki/projects/"):
        return "project", 5
    if low.startswith("people/"):
        return "people", 4
    if low.startswith("wiki/") and "/_archive/" not in low:
        return "synthesis", 4
    if low.startswith(("daily/", "meetings/")):
        return "operating", 3
    if "archive" in low or low.startswith("projects/completed/"):
        return "historical", 1
    return "source", 2


def chunks_for(vault: Path, path: Path, text: str, config: dict) -> list[Chunk]:
    _, body = frontmatter(text)
    rel = path.relative_to(vault).as_posix()
    title_match = re.search(r"^#\s+(.+)$", body, re.M)
    title = title_match.group(1) if title_match else path.stem
    target, maximum, overlap = (config["chunk_target_chars"],
                                config["chunk_max_chars"],
                                config["chunk_overlap_chars"])
    if not (0 <= overlap < maximum and 0 < target <= maximum):
        raise ValueError("chunk sizes require 0 <= overlap < maximum and 0 < target <= maximum")
    result = []
    headings = [(m.start(), m.group(1).strip()) for m in re.finditer(r"^#{1,6}[ \t]+(.+)$", body, re.M)]
    sections = [(0, title), *headings, (len(body), "")]
    body_offset = len(text) - len(body)
    newlines = [m.start() for m in re.finditer("\n", text)]
    for (offset, heading), (stop, _) in zip(sections, sections[1:]):
        raw = body[offset:stop]
        section = raw.strip()
        offset += len(raw) - len(raw.lstrip())
        start = 0
        while start < len(section):
            end = min(start + maximum, len(section))
            if end < len(section):
                boundary = section.find("\n\n", start + max(target, overlap + 1), end)
                if boundary != -1:
                    end = boundary
            combined = section[start:end]
            ordinal = len(result)
            prefix = f"Vault note: {rel}. Title: {title}. Section: {heading}."
            cid = hashlib.sha256(f"{rel}\0{ordinal}\0{combined}".encode()).hexdigest()[:24]
            first_line = 1 + bisect_left(newlines, body_offset + offset + start)
            result.append(Chunk(cid, rel, ordinal, heading, combined, prefix, first_line))
            if end == len(section):
                break
            start = end - overlap
    return result


def embed(config: dict, texts: list[str]):
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(
            'semantic retrieval needs NumPy; install with pip install "mindwell-framework[semantic]"'
        ) from exc
    url = config["ollama_url"]
    request = urllib.request.Request(
        url.rstrip("/") + "/api/embed",
        data=json.dumps({"model": config["embedding_model"], "input": texts}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            vectors = [np.asarray(item, dtype=np.float32)
                       for item in json.loads(response.read())["embeddings"]]
    except OSError as exc:
        raise OllamaUnavailable(url, str(exc)) from exc
    if len(vectors) != len(texts) or any(v.ndim != 1 or not v.size for v in vectors):
        raise OllamaUnavailable(url, "incomplete embedding batch")
    return vectors


def note_paths(vault: Path, excluded: set[str]):
    pending = [vault]
    while pending:
        directory = pending.pop()
        with os.scandir(io_path(directory)) as entries:
            for entry in entries:
                if entry.name in excluded or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if os.name == "nt":
                        tag = entry.stat(follow_symlinks=False).st_reparse_tag
                        if tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
                            continue
                    pending.append(directory / entry.name)
                elif os.path.normcase(entry.name).endswith(".md") and entry.is_file(follow_symlinks=False):
                    yield directory / entry.name


def build(vault: Path, rebuild: bool = False, verify_content: bool = False) -> dict:
    config, con = load_config(vault), connect(vault)
    try:
        index_model = ("lexical" if config["retrieval_provider"] == "lexical"
                       else f"ollama:{config['embedding_model']}")
        # Old caches must be re-chunked once. Future setting changes likewise
        # invalidate unchanged text without requiring a manual rebuild.
        layout = json.dumps([4, config["chunk_target_chars"], config["chunk_max_chars"],
                             config["chunk_overlap_chars"]])
        # Publish a complete scan in one transaction. WAL readers can continue
        # to use the previous snapshot if a read or embedding batch fails.
        con.execute("BEGIN IMMEDIATE")
        if "signature" not in {r[1] for r in con.execute("PRAGMA table_info(meta)")}:
            con.execute("ALTER TABLE meta ADD COLUMN signature TEXT")
        con.execute("CREATE TABLE IF NOT EXISTS index_settings(name TEXT PRIMARY KEY, value TEXT)")
        previous = con.execute("SELECT value FROM index_settings WHERE name='chunk_layout'").fetchone()
        if previous != (layout,):
            rebuild = True
            con.execute("INSERT OR REPLACE INTO index_settings VALUES ('chunk_layout', ?)", (layout,))
        if rebuild:
            con.execute("DELETE FROM open_callouts")
            con.execute("DELETE FROM fts"); con.execute("DELETE FROM chunks"); con.execute("DELETE FROM meta")
        known = {p: (sha, model, sig) for p, sha, model, sig in con.execute("SELECT path,sha256,model,signature FROM meta")}
        seen, changed, chunk_count = set(), 0, 0
        for path in note_paths(vault, set(config["exclude_dirs"])):
            rel = path.relative_to(vault).as_posix()
            seen.add(rel)
            local = io_path(path)
            signature = file_signature(local)
            previous = known.get(rel)
            source_class, authority = classify(rel, {}, config)
            if not verify_content and signature and previous and previous[1:] == (index_model, signature):
                digest = previous[0]
            else:
                text = local.read_text(encoding="utf-8", errors="replace")
                digest = hashlib.sha256(text.encode()).hexdigest()
            if previous and previous[:2] == (digest, index_model):
                if signature != previous[2]:
                    con.execute("UPDATE meta SET signature=? WHERE path=?", (signature, rel))
                # Path policy can change without a note or embedding changing.
                con.execute("UPDATE chunks SET source_class=?, authority=? WHERE path=? "
                            "AND (source_class!=? OR authority!=?)",
                            (source_class, authority, rel, source_class, authority))
                continue
            index_callouts(con, rel, text)
            meta, _ = frontmatter(text)
            note_chunks = chunks_for(vault, path, text, config)
            vectors = [None] * len(note_chunks)
            if config["retrieval_provider"] == "ollama":
                vectors = []
                for start in range(0, len(note_chunks), 16):
                    batch = note_chunks[start:start + 16]
                    vectors.extend(embed(config, [c.text for c in batch]))
            if rel in known:
                con.execute("DELETE FROM fts WHERE path=?", (rel,))
                con.execute("DELETE FROM chunks WHERE path=?", (rel,))
            for chunk, vector in zip(note_chunks, vectors):
                if vector is not None:
                    import numpy as np
                    vector /= np.linalg.norm(vector) + 1e-9
                    dim, blob = vector.size, vector.tobytes()
                else:
                    dim, blob = 0, None
                con.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (chunk.id, rel, chunk.ordinal, chunk.heading, chunk.body, chunk.prefix,
                             source_class, meta.get("status", ""), meta.get("updated", ""), authority,
                             dim, blob))
                con.execute("INSERT INTO fts VALUES (?,?,?,?)", (chunk.id, rel, chunk.heading, chunk.text))
                con.execute("INSERT INTO chunk_locations VALUES (?,?)", (chunk.id, chunk.start_line))
            con.execute("INSERT OR REPLACE INTO meta(path,sha256,model,signature) VALUES (?,?,?,?)",
                        (rel, digest, index_model, signature))
            changed += 1
            chunk_count += len(note_chunks)
        for rel in set(known) - seen:
            con.execute("DELETE FROM open_callouts WHERE origin=?", (rel,))
            con.execute("DELETE FROM fts WHERE path=?", (rel,)); con.execute("DELETE FROM chunks WHERE path=?", (rel,)); con.execute("DELETE FROM meta WHERE path=?", (rel,))
        con.commit()
        result = {"files": con.execute("SELECT count(*) FROM meta").fetchone()[0],
                  "chunks": con.execute("SELECT count(*) FROM chunks").fetchone()[0],
                  "changed_files": changed, "indexed_chunks": chunk_count,
                  "index": str(index_path(vault))}
        return result
    finally:
        con.close()


def intent(query: str) -> set[str]:
    low, out = query.lower(), set()
    if any(x in low for x in ("current", "now", "planned", "who is", "when is")): out.add("current")
    if any(x in low for x in ("completed", "historical", "previously", "past", "retired", "former")): out.add("historical")
    if any(x in low for x in ("rule", "must", "should", "after", "where do")): out.add("procedure")
    return out


def rrf(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    scores = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            scores[item] = scores.get(item, 0) + 1 / (k + rank)
    return scores


def evidence_units(text: str) -> list[str]:
    """Split a retrieved chunk into compact, readable evidence units."""
    units = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= 700:
            units.append(paragraph)
            continue
        for line in (line.strip() for line in paragraph.splitlines() if line.strip()):
            if len(line) <= 700:
                units.append(line)
            else:
                units.extend(part.strip() for part in
                             re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return units


def _evidence_offsets(text: str, query: str, budget_chars: int) -> list[tuple[int, int]]:
    """Select query-bearing evidence from one chunk inside a hard budget."""
    if len(text) <= budget_chars:
        return [(len(text) - len(text.lstrip()), len(text.rstrip()))] if text.strip() else []
    terms = {token.lower() for token in re.findall(r"[A-Za-z0-9_.-]{3,}", query)
             if token.lower() not in EVIDENCE_STOPWORDS}
    low_query = query.lower()
    if "layer" in low_query or "architecture" in low_query:
        terms.update({"sources", "schema", "synthesis"})
    if "retrieval-first" in low_query or "retrieve-first" in low_query:
        terms.update({"index", "search", "retrieve"})
    if "sqlite" in low_query or "sync" in low_query:
        terms.update({"conflict", "corruption", "database", "replica"})
    units = evidence_units(text)
    scored = []
    for index, unit in enumerate(units):
        low = unit.lower()
        matched = {term for term in terms if term in low}
        score = sum(3 if any(ch.isdigit() for ch in term) else 1 for term in matched)
        score += 2 * sum(1 for term in matched if low.count(term) > 1)
        scored.append((score, len(matched), -len(unit), index))
    order = [item[3] for item in sorted(scored, reverse=True)]
    selected, used = [], 0
    for index in order:
        unit = units[index]
        separator = 2 if selected else 0
        if used + separator + len(unit) <= budget_chars:
            selected.append(index)
            used += separator + len(unit)
        elif not selected:
            selected.append(index)
            used = budget_chars
        if used >= budget_chars * .88:
            break
    selected = set(selected)
    spans = []
    cursor = used = 0
    for index, unit in enumerate(units):
        start = text.index(unit, cursor)
        cursor = start + len(unit)
        if index in selected:
            remaining = budget_chars - used - (2 if spans else 0)
            excerpt = unit[:remaining].rstrip() if remaining > 0 else ""
            if excerpt:
                used += len(excerpt) + (2 if spans else 0)
                spans.append((start, start + len(excerpt)))
    return spans


def compact_evidence(text: str, query: str, budget_chars: int) -> str:
    return "\n\n".join(text[a:b] for a, b in _evidence_offsets(text, query, budget_chars))


def assemble_context(selected: list[tuple], query: str, budget_chars: int) -> tuple[str, list[dict]]:
    """Preserve top-source coverage while compacting each source around the query."""
    if not selected:
        return "", []
    # The embedding prefix repeats the path, title and section. Keep it in the
    # audit manifest instead of charging the answer budget for those twice.
    headers = []
    for _score, _cid, row in selected:
        header = f"=== SOURCE_PATH: {row[0]} ===\nSECTION: {row[1]}\n"
        qualifiers = [f"{key}={value}" for key, value in
                      (("status", row[5]), ("updated", row[6])) if value]
        if qualifiers:
            header += "METADATA: " + ", ".join(qualifiers) + "\n"
        headers.append(header + "\n")
    text_budget = max(220 * len(selected), budget_chars - sum(map(len, headers))
                      - 2 * (len(selected) - 1))
    per_source = max(220, text_budget // len(selected))
    blocks, manifest = [], []
    for (score, cid, row), header in zip(selected, headers):
        remaining = budget_chars - sum(len(item) for item in blocks) - 2 * len(blocks)
        if remaining <= len(header):
            break
        text = row[2]
        spans = _evidence_offsets(text, query, min(per_source, remaining - len(header)))
        block = header + "\n\n".join(text[a:b] for a, b in spans)
        excerpts = []
        for a, b in spans:
            first = row[8] + text.count("\n", 0, a) if len(row) > 8 and row[8] is not None else None
            excerpts.append({"text": text[a:b], "start_line": first,
                             "end_line": first + text.count("\n", a, b) if first is not None else None})
        blocks.append(block)
        manifest.append({"path": row[0], "chunk_id": cid, "score": round(score, 6),
                         "source_class": row[4], "authority": row[7], "chars": len(block),
                         "heading": row[1], "prefix": row[3], "excerpts": excerpts,
                         "status": row[5], "updated": row[6]})
    return "\n\n".join(blocks), manifest


def retrieve(vault: Path, query: str, mode: str = "standard",
             refresh: bool = True, folder: str | None = None) -> dict:
    # Keep ordinary searches current. The incremental build checks file identities, so
    # unchanged vaults are inexpensive while new and edited notes are available
    # immediately without asking the user to remember a separate index command.
    ollama_error = None
    busy = False
    refresh_status = "complete" if refresh else "skipped"
    try:
        refresh_stats = build(vault) if refresh else None
    except OllamaUnavailable as exc:
        # Indexing couldn't embed changed notes, but the lexical ranking below
        # is computed independently - fall back to it instead of crashing.
        refresh_stats = None
        refresh_status = "incomplete"
        ollama_error = exc
    except sqlite3.OperationalError as exc:
        if str(exc) not in {"database is locked", "database table is locked"}:
            raise
        refresh_stats = None
        refresh_status = "incomplete"
        busy = True
    with closing(connect(vault)) as con:
        con.execute("BEGIN")
        result = _retrieve(con, vault, query, mode, folder, refresh_status, refresh_stats, ollama_error)
    if busy:
        result["warnings"].append("Another writer held the index lock during refresh.")
    return result


def _retrieve(con, vault, query, mode, folder, refresh_status, refresh_stats, ollama_error):
    config = load_config(vault)
    cfg = config["context_modes"][mode]
    tokens = re.findall(r"[^\W_]+(?:[_.-][^\W_]+)*", query)
    words = [word for word in tokens if len(word) >= 3] or tokens
    expression = " OR ".join(f'"{w}"' for w in words[:12])
    prefix = (folder or "").replace("\\", "/").strip("/")
    path_filter = " AND substr(path, 1, length(?)) = ?" if prefix else ""
    params = (prefix + "/", prefix + "/") if prefix else ()
    lexical = []
    if expression:
        lexical = [row[0] for row in con.execute(
            "SELECT id FROM fts WHERE fts MATCH ?" + path_filter + " ORDER BY bm25(fts) LIMIT 100",
            (expression, *params))]
    rankings = [lexical]
    if config["retrieval_provider"] == "ollama" and ollama_error is None:
        import numpy as np
        model = f"ollama:{config['embedding_model']}"
        rows = con.execute(
            "SELECT id,vec FROM chunks JOIN meta USING(path) WHERE vec IS NOT NULL AND model=?" + path_filter,
            (model, *params)).fetchall()
        if rows:
            try:
                q = embed(config, ["Instruct: retrieve relevant notes\nQuery: " + query])[0]
            except OllamaUnavailable as exc:
                ollama_error = exc
            else:
                q /= np.linalg.norm(q) + 1e-9
                matrix = np.vstack([np.frombuffer(row[1], dtype=np.float32) for row in rows])
                rankings.append([rows[i][0] for i in np.argsort(-(matrix @ q))[:100]])
    scores, query_intent = rrf(rankings), intent(query)
    ranked = []
    placeholders = ",".join("?" for _ in scores)
    candidates = ()
    if scores:
        candidates = con.execute(
            "SELECT id,path,heading,body,prefix,source_class,status,updated,authority,start_line "
            f"FROM chunks LEFT JOIN chunk_locations USING(id) WHERE id IN ({placeholders})", tuple(scores))
    for cid, *row in candidates:
        base = scores[cid]
        adjust = row[7] * .00035
        if "current" in query_intent and row[4] in {"current", "project", "people"}: adjust += .005
        if "current" in query_intent and row[4] == "core": adjust += .001
        if "current" in query_intent and row[4] == "historical": adjust -= .008
        if "historical" in query_intent and (row[4] == "historical" or row[5] in {"completed", "archived"}):
            adjust += .006
        # A list of links can match an ID exactly while omitting the fact that
        # the surrounding note explains. Prefer its substantive passage.
        if row[1].casefold() in {"sources", "references"} and "[[" in row[2]:
            adjust -= .004
        if "procedure" in query_intent and row[4] == "core": adjust += .008
        ranked.append((base + adjust, cid, row))
    ranked.sort(reverse=True)
    pages, selected = set(), []
    for score, cid, row in ranked:
        if row[0] in pages: continue
        pages.add(row[0]); selected.append((score, cid, row))
        if len(selected) >= cfg["top_k"]: break
    body, manifest = assemble_context(selected[:cfg["chunks"]], query, cfg["budget_chars"])
    provider = config["retrieval_provider"]
    result = {"mode": mode, "provider": provider, "query": query,
              "index_refresh": refresh_stats, "index_refresh_status": refresh_status,
              "context": body,
              "context_chars": len(body), "estimated_tokens": math.ceil(len(body) / 4),
              "results": manifest}
    if ollama_error is not None:
        guidance = ollama_unreachable_guidance(vault, ollama_error.url)
        result["provider"] = "lexical (ollama unreachable, degraded)"
        result["warnings"] = [guidance["summary"] +
                              " Results below are lexical-only. Semantic retrieval "
                              "requires running the whole `retrieve` call on the "
                              "machine where Ollama is reachable - see 'guidance'."]
        result["guidance"] = guidance["guidance"]
    if refresh_status == "incomplete":
        result.setdefault("warnings", []).append(
            "Index refresh did not complete. Cached results may omit new or changed notes "
            "or retain removed notes; verify source files before making current-state claims.")
    for item in attach_callouts(con, manifest, query, EVIDENCE_STOPWORDS):
        links = ", ".join(item["source_paths"]) or item["page"]
        result.setdefault("warnings", []).append(
            f"Open {item['kind']}: {item['claim']} Sources: {links}. Recorded at {item['page']} line {item['line']}.")
    return result
