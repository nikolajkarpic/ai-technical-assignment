# Data Model: Tone Changes

Both tables are in the existing SQLite file. Times are UTC.

## `company_tones`

| Column | Rule |
|---|---|
| `version` | Whole number, never reused |
| `text` | 1 to 500 characters. Empty (NULL) means the built-in tone |
| `user_id` | Who made the change, from the session |
| `restored_from` | The version it was copied from, if it was restored |
| `created_at` | |

The highest version is live. No row means the built-in tone. Rows are only added, never changed or deleted: restoring version 2 adds a
new version with its text. Two changes at the same time get two versions, and the later one is live.

## `personal_tones`

| Column | Rule |
|---|---|
| `user_id` | Key, from the session |
| `text` | 1 to 500 characters |
| `updated_at` | |

No row means that the company-wide tone applies. Removing the tone deletes the row.

## Checks of a text

In this order, for both levels and for a preview:

1. Spaces and line breaks at both ends are removed. Nothing else is changed.
2. It has 1 to 500 characters, and no control characters except line breaks and tabs.
3. The private-data check finds nothing.

The tables check the length too. A tone is checked again when it is read for a turn. One that fails is treated as "cannot be read".

## Which tone applies to a turn

1. The user's personal tone.
2. The live company-wide tone.
3. The built-in tone, also if reading fails.

The turn record gets `tone`: `personal, saved <time>`, `company v<version>`, `built-in` or `built-in (not readable)`. It does not hold the
text.
