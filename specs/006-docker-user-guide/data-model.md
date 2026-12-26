# Data: volumes

No change to the database.

| Volume | Content | Used by |
|---|---|---|
| `app-data` | SQLite database and local trace file | `api`, `cli` |
| `app-secret` | Token secret | `setup`, `api`, `chat` |
| `langfuse-secrets` | Passwords and keys of Langfuse | `setup`, Langfuse |
| `langfuse-keys` | Only the two API keys | `setup`, `api`, `cli`, `cases` |
| `postgres`, `clickhouse`, `redis`, `minio` | Langfuse, unchanged | Langfuse |

`setup` never changes a value that exists. If both a volume and `.env.langfuse` have one, the volume wins.
