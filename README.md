# 📚 QuizFetch

Forward Telegram **quiz polls** to your bot, send `/start`, and they are saved as JSON in this repo.

## How it works

```
anyone ── forwards quiz ──▶ bot
admin  ── /start ─────────▶ bot
                             │
       GitHub Action (schedule, or "Run workflow") reads the updates
                             │
    state/inbox.json ── on /start ──▶ quizzes/*.json ──▶ one summary to the admin
```

- **Anyone** can send quizzes. They wait in `state/inbox.json`.
- Only `ALLOWED_USER_IDS` can run `/start`, in a private chat with the bot. Others are ignored.
- A Telegram message cannot wake GitHub, so the workflow checks on a schedule, which GitHub
  often runs hours late. For an instant result, send `/start`, then
  **Actions → Fetch Telegram Quiz → Run workflow**.
- Each batch of updates is pushed to GitHub before Telegram is told to delete it.

The summary:

```
QuizFetch Complete

Added: 25
Duplicates: 8
Hidden answers saved: 17
Total quizzes: 1200
```

## Setup

1. Telegram → **@BotFather** → `/newbot` → copy the token.
2. Repo → **Settings → Secrets and variables → Actions → New repository secret**
   - `BOT_TOKEN`: the token
   - `ALLOWED_USER_IDS`: your numeric Telegram user ID, from @userinfobot (comma-separated for several)
3. **Actions** tab → enable workflows → **Run workflow** once.

## Hidden answers

Telegram tells a bot the correct answer only if the quiz is **closed**, or was sent (not
forwarded) by the bot or to the private chat with the bot. A forwarded open quiz is saved with
`null` as its correct index. Forward it again after it closes and the
answer is filled in.

## Data

`quizzes/index.json` lists the batch files. Each holds one quiz per line:

```json
["question", ["option A", "option B", "option C"], 2, "explanation"]
```

The items are the question, the options, the index of the correct option (counting from 0)
and the explanation. A hidden answer is `null`. A quiz with several correct answers has a
fifth item listing all of them. `index.html` (GitHub Pages) plays them.

Duplicates are detected from the question and options, ignoring case, extra spaces, option order
and counters such as `[3/10]` or `Q90/100:`.

| File | Purpose |
|---|---|
| `state/telegram_offset.json` | next Telegram update to read |
| `state/inbox.json` | quizzes waiting for `/start` |
| `metadata.json` | schema version and duplicate hashes |

## Optional: answer `/start` within minutes

Let a free scheduler such as cron-job.org start the workflow every 5 minutes.

1. GitHub → create a **fine-grained token** limited to this repository, permission **Actions: Read and write**.
2. In cron-job.org create a job:
   - URL: `https://api.github.com/repos/HelloSamar/QuizFetch/actions/workflows/fetch.yml/dispatches`
   - Method: `POST`
   - Headers: `Authorization: Bearer <token>` and `Accept: application/vnd.github+json`
   - Body: `{"ref":"main"}`

## Good to know

- Telegram deletes unread updates after **24 hours**.
- GitHub disables schedules in public repos after 60 days without repository activity.
- Anyone who finds the bot can send quizzes, and their text is committed to this repo before
  you approve it. Remove unwanted lines from `state/inbox.json` (keep it valid JSON) before `/start`.
- Only text is saved, not images or other media. Quizzes with identical text and options count as one.
- Do not set a webhook on the bot: it stops `getUpdates`.

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python validate.py
```

For local runs use a **separate test bot**: reading updates removes them from the queue.

```bash
export BOT_TOKEN=... ALLOWED_USER_IDS=...
python -m src.bot          # writes files, does not commit
```
