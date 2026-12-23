# Quickstart and validation: Golden Bucket

Set-up as in [spec 001](../001-cli-assistant/quickstart.md).

## Automatic checks

```bash
pytest                                  # offline
python -m evals golden_bucket           # finding the right example, and using it
python -m evals golden --compare        # with and without the bucket
```

## Check by hand, with only a Gemini key

| # | Do this | Expected |
|---|---|---|
| 1 | As `ceo`: "How do shoppers in Texas and Ohio differ in spending in 2025?" | Checks and structure of the sample, figures from a new query |
| 2 | "and in Florida?" | Still a comparison of states |
| 3 | "Who were our best customers in 2025?" | Ranked by total spend, says so, offers number of orders |
| 4 | "by number of orders" | The same question, ranked that way |
| 5 | "Who are our best customers?" | Asks for the period, with choices |
| 6 | As `diesel_manager`: the question of row 3 | Diesel only |
| 7 | "What is the average age of our customers?" | An answer with its assumptions |
| 8 | `python -m assistant trace <code>` for rows 1 and 7 | Example, version and similarity. For row 7 no example |
| 9 | `python -m assistant gaps` | The question of row 7, not the ones of rows 1 to 6 |
| 10 | Only a Claude key, row 1 again | Works. The trace says `words` |
| 11 | Rename `golden_bucket/trios.toml` and ask row 1 | Still an answer |
