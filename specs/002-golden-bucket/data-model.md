# Data Model: Golden Bucket

## Trio (`golden_bucket/trios.toml`, one `[[trio]]` each)

| Field | Type | Rule |
|---|---|---|
| `id` | text | Unique, such as `compare-two-states` |
| `question` | text | The analyst's question |
| `also_asked` | list of text | Two or three other wordings. Used for the search only |
| `sql` | text | One SELECT on the four plain tables. Must pass the SQL check |
| `report` | text | Method, checks, structure and wording. No results: placeholders such as `<revenue>` instead of figures |
| `definitions` | list of text | Names of the shared definitions used, such as `revenue` |
| `status` | `draft`, `approved` or `retired` | Only `approved` is used |
| `author` | text | `sample` for ours |
| `version` | whole number, from 1 | Raised with every change |
| `checked_on` | date | When the query was last run |
| `not_brands` | list of text, optional | Words from the brand list that are normal words in this trio |

An approved trio that names a brand is not used, unless the word is in `not_brands`. `python -m assistant suggestions` lists
such trios. Drafts and retired trios are ignored without a message, so a draft may be incomplete.

A good rating that a person approves becomes a draft. To complete it, follow the comment above it, set the status to
`approved` on your own computer, run `python -m evals golden`, and commit only if nothing got worse. A draft is not used, so
the evaluation cannot test it.

A damaged trio is skipped and named in the log and in the setup check. A missing or unreadable file means an empty bucket.

## Match (in memory and in the trace)

`trio` (the trio), `similarity` (0 to 1), and for the whole search `method`: `meaning`, `words` or `none`.

## Gap (table `gaps` in the local database)

| Column | Rule |
|---|---|
| `id` | Whole number |
| `question` | Masked and rewritten |
| `method` | How it was searched: `meaning`, `words` or `none`. Words miss more, so such an entry may have an example |
| `closest` | ID of the closest trio, or empty |
| `similarity` | Of the closest trio, or empty |
| `created_at` | UTC |

Written only when a query has worked for the question and no example was similar enough. No user ID: analysts need the
question, not who asked it.

## Trace

One step of kind `examples`: the method, and the ID, version and similarity of each trio used, or of the closest one.
