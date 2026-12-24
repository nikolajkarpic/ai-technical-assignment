# Data Model: Preferences and Ratings

All tables are in the existing SQLite file. Times are UTC. Every read and write of a user's data filters by `user_id`.

## `preferences`

| Column | Rule |
|---|---|
| `user_id`, `kind` | Together the key. `kind` is `format` or `depth` |
| `value` | For `format`: `table`, `bullets`, `text`. For `depth`: `short`, `standard`, `detailed`. Checked by the database too |
| `updated_at` | |

No row means the standard style. Resetting deletes rows.

## `style_requests` (for counting only)

| Column | Rule |
|---|---|
| `turn_id`, `kind` | Together the key, so one message counts once per kind |
| `user_id`, `value`, `created_at` | `value` as above |

Not written if the value is already the user's saved preference.

## `offers`

`user_id` and `kind` together are the key, plus `value` and `created_at`. The key makes a second offer impossible.

## `messages`: new column `can_rate`

0 or 1, default 0. Added to existing databases, as was done for `gaps.method`.

## `ratings`

| Column | Rule |
|---|---|
| `turn_id` | Key. Must belong to a message of this user with `can_rate` = 1 |
| `user_id`, `code` | `code` is empty if the trace record was not found |
| `rating` | `good` or `bad` |
| `comment` | Masked, or empty. The typed comment has at most 1,000 characters |
| `queries` | List of queries that worked. Only for `good` |
| `suggestion_id` | Empty if there is none |
| `created_at` | Of the last change |

## `suggestions`

| Column | Rule |
|---|---|
| `id` | Whole number, never reused |
| `kind` | `example` (from good ratings) or `test` (from bad ones) |
| `question` | Masked. The rewritten question, or the message if the safety check refused it |
| `question_key` | The question without capitals and punctuation. At most one open suggestion per `kind` and key |
| `status` | `open`, `approved`, `rejected` or `withdrawn` |
| `decided_before` | 1 if an earlier one with the same `kind` and key was approved or rejected |
| `created_at`, `decided_at` | |

The number of ratings, the codes, the comments and the most recent queries come from `ratings`.

```mermaid
stateDiagram-v2
    [*] --> open: first rating
    open --> open: same question rated again
    open --> withdrawn: last rating changed or removed
    open --> approved: person approves
    open --> rejected: person rejects
```

After `approved` or `rejected`, a new good rating creates nothing. A new bad rating creates a new `open` one with `decided_before`.
After `withdrawn`, both create a new one. Rating the same answer again with the same choice only changes the comment.

## Files

- **Draft example** in `golden_bucket/trios.toml`: `id` = `suggestion-<number>`, the question, the queries, an empty `report`, `status` =
  `draft`, `version` = 1. A comment above it lists the words to make general. New optional field for every trio: `not_brands`, a list
  of words that are in the brand list but mean something else here.
- **Unfinished case** in `evals/cases/from_ratings.toml`: `id`, `issue`, `user`, `turns` with the question, and `unfinished = true`. No
  comment from the user.
