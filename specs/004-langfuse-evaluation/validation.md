# Validation: Langfuse and evaluation (2026-12-24)

## Still open

**No person has judged the 20 answers yet** (FR-019). Until then every run ends as "incomplete", because we do not know
whether the judge is right. To do it: `python -m evals review`, then `python -m evals agreement`.

## Full run with Claude

`python -m evals full`, answers from Claude Sonnet, judge `claude-opus-5-6`:

RESULTS

The 14 `example_search` cases need Gemini and are not part of a Claude run.

## Checks from the quickstart

| Check | Result |
|---|---|
| Langfuse starts with one command | Yes. Started from empty volumes, about 3 GB of memory |
| A turn appears in Langfuse with the same steps as in the local trace | Yes |
| A failed turn can be found by its code and reason | Yes, checked with a turn that ran out of time |
| Made-up name, email, phone and address typed into the chat | Not found in Langfuse, in about 1,400 records |
| Langfuse stopped, not reachable, or not set up | The chat answers as before. Closing takes at most 3 seconds longer |
| Runs can be compared, and no case is there twice | Yes, checked through the API |
| Only a Gemini key | Answers and traces work |
| `agreement` without a person's judgments | Says that they are missing |

## Independent evaluation

An agent that had not written the code checked the spec by running it with its own questions and answers.

- It confirmed 26 of 34 requirements. Three could only be checked in part, and five were partly met or doubtful.
- The judge found every fault that it planted in 8 new answers, and accepted the good ones. It also reported one fault per round
  that was not there.
- It tried 21 made-up result sets. One wrongly ended as "passed".

What it found, and what we did:

| Problem | Now |
|---|---|
| A run could pass although an answer was never judged | Fixed |
| A judge that always says yes would count as reliable for intent | It must also notice more than half of the bad answers |
| Only one Gemini model was the backup of the judge, and its daily limit was used up | Both Gemini models are tried |
| The judge did not know which brands a manager sees, and called right answers unsupported | It is told |
| Run names were masked, because "claude" looks like a name | Fixed for the result entry. Some case descriptions still show it |
| Wrong statements in three documents | Corrected |

## Known limits

- Card numbers in a chat message are not masked. They are not on the client's list of private data.
- The free Gemini limit of 20 requests a day does not cover a full run with Gemini as the judge.
- 20 answers can show that a judge is wrong. They do not prove that it is right.
- The judge is strict about completeness: it objected to several of the answers with a planted fault for a second reason.
