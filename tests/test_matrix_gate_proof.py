import os
import sys
import unittest


class RequiredMatrixProof(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt" and sys.version_info[:2] == (3, 10), "Windows floor only")
    def test_deliberate_failure(self):
        self.fail("Controlled negative check on Windows Python 3.10")
