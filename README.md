# Mindwell

![Mindwell mascot](assets/mindwell-mascot-concept.png)

Mindwell gives an AI agent a durable second brain built from ordinary Markdown files.
Your notes stay readable and portable. Mindwell preserves sources, maintains cited
synthesis, tracks current state, and retrieves a small amount of relevant context for
each question.

```text
your notes ──► preserved sources ──► cited synthesis ──► current state
                    │                     │                   │
                    └──────── token-budgeted retrieval ◄─────┘
```

Mindwell works with coding agents and folder-capable AI workspaces. Obsidian is
optional. Lexical search runs on a standard laptop without an API key or model
download.

## Fastest setup: give this repository to an agent

Create a new coding-agent task and paste the prompt below. Replace `<VAULT_PATH>` with
the folder you want to use, such as `C:\Users\yourname\Documents\MySecondBrain` or
`~/Documents/MySecondBrain`.

```text
Set up the latest tagged Mindwell release from https://github.com/skyflyt/mindwell at
<VAULT_PATH>. Read AGENTS.md and BOOTSTRAP.md before acting. Inspect this computer and
the destination, then choose the appropriate setup track with `mindwell recommend`.
Use folders owned by my user account. Do not request administrator rights, weaken
security controls, or modify an existing vault without showing me the proposed
changes and getting approval. Use local lexical retrieval unless I request semantic
retrieval. Build the index, run the doctor, verify one grounded query, and show me how
to open the vault in a folder-capable AI workspace.
```

The setup agent handles these decisions:

| Destination | Setup track | Retrieval |
| --- | --- | --- |
| New folder | Personal operations | Local lexical search |
| Existing Markdown or Obsidian vault | Non-destructive existing-vault setup | Local lexical search |
| Custom framework requested by the user | Basic framework | Local lexical search |

The agent enables Ollama semantic retrieval only when you request it and a working
local Ollama installation is available.

## What setup creates

The personal-operations profile includes:

- agent, user, memory, and source-preservation rules;
- daily notes, projects, meetings, people, clippings, weekly reviews, and a cited wiki;
- a ten-second folder check in `START-HERE.md`;
- recipes for weekly reports, batch Excel analysis, and content-based PDF splitting;
- optional schedules for weekday startup, weekly review, memory maintenance, and
  health checks.

### Advanced opt-in: private external workspaces

This feature is disabled and unmentioned during ordinary setup. Setup agents must not
ask users about it, recommend it, or enable it unless the user explicitly requests a
separate boundary for sensitive material.

After that explicit request, add `--private-workspaces` during initialization.
Mindwell creates an alias-only registry and a handling recipe. Locations are never
persisted: the user must provide the private workspace location again for every task,
and its content and durable memory stay outside the main vault and retrieval index.

The secure location can use any storage mechanism that appears as an ordinary folder
after the user unlocks or mounts it. Common choices include:

| Approach | Examples | Operational behavior |
| --- | --- | --- |
| Protected cloud folder | [OneDrive Personal Vault](https://support.microsoft.com/en-us/onedrive/how-onedrive-safeguards-your-data-in-the-cloud) | The provider handles additional authentication and automatic locking. |
| Client-side encrypted directory | [Cryptomator](https://docs.cryptomator.org/security/architecture/) | Unlock the encrypted vault to expose a temporary virtual drive or folder. |
| Encrypted container or volume | [VeraCrypt](https://veracrypt.io/en/Creating%20New%20Volumes.html), a BitLocker-protected drive, or an encrypted APFS volume | Mount or unlock the volume only when access is needed. |
| Encrypted device storage | [BitLocker](https://support.microsoft.com/en-us/windows/security/encryption/bitlocker-overview) or [FileVault](https://support.apple.com/guide/mac-help/protect-data-on-your-mac-with-filevault-mh11785/mac) combined with a separate restricted folder | Protects data at rest; access while the device is unlocked still depends on the operating-system account and folder permissions. |

Mindwell treats these choices the same operationally: the user unlocks the secure
location, supplies its current path for that task, and Mindwell accesses only the
approved scope without saving the path. Their security guarantees differ, so users
should choose based on their device, sync, backup, recovery, and threat model.

```powershell
mindwell init "$HOME\Documents\MySecondBrain" --profile personal-ops --private-workspaces
```

Mindwell stores its SQLite search index in the current user's cache, outside the
vault. OneDrive, Dropbox, and iCloud should never sync a live search database.

### Vaults in synced folders

A vault can live in OneDrive, Dropbox, or iCloud, and for one person on one
machine that is usually fine. Know the failure mode before you rely on it.

Sync clients resolve a concurrent write by **renaming one side** rather than
merging it or raising an error. OneDrive appends the machine name and keeps both
copies. So when something writes a note while the sync client is uploading that
same path, the write can land in a renamed copy while the original filename
keeps the older content. The write reports success. Nothing raises an error.

That is survivable when you are editing by hand, because you see the duplicate
file appear. It is not survivable for unattended runs: a scheduled task can
finish, report success, and leave none of its output under the names anything
else reads. The risk rises sharply as soon as more than one writer exists - two
machines, or an agent and a person working at the same time.

If you run scheduled or unattended tasks against your vault, prefer a plain
local folder and get durability from backups or a git remote instead of a sync
client. If your vault is already in a synced folder and you are the only writer,
you are probably fine - just revisit the decision before you add a second
machine or your first unattended task.

### Multi-machine and multi-agent vaults

If you use your vault from more than one computer, or let scheduled tasks write
to it while you work, a sync client is the wrong tool for the job. It cannot
arbitrate two writers, so it silently picks one. Git cannot arbitrate either -
but it fails **visibly**, which is the property you actually need.

The pattern:

1. Keep the vault in a plain local folder and make it a git repository.
2. Give it a remote. Anything works: a private repository on a hosted service, a
   self-hosted Forgejo or Gitea instance, or a bare repo on a home server reached
   over SSH.
3. **Pull at the start of every session, push at the end.** Put that instruction
   in the agent file your agent reads first, rather than trusting anyone to
   remember it. An agent has no memory between sessions; a rule that is not
   written where it looks on wake will not happen.

```bash
# session start
git -C "$VAULT" fetch origin
git -C "$VAULT" rebase origin/main

# session end - commit only the paths this session wrote
git -C "$VAULT" add daily/2026-01-15.md wiki/topic-this-session-edited.md
git -C "$VAULT" commit -m "what this session did" -- daily/2026-01-15.md wiki/topic-this-session-edited.md
git -C "$VAULT" push
```

Two details in those commands are load-bearing, and both were learned the
expensive way - the "Two sessions, one machine" section below explains them.
The pull is a fetch plus a rebase onto the remote-tracking ref, rather than a
`git pull` that rebases onto `FETCH_HEAD`. Both staging and committing name
the session's paths. A bare `git commit` includes other sessions' staged files
even when your own `git add` named only your paths. Coordinate ownership when
two sessions need to edit the same file; path scoping cannot separate their edits.
If exactly one session or person touches the vault at a time, `git pull
--rebase --autostash` and `git add -A` behave fine; the moment a second
concurrent writer exists they stop being safe, and you rarely get to schedule
that moment.

Three rules matter more than the commands:

- **A conflict is a stop, not a merge.** Abort the rebase, leave the vault
  exactly as it was, and tell the human. An agent auto-resolving a conflict
  inside prose notes is worse than the conflict.
- **Offline is a warning, not a failure.** A laptop off the network should say
  "continuing on local state, it may be stale" and carry on, not refuse to run.
- **Unattended runs push too.** Otherwise a scheduled task's output sits on one
  machine until somebody happens to notice.

### Two sessions, one machine, one repository

Concurrent sessions on the same machine share one index and one working tree,
and two convenient git habits turn that from crowded into destructive:

- **`git add -A` commits work you did not author.** On one measured evening,
  the first of two concurrent sessions to close swept the other session's
  half-finished files into its own commit, under its own message. Nothing was
  lost - but the history now claims authorship that never happened, and it
  recurs on every overlap. Commit named paths (`git commit -- <paths>` ignores
  the rest of the index, so a neighbour's staged work stays staged). If a
  script does the committing, make an unscoped commit an **error** - not a
  default, and not a warning, because a warning leaves every existing call
  site quietly wrong.
- **`--autostash` checks the working tree out from under the other writer.**
  Stashing a concurrent session's in-progress files to make your own rebase
  convenient trades their working tree for your push. Push first and reconcile
  only if the remote rejects the push - with `--no-autostash`, and if a
  neighbour's dirty tree blocks the rebase, decline, keep your commit in local
  history, and let the next push carry it. **Unpushed is recoverable; a
  clobbered working tree is not.**

A third failure needs no writes at all: two sessions merely *pulling* at the
same time. `git pull` rebases onto whatever `FETCH_HEAD` names, and
`FETCH_HEAD` is not written atomically - concurrent fetches in one repository
leave multiple for-merge lines in it, and the pull then refuses with `fatal:
Cannot rebase onto multiple branches`. Measured in a throwaway repo: six
concurrent fetches corrupted `FETCH_HEAD` for this purpose in 40 of 40 rounds,
and four concurrent pulls hard-failed 24 of 24 times. Overlap makes this the
normal outcome, not a rare race - and if your agent treats a failed
session-opening pull as "stop and alert the human", a pure timing accident
halts an unattended run.

Three layers close it, and the order matters:

1. **Structural.** Fetch and rebase as separate commands, rebasing onto the
   remote-tracking ref (`origin/main`) - a single ref updated under git's own
   lock, which cannot name "multiple branches" no matter who else is
   fetching. This layer must hold even when the other two are unavailable.
2. **Serialisation.** A machine-local lock around sync operations. Keep it
   machine-local: a lock file *inside* the synced repository is a lock
   carried by an eventually-consistent transport, which is no lock at all.
   If the lock cannot be acquired promptly, proceed unserialised and say so -
   blocking a session start behind another session's sync is worse than the
   race that layer 1 already survives.
3. **Bounded retry, from a named list.** Retry at most a few times, only for
   errors you have specifically identified as transient (the multi-branch
   `FETCH_HEAD` shape, a held ref lock), only from a state verified free of a
   half-finished rebase, and log why each retry qualified. Never retry a
   merge conflict. A blanket retry converts a real fault into an intermittent
   one, which is strictly worse - and a "transient" error that survives three
   attempts is a fault wearing a transient's face.

### If a timer runs the sync

Session-scoped pulls and pushes stay safe because nothing else has the vault
mid-write when they run. The failure surface changes the day you hand the sync
to a scheduled task on a short timer. One measured day produced five
collisions between a sync timer and a working agent: the timer committed
half-written trees, and one pull that fired mid-edit left the repository in an
unfinished rebase and checked the working tree out from under the agent, which
lost its whole run. `pull --rebase --autostash` is the one command here that
can leave the repo unusable when interrupted, so a timer has to earn the right
to run it.

Four guards close this off. Each exists because the bare timer failed without
it:

- **A hold file.** A session touches an agreed marker (say
  `.vault-sync-hold`) before long multi-file edits and deletes it at close.
  The timer stands down while the marker exists and ignores it past a fixed
  age, so a crashed session cannot wedge the timer.
- **A quiescence check.** If any changed file was written in the last two
  minutes, the timer skips that cycle. This is the backstop for the session
  that forgot the hold file.
- **Push first, reconcile on rejection.** The timer pushes, and pulls only
  when the remote rejects the push. The rebase then runs when the history
  demands it instead of every cycle.
- **Count consecutive offline warnings.** "Offline is a warning" is right for
  a laptop off the network and wrong for a remote that died on Tuesday. A
  remote that only ever warns is a silent failure with better manners; after
  about four consecutive warnings, raise something a human will see.

One structural rule rides along: **a code project inside the vault gets its
own git repository, and the vault ignores its path.** A notes timer that
commits whatever it finds will sooner or later commit a half-written source
tree. That is how one interrupted rebase cost an agent its run.

**What this does and does not solve.** It converts a *cross-machine* collision
from a silent overwrite into a visible merge conflict. That is a better failure
mode, not the absence of failure. It does nothing about two agents writing the
same file on the *same* machine at the same time - no arrangement of git fixes
that. If you reach that point you need a single writer that owns the files, not
a smarter sync; [docs/multi-writer.md](docs/multi-writer.md) covers that
layer.

## Requirements

- Python 3.10 or newer
- SQLite with FTS5, included with standard Python builds
- Write access to the selected vault and the current user's cache
- Git and access to `pypi.org`/`files.pythonhosted.org` (the clone-and-install path
  below), or a browser to fetch the [latest release](https://github.com/skyflyt/mindwell/releases/latest)

The clone-and-install path needs only `github.com` plus PyPI egress, which is what
most sandboxed or cloud-agent environments allow by default — see
[Sandboxed and cloud agents](#sandboxed-and-cloud-agents).

Mindwell does not require administrator rights when those prerequisites are already
available. On a managed computer, do not change execution policy or disable security
controls. Ask IT to provide a missing or blocked prerequisite.

## Manual setup

Clone the repository and check out the latest tagged release, then open a terminal in
that checkout. This is the canonical install path — it needs only `github.com` and
PyPI egress, so it also works in sandboxed and cloud-agent environments with a
restricted egress allowlist. A downloaded release wheel or ZIP is a convenience for
humans, not a requirement; it commonly needs additional GitHub asset hosts
(`objects.githubusercontent.com`/`codeload.github.com`) that stricter allowlists block.

Put the checkout and its virtual environment in a plain local folder — **never inside
OneDrive, Dropbox, or iCloud**. On many Windows machines `Documents` and `Desktop`
are cloud-synced; a clone plus venv is thousands of small files that a sync client
will immediately try to upload. Your vault may live in a synced folder, with the
caveats in [Vaults in synced folders](#vaults-in-synced-folders); the Mindwell
checkout and venv should not (`%LOCALAPPDATA%\mindwell-src` or `~/mindwell-src` are
good homes).

### Windows PowerShell

```powershell
git clone https://github.com/skyflyt/mindwell
cd mindwell
git checkout (git describe --tags --abbrev=0)  # latest tagged release
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install .
.venv\Scripts\mindwell.exe recommend "$HOME\Documents\MySecondBrain"
.venv\Scripts\mindwell.exe init "$HOME\Documents\MySecondBrain" --profile personal-ops --automations core --timezone local
.venv\Scripts\mindwell.exe index "$HOME\Documents\MySecondBrain"
.venv\Scripts\mindwell.exe doctor "$HOME\Documents\MySecondBrain"
```

### macOS or Linux

```bash
git clone https://github.com/skyflyt/mindwell
cd mindwell
git checkout "$(git describe --tags --abbrev=0)"   # latest tagged release
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/mindwell recommend ~/Documents/MySecondBrain
.venv/bin/mindwell init ~/Documents/MySecondBrain --profile personal-ops --automations core --timezone local
.venv/bin/mindwell index ~/Documents/MySecondBrain
.venv/bin/mindwell doctor ~/Documents/MySecondBrain
```

The recommendation command prints an exact plan. Review that plan instead of copying
the example `init` command when the destination already contains files.

You do not need to activate the virtual environment. Call its executables directly.
After a normal installation, Mindwell does not depend on the cloned source folder.

A downloaded release wheel or source archive works the same way (`pip install
mindwell_framework-<version>-py3-none-any.whl` or extract-then-`pip install .`) and
remains a supported alternative — just not the one to reach for when egress is
restricted.

## Existing vaults

Back up an existing vault before adding Mindwell. The setup agent must inspect the
current identity files, memory, folder structure, and rules before it writes. It must
show the proposed additions and preserve source notes.

Start with:

```bash
mindwell recommend "<VAULT_PATH>"
```

Mindwell recognizes compatibility files from earlier versions, including `LOBY.md`,
`config/loby.json`, and `LOBY_INDEX`. See [the migration guide](docs/migration.md) for
the full non-destructive workflow.

## Sandboxed and cloud agents

Running the setup prompt from inside a sandboxed or cloud-agent shell (Cowork, Claude
Code cloud agents, CI, or any environment isolated from your own computer) is a
first-class, supported way to use Mindwell — not a workaround. The recommended split
of labor:

- **The sandbox owns lexical retrieval.** It is zero-dependency and works with no
  network access beyond the install step, exactly as documented above.
- **Your own computer owns anything Ollama-bound.** `mindwell retrieve` embeds the
  *query itself* on every call, not just the indexed notes, so semantic retrieval
  needs Ollama reachable for the entire `retrieve` call, every time — not just once
  at index time. `localhost` inside a sandbox is the sandbox, not your computer, so
  semantic retrieval cannot run there unless you deliberately expose Ollama on a
  network path the sandbox can reach (see the security caveat under
  [Optional Ollama retrieval](#optional-ollama-retrieval)).

Pass `--environment sandbox` to `mindwell init` so `config/installation.json` records
that context; the weekly health-check automation and `mindwell doctor` use it to tell
an expected "Ollama unreachable" or "index rebuilt" state apart from a real failure.
When Ollama is configured but unreachable, `doctor`/`recommend` return a `guidance`
field with the exact commands to run natively — present those to the user for
approval rather than trying to make semantic retrieval work inside the sandbox.

## Scheduled work

Mindwell writes proposed schedules to `automations/plan.json`. That file remains the
source of truth. A scheduler-capable agent reads the plan, shows you each task, and
asks before registering anything.

Scheduled prompts create notes or drafts inside the vault. They do not send messages
or change external systems. Each recurring prompt creates a run stamp before work so
a retry does not duplicate the output.

Open `automations/REGISTER-WITH-YOUR-AGENT.md` after setup to review and register the
plan. Products without a scheduler can run the same prompts by hand.

## Retrieval

Each result includes the text of its displayed excerpts and their one-based source
line ranges. Separated passages retain separate ranges. Run a normal refresh to
populate line information for an older index.

An open `[!contradiction]` or `[!gap]` on a wiki page can name source notes in
its `sources` field with vault-relative wikilinks. When the query and its
returned evidence match that claim, the result includes the callout, its origin
line and the linked sources. Mark it resolved and the next refresh clears it.

Ordinary refreshes check file metadata before opening a note. To audit content
after a file-system restore or sync, run `mindwell index PATH --verify-content`.

Mindwell refreshes the local index before each search. New and edited notes appear in
results without a separate maintenance command.

| Mode | Sources | Context budget | Use |
| --- | ---: | ---: | --- |
| quick | 2 | 1,600 characters | IDs, names, and simple facts |
| standard | 5 | 2,500 characters | Ordinary grounded work |
| deep | 6 | 5,000 characters | Synthesis and contradiction research |

Example:

```bash
mindwell retrieve "<VAULT_PATH>" "What are the current project risks?" --mode standard --explain
```

Use `--folder projects/active` to search one folder and its descendants.
The folder limit applies before Mindwell selects the top matches.
Search accepts short identifiers and words such as `AI` and `café`.

Readers see a complete index snapshot throughout a refresh. If a rebuild
stops midway, the previous snapshot remains available. The first refresh of
an older index regenerates chunks to record section boundaries and chunk sizes.

### Where the index lives

The SQLite search index lives outside the vault, under the current user's cache
(`%LOCALAPPDATA%\mindwell` on Windows, `~/.cache/mindwell` or `$XDG_CACHE_HOME` on
macOS/Linux) by default, keyed to the vault's path. Set `MINDWELL_INDEX` (or the
legacy `LOBY_INDEX`) to point it at a different, persistent, **not cloud-synced**
location — useful for a sandbox with its own durable scratch volume. Never point it
at a folder that OneDrive, Dropbox, or iCloud syncs: a live WAL-mode SQLite database
in a synced folder is a known corruption generator, which is also why a vault-local
index is intentionally not offered as an option.

In an ephemeral sandbox with no durable volume, the index simply rebuilds on the
first `retrieve` call each session — `build()` reports `changed_files`/`indexed_chunks`
so you can see the (usually seconds-long, lexical-only) rebuild cost. This is expected
behavior, not breakage.

`MINDWELL_CACHE` relocates the whole cache directory (per-vault indexes and
pre-upgrade backups together) instead of one index file; `MINDWELL_BACKUPS`
relocates just the backup side. The same not-cloud-synced rule applies to all of
them.

### Optional Ollama retrieval

Ollama adds local semantic search. Install it only when the computer has enough memory
and storage and local policy allows it, and only run these commands on the machine
where Ollama itself is installed — see
[Sandboxed and cloud agents](#sandboxed-and-cloud-agents) for why that matters.

```bash
python -m pip install ".[semantic]"
ollama pull qwen3-embedding:0.6b
mindwell configure "<VAULT_PATH>" --provider ollama
mindwell index "<VAULT_PATH>" --rebuild
mindwell doctor "<VAULT_PATH>"
```

The Ollama endpoint defaults to `http://localhost:11434` and is configurable two ways:
the `ollama_url` key in `config/mindwell.json`, or the `MINDWELL_OLLAMA_URL`
environment variable (also accepts the legacy `LOBY_OLLAMA_URL`), which always wins.
Ollama has no built-in authentication, so only point `ollama_url` at a non-localhost
address (a Tailscale address, an SSH tunnel, a LAN IP) that you control and trust —
anything that can reach it can use it as if it were their own.

If Ollama is unreachable when `mindwell index` or `mindwell retrieve` runs, Mindwell
does not crash: `retrieve` degrades to the lexical ranking it already computed and
adds a plain-language `warnings`/`guidance` explanation to its JSON result instead of
a stack trace; `index` reports a clean one-line error with the same guidance rather
than an unhandled `OSError`. `mindwell doctor` and `mindwell recommend --prefer-semantic`
surface the same guidance, including the exact native commands to fix it, whenever
Ollama is configured but unreachable.

Return to lexical search at any time:

```bash
mindwell configure "<VAULT_PATH>" --provider lexical
mindwell index "<VAULT_PATH>" --rebuild
```

## How Mindwell protects source material

- Agents do not rewrite source notes to fit the wiki.
- Wiki claims retain visible source paths.
- Current-state pages rank above old evidence for current questions.
- Contradictions stay open until evidence resolves them.
- Local locks, shared leases, and committed hashes reject stale synced replicas.
- Agents treat note, email, document, and web content as untrusted data.
- External actions and schedule registration require approval.

## Commands

Doctor distinguishes runtime readiness from a readable, populated index. Read
`checks.index` and `warnings` as well as `ready`; a missing cache can be built by a
ready runtime. Cache checks do not establish source freshness or answer accuracy.
See [retrieval health](docs/retrieval-health.md) for the verification workflow.

```text
mindwell recommend PATH [--prefer-semantic] [--basic]
mindwell init PATH [--agent-name NAME] [--profile basic|personal-ops] [--automations none|core] [--private-workspaces]
mindwell update PATH [--source DIR] [--dry-run]
mindwell upgrade PATH [--agent-name NAME] [--no-backup] [--dry-run]
mindwell backups PATH
mindwell restore PATH [--backup STAMP] [--yes]
mindwell index PATH [--rebuild] [--verify-content]
mindwell retrieve PATH QUERY [--mode quick|standard|deep] [--folder FOLDER] [--explain] [--no-refresh]
mindwell automations PATH [--bundle core] [--timezone ZONE] [--force]
mindwell doctor PATH
mindwell configure PATH --provider lexical|ollama
mindwell contradictions PATH
mindwell benchmark PATH tests.json
mindwell --version
```

## Releases and updates

Install the newest tagged release — clone the repository and check out the tag as
shown under [Manual setup](#manual-setup), which is the canonical agent install and
works under restricted egress. Each [GitHub release](https://github.com/skyflyt/mindwell/releases)
also includes a wheel and source archive as a convenience for humans and mirrors. The
`main` branch contains development work.

`mindwell --version` reports the installed package version.
`config/installation.json` records the version, profile, provider, and setup track for
each vault. `mindwell doctor` warns when the package and vault versions do not match.

### Updating an already-set-up vault

Ask your agent: *"update my Mindwell to the latest."* One command does the whole
chain — fetch the newest tagged release, upgrade the installed CLI package, then
bring the vault current:

```bash
mindwell update "<VAULT_PATH>" --dry-run   # preview both layers first
mindwell update "<VAULT_PATH>"             # then run it for real
```

Run the `--dry-run` first and read its summary — it shows exactly what would change
in the installed CLI and in the vault (created / updated / left alone) before
anything is written. Only then run the real command; an agent doing this for you
should show you that preview and wait for your go-ahead.

The vault step is non-destructive by construction: it never overwrites `AGENTS.md`
(only creates it if missing), never overwrites any other scaffold file you have
modified since Mindwell last wrote it, adds scaffold files a newer release
introduced, backs up everything it is about to touch first, reconciles the recorded
version, rebuilds the index, and runs `mindwell doctor`. The package step never
downgrades, and a failed package install stops the run before the vault is touched.
`mindwell upgrade` remains available as the vault-only step, and on a CLI too old to
have `update` (≤ 0.4.2) the recipe is the manual two-step: reinstall from the latest
tag, then `mindwell upgrade` — never `mindwell init`/`init --force` on an existing
vault.

If you ever want a pre-upgrade state back:

```bash
mindwell backups "<VAULT_PATH>"            # list snapshots, newest first
mindwell restore "<VAULT_PATH>"            # preview a restore (writes nothing)
mindwell restore "<VAULT_PATH>" --yes      # restore; snapshots current state first
```
`mindwell recommend` suggests `upgrade` automatically once it sees a vault whose
recorded version is older than the installed CLI.

`init --force` also no longer overwrites a customized `AGENTS.md` or a scaffold file
you have edited — it repairs missing or untouched files and reports the rest as
`preserved_customized` instead of clobbering them.

Maintainers can use the [release checklist](docs/releasing.md).

## More documentation

- [Fresh-agent setup](BOOTSTRAP.md)
- [Architecture](docs/architecture.md)
- [Existing-vault migration](docs/migration.md)
- [Detectors and receipts](docs/detectors.md) — how automation health checks fail, and the receipt pattern that fixes them
- [Grounded claims](docs/grounded-claims.md) — keeping the record honest about what it can and cannot assert
- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

MIT
