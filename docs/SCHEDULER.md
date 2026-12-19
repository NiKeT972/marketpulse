# External timer for the scheduled runs

GitHub's free cron starts our runs hours late (on 15–18 Dec 2026 by 3–9 hours), so a scheduled run
often misses its window and records `missed_late`. The GitHub crons stay as a backup. An external
timer (cron-job.org, free) asks GitHub to start each run at the exact minute.

A dispatch with `scheduled: true` is treated like a cron run: it only proceeds inside its IST
window (pre-market 06:30–08:45, post-close 16:00–18:30), and exits `already_done` when another
attempt has covered the session, so the timer and the GitHub crons never double-run a session.

## 1. GitHub token (only allowed to start workflows)

GitHub → your avatar → **Settings → Developer settings → Personal access tokens → Fine-grained
tokens → Generate new token**:

- Name: `marketpulse-timer`, expiry: 1 year
- Repository access: **Only select repositories → NiKeT972/marketpulse**
- Repository permissions: **Actions: Read and write** (nothing else)
- Generate, and copy the token (`github_pat_…`). Paste it only into cron-job.org.

## 2. Two jobs on cron-job.org

Sign up at cron-job.org, then **Create cronjob** twice:

| | Post-close | Pre-market |
| --- | --- | --- |
| Title | MarketPulse post-close | MarketPulse pre-market |
| URL | `https://api.github.com/repos/NiKeT972/marketpulse/actions/workflows/run-post-close.yml/dispatches` | `https://api.github.com/repos/NiKeT972/marketpulse/actions/workflows/run-pre-market.yml/dispatches` |
| Schedule | Custom: Mon–Fri, **16:47**, time zone **Asia/Kolkata** | Custom: Mon–Fri, **07:37**, time zone **Asia/Kolkata** |

In **Advanced** for both:

- Request method: **POST**
- Headers:
  - `Authorization: Bearer <your github_pat_… token>`
  - `Accept: application/vnd.github+json`
  - `X-GitHub-Api-Version: 2022-11-28`
  - `Content-Type: application/json`
- Request body: `{"ref":"main","inputs":{"scheduled":"true"}}`

Save, then use **Test run** once on each. GitHub answers **204 No Content** when it accepted the
dispatch, and a new run appears under **Actions**. Outside the window it exits `too_early` (pre-market
before 06:30) or `missed_late`, which is expected for a test.

## 3. Keep the API awake on trading days (optional, recommended)

Render's free service sleeps after about 15 idle minutes and takes up to a minute to wake, which
slows approvals and the public site's pipeline panel. A third cron-job.org job keeps it awake:

- Title: `MarketPulse keep-awake`
- URL: `https://marketpulse-api-liie.onrender.com/health`
- Schedule: Custom, Mon–Fri, every 10 minutes, 06:00–21:00, time zone Asia/Kolkata
- Method GET, no headers, no body. A test run answers **200** (the first one may take a minute).

About 15 hours a day on weekdays stays well inside Render's free 750 hours a month.

## 4. If a run is still missed

The `watchdog` workflow checks each session after its window (09:37 and 19:37 IST) and emails the
owner when no run completed, listing the attempts (for example `4× missed late`).
