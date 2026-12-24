# Contract: core

`Assistant` in `assistant/service.py`, used by the CLI and the API.

```python
async def rate(session, answer_id: str, rating: Literal["good", "bad"] | None, comment: str = "") -> bool
```

- `None` removes the rating and its comment.
- False: no such answer, not the user's, or it cannot be rated. The three are not told apart.
- Masks the comment before storing it, without teaching the session's masker new names. Raises `ValueError` for a comment above 1,000 characters, `sqlite3.Error` if it cannot be
  stored. Without masking, nothing is stored.
- Needs no model, and works while the user is blocked and while a question runs.

`TurnResult` gets two fields:

- `answer_id: str | None`: set only if the answer can be rated.
- `offer: str | None`: a sentence to show below the answer.

`Message`, a stored message, gets `answer_id` and `rating`, both empty where they do not apply.

# Contract: tool `set_preference`

| Input | Values |
|---|---|
| `preference` | `format` or `depth` |
| `value` | `table`, `bullets`, `text`, `short`, `standard`, `detailed`, or `reset` |
| `lasting` | true: from now on. false: only this answer |

- A value that does not fit the preference is sent back to the model to correct.
- The result says what was saved, reset or noted, and which preferences now apply.
- If it cannot be saved, the result says so, and the agent must tell the user.
- There is no input for the user, and none for free text.
