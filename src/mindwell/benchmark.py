from __future__ import annotations

import json
import time
from pathlib import Path

from .engine import OllamaUnavailable, build, retrieve


def run(vault: Path, question_file: Path, mode: str = "standard") -> dict:
    questions = json.loads(question_file.read_text(encoding="utf-8"))["questions"]
    results, reciprocal = [], []
    started = time.perf_counter()
    warnings = []
    if questions:
        try:
            build(vault)
        except OllamaUnavailable:
            warnings.append("Index refresh failed. Scores use the previously committed index.")
    refresh_ms = round((time.perf_counter() - started) * 1000)
    for item in questions:
        started = time.perf_counter()
        answer = retrieve(vault, item["q"], mode, refresh=False, folder=item.get("folder"))
        paths = [row["path"] for row in answer["results"]]
        expected = {path.lower() for path in item["expected_sources"]}
        rank = next((i for i, path in enumerate(paths, 1) if path.lower() in expected), None)
        if rank: reciprocal.append(1 / rank)
        failures = []
        if expected and (rank is None or rank > item.get("max_rank", len(paths))):
            failures.append(f"expected source by rank {item.get('max_rank', 'k')}, got {rank}")
        if not expected and paths:
            failures.append("expected no results")
        excerpts = [excerpt["text"].casefold() for r in answer["results"] if r["path"].lower() in expected
                    for excerpt in r.get("excerpts", [])]
        for phrase in item.get("required_evidence", []):
            if not any(phrase.casefold() in excerpt for excerpt in excerpts):
                failures.append(f"missing evidence: {phrase}")
        results.append({"id": item["id"], "question": item["q"], "rank": rank, "failures": failures,
                        "paths": paths, "context_chars": answer["context_chars"],
                        "milliseconds": round((time.perf_counter() - started) * 1000)})
    answerable = sum(bool(q["expected_sources"]) for q in questions)
    return {"questions": len(results), "regressions": [r["id"] for r in results if r["failures"]],
            "warnings": warnings,
            "refresh_milliseconds": refresh_ms,
            "source_recall_at_k": len(reciprocal) / answerable if answerable else None,
            "mean_reciprocal_rank": sum(reciprocal) / answerable if answerable else None,
            "results": results}
