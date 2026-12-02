"""Disposable pull request for verifying the required unit-test check."""
import unittest

from mindwell.engine import assemble_context


class MergeGateProbe(unittest.TestCase):
    def test_empty_selection_has_no_sources(self):
        _, sources = assemble_context([], "Who maintains the observatory?", 700)
        self.assertEqual(0, len(sources))
