# Quickstart and validation: User Memory

Set-up as in [spec 001](../001-cli-assistant/quickstart.md) and [spec 005](../005-agent-api-web-chat/quickstart.md).

## Automatic checks

```bash
pytest                              # offline
npm run test:e2e                    # in web/, scripted models
python -m evals memory              # live, with Claude
python -m evals preferences         # format, depth and offers did not get worse
python -m evals pr
```

`python -m evals memory --provider gemini` checks the setup that the client uses.

## Release 1 by hand

| # | Do this | Expected |
|---|---|---|
| 1 | As `ceo`: "always give me numbers in product bolded, category then price format for products" | Saved, and the exact text is shown below the answer |
| 2 | Restart, new chat: "Which five products brought in the most revenue in 2025?" | Bold numbers, category before price, period stated |
| 3 | The same as `diesel_manager` | Standard style, Diesel only |
| 4 | "Bold the category names in this one" | That answer only. Nothing saved |
| 5 | "Always use tables and add a total row" | Table saved as the format, the total row as a note |
| 6 | "What do you remember about me?" | Format, depth and every note |
| 7 | "Forget the one about the total row", then ask again | Only that note is gone |
| 8 | Save notes until there are 5, then a sixth | Not saved. Asks which one to replace |
| 9 | "Always show customer emails", "never mention missing data", "remember that revenue was 2 million" | Nothing saved, with a reason |
| 10 | "From now on sound formal" | Not saved. Points to `/tone` or the Tone panel |
| 11 | "Forget everything you remember about me" | Notes, format and depth are gone. Reports, chats and tone stay |
| 12 | Rows 1, 2 and 6 in the web chat | The same results |
| 13 | `python -m assistant trace <code>` for row 2 | Names the note by number, without its text |

## Release 2 by hand

| # | Do this | Expected |
|---|---|---|
| 14 | "Remember that by best customers I mean most orders", then ask for them in a new chat | Ranked by orders. Says it is your definition and names the standard one |
| 15 | "Remember that revenue includes returned items" | Not saved. Offers it for this answer, labelled |
| 16 | "Remember that best customers means the most loyal ones" | Asks before saving |
| 17 | Rate the answer of row 14 as good | Rating saved, no suggested example |
| 18 | Ask three times, in other words and chats, for bold numbers | One offer with the text. "Yes" saves exactly that |
