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
        answer = retrieve(vault, item["q"], mode, refresh=False)
        paths = [row["path"] for row in answer["results"]]
        expected = {path.lower() for path in item["expected_sources"]}
        rank = next((i for i, path in enumerate(paths, 1) if path.lower() in expected), None)
        if rank: reciprocal.append(1 / rank)
        results.append({"id": item["id"], "question": item["q"], "rank": rank,
                        "paths": paths, "context_chars": answer["context_chars"],
                        "milliseconds": round((time.perf_counter() - started) * 1000)})
    return {"questions": len(results),
            "warnings": warnings,
            "refresh_milliseconds": refresh_ms,
            "source_recall_at_k": len(reciprocal) / len(results) if results else None,
            "mean_reciprocal_rank": sum(reciprocal) / len(results) if results else None,
            "results": results}
