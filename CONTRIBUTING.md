# Contributing

Use fictional fixtures only. Never contribute personal notes, credentials, company names, internal paths, email addresses, or sanitized copies that retain real metadata.

Every pull request runs the test suite, the repository privacy scan, and a smoke test against a wheel installed in a fresh environment. All three checks must pass against the latest `main` before a pull request can merge into it.

```bash
python -m pip install -e ".[semantic]"
python -m unittest discover -s tests
python scripts/privacy_scan.py .
```

Architecture changes should include benchmark evidence. A retrieval change is not an improvement merely because one example looks better.
