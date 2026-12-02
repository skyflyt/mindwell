# Releasing Mindwell

Users install the newest tagged GitHub release. The `main` branch is a development
channel and should not be presented as stable.

## Release checklist

From 0.4.6 onward, each new backup stores a SHA-256 manifest. Restore checks the
entire file list and its contents before writing. Older backups remain available
and previews and restores identify them as `legacy_unverified`.

The PR suite runs the fictional retrieval questions in `examples/questions.json`.
Each case checks the expected rank and, where specified, the text actually shown
from the expected source. Use that set for ranking changes. The independent
`examples/held-out.json` corpus is for final validation. Keep both sets' expected
ranks and evidence fixed when comparing a change. Run either set with
`mindwell benchmark VAULT QUESTIONS --check` to see the failing question IDs.

1. Confirm `pyproject.toml` and `mindwell.__version__` match.
2. Run the complete test suite and a clean, non-editable package installation.
3. Review migration notes and update the setup contract when behavior changes.
4. Merge the release-ready changes to `main`.
5. Create and push an annotated tag such as `v0.3.0`.

The release workflow verifies that the tag matches the package version, runs tests,
builds a wheel and source archive, and attaches both to a GitHub release. Do not reuse
or move a published version tag.

Fresh setup agents should inspect the repository contract, resolve the newest release
tag, and install **from a tag checkout** in a user-owned virtual environment:

```bash
git clone https://github.com/skyflyt/mindwell
cd mindwell
git checkout "$(git describe --tags --abbrev=0)"
python3 -m venv .venv
.venv/bin/python -m pip install .
```

This is the agent contract, not the release wheel or source archive — those are
convenience mirrors for humans, and typically require GitHub asset-hosting domains
(`objects.githubusercontent.com`/`codeload.github.com`) beyond `github.com` and PyPI,
which sandboxed and cloud-agent egress allowlists commonly block (see AGENTS.md's
"Sandboxed and cloud agents" section). If no release exists, they must identify `main`
as prerelease and ask before proceeding.
