# Data Model: User Memory

All tables are in the existing SQLite file and are created at the next start. Times are UTC.

## `memories` (release 1)

| Column | Rule |
|---|---|
| `id` | Whole number, never reused. The model and the tools use it to name an item |
| `user_id` | From the session |
| `kind` | One of the kinds in `assistant/memory.py`. The table does not check it, so that a new kind needs no migration |
| `text` | Not empty. Unique for each user and kind |
| `updated_at` | |

## Kinds

| Kind | Release | Most items | Characters | May affect |
|---|---|---|---|---|
| `style_note` | 1 | 5 | 1 to 150 | How a reply looks |
| `definition` | 2 | 10 | 1 to 150, as `term = meaning` | What a vague word or the user's own term means |

An item of a kind that is not in the list is not used. It is still listed and can be forgotten.

## Checks of a text

In this order, before saving and again when read for a turn:

1. Line breaks and repeated spaces become one space.
2. The length fits the kind.
3. No control characters, no private data, no placeholder of the masker.
4. The check of the kind. For a definition: it has a term and a meaning, and the term is not a fixed measure (FR-029) or one of its
   listed synonyms, ignoring capitals, punctuation and a plural.

An item that fails when it is read is left out of that turn, and its number is logged without the text.

## Changes

| Action | Result |
|---|---|
| Save | New row. The same text again changes nothing |
| Save with `replaces` | That row gets the new text. It must be the user's and of the same kind |
| Save at the limit | Nothing is saved. The items are returned, so that the user can choose |
| Save a definition of a term that has one (release 2) | Replaces it |
| Forget items | Only the user's rows are deleted |
| Forget everything | In one transaction: all rows of the user, format, depth and counted style requests. Offers already made stay |

## Learning (release 2)

| Table | Columns |
|---|---|
| `style_wishes` | `id`, `user_id`, `text` (checked like a note), `created_at`, `offered_at` (empty until offered) |
| `style_wish_requests` | `wish_id`, `turn_id`, together the key, so one message counts once |

The model sees the 10 most recently used wishes that were not offered yet. Requests for a format or depth stay in `style_requests`.

## Turn record

`memory`: the kind and number of each item that applied, such as `style_note 3`, or `not readable`. Never the text. Old records without it
can still be read.
