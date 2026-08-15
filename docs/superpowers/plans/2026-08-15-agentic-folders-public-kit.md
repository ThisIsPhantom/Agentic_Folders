# Agentic Folders Public Kit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and publish a sanitized, provider-neutral AI implementation kit that teaches an agent to create an agentic folder system without access to any private reference workspace.

**Architecture:** The repository is a documentation-first product with three independently testable parts: public guidance and templates, a fictional end-to-end example, and a Python standard-library validator. The validator enforces the same path, manifest, privacy, and link contracts documented for receiving agents. GitHub Actions runs the complete offline validation on Windows and Ubuntu before the locally verified tree is published to public `main` through the GitHub connector.

**Tech Stack:** Markdown, JSON and JSON Schema, Python 3.11+ standard library, `unittest`, GitHub Actions YAML, local Git for preparation, GitHub connector for remote reads and writes.

## Global Constraints

- English is canonical; `QUICKSTART.de.md` is the only German orientation document.
- Every example identity, organization, project, domain, path, and repository is fictional.
- Do not copy files, hashes, logs, paths, screenshots, names, or inventories from a private workspace.
- Use `<SYNC_ROOT>`, `<LOCAL_CLONE_ROOT>`, `<PROJECT_ID>`, and `<OWNER>/<REPOSITORY>` only as declared template variables.
- The synchronized control plane must never contain an active `.git` directory.
- Active Git worktrees, dependency caches, locks, logs, and runtime state belong in a machine-local data plane.
- Python code uses only the Python 3.11 standard library and must run on Windows and Linux.
- Validation is offline, does not follow symlinks outside the repository, and never prints a matched secret value.
- Migrations are inventory-first, additive, reversible, and non-destructive until the operator explicitly authorizes retirement.
- Repository creation, visibility changes, commits, pushes, deployments, deletions, force operations, and irreversible migrations require explicit authorization.
- The GitHub workflow has `contents: read`, uses no secrets, and performs no writes.
- Local Git prepares and verifies content; every GitHub read and write uses the installed GitHub connector.

## File map

- `README.md`: canonical product overview, architecture diagram, safety model, and five-minute start.
- `QUICKSTART.de.md`: short German orientation linked to canonical English documents.
- `IMPLEMENT_WITH_AI.md`: copy/paste-ready, phased agent execution contract.
- `SECURITY.md`: private-data, credential, reporting, and safe-use policy.
- `CONTRIBUTING.md`: fictional-data and validation contribution rules.
- `LICENSE`: MIT license for the public kit.
- `.gitattributes`: stable LF text normalization and binary exclusions.
- `.gitignore`: Python caches, virtual environments, local reports, editor files, and operating-system metadata.
- `docs/*.md`: focused architecture, routing, migration, security, multi-computer, implementation, and troubleshooting guides.
- `templates/root/`: root `AGENTS.md`, `CONTEXT.md`, and `PROJECT_MEMORY.md` templates.
- `templates/domain/CONTEXT.md`: selective domain router template.
- `templates/project/`: code/non-code leaf routing and repository-memory templates.
- `templates/registry/workspaces.example.json`: two-kind manifest example.
- `templates/registry/workspaces.schema.json`: strict Draft 2020-12 structural schema.
- `examples/fictional-workspace/`: complete fictional control plane with one code and one non-code project.
- `validator/findings.py`: immutable redacted diagnostic type.
- `validator/paths.py`: portable relative-path and collision rules.
- `validator/manifest.py`: semantic manifest validation.
- `validator/content.py`: encoding, secret, private-path, marker, and `.git` checks.
- `validator/markdown.py`: repository-contained relative-link validation.
- `validator/repository.py`: required-file policy and aggregate validation.
- `validator/cli.py`, `validator/__main__.py`: deterministic command-line boundary.
- `tests/`: standard-library unit and integration tests using temporary directories.
- `.github/workflows/validate.yml`: read-only Windows and Ubuntu validation.

---

### Task 1: Public repository foundation

**Files:**
- Create: `.gitattributes`
- Create: `.gitignore`
- Create: `LICENSE`
- Create: `SECURITY.md`
- Create: `CONTRIBUTING.md`
- Create: `tests/__init__.py`
- Create: `tests/test_public_metadata.py`
- Modify: `PROJECT_MEMORY.md`

**Interfaces:**
- Consumes: the approved design and root `AGENTS.md`.
- Produces: stable repository metadata and `PublicMetadataTests`, which later tasks run unchanged.

- [ ] **Step 1: Write the failing metadata tests**

Create `tests/test_public_metadata.py` with exact required-file, line-ending, workflow-permission, and public-identity assertions:

```python
from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicMetadataTests(unittest.TestCase):
    def test_required_public_metadata_exists(self) -> None:
        for relative in (
            ".gitattributes",
            ".gitignore",
            "LICENSE",
            "SECURITY.md",
            "CONTRIBUTING.md",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_mit_license_is_explicit(self) -> None:
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        self.assertIn("Copyright (c) 2026 ThisIsPhantom", text)

    def test_tracked_text_policy_is_lf(self) -> None:
        text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\* text=auto eol=lf$")

    def test_public_documents_contain_no_contact_secret(self) -> None:
        combined = "\n".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("SECURITY.md", "CONTRIBUTING.md")
        )
        self.assertIsNone(re.search(r"(?i)(password|token|private key)\s*[:=]", combined))
```

Create an empty `tests/__init__.py` so tests are importable.

- [ ] **Step 2: Run the metadata tests and confirm RED**

Run:

```bash
python -m unittest tests.test_public_metadata -v
```

Expected: failures because `.gitattributes`, `.gitignore`, `LICENSE`, `SECURITY.md`, and `CONTRIBUTING.md` do not exist.

- [ ] **Step 3: Add deterministic repository metadata**

Create `.gitattributes`:

```gitattributes
* text=auto eol=lf
*.png binary
*.jpg binary
*.jpeg binary
*.gif binary
*.ico binary
*.pdf binary
```

Create `.gitignore`:

```gitignore
__pycache__/
*.py[cod]
.venv/
venv/
.coverage
htmlcov/
.pytest_cache/
.mypy_cache/
.idea/
.vscode/
.DS_Store
Thumbs.db
desktop.ini
validation-report.json
```

Create the unmodified MIT license text with `Copyright (c) 2026 ThisIsPhantom`.

Create `SECURITY.md` with these exact sections and contracts:

```markdown
# Security Policy

## Supported versions
Only the current `main` branch is supported.

## Reporting a vulnerability
Use GitHub private vulnerability reporting when available. Do not open a public issue containing credentials, private paths, personal data, or an exploit payload.

## Safety boundary
This project is an implementation guide. It does not grant an AI agent permissions and it does not authorize destructive, publishing, deployment, or visibility-changing actions.
```

Create `CONTRIBUTING.md` with `Fictional data only`, `Validation`, and `Pull requests` sections. Require `python -m validator` and `python -m unittest discover -s tests -v` before review, and prohibit real customer or private workspace data.

- [ ] **Step 4: Update durable project state**

In `PROJECT_MEMORY.md`, replace the reviewed-design transitional wording with:

```markdown
- Repository metadata and public contribution boundaries are implemented.
- The implementation plan is `docs/superpowers/plans/2026-08-15-agentic-folders-public-kit.md`.
```

Keep later components explicitly marked as not yet implemented.

- [ ] **Step 5: Run Task 1 GREEN checks**

Run:

```bash
python -m unittest tests.test_public_metadata -v
git diff --check
git status -sb
```

Expected: metadata tests pass, diff check exits `0`, and only Task 1 files are changed.

- [ ] **Step 6: Commit Task 1**

```bash
git add .gitattributes .gitignore LICENSE SECURITY.md CONTRIBUTING.md tests/__init__.py tests/test_public_metadata.py PROJECT_MEMORY.md
git commit -m "chore: establish public repository policy"
```

---

### Task 2: Versioned manifest and portable path validator

**Files:**
- Create: `validator/__init__.py`
- Create: `validator/findings.py`
- Create: `validator/paths.py`
- Create: `validator/manifest.py`
- Create: `tests/test_paths.py`
- Create: `tests/test_manifest.py`
- Create: `templates/registry/workspaces.example.json`
- Create: `templates/registry/workspaces.schema.json`

**Interfaces:**
- Consumes: Python 3.11 standard library and the manifest contract in the approved design.
- Produces: `Finding`, `normalize_relative_path(value: str) -> str`, `validate_manifest_data(data: object, source: str) -> list[Finding]`, and `validate_manifest_file(path: Path) -> list[Finding]`.

- [ ] **Step 1: Write path-validation tests**

Create `tests/test_paths.py`:

```python
from __future__ import annotations

import unittest

from validator.paths import PathContractError, normalize_relative_path


class PathContractTests(unittest.TestCase):
    def test_normalizes_safe_relative_path(self) -> None:
        self.assertEqual(
            normalize_relative_path("project-registry/projects/sample-app/CONTEXT.md"),
            "project-registry/projects/sample-app/CONTEXT.md",
        )

    def test_rejects_unsafe_paths(self) -> None:
        values = (
            "",
            ".",
            "../outside",
            "/absolute/path",
            "C:" + "\\Users\\" + "sample-user\\project",
            "domain//CONTEXT.md",
            "domain/./CONTEXT.md",
            "domain/CON/CONTEXT.md",
            "domain/trailing./CONTEXT.md",
        )
        for value in values:
            with self.subTest(value=value), self.assertRaises(PathContractError):
                normalize_relative_path(value)
```

- [ ] **Step 2: Write manifest-validation tests**

Create `tests/test_manifest.py` with a `valid_manifest()` fixture containing exactly these entries:

```python
def valid_manifest() -> dict[str, object]:
    return {
        "version": 1,
        "projects": [
            {
                "id": "sample-app",
                "kind": "code",
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
                "aliases": ["sample app", "demo application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "archivePath": None,
            },
            {
                "id": "field-notes",
                "kind": "non-code",
                "syncedPath": "projects/field-notes",
                "aliases": ["field notes", "trip notes"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "archivePath": None,
            },
        ],
    }
```

Tests must assert zero findings for the fixture and findings for each independent mutation: wrong version type, unknown root field, duplicate ID, case-insensitive duplicate alias, slash-equivalent duplicate context, non-code entry with Git fields, code entry without Git fields, credential-bearing URL, mismatched repository identity, unsafe local directory, traversal in any context, and a string archive path that collides with another canonical path.

Use only generated fictional values. Assert diagnostic codes, never matched input values.

- [ ] **Step 3: Run manifest tests and confirm RED**

Run:

```bash
python -m unittest tests.test_paths tests.test_manifest -v
```

Expected: import failures because `validator.paths` and `validator.manifest` do not exist.

- [ ] **Step 4: Implement immutable redacted findings**

Create `validator/findings.py`:

```python
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Finding:
    code: str
    path: str
    message: str

    def render(self) -> str:
        return f"{self.code} {self.path}: {self.message}"
```

Messages describe the violated contract and never interpolate the rejected value.

- [ ] **Step 5: Implement portable path normalization**

Create `validator/paths.py` with:

```python
class PathContractError(ValueError):
    pass


def normalize_relative_path(value: str) -> str:
    """Return a slash-normalized safe relative path or raise PathContractError."""
```

Implement these exact checks before returning `"/".join(segments)`:

1. value is a non-empty `str` with no NUL or control characters,
2. value is not absolute in POSIX, drive-letter, UNC, or rooted-backslash form,
3. replace backslashes with slashes and reject empty, `.` or `..` segments,
4. reject `<>:"|?*` and colon alternate-data-stream syntax,
5. reject segments ending in a dot or space,
6. reject case-insensitive Windows device names `CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, and `LPT1`-`LPT9`, including names with extensions.

- [ ] **Step 6: Implement strict manifest semantics**

Create `validator/manifest.py` with these public functions:

```python
def validate_manifest_data(data: object, source: str = "<memory>") -> list[Finding]:
    ...


def validate_manifest_file(path: Path) -> list[Finding]:
    ...
```

The implementation must:

- accept only an object with exactly `version` and `projects`,
- require exact integer version `1` and at least one project,
- require exact field sets by `kind`,
- canonicalize IDs, aliases, paths, and repository identities with `casefold()`,
- compare paths after slash normalization,
- allow `archivePath` to be `null` or a safe relative path,
- require credential-free HTTPS or SSH clone URLs with a final `.git`,
- verify that code `repository` and `cloneUrl` identify the same host/owner/repository,
- reject query strings, fragments, passwords, tokens, and embedded credentials,
- return sorted findings rather than raising for user input,
- catch JSON decoding and UTF-8 failures in `validate_manifest_file` and return redacted findings.

- [ ] **Step 7: Add the example manifest and schema**

Create `templates/registry/workspaces.example.json` from `valid_manifest()` using two-space indentation and a final newline.

Create a Draft 2020-12 `templates/registry/workspaces.schema.json` with `additionalProperties: false`, exact version `1`, `minItems: 1`, shared alias/path definitions, and `oneOf` branches:

- `kind: code` requires `repository`, `cloneUrl`, and `localDirectory` and forbids `syncedPath`,
- `kind: non-code` requires `syncedPath` and forbids the three Git fields,
- both kinds require `id`, `kind`, `aliases`, `workspaceContext`, `domainContexts`, and `archivePath`,
- `archivePath` accepts string or null.

- [ ] **Step 8: Run Task 2 GREEN checks**

```bash
python -m unittest tests.test_paths tests.test_manifest -v
python -m json.tool templates/registry/workspaces.example.json > NUL
python -m json.tool templates/registry/workspaces.schema.json > NUL
```

On POSIX replace `NUL` with `/dev/null`. Expected: all tests pass and both JSON documents parse.

- [ ] **Step 9: Commit Task 2**

```bash
git add validator tests/test_paths.py tests/test_manifest.py templates/registry
git commit -m "feat: validate portable workspace manifests"
```

---

### Task 3: Offline repository content validator

**Files:**
- Create: `validator/content.py`
- Create: `validator/markdown.py`
- Create: `validator/repository.py`
- Create: `validator/cli.py`
- Create: `validator/__main__.py`
- Create: `tests/test_content.py`
- Create: `tests/test_markdown.py`
- Create: `tests/test_cli.py`

**Interfaces:**
- Consumes: `Finding`, `normalize_relative_path`, and `validate_manifest_file` from Task 2.
- Produces: `validate_content(root: Path)`, `validate_markdown_links(root: Path)`, `validate_repository(root: Path)`, and `main(argv: Sequence[str] | None = None) -> int`, each returning deterministic sorted diagnostics or an exit code.

- [ ] **Step 1: Write content-safety tests**

Create `tests/test_content.py` using `tempfile.TemporaryDirectory`. Cover UTF-8 text, BOM, invalid UTF-8, generated secret text, generated Windows and POSIX user paths, unfinished prose marker, a real nested `.git` directory, and a symlink that points outside the temporary repository when symlink creation is available.

Generate sensitive fixtures at runtime so forbidden values never appear contiguously in tracked test source:

```python
secret = "gh" + "p_" + "A" * 36
windows_user_path = "C:" + "\\Users\\" + "sample-user\\private"
posix_user_path = "/" + "home/" + "sample-user/private"
```

Assert that findings contain codes such as `CONTENT_SECRET`, `CONTENT_USER_PATH`, and `CONTENT_GIT_DIR`, while `"A" * 36` and `sample-user` never appear in rendered output.

- [ ] **Step 2: Write Markdown-link tests**

Create `tests/test_markdown.py` with temporary Markdown files. Assert success for an existing relative link plus normalized heading fragment, and findings for missing file, missing fragment, repository escape, absolute local path, and a link reached only through an escaping symlink.

- [ ] **Step 3: Write CLI boundary tests**

Create `tests/test_cli.py`. Isolate the CLI boundary from repository-policy fixtures with `unittest.mock.patch`, while using a real temporary root and in-memory output streams:

```python
from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from validator.cli import main
from validator.findings import Finding


class CliTests(unittest.TestCase):
    def test_success_is_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before = tuple(root.iterdir())
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch("validator.cli.validate_repository", return_value=[]):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    result = main([str(root)])
            self.assertEqual(0, result)
            self.assertEqual("Agentic Folders validation passed.\n", stdout.getvalue())
            self.assertEqual("", stderr.getvalue())
            self.assertEqual(before, tuple(root.iterdir()))

    def test_findings_are_sorted_and_redacted(self) -> None:
        findings = [
            Finding("Z_CODE", "z.md", "generic failure"),
            Finding("A_CODE", "a.md", "generic failure"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch("validator.cli.validate_repository", return_value=findings):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    result = main([directory])
        self.assertEqual(1, result)
        self.assertEqual("", stdout.getvalue())
        self.assertEqual(
            ["A_CODE a.md: generic failure", "Z_CODE z.md: generic failure"],
            stderr.getvalue().splitlines(),
        )

    def test_missing_root_is_usage_error(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(["path-that-does-not-exist"])
        self.assertEqual(2, result)
        self.assertEqual("", stdout.getvalue())
        self.assertIn("VALIDATOR_ROOT", stderr.getvalue())
```

The test module imports no networking library and writes no persistent file.

- [ ] **Step 4: Run validator tests and confirm RED**

```bash
python -m unittest tests.test_content tests.test_markdown tests.test_cli -v
```

Expected: import failures for the Task 3 modules.

- [ ] **Step 5: Implement content scanning**

Create `validator/content.py` with:

```python
CONTROLLED_SUFFIXES = {".md", ".json", ".py", ".yml", ".yaml", ".txt"}


def iter_repository_files(root: Path) -> Iterator[Path]:
    ...


def validate_content(root: Path) -> list[Finding]:
    ...
```

Use `os.scandir` with `follow_symlinks=False`. Skip the repository's own root `.git` directory, but report any nested `.git` directory. Report a symlink instead of following it. Decode controlled files with `utf-8-sig` only to detect and reject BOM; decode accepted content with strict UTF-8. Compile secret and user-path patterns once. Diagnostics contain only code, repository-relative path, and a generic message.

Allow declared template variables and generated test constructions. Reject unfinished prose markers only when they begin a Markdown line outside fenced code blocks.

- [ ] **Step 6: Implement contained Markdown-link validation**

Create `validator/markdown.py` with:

```python
def github_heading_slug(heading: str) -> str:
    ...


def validate_markdown_links(root: Path) -> list[Finding]:
    ...
```

Parse inline Markdown links with a compiled expression, skip `https`, `http`, `mailto`, and same-page links only after validating their fragments, URL-decode relative paths, reject absolute forms, resolve without following an escaping symlink, and require every fragment to match a normalized ATX heading in the target file. Ignore links inside fenced code blocks.

- [ ] **Step 7: Implement aggregate validation and CLI**

Create `validator/repository.py`:

```python
REQUIRED_FILES = (
    "README.md",
    "QUICKSTART.de.md",
    "IMPLEMENT_WITH_AI.md",
    "AGENTS.md",
    "PROJECT_MEMORY.md",
    "LICENSE",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "templates/registry/workspaces.example.json",
    "templates/registry/workspaces.schema.json",
)


def validate_repository(root: Path) -> list[Finding]:
    ...
```

Aggregate missing-file, content, link, and manifest findings, deduplicate identical `Finding` values, and sort by `(path, code, message)`.

Create `validator/cli.py` with `argparse`, default root equal to the parent of the `validator` package, and exact exit codes `0`, `1`, and `2`. Create `validator/__main__.py` containing only:

```python
from .cli import main

raise SystemExit(main())
```

- [ ] **Step 8: Run Task 3 GREEN checks**

```bash
python -m unittest tests.test_content tests.test_markdown tests.test_cli -v
```

Expected: all tests pass. `python -m validator` may still report missing Task 4 and Task 5 content; that is expected and must contain only `REPO_REQUIRED_FILE` findings.

- [ ] **Step 9: Commit Task 3**

```bash
git add validator tests/test_content.py tests/test_markdown.py tests/test_cli.py
git commit -m "feat: add offline repository validator"
```

---

### Task 4: Reusable templates and fictional workspace

**Files:**
- Create: `templates/root/AGENTS.md`
- Create: `templates/root/CONTEXT.md`
- Create: `templates/root/PROJECT_MEMORY.md`
- Create: `templates/domain/CONTEXT.md`
- Create: `templates/project/CODE_CONTEXT.md`
- Create: `templates/project/NON_CODE_CONTEXT.md`
- Create: `templates/project/AGENTS.md`
- Create: `templates/project/PROJECT_MEMORY.md`
- Create: `examples/fictional-workspace/AGENTS.md`
- Create: `examples/fictional-workspace/CONTEXT.md`
- Create: `examples/fictional-workspace/PROJECT_MEMORY.md`
- Create: `examples/fictional-workspace/domains/example-labs/CONTEXT.md`
- Create: `examples/fictional-workspace/domains/personal/CONTEXT.md`
- Create: `examples/fictional-workspace/projects/field-notes/CONTEXT.md`
- Create: `examples/fictional-workspace/project-registry/projects/sample-app/CONTEXT.md`
- Create: `examples/fictional-workspace/project-registry/workspaces.json`
- Create: `tests/test_templates.py`
- Create: `tests/test_fictional_workspace.py`

**Interfaces:**
- Consumes: the manifest contract and repository validator from Tasks 2 and 3.
- Produces: the complete neutral template set and a self-consistent fictional routing tree used by documentation and integration tests.

- [ ] **Step 1: Write template contract tests**

Create `tests/test_templates.py`. Define the allowed variable set exactly:

```python
ALLOWED = {
    "SYNC_ROOT",
    "LOCAL_CLONE_ROOT",
    "PROJECT_ID",
    "PROJECT_NAME",
    "DOMAIN_ID",
    "DOMAIN_NAME",
    "OWNER",
    "REPOSITORY",
    "DATE",
}
```

Scan template Markdown and JSON strings for `<[A-Z][A-Z0-9_]*>` variables. Assert that every used variable belongs to `ALLOWED`, every template documents its required variables in a `Template variables` section, root templates contain the four context layers, code templates prohibit synced `.git`, and non-code templates contain no Git remote requirement.

- [ ] **Step 2: Write fictional-workspace integration tests**

Create `tests/test_fictional_workspace.py`. Assert:

- the example manifest has exactly one `code` and one `non-code` entry,
- `validate_manifest_file` returns no findings,
- every context path named in the manifest exists inside the example,
- root routing sends application work to `sample-app` and notes work to `field-notes`,
- code leaf routing names a local worktree symbolically and never embeds an absolute path,
- non-code routing remains inside the synchronized example,
- no paragraph longer than 80 characters is duplicated across leaf routers,
- `validate_content` and `validate_markdown_links` return no findings.

- [ ] **Step 3: Run template tests and confirm RED**

```bash
python -m unittest tests.test_templates tests.test_fictional_workspace -v
```

Expected: failures because templates and the fictional workspace do not exist.

- [ ] **Step 4: Create root, domain, and project templates**

Create concise English templates with these exact responsibilities:

- root `AGENTS.md`: permanent operating order, safe-stop rules, context loading, storage-plane boundary, verification, and completion reporting,
- root `CONTEXT.md`: a Markdown routing table with `Request`, `Stable ID`, `Context`, and `Boundary` columns,
- root `PROJECT_MEMORY.md`: the approved headings `Last Verified`, `Project Overview`, `Current State`, `Architecture and Key Paths`, `Commands and Verification`, `Decisions`, `Important Findings`, `Known Pitfalls`, `Open Issues and Risks`, and `Recent Material Changes`,
- domain router: domain purpose, in-scope request patterns, child contexts, and exclusions,
- code leaf: stable project ID, manifest lookup, local worktree resolution, repository context loading, and Git safety checks,
- non-code leaf: stable project ID, synchronized project path, context loading, and no Git requirement,
- repository `AGENTS.md` and `PROJECT_MEMORY.md`: repository-local truth and verification rules.

Each template begins with `# Template: ...` and a `## Template variables` list before its deployable body. Examples use only the allowed variables.

- [ ] **Step 5: Build the fictional workspace**

Use the invented organization `Example Labs`, code project `Sample App`, and non-code project `Field Notes`. Use the reserved Git host `git.example.invalid`; do not use a real domain, user, or organization.

The root route table contains exactly these durable routes:

| Request | Stable ID | Context | Boundary |
|---|---|---|---|
| Build or maintain the sample application | `sample-app` | `project-registry/projects/sample-app/CONTEXT.md` | Resolve a machine-local Git worktree through the registry |
| Organize travel observations and field notes | `field-notes` | `projects/field-notes/CONTEXT.md` | Non-code content stays in the synchronized control plane |

Copy the semantic data from `templates/registry/workspaces.example.json` to the example manifest. Do not share files by copy at runtime; both committed JSON files remain independently readable examples and tests assert semantic equality.

- [ ] **Step 6: Run Task 4 GREEN checks**

```bash
python -m unittest tests.test_templates tests.test_fictional_workspace -v
python -m unittest tests.test_paths tests.test_manifest tests.test_content tests.test_markdown -v
```

Expected: all Task 2-4 tests pass.

- [ ] **Step 7: Commit Task 4**

```bash
git add templates examples tests/test_templates.py tests/test_fictional_workspace.py
git commit -m "feat: add templates and fictional workspace"
```

---

### Task 5: Canonical documentation and AI handoff prompt

**Files:**
- Create: `README.md`
- Create: `QUICKSTART.de.md`
- Create: `IMPLEMENT_WITH_AI.md`
- Create: `docs/architecture.md`
- Create: `docs/implementation-guide.md`
- Create: `docs/routing-and-context.md`
- Create: `docs/multi-computer-workflow.md`
- Create: `docs/migration-safety.md`
- Create: `docs/security-boundaries.md`
- Create: `docs/troubleshooting.md`
- Create: `tests/test_documentation.py`

**Interfaces:**
- Consumes: all implemented templates, examples, validator contracts, and the approved design.
- Produces: the human and machine-consumable product surface required by `validate_repository`.

- [ ] **Step 1: Write documentation contract tests**

Create `tests/test_documentation.py`. Assert:

- README contains `Control plane`, `Local data plane`, `Remote history plane`, `Five-minute start`, and `Safety boundaries`,
- README links to every canonical guide and uses a Mermaid flowchart with no personal paths,
- `IMPLEMENT_WITH_AI.md` contains the nine workflow phases in approved order,
- the AI prompt says `STOP` for ambiguous identity, ownership, sensitivity, destination, or authorization,
- the prompt requires read-only discovery before any proposal and approval before any write,
- the prompt separates code and non-code project outcomes,
- the prompt never authorizes public repositories, later pushes, deployments, deletion, or force operations implicitly,
- every canonical subject appears in one guide and other documents link instead of copying a paragraph longer than 160 characters,
- the German quickstart links to README and `IMPLEMENT_WITH_AI.md` and is shorter than 120 lines,
- every internal link and heading fragment validates.

- [ ] **Step 2: Run documentation tests and confirm RED**

```bash
python -m unittest tests.test_documentation -v
```

Expected: failures because the public documentation files do not exist.

- [ ] **Step 3: Write the canonical README and German quickstart**

`README.md` follows this exact section order:

1. title and one-sentence promise,
2. `Why agentic folders?`,
3. `Architecture` with a Mermaid flowchart of the three storage planes and four routing layers,
4. `Five-minute start` with separate human and AI paths,
5. `What the kit creates`,
6. `Safety boundaries`,
7. `Repository map`,
8. `Validation`,
9. `Limitations`,
10. `Contributing and license`.

`QUICKSTART.de.md` explains in concise German: Repo herunterladen, `IMPLEMENT_WITH_AI.md` dem Agenten geben, Vorschlag prüfen, riskante Schritte ausdrücklich freigeben, Validator ausführen, und aktive Git-Repositories nicht im synchronisierten Ordner ablegen.

- [ ] **Step 4: Write the copy/paste AI implementation contract**

`IMPLEMENT_WITH_AI.md` begins with:

```markdown
# Implement Agentic Folders on this machine

You are implementing a selective, file-backed context system for the operator of this machine. Read every file listed under Required reading before taking action. Do not assume that this repository grants filesystem, Git-hosting, browser, or operating-system permissions.
```

It then defines `Required reading`, `Non-negotiable safety rules`, `Inputs to discover`, the nine numbered phases from the design, exact code/non-code outcomes, outcome categories, verification checklist, and final handoff format.

The prompt requires a written proposal and user approval after read-only discovery. It may accept a standing authorization only when the operator states its exact scope. It must never infer authorization from access alone.

- [ ] **Step 5: Write focused canonical guides**

Create each guide with these non-overlapping responsibilities:

- `architecture.md`: four context layers, three storage planes, dependency direction, and ownership table,
- `implementation-guide.md`: environment-neutral setup sequence, variable mapping, template instantiation, and validation commands,
- `routing-and-context.md`: stable IDs, aliases, selective loading, leaf routers, and memory maintenance,
- `multi-computer-workflow.md`: synchronize control plane first, bootstrap independent local worktrees, reconcile through remote history, and preserve unpublished local state,
- `migration-safety.md`: inventory, classification, exclusion, hashing, additive copy, verification, rollback evidence, and explicit retirement,
- `security-boundaries.md`: credentials, privacy, tool permissions, Git-hosting authorization, symlinks/reparse points, and prohibited operations,
- `troubleshooting.md`: ready/blocked/configuration-error/operation-failed decision table with safe next actions.

Every guide links to the template or validator file that implements its contract.

- [ ] **Step 6: Run Task 5 GREEN checks**

```bash
python -m unittest tests.test_documentation -v
python -m validator
```

Expected: documentation tests pass and repository validation exits `0`.

- [ ] **Step 7: Commit Task 5**

```bash
git add README.md QUICKSTART.de.md IMPLEMENT_WITH_AI.md docs/*.md tests/test_documentation.py
git commit -m "docs: publish agentic folders implementation guide"
```

---

### Task 6: Cross-platform CI and release candidate verification

**Files:**
- Create: `.github/workflows/validate.yml`
- Create: `tests/test_workflow.py`
- Modify: `PROJECT_MEMORY.md`
- Modify: `docs/superpowers/specs/2026-08-15-agentic-folders-public-kit-design.md`

**Interfaces:**
- Consumes: the complete local public kit and its two validation entry points.
- Produces: a locally verified release-candidate tree and a read-only cross-platform CI contract.

- [ ] **Step 1: Write CI policy tests**

Create `tests/test_workflow.py` using `json`-free text assertions because PyYAML is not allowed. Assert that `.github/workflows/validate.yml`:

- triggers on `push` and `pull_request`,
- declares `permissions:\n  contents: read`,
- uses a matrix containing `ubuntu-latest` and `windows-latest`,
- sets Python `3.11`,
- runs `python -m unittest discover -s tests -v`,
- runs `python -m validator`,
- contains no `${{ secrets.` expression,
- contains no write permission, deployment, release, package publication, or shell upload command.

- [ ] **Step 2: Run the workflow test and confirm RED**

```bash
python -m unittest tests.test_workflow -v
```

Expected: failure because `.github/workflows/validate.yml` does not exist.

- [ ] **Step 3: Create the read-only workflow**

Create `.github/workflows/validate.yml`:

```yaml
name: validate

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  test:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: python -m unittest discover -s tests -v
      - run: python -m validator
```

- [ ] **Step 4: Run complete local verification**

Run from the repository root:

```bash
python -m unittest discover -s tests -v
python -m validator
git diff --check
git status -sb
```

Additionally execute one repository-tracked-file scan that checks strict UTF-8 without BOM, internal links, secret patterns, private-key headers, Windows and POSIX user-specific absolute paths, real email addresses outside the MIT copyright/approved Git metadata, nested `.git` directories, and unfinished prose markers. The scan prints only filenames and rule codes.

Expected: all tests pass, validator exits `0`, scans return zero findings, and only Task 6 files are changed.

- [ ] **Step 5: Update design and project memory**

Change design status to `Implemented and locally verified on 2026-08-15.`

Update `PROJECT_MEMORY.md` with:

- exact test and validator results,
- implemented file map and commands,
- durable three-plane and four-layer decisions,
- the empty-remote connector bootstrap constraint,
- a release-candidate status that does not claim remote publication,
- no live machine paths, credentials, transient branches, or private source details.

- [ ] **Step 6: Re-run only verification affected by documentation state**

```bash
python -m unittest tests.test_public_metadata tests.test_documentation tests.test_workflow -v
python -m validator
```

Expected: zero failures and validator exit `0`.

- [ ] **Step 7: Commit Task 6**

```bash
git add .github/workflows/validate.yml tests/test_workflow.py PROJECT_MEMORY.md docs/superpowers/specs/2026-08-15-agentic-folders-public-kit-design.md
git commit -m "ci: verify the public kit across platforms"
```

---

### Task 7: Final review and public GitHub publication

**Files:**
- Verify: every tracked file and all local commits.
- Remote target: the already approved empty public repository configured as `origin`.
- Branch: `main`.

**Interfaces:**
- Consumes: a clean, fully verified local `main` release-candidate tree and explicit user authorization to publish publicly.
- Produces: a connector-verified public `main` whose tree equals local `HEAD^{tree}`.

- [ ] **Step 1: Perform an independent read-only release review**

Review the complete tree against the design and this plan. Compare tracked content with the public-data rules. Classify concrete findings as critical, important, or minor. Fix critical and important findings before publication; rerun only directly affected checks plus the complete validator.

- [ ] **Step 2: Verify the final local release candidate**

```bash
git status -sb
git diff --check HEAD
git ls-files
python -m unittest discover -s tests -v
python -m validator
git rev-parse HEAD
git rev-parse "HEAD^{tree}"
```

Expected: clean `main`, no diff errors, only declared files, zero test failures, validator exit `0`, and recorded local commit/tree SHAs.

- [ ] **Step 3: Re-verify remote identity and empty state through the GitHub connector**

Call `github_get_user_login` and `github_get_repo` for the approved `origin` identity. Require authenticated ownership or admin permission, `visibility: public`, `default_branch: main`, `archived: false`, and repository size `0` or a still-empty `main`. Stop if visibility, owner, branch, permissions, or remote head differ from the approved state.

- [ ] **Step 4: Bootstrap the empty remote through the connector**

Read the exact final README bytes from local Git:

```bash
git show HEAD:README.md
```

Call `github_create_file` with path `README.md`, branch `main` or the repository default, commit message `docs: bootstrap agentic folders`, and the exact UTF-8 text. Fetch the resulting `main` commit through `github_fetch_commit` and record its commit and base-tree SHAs.

This first connector commit is necessary because the Git data connector requires an existing parent commit.

- [ ] **Step 5: Build and publish the complete verified tree**

For every tracked local file except `README.md`:

1. read exact content with `git show HEAD:<path>`,
2. call `github_create_blob` with UTF-8 content,
3. add a `100644 blob` entry to `github_create_tree` using the bootstrap tree as `base_tree`.

Require the returned tree SHA to equal local `git rev-parse "HEAD^{tree}"`. Create a remote commit with message `feat: publish the agentic folders implementation kit` and the bootstrap commit as its single parent. Re-fetch remote `main`; if it moved, stop. Move `refs/heads/main` with `github_update_ref` and `force: false`.

- [ ] **Step 6: Verify published state through the connector**

Fetch the new remote `main` commit. Require:

- remote commit SHA equals the SHA returned by `github_create_commit`,
- remote tree SHA equals local `HEAD^{tree}`,
- repository remains public and unarchived,
- default branch remains `main`,
- canonical URL is the approved repository URL.

Do not use shell `git push`, force updates, visibility changes, releases, deployments, or branch deletion.

- [ ] **Step 7: Handoff**

Report:

- repository URL and branch,
- remote commit SHA and local release-candidate SHA,
- whether commit SHAs differ while tree SHAs match,
- exact test and validator counts,
- privacy/secret/path scan result,
- GitHub connector verification result,
- the fact that no private workspace files or personal project data were published,
- any remaining limitation, especially that users must authorize their own agent's filesystem and Git-hosting actions.
