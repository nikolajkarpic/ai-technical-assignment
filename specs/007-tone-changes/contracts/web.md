# Contract: Tone panel

A "Tone" button in the top bar opens a panel in the place of the report panel. Only one of the two is open at a time. It closes with
Close or Escape, and focus returns to the button. Switching executive closes it.

| Part | Everyone | CEO only |
|---|---|---|
| My tone | Text field with a counter to 500, Preview, Save, Remove | |
| Company tone | Text, read-only | Text field with a counter, Preview, Save, Use built-in |
| History | | Versions with date and text. The live one is marked, the others have Restore |

- The panel says which tone applies now.
- Next to the CEO's field: "Everyone can read this. Do not include results."
- Preview shows "Current tone" and "New tone", marked as an example with made-up figures. It is never needed before Save.
- After Save, a status line says that the change is live and for whom. An error keeps the typed text.
- Everything works with the keyboard, and status lines are announced, as in the report panel.
