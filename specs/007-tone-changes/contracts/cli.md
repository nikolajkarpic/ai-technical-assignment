# Contract: CLI

| Command | Who | Does |
|---|---|---|
| `/tone` | Everyone | Shows both tones, which one applies, and the commands this user may use |
| `/tone set <text>` | Everyone | Saves the personal tone |
| `/tone preview <text>` | Everyone | Shows the example in the current and in the new tone. Saves nothing |
| `/tone remove` | Everyone | Removes the personal tone |
| `/tone company set <text>` | CEO | Saves the company-wide tone |
| `/tone company history` | CEO | Lists the versions |
| `/tone company restore <number>` | CEO | Makes that version live again. `0` is the built-in tone |

- The text is taken as typed, without quotes around it.
- After a company-wide change: "This is now live for everyone without a personal tone."
- If the CEO has a personal tone, they are also told that they will not see the change in their own replies.
- A manager who uses `/tone company` is told that only the CEO can change it.
- An unknown or incomplete `/tone` command shows the list of commands. Nothing is sent to the assistant.
