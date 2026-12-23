# Contract: command line

| Command | Purpose |
|---|---|
| `python -m assistant` | Choose an executive and start chatting |
| `python -m assistant --user ceo` | Start directly as one executive |
| `python -m assistant trace <code>` | Show the steps of one turn |
| `python -m assistant stats` | Show the main figures |

Inside the chat:

| Input | Effect |
|---|---|
| any text | Sent as a message |
| `/chats`, `/open <number>` | List and reopen own chats |
| `/reports`, `/report <number>` | List and read own reports |
| `/switch` | Choose another executive, starts a new chat |
| `/help`, `/quit` | Help, close |
| Ctrl+C | Stop the question, cancel a waiting deletion, or close when idle |

- The slash commands above never use a model and also work while blocked.
- Startup checks the keys and Google Cloud access, and explains any problem in plain language.
- Each kind of reply is shown differently: answers as text and tables, reports in a frame with their
  number, questions with numbered choices.
