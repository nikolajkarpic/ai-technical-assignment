# Validation: User Memory, release 1 (2026-12-26)

Style notes only. Personal definitions and learning (release 2) are not built. Answers from Claude Sonnet, judged by Claude Haiku.

## Automatic checks

| Check | Result |
|---|---|
| Offline tests, final code | All pass, also in CI |
| Browser tests | 44 of 45 in the full run. The last one, new, had a wrong locator. Corrected, and both tests of this spec pass |
| `python -m evals memory`, after the review fixes | 17 of 17. 16 of 16 before, without the case that the review added |
| Changed or new cases of `access` (4) and `preferences` (3) | All passed, before the review fixes |
| `python -m evals pr` and `memory` by a separate agent | See the comment on the pull request |

Not run: the rest of `access` and `preferences`, `--provider gemini`, and the manual list in quickstart.md. The browser tests use scripted
models.

## Code review

One round by a separate agent (Claude Sonnet). Fixed:

| Found | Fix |
|---|---|
| "What do you remember?" could fail when a note holds an amount or a year | Texts of the memory are left out of both checks, in any case and longest first. "< 10%" is no longer changed |
| A name split over two lines was saved, shown and then refused on every read | The check also runs after the white space is cleaned |
| "Back to normal" deleted all notes for good | The instructions ask back if it is unclear. New case `normal-is-not-forget` |
| The saved text disappeared from an answered deletion card | Kept in the web chat and the API |

Not fixed: a reopened chat shows the saved line as Markdown, so a note with `**` in it looks different there. If `forget` works and the
turn then fails, no line says so.

## With the figure check of pull request 12

Merged into this branch. The texts of the memory are also left out of that check, so that quoting a note such as "bold amounts over
$1,000" is not questioned.

## Known limits

- The model decides what is a lasting style. The instructions and the evaluation cover this, code does not.
- A note can carry an instruction. Queries, brands, private data and deletion are protected in code, whatever it says.
- Ordinary words that look like names are refused in a note.
