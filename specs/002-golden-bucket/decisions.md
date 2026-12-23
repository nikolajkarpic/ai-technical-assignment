# Decisions: Golden Bucket

Approved by the project owner on 2026-12-23. The plan must follow them.

## 1. Our code always looks for examples, before the agent starts

- **Decision**: after the safety check, the service looks for matching trios and gives them to the agent with the question.
- **Why**: the client requires that the bucket is used. Code does it every time, a model may forget. It also needs no
  extra model step, so the answer is faster.
- **Rejected**: a search tool that the agent calls when it wants to. It can be skipped, and each call costs a model request.

## 2. Search by meaning, with a search by words as backup

- **Decision**: a Gemini embedding model compares the question with the trios. Without it, plain Python compares words.
- **Why**: "shoppers in Texas" and "customers in Texas" must match. A Gemini key is the one key the client has. The backup
  needs no key and no network, so a failure never stops an answer.
- **Rejected**: words only, because different wording is missed. A model that picks the examples, because it is slower and
  costs more. A second embedding provider, because Claude has no embedding model and another key would be needed.

## 3. Six trios in one text file, compared in memory

- **Decision**: `golden_bucket/trios.toml`, read at startup. Embeddings are made at the first question and kept in memory.
- **Why**: readable and easy to review in Git, the same format as the evaluation cases, and nothing can get out of sync.
- **Rejected**: a vector database, which adds a service and brings nothing for six trios. Stored embeddings, which become
  wrong when somebody edits a trio or changes the model. Production does use a database, see decision 7.

## 4. Trios are reference only

- **Decision**: up to three, marked as reference. The shared definitions, access, privacy and safety rules win over them.
  Figures always come from a new query.
- **Why**: an example may be old, wrong or contain text that looks like an instruction. The checks in code from spec 001
  still apply, so a bad example cannot open access.
- **Rejected**: running the example's query again with other values. It breaks as soon as the question differs a little.

## 5. Sensible defaults instead of always asking

- **Decision**: "best customers" means total spend. The answer says so and the user can change it. The assistant asks when
  the answer would change a lot and there is no default, above all when the period is missing.
- **Why**: a client answer. It replaces the rule "always ask first" of spec 001.
- **Rejected**: always asking, which slows executives down and ignores what analysts already decided.

## 6. Questions without an example are kept

- **Decision**: they are stored masked in the local database, and a developer command lists them.
- **Why**: they show which trios to write next. The local database already exists.
- **Rejected**: only the trace file, because it is harder to search and mixes them with everything else.

## 7. Production (design only)

- **Decision**: trios in Cloud Storage, searched in PostgreSQL with pgvector, by meaning and by words. New trios are checked
  automatically. Low risk goes live by itself, high risk is decided by an analyst, and samples are checked afterwards.
- **Why**: a client answer: human review alone does not scale. PostgreSQL is already used for chats and reports.
- **Rejected**: an analyst approves everything, which does not scale. Everything automatic, because one wrong definition
  would spread to many answers.
