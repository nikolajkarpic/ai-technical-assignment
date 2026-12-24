# Quickstart: checks for this spec

Needs Docker for Langfuse, and the keys in `.env`.

1. `python -m assistant langfuse`, then open the printed address and log in.
2. Ask a question in the CLI. It appears in Langfuse within 30 seconds, with the same steps as `python -m assistant trace <code>`.
3. Cause a failure and find it by its code in the tags.
4. Send a message with a made-up name, email and address. Search Langfuse for them: nothing is found.
5. `python -m assistant langfuse --stop`, then ask again: the answer is as fast as before, and the program closes promptly.
6. Rename `.env.langfuse` and ask again: nothing changes for the user.
7. `python -m evals pr` twice: two runs can be compared in Langfuse, and no case is there twice.
8. `python -m evals agreement` before judging: it says that the person's judgments are missing.
9. Run the assistant with only a Gemini key: answers and traces work.
