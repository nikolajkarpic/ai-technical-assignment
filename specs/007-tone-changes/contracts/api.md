# Contract: Agent API

All routes need the signed identity, as before.

| Route | Body | Answer |
|---|---|---|
| `GET /tone` | | `ToneView` |
| `POST /tone/personal` | `{"text": "..." or null}` | `ToneView` |
| `POST /tone/company` | `{"text": "..." or null}` | `ToneView` |
| `GET /tone/company/versions` | | List of versions, newest first |
| `POST /tone/company/restore` | `{"version": 3}` | `ToneView` |
| `POST /tone/preview` | `{"text": "..."}` | `{"current": "...", "new": "..."}` |

`text` is required, so that an empty body does not remove a tone.

| Status | When |
|---|---|
| 403 | A company-wide route without the right |
| 404 | No such version |
| 422 | The text is not accepted. `message` says why, without repeating the text |
| 503 | The tone could not be read or saved, or the preview is not available |
