# Research: Docker Setup and User Guide

- **Created secrets**: tested on 2026-12-26 with Compose 5.3.1. A service that has finished successfully can be waited for,
  `up --wait` accepts it, and the secret is the same after `down` and `up`.
- **Third-party images**: every image of Langfuse has a known start command (`docker image inspect`), so each can read the
  secrets file first and then start as before. Images run as different users, so the file must be readable by all of them inside
  the volume. Still to be tested: the shell in the `minio` image, which our file already uses.
- **Reaching the API**: it listens on 127.0.0.1 only. It needs a setting for the address, which stays 127.0.0.1 by default. In
  Docker, its port is not published. It does not check the host name, so `http://api:8000` is accepted.
- **Google file**: the login file is readable by its owner only, so `api` and `cli` must be able to read files of another user.
  They run without all other special rights.
- **Settings**: `env_file` with `required: false` takes over an existing `.env.langfuse` and does not need one.
- **To check while building**: that Langfuse accepts the demo password, and leaves the password of an existing login unchanged.
