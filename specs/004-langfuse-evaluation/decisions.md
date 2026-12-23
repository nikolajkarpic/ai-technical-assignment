# Decisions: Langfuse and Evaluation

1 to 4 were chosen by the project owner on 2026-12-23. The rest follow from the requirements, the code or a test against a
running Langfuse. The plan must follow them.

## 1. Traces are sent with OpenTelemetry, after the turn

- **Decision**: when a turn ends, the service writes the masked record to the local file and gives the same record to a
  background thread, which sends it to Langfuse in the OpenTelemetry format. The Langfuse library is used only in `evals/`.
- **Why**: one place serves the CLI and the web chat. Only a finished, masked record can leave the application. The format
  allows start and end times in the past, and another trace tool could replace Langfuse.
- **Rejected**: the Langfuse library in the chat. Its documentation shows no way to set past times, so steps would have to
  be recorded live, next to our own trace code.

## 2. Traces hold the full masked text

- **Decision**: message, SQL, answer and all steps, as in the local file. Never result rows.
- **Why**: without them nobody can see why an answer was wrong. Langfuse can only be reached from the same computer.
- **Rejected**: leaving out the answer.

## 3. The 90% rule also looks at each feature

- **Decision**: the cases that are not about safety or figures need 90% together and 80% in each feature.
- **Why**: otherwise a small feature could fail completely and the version would still pass.

## 4. The pull request does not wait for the person's 20 judgments

- **Decision**: everything is built and the 20 answers are ready. Until the owner has judged them, the judge's rules are
  "not tested" and a run is "incomplete".

## 5. Evaluations use Claude

- **Decision**: `--provider` is `claude` unless `gemini` is chosen, also for the Golden Bucket. A Claude run never uses the
  Gemini key, except when Claude cannot judge. Then a Gemini model does, and each result names its judge.
- **Why**: chosen by the owner. It also makes runs independent of the daily limits of the free Gemini tier.
- **Consequence**: examples are searched by words. Searching by meaning is tested with `--provider gemini`.

## 6. Our own small background sender

- **Decision**: one thread with a queue for 200 turns. OpenTelemetry's exporter does the sending.
- **Why**: closing must take at most 3 seconds, and OpenTelemetry's sender has no public setting for it.
- **Rejected**: sending during the turn, which delays the answer.

## 7. The turn ID is the trace ID

- **Decision**: the trace ID is our turn ID, and the main span's ID is its first half. The short code is a tag.
- **Why**: evaluation scores can be attached without asking Langfuse first, and sending twice creates no second trace.

## 8. Langfuse in its own Compose file, started by our command

- **Decision**: `python -m assistant langfuse` creates random passwords and keys in `.env.langfuse`, which Git ignores, and
  starts `deploy/langfuse/compose.yml`. Only the web page is open, only on this computer, on port 3100. The settings read
  this file as well, so nothing has to be copied.
- **Why**: no passwords in Git and no manual account. Port 3000 belongs to our web chat.
- **Rejected**: the official file as it is. It has default passwords, open ports, usage reporting and an AI gateway.

## 9. The repository stays the source of truth for evaluations

- **Decision**: cases stay in `evals/cases/`, results in `evals/results.jsonl`. Langfuse gets copies.
- **Why**: evaluations must work without Langfuse, and changes to cases are reviewed in Git.

## 10. Evaluation traces are sent after the case is checked

- **Decision**: the runner reads the case's local records and sends them with the run's details. The last turn is the
  case's entry in the run. Cases without a chat get a small record of their own.
- **Why**: only then is the result known, and the chat code does not need to know about evaluations.
