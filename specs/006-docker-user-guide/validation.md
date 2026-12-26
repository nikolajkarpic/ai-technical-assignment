# Validation: Docker Setup and User Guide (2026-12-26)

Docker Desktop with WSL 2, Compose 5.3.1. Test projects with their own names, data and ports. The numbers are those of
[quickstart.md](quickstart.md).

| # | Check | Result |
|---|---|---|
| 1 | Fresh start | Web chat after 16 seconds, before Langfuse, which needed about 40. Images were already downloaded |
| 2 | Environment only | Works without `.env`. If both have a value, the environment wins |
| 3 | Missing settings | The web chat names a missing model key, project or Google login |
| 4 | Langfuse | The demo login works and a wrong password does not. All 152 evaluation cases are there. The trace has the code of the answer as a tag |
| 5 | Langfuse stopped | A live question is answered, and its trace is in the local file |
| 6 | Command line chat in Docker | Lists the chat made in the web chat |
| 7 | `down`, then `up` | Chats and traces are still there. Checked with a chat, not with a saved report |
| 8 | Langfuse set up by the earlier version | Updated while running. Its keys and old password still work, and `.env.langfuse` is unchanged |
| 9 | Docker first, then `python -m assistant langfuse` | Saves the same keys, and Langfuse accepts them. No trace was sent from outside Docker |
| 10 | Search for the real keys and the Google login | None in the images, their history, Git or the logs |
| 11 | Ports | Only on 127.0.0.1. The API and the databases have none |
| 12 | Guide without Docker, on a clean copy | The command line chat answers. The web chat starts and reaches the API |
| 13 | Tests | All pass, also the offline evaluation |

Memory of all containers without load: about 2 GB. The web app has only the secret that signs its tokens.

## Found and fixed

- Docker Desktop creates an empty folder if the Google login file is missing, although it is told not to. The chat now explains it.
- A setting that is listed without a value in `compose.yml` hides the value from an `env_file`, so the chosen Langfuse password has its own name.

- The review found seven problems, all fixed: Windows line endings in `start.sh`, no hint about old Langfuse passwords, an apostrophe in
  the Langfuse password, a changed Langfuse port, the message for a missing Google file on Linux, `suggestions approve` losing its
  result in Docker (now refused), and the step that evaluation results need to reach Langfuse.

- The second round found eight more, all fixed: file rights after a clone with a strict umask, other keys in `.env.langfuse` than in Docker,
  no hint when an image cannot be downloaded, names looked up outside Docker when Langfuse is off, old evaluation cases copied over newer
  ones, SELinux (not tested, no such system), no hint that `executives.toml` needs `--build`, and all Langfuse passwords in the API
  container (now only the two keys). The full start and a live question were checked again afterwards.

- The third round found three more, all fixed: a proxy set in Docker stopped the web chat, a wrong setting gave no reason on the screen,
  and a Langfuse password with fewer than 8 characters. The project owner decided to stop the review after this round.

## Only Gemini

With only the Gemini key, one of two questions ran out of time: two calls to `gemini-helium` took about 40 seconds each. A call outside
Docker at that time failed with "503", so the model was overloaded, and Docker is not the cause. The other question was answered.

## Not checked

- macOS, Windows without WSL, and Docker without Docker Desktop. The CI job covers the last one, once it has run.
- The download time of a first start.
- A small or full evaluation with real models. The agent did not change.
