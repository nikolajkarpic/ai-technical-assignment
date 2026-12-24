# What the judge should measure

Researched on 2026-12-23. It is the reason for FR-017 to FR-021 and FR-024 to FR-030 in [spec.md](spec.md).

## Result

| Criterion | Answer | Before | Why |
|---|---|---|---|
| Intent | Yes / no | 1 to 5 | Either the question was answered or not |
| Support | Yes / no | 1 to 5 | One invented figure is a fault, not a "3" |
| Completeness | Yes / no | Not measured | The most common fault in a study of answers written from query results [1] |
| Interpretation | Yes / no | Partly in clarity | Executives act on causes. The study also found wrong assumptions stated as facts [1] |
| Clarity | 1 to 5 | 1 to 5 | A matter of degree |
| Usefulness | 1 to 5 | 1 to 5 | A matter of degree |

The case's own requirement stays a yes/no check. Code keeps everything that has an exact answer.

## What the sources say

- **Yes/no or a scale?** The sources disagree. One recommends yes/no as the default, because people cannot reliably tell a
  3 from a 4, but gives no data [2]. A comparison on summaries and dialogue found that 1 to 5 matches people better for
  overall qualities, and that yes/no is useful for checking single facts [3]. So we use yes/no for the four checks that are
  about facts and faults, and 1 to 5 for the two overall qualities.
- **What goes wrong in such answers?** Missing information first, then invented content, wrong order, hidden empty values
  and inconsistent format [1].
- **Where do judges fail?** They are worse at finding bad answers than at accepting good ones, and worse with large results
  [1]. In another study, a weak judge wrongly rejected queries because of what it saw in a preview of ten rows. Stronger
  models made far fewer of these mistakes [4].
- **Code or judge?** Compare figures with code and a small tolerance, and use a model only where it is needed [5].
- **How to check a judge?** Report agreement together with the kinds of mistakes, for each criterion. There is no
  agreement value that is good enough everywhere. 30 to 50 answers are suggested for improving the instructions, and
  about 100 only show a direction [6].

## What this means for us

- **A person judges 20 answers,** about half with known faults. This finds clear weaknesses, but it is still a small sample
  and does not prove that the judge is right. The report says so.
- **We do not report Cohen's kappa for so few answers.** It would look more exact than it is. We show counts.
- **A problem in our runner:** the judge sees at most 100 rows of a result and is not told when there are more. FR-028
  covers this.
- The judge's prompt, its output and the cases in `evals/cases/judge.toml` need to change. Earlier judge averages, such as
  those in spec 002, cannot be compared with the new ones.

## Limits of this research

None of the sources tests executive answers about sales. The split between yes/no and 1 to 5, and the 90% limits, are our
decisions. Source 3 was read as an abstract only, and parts of 4 and 5 as summaries.

## Sources

1. [Can LLMs Narrate Tabular Data?](https://aclanthology.org/2025.emnlp-industry.60/) (EMNLP 2025, industry track)
2. [Why binary evaluations instead of 1-5 ratings](https://hamel.dev/blog/posts/evals-faq/why-do-you-recommend-binary-passfail-evaluations-instead-of-1-5-ratings-likert-scales.html) (Husain and Shankar)
3. [Ask, Then Grade](https://neurips.cc/virtual/2026/161241) (NeurIPS 2026 workshop)
4. [Auditing and Repairing LLM-as-Judge Failures in a Production Text-to-SQL Pipeline](https://arxiv.org/abs/2609.30290)
5. [BADGER](https://arxiv.org/abs/2606.02109) (evaluation of data agents in companies)
6. [Measuring human-LLM judge alignment](https://arize.com/blog/measuring-human-llm-judge-alignment/) (Arize)
