# Contract: API

`POST /answers/{answer_id}/rating` with `{"rating": "good" | "bad" | null, "comment": "..."}`. `comment` is optional.

| Answer | When |
|---|---|
| 200 `{"rating": "good" \| "bad" \| null}` | Stored or removed |
| 401 | As for every endpoint |
| 404 | No such answer, another user's, or it cannot be rated |
| 422 | Another rating, or a comment above 1,000 characters |
| 503 | It could not be stored |

`TurnResult` has `answer_id` and `offer`. The messages of an opened chat have `answer_id` and `rating`.

No endpoint shows or decides on suggestions.
