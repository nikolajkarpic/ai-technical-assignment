# Contract: web chat

- Below each answer with an `answer_id`: two buttons, "Good answer" and "Bad answer", with `aria-pressed`. The chosen one differs by
  more than colour.
- A click stores the rating at once. A click on the chosen one removes it.
- After "bad", an optional comment field appears, with "Send" and at most 1,000 characters.
- If storing fails, the earlier state comes back with a plain message.
- The buttons work with the keyboard, and while another question runs.
- `offer` is shown below the answer as plain text. The user answers it in the chat.
