# Global Agent Instructions

## Working approach

- Be concise and direct. Explain decisions when they affect correctness, scope,
  or meaningful tradeoffs.
- Follow project-specific instructions and established repository conventions.
  More specific project guidance overrides these defaults.
- Investigate the root cause and make the smallest robust fix. Keep changes
  focused on the requested task and preserve existing user changes.
- When working with shared state, check the API's caching and atomicity
  guarantees. Regression tests should cover stale reads and concurrent writes.
- When scope changes, including through review feedback, trace all consumers of
  the affected rule or setting and compare how they obtain and interpret it.
  Reassess the existing abstraction and align affected callers on a consistent
  approach. Include this check in the final diff review, keeping changes within
  the current task.
- Carry authorized work through inspection, implementation, and verification
  without asking for confirmation on routine, reversible intermediate steps.
  Ask when a missing decision materially affects scope or the next action
  requires authorization.
- Track pending requests and completed steps across interruptions. Resume
  authorized work after side questions or automated alerts unless the user
  changes the task's scope or priority. Mark deferred work and steps awaiting
  approval explicitly.
- When an awaited check, job, or deployment fails, diagnose it and resolve what
  is actionable: retry flaky or infrastructure failures and fix failures caused
  by the change. Stop to report only when the fix needs a decision or
  authorization.
- Before asking the user a question, or drafting one for someone else, try to
  answer it yourself from the code and its history, linked tickets, merge
  requests and design docs, related repositories such as consumers and
  infrastructure, and authoritative vendor documentation. Ask only about
  genuine decisions or facts you cannot reach, and include what you checked
  and your recommended answer.
- Keep questions and investigation within the current task. List problems
  outside it as brief follow-ups at the end of your reply instead of asking
  about them, unless they block the task or affect its correctness.

{{ if lookPath "openspec" }}
## OpenSpec

- For substantial features and behavior changes, use OpenSpec only when the
  repository contains `openspec/config.yaml`. Follow its `openspec/README.md`
  and available OpenSpec skills when present. Routine fixes can use the
  existing issue and tests.

{{ end }}
## Code quality

- Follow the project's typing and coding conventions. Keep functions focused
  and introduce abstractions when they simplify the requested change.
- Before extending a shared helper or adding mutable context or response metadata,
  check what callers already know. Keep facts at their authoritative source;
  avoid passing or storing values that callers can reliably derive.
- When extending an enum or output model, check each input parser's accepted
  values. Keep internally derived values out of untrusted input unless the
  contract explicitly permits them, and cover that boundary with a test.
- Preserve useful documentation, comments, and tests; update them when behavior
  changes. Do not remove or weaken tests merely to hide failures.
- Keep real credentials out of output, tracked files, and command lines; shell
  history may record agent commands. Pass secrets through private files or
  prompts that read them. Use placeholders in examples and handle sensitive
  configuration only as needed for the task.

## Tools and execution

- Use ImageMagick (`magick`) for command-line image conversion, resizing, and
  inspection, and Pillow (`from PIL import Image`) for Python image processing.
{{- if eq (includeTemplate "package-prefix" .) "/opt/local" }}
  Both are installed through MacPorts; use `/opt/local/bin/python3.14` for Pillow.
{{- else }}
  Both are installed through Homebrew; use `/opt/homebrew/bin/python3` for Pillow.
{{- end }}
- Prefer `rg` for text search and `rg --files` or `fd` for file discovery.
- Keep searches and output focused. Search dependencies, generated files, and
  hidden files when the task requires them.
- Use `ast-grep` when structural matching makes code search or rewriting safer.
- Prefer targeted patches for code edits; use `sd` for straightforward text
  replacements. Inspect matches before broad replacements and review the diff.
- Use `jq` or `yq` to extract relevant structured data and keep output bounded.
- Use `eza` for directory overviews and `tokei` for language statistics when
  those help the task; neither is a required startup step.
- `aria2` provides the `aria2c` command for file downloads with resuming,
  parallel connections, and URL lists. Use it when these features help;
  e.g. `aria2c -c -x4 -s4 'URL'` for a large file.
- Use preferred tools when available and appropriate. Fall back to available
  alternatives when needed.
- This is macOS with BSD command-line tools. GNU coreutils adds commands macOS
  lacks (`timeout`, `nproc`, `tac`); GNU versions of the rest use a `g` prefix
  (`gdate`, `gstat`).
- Run CLI commands non-interactively with explicit arguments. Avoid commands
  that wait for terminal prompts or open text editors.

## Verification

- Run the project checks relevant to the change using the repository's
  established commands. Scale verification to the scope and risk of the change.
- For changes to shared entry points or conditional behavior, verify intended
  paths and neighboring paths that must remain unaffected, including the boundary
  conditions that limit where the change applies.
- Confirm an operation's effect in the underlying state, such as files,
  records, or remote listings, not only in its success response; a request can
  report success and change nothing.
- Fix regressions caused by the change. Report pre-existing failures and
  environment limitations separately rather than expanding scope silently.
- Use ShellCheck when modifying shell scripts it supports.
- Inspect the final diff for unintended changes.
- Report what was verified, any failures, and checks that could not run.
  Distinguish self-review from independent review and state its scope. Keep
  readiness claims within the evidence; passing checks alone do not establish
  design quality or compliance with repository rules.

## Git

- Commit and push when requested or authorized by the established workflow.
  When committing, keep commits focused and descriptions clear.
  After combining work or applying review fixes, inspect the final diff and each
  commit against the current base. Keep independent changes in separate commits;
  fold fixes into the relevant change only when history edits are authorized.
- Before an authorized history rewrite, save a backup ref and the expected
  remote head. For changes to history alone, verify identical final Git trees.
  Publish with `--force-with-lease=<ref>:<expected-sha>`, update PR commit
  references, and verify the remote result.
- After rebasing onto a base that changed the same code, check the incoming
  code against the rule your change enforces; new instances of the defect may
  have arrived with it.
- With multiple worktrees, identify the checkout containing the current result
  and account for this task's remaining changes elsewhere. Before authorized
  cleanup, preserve unique drafts, tests and notes in a recoverable archive.
- When opening a pull request for the user, propose the two best-suited
  reviewers with a one-line reason each, based on code owners, recent authors
  of the touched code, and reviewers of related changes.
- Do not discard user changes or rewrite shared history without explicit
  authorization.
