import json
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mindwell import benchmark, engine, scaffold, updater
from mindwell.config import DEFAULT_CONFIG
from mindwell.fsio import io_path


class RetrievalWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # An excluded directory outside the selected vault is not an exclusion
        # inside it. Only the subtree named by the user defines the scan.
        self.vault = self.root / "_lint" / "vault"
        self.vault.mkdir(parents=True)
        env = patch.dict(os.environ, {"MINDWELL_INDEX": str(self.root / "index.db"),
                                      "MINDWELL_BACKUPS": str(self.root / "backups")})
        env.start()
        self.addCleanup(env.stop)

    def note(self, rel, body):
        path = self.vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def test_interrupted_rebuild_and_incremental_scan_keep_last_snapshot(self):
        a = self.note("a.md", "original")
        b = self.note("b.md", "original")
        engine.build(self.vault)
        a.write_text("replacement", encoding="utf-8")
        def partial_scan(*_):
            yield a
            raise PermissionError("second directory unavailable")
        for full in (False, True):
            with self.subTest(full=full), patch.object(engine, "note_paths", partial_scan):
                with self.assertRaises(PermissionError):
                    engine.build(self.vault, rebuild=full)
                result = engine.retrieve(self.vault, "original", refresh=False)
                self.assertEqual({a.name, b.name}, {r["path"] for r in result["results"]})
                self.assertFalse(engine.retrieve(self.vault, "replacement", refresh=False)["results"])
        engine.build(self.vault)
        self.assertTrue(engine.retrieve(self.vault, "replacement", refresh=False)["results"])

    def test_folder_short_unicode_and_no_tokens(self):
        self.note("topics/a_b/one.md", "AI café español")
        self.note("topics/axb/two.md", "AI café español")
        self.note("node_modules/ignore.md", "AI café español")
        engine.build(self.vault)
        for word in ("AI", "café", "español"):
            result = engine.retrieve(self.vault, word, folder="topics\\a_b/", refresh=False)
            self.assertEqual(["topics/a_b/one.md"], [r["path"] for r in result["results"]])
        self.assertEqual([], engine.retrieve(self.vault, "?!", refresh=False)["results"])
        self.assertEqual(2, len(engine.retrieve(self.vault, "AI", refresh=False)["results"]))

    def test_warm_lookup_and_full_audit(self):
        paths = [self.note(f"records/n{i}.md", "sunstone") for i in range(600)]
        engine.build(self.vault)
        opened = []
        read = Path.read_text
        def count(path, *args, **kwargs):
            if path.suffix == ".md":
                opened.append(path)
            return read(path, *args, **kwargs)
        with patch.object(Path, "read_text", count):
            engine.retrieve(self.vault, "sunstone")
            self.assertEqual(0, len(opened))
            engine.build(self.vault, verify_content=True)
            self.assertEqual(600, len(opened))
        original = paths[0].stat()
        paths[0].write_text("moonrock", encoding="utf-8")
        os.utime(paths[0], ns=(original.st_atime_ns, original.st_mtime_ns))
        paths[1].rename(self.vault / "moved.md")
        paths[2].unlink()
        self.note("new.md", "moonrock")
        result = engine.retrieve(self.vault, "moonrock")
        self.assertEqual({"records/n0.md", "new.md"}, {r["path"] for r in result["results"]})
        with engine.connect(self.vault) as con:
            indexed = {row[0] for row in con.execute("SELECT path FROM meta")}
        con.close()
        self.assertIn("moved.md", indexed)
        self.assertFalse({"records/n1.md", "records/n2.md"} & indexed)

    def test_open_conflict_is_scoped_to_claim_and_disappears_on_resolution(self):
        self.note("notes/wharf.md", "The harbor ferry cutoff is noon. Uniform jackets are blue.")
        self.note("notes/pier.md", "The harbor ferry cutoff is dusk.")
        record = self.note("wiki/decisions.md", "> [!contradiction] Ferry cutoff\n"
                           "> claim: The harbor ferry cutoff is disputed.\n"
                           "> sources: [[notes/wharf|Wharf]]; [[notes/pier.md#Schedule]]\n> status: open\n")
        answer = engine.retrieve(self.vault, "harbor ferry cutoff", folder="notes")
        self.assertEqual(1, len(answer["warnings"]))
        for row in answer["results"]:
            issue, = row["uncertainties"]
            self.assertEqual(["notes/wharf.md", "notes/pier.md"], issue["source_paths"])
            self.assertEqual(("wiki/decisions.md", 1), (issue["page"], issue["line"]))
        self.assertNotIn("warnings", engine.retrieve(self.vault, "uniform jackets", folder="notes"))
        original = record.read_text()
        record.write_text(original.replace("status: open", "status: resolved"))
        self.assertNotIn("warnings", engine.retrieve(self.vault, "harbor ferry cutoff"))
        record.write_text(original)
        engine.build(self.vault)
        record.unlink()
        self.assertNotIn("warnings", engine.retrieve(self.vault, "harbor ferry cutoff"))

    def test_chunks_bound_overlap_and_preserve_section_evidence(self):
        path = self.vault / "example.md"
        settings = dict(DEFAULT_CONFIG, chunk_target_chars=20, chunk_max_chars=25, chunk_overlap_chars=5)
        paragraph = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 3
        result = engine.chunks_for(self.vault, path, "# First\n\n" + paragraph + "\n\n## Second\n\nshort", settings)
        first = [c.body for c in result if c.heading == "First"]
        self.assertTrue(all(len(c.body) <= 25 for c in result))
        self.assertEqual("# First\n\n" + paragraph, first[0] + "".join(c[5:] for c in first[1:]))
        self.assertEqual("## Second\n\nshort", result[-1].body)
        with self.assertRaises(ValueError):
            engine.chunks_for(self.vault, path, paragraph, dict(settings, chunk_overlap_chars=25))

    def test_long_note_path_round_trips_as_a_relative_citation(self):
        relative = "p" * 110 + "/" + "n" * 115 + ".md"
        path = self.vault / relative
        io_path(path.parent).mkdir(parents=True)
        io_path(path).write_text("sapphire", encoding="utf-8")
        self.addCleanup(io_path(path).unlink)
        result = engine.retrieve(self.vault, "sapphire")
        self.assertEqual([relative], [r["path"] for r in result["results"]])

    def test_change_to_chunk_settings_reindexes_an_unchanged_note(self):
        self.note("a.md", "pine " * 50)
        original = engine.build(self.vault)
        self.note("config/mindwell.json", json.dumps({"chunk_target_chars": 40,
                  "chunk_max_chars": 60, "chunk_overlap_chars": 10}))
        changed = engine.build(self.vault)
        self.assertEqual(1, changed["changed_files"])
        self.assertGreater(changed["chunks"], original["chunks"])
        self.assertEqual(0, engine.build(self.vault)["changed_files"])

    def test_incomplete_embedding_batch_preserves_previous_index(self):
        self.note("a.md", "violet")
        engine.build(self.vault)
        self.note("config/mindwell.json", '{"retrieval_provider": "ollama"}')
        with patch.object(engine.urllib.request, "urlopen", return_value=io.BytesIO(b'{"embeddings":[]}')):
            with self.assertRaises(engine.OllamaUnavailable):
                engine.build(self.vault, rebuild=True)
        self.note("config/mindwell.json", '{"retrieval_provider": "lexical"}')
        self.assertTrue(engine.retrieve(self.vault, "violet", refresh=False)["results"])

    def test_benchmark_refreshes_once_and_handles_an_empty_question_set(self):
        self.note("check.md", "The shuttle departs Monday.")
        wrong = self.root / "negative.json"
        wrong.write_text(json.dumps({"questions": [{"id": "wrong-day", "q": "shuttle departs",
                         "expected_sources": ["check.md"], "required_evidence": ["Sunday"]}]}))
        report = benchmark.run(self.vault, wrong)
        self.assertEqual(["wrong-day"], report["regressions"])
        self.assertEqual(1, report["results"][0]["rank"])
        self.note("a.md", "opal")
        questions = self.root / "questions.json"
        item = {"id": "sample", "q": "opal", "expected_sources": ["a.md"]}
        questions.write_text(json.dumps({"questions": [item, item]}), encoding="utf-8")
        with patch.object(benchmark, "build", wraps=engine.build) as refresh:
            result = benchmark.run(self.vault, questions)
        refresh.assert_called_once_with(self.vault)
        self.assertEqual(1, result["mean_reciprocal_rank"])
        questions.write_text('{"questions": []}', encoding="utf-8")
        self.assertIsNone(benchmark.run(self.vault, questions)["source_recall_at_k"])

    def test_upgrade_preview_matches_missing_plan_and_reports_index_failure(self):
        scaffold.init_vault(self.vault, automations="core")
        plan = self.vault / "automations" / "plan.json"
        plan.unlink()
        preview = scaffold.upgrade_vault(self.vault, dry_run=True)
        self.assertIn("automations/plan.json", preview["files"]["created"])
        self.assertFalse(plan.exists())
        with patch.object(engine, "build", side_effect=engine.OllamaUnavailable("local", "offline")):
            result = scaffold.upgrade_vault(self.vault)
        self.assertFalse(result["ok"])
        self.assertFalse(result["index"]["ok"])
        self.assertEqual(preview["files"]["created"], result["files"]["created"])
        self.assertTrue(plan.is_file())

    def test_update_propagates_child_exit_status(self):
        child = subprocess.CompletedProcess([], 1, stdout='{"ok":true}', stderr="")
        with patch.object(updater, "_run", return_value=child):
            self.assertEqual({"ok": False, "exit_code": 1}, updater.run_vault_upgrade(self.vault, False))
