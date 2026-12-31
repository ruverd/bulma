# Failure classes (LSTM)

| Class | Action |
|---|---|
| Review still valid | **fix** |
| Review stale / wrong / YAGNI | **skip** + cite (path, test, or DECIDE) |
| Patch did not address the comment | **prove** fail → patch; do not dismiss |
| Merge conflict | rebase, always |
| CI red, even before this run or without review comments | **ci_fix** automatically, then prove and re-check; no explicit request or `--force` needed |
| CI pending / missing / unknown | **ci_watch**, persist and resume; never done |
| CI retry cap / external blocker | escalate with head, failed check URLs/logs and attempts; never claim green |
| Local proof/test red | return to patch or ci_fix per fix_source; never `--no-verify` |
| Unclear product / security | ASK last resort or escalate |
| Unrelated bug | note; do not pad this PR |
| Comment with no 👍 or no reply | reply is not done; go back |
| `CHANGES_REQUESTED` still on a processed review | dismiss only when its complete feedback is proved fixed; otherwise retain it and report outstanding concerns ([GITHUB.md](GITHUB.md)) |
| GitHub reply posted without kevin | rewrite and POST again; never leave the first draft |
