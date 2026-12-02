"""Fictional passage-coverage fixtures; no answer-model accuracy claims."""
import unittest

from pathlib import Path
from mindwell.config import DEFAULT_CONFIG
from mindwell.engine import assemble_context, chunks_for


class EvidenceBudgetTests(unittest.TestCase):
    def selected(self, count=5):
        selected = []
        for index in range(count):
            path = f"wiki/projects/regional-observatory-{index}-maintenance-bulletin.md"
            heading = f"Regional observatory {index} maintenance bulletin ownership and delivery"
            prefix = f"Vault note: {path}. Title: {heading}. Section: {heading}."
            body = (f"The observatory {index} maintenance bulletin recipient is Morgan Example-{index}. "
                    "The delivery coordinator is a separate role and does not receive this bulletin.\n\n"
                    + "Unrelated history. " * 100)
            row = (path, heading, body, prefix, "project", "active", "2024-01-02", 5)
            selected.append((.05, f"chunk-{index}", row))
        return selected

    def test_all_five_recipient_facts_fit_standard_budget(self):
        selected = self.selected()
        context, manifest = assemble_context(
            selected, "Who is the observatory maintenance bulletin recipient?", 2500)
        self.assertLessEqual(len(context), 2500)
        self.assertEqual(5, len(manifest))
        for index in range(5):
            self.assertIn(f"Morgan Example-{index}", context)
        self.assertNotIn("Vault note:", context)
        self.assertEqual(selected[0][2][3], manifest[0]["prefix"])

    def test_historical_status_and_date_remain_in_answer_context(self):
        selected = self.selected(1)
        row = list(selected[0][2])
        row[5] = "historical"
        selected[0] = (.05, "chunk-0", tuple(row))
        context, manifest = assemble_context(selected, "Who receives the bulletin?", 700)
        self.assertIn("status=historical", context)
        self.assertIn("updated=2024-01-02", context)
        self.assertEqual("historical", manifest[0]["status"])

    def test_empty_selection(self):
        self.assertEqual(("", []), assemble_context([], "Any evidence?", 2500))

    def test_disjoint_excerpts_and_repeated_headings_point_to_original_lines(self):
        note = ("---\nstatus: current\n---\n\n# Log\nFirst section.\n\n# Log\n\n"
                "Amber shuttle opens Monday.\n\n\n" + "Routine. " * 64 +
                "\n\nAmber shuttle closes Friday.\n")
        chunk = chunks_for(Path("."), Path("record.md"), note, DEFAULT_CONFIG)[-1]
        row = ("record.md", chunk.heading, chunk.body, chunk.prefix, "source", "", "", 2, chunk.start_line)
        for budget in (135, 76):
            context, manifest = assemble_context([(1, chunk.id, row)], "Amber shuttle", budget)
            spans = manifest[0]["excerpts"]
            self.assertTrue(spans)
            lines = note.splitlines()
            for e in spans:
                self.assertIn(e["text"], "\n".join(lines[e["start_line"]-1:e["end_line"]]))
                self.assertIn(e["text"], context)
            if budget == 135:
                self.assertTrue({10, 15}.issubset({e["start_line"] for e in spans}))
