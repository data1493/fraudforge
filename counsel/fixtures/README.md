# Counsel fixtures (not a live book, not a spam list)

Synthetic, anonymized research **templates**. Names, venues, and URLs are fake (`example.test`). They show the clerk the row shape. They are not people to email.

| File | What it shows |
|---|---|
| `firms.json` | Three `firm-fixture-00N` rows. `do_not_contact=true`. `last_contact=null`. `status=research`. |
| `labels.jsonl` | One `send`, one `fix`, one `decline` training-signal line. `outbound=false`. Not a transmission log. |

Do not copy these into live `counsel/firms.json` as a claimed counsel book. Do not mail them.
