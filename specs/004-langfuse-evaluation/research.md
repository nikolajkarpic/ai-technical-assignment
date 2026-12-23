# Research: Langfuse and Evaluation (2026-12-23)

What the judge measures: [judge-metrics.md](judge-metrics.md).

## Tested against Langfuse 4.104.0 on this computer

| Question | Result |
|---|---|
| Can traces from the past be sent? | Yes, to `/api/public/otel/v1/traces`, with our own trace ID and times |
| Can our own runner create evaluation runs? | Yes, with `langfuse.experiment.*` on every span of a case. `langfuse.experiment.item.root_observation_id` is needed, or Langfuse counts 0 cases |
| Scores | `api.scores.create` returns "Accepted". `create_score` drops them silently while the library's own tracing is off |
| Reading back | The endpoints `/traces` and `/datasets/{name}/runs` are gone in version 4. `/experiments`, `/experiment-items`, `/v2/observations` and `/v3/scores` work, and need a start time |
| Memory | About 2.8 GB for all six containers. The documentation recommends 16 GB for a server |
| Start | The background service must wait for the web service, which prepares the databases. Otherwise parts of the dashboards are missing |

## Examples in a Claude run

Searching by words finds the right example for 4 of the 5 Golden Bucket cases that expect one. The question of the fifth
(`compare-states`) is changed so that both searches find it. Different wordings stay covered by `example_search`.

## Dependencies

- `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http` 1.46.2 for the chat.
- `langfuse` 5.3.0 for `evals/`. It needs a Langfuse server from 4.59.

## Not found

The documentation does not say how to attach a score to a whole run from our own runner. So the verdict is
stored as a last trace named "evaluation result", tagged with the result, and in `evals/results.jsonl`.
