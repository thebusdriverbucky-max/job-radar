# Job Radar

Four times a day, a GitHub Actions job checks 16 job boards for fresh developer jobs: remote ones, and local ones in Cyprus. It also picks out entry-level jobs in Cyprus outside development, a bridge for income and local experience while the developer search goes on. It filters the jobs by stack, level, language and location, has an LLM rate the best ones, and sends a short digest to Telegram.

```
Job Radar · 2 remote · 1 Cyprus · 1 bridge · 1 gig

Remote

1. Full Stack Engineer (Next.js / TypeScript / AI)
Acme · Worldwide · Full Time · $60k–80k
Himalayas · fit 9/10 · +stripe
Next.js + TypeScript + LLM, 2+ years: strong match

2. Junior Full-Stack JavaScript Developer
Northwind · Countries of Europe or Ukraine
Djinni · fit 6/10 · ⚠ low reply rate
Junior, React + Node, but the recruiter rarely replies

Cyprus

1. Frontend Developer (React)
Bluebay · Larnaca, Cyprus · hybrid · Full-time
ergodotisi · fit 7/10
React + TypeScript, hybrid in Larnaca

Bridge: Cyprus, not dev

1. Technical Support Specialist
Contoso · Larnaca, Cyprus · on-site · Full-time
Workable · fit 7/10 · ⚠ igaming
Entry-level tech support; the dev background helps

Gigs

1. Software Engineer - AI Trainer
micro1 · Worldwide · Contract
Himalayas · fit 6/10
Per-task AI training, TypeScript tasks

Turned down by the LLM: 1  (collapsed until tapped)
fit 4 · Senior Frontend Engineer — Initech
Senior title, 5+ years of React
```

## How it works

1. **Fetch.** All boards are queried in parallel through public APIs, RSS feeds and web pages. If a board fails, it is skipped and reported, and the run continues.
2. **Dedupe.** Three kinds of postings are dropped:
   - older than 3 days, counted from the first publication rather than the latest renewal (Djinni and DOU renew old postings);
   - already sent;
   - posted again on another board (same company and title).
3. **Screen.** Rules from [config.toml](config.toml) decide what stays:
   - the title must be a developer role in the right stack, below Senior or Lead ("Middle/Senior" stays);
   - the job may ask for at most 3 years of experience; years that are only "a plus" don't count;
   - the location, the board's list of countries or the time zones must fit;
   - remote jobs must be fully remote; Cyprus jobs may be on-site or hybrid near home, but must be remote anywhere else on the island;
   - phrases like "US only" rule a job out.

   The remaining jobs earn points for stack keywords. Paid-per-task gigs, such as AI training, skip the level rules and get a section of their own.

   A Cyprus job whose title isn't a developer role gets a second look as a **bridge** job. Its title must name a role from `[bridge]`, such as technical support, QA, KYC, customer support, office work or driving. IT-adjacent roles score highest. The job must be entry level, asking for at most 2 years of experience, and must not need a language the candidate doesn't speak: a posting written in Greek, or one asking for "fluent Greek", is dropped, while "Greek is a plus" is fine. Senior titles, sales targets, licensed professions and couriers are dropped too. The place rules are the same as for Cyprus developer jobs. iGaming and forex jobs stay in, but lose a point of fit.
4. **Read job pages.** Djinni's RSS and the ergodotisi, Carierista and Kariera lists leave out the full text, the years of experience, the countries, the recruiter's reply rate or the first publication date. For up to 40 jobs that pass, or nearly pass, the bot reads the job's page and screens it again.
5. **Rate.** The top 15 go to an LLM in one request; Cyprus jobs, bridge jobs and gigs keep up to 5, 4 and 3 of those places. The default is `gpt-oss-120b` on Groq's free tier. The LLM rates each job's fit from 0 to 10 and gives a one-line reason. It reads the start of each posting and its requirements: 600 characters a job when all 15 places are taken, and up to 3,000 when fewer jobs share the same budget. Keywords with a `fit_bonus` in [config.toml](config.toml), such as Stripe, webhooks or MCP, add a point to the fit of a job that passes; a recruiter who rarely replies, or hasn't replied for 30 days, takes one off. If no key is set or the call fails, the digest falls back to the keyword ranking.
6. **Send.** The digest goes to Telegram in up to four sections: Remote, Cyprus, Bridge and Gigs. Jobs the LLM turned down follow in a collapsed quote with their fit and reason, so you can check its judgement. A run that has only turned-down jobs sends them without a notification sound. Sent jobs, and jobs the LLM turned down, are stored in the Actions cache, so the same job never arrives twice.

## Setup

1. Push the repo to GitHub. For a public repo, Actions minutes are free (see [Limits](#limits-and-costs)).
2. Create a Telegram bot with [@BotFather](https://t.me/BotFather) and send the bot any message. Then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. Optional: create an API key at [console.groq.com](https://console.groq.com). Any OpenAI-compatible API works; set `[llm].base_url` and `model` to use another one.
4. In **Settings → Secrets and variables → Actions**, add these secrets:
   - `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`;
   - optionally `LLM_API_KEY` and `LLM_PROFILE` (see [Privacy](#privacy)).
5. Go to **Actions → Job Radar → Run workflow** to try it.

## Run locally

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run python -m job_radar --dry-run    # print the digest with score breakdowns; send and store nothing
uv run pytest
```

To send a real digest from your machine, run `cp .env.example .env`, fill in the values, then run `uv run --env-file .env python -m job_radar`.

## Tuning

Every setting lives in [config.toml](config.toml): keywords and their weights, title rules, allowed locations, seniority and years limits, gigs, Cyprus towns, bridge roles, feeds and LLM settings. Terms match whole words only, so `java` doesn't match "JavaScript".

A dry run prints how each job's score was built, for example `+3 typescript +3 react +2 full-stack (title) +2 stripe +2 location`. Each run's summary also counts the jobs each rule rejected, so you can see which rule is too strict.

## Boards

| Name | Board | Source |
|---|---|---|
| `remotive` | [Remotive](https://remotive.com) | API, software development |
| `remoteok` | [Remote OK](https://remoteok.com) | API |
| `wwr` | [We Work Remotely](https://weworkremotely.com) | RSS: full-stack, front-end, back-end |
| `himalayas` | [Himalayas](https://himalayas.app) | Search API, one query per keyword, filtered by country |
| `jobicy` | [Jobicy](https://jobicy.com) | API, dev jobs |
| `workingnomads` | [Working Nomads](https://www.workingnomads.com) | API |
| `hn` | [HN "Who is hiring?"](https://news.ycombinator.com/submitted?id=whoishiring) | Algolia API: the newest thread, remote posts only |
| `hn_jobs` | [HN jobs](https://news.ycombinator.com/jobs) | HN API, remote posts only |
| `dou` | [DOU](https://jobs.dou.ua) | RSS, remote |
| `djinni` | [Djinni](https://djinni.co) | RSS, remote, plus job pages |
| `dou_cy` | [DOU](https://jobs.dou.ua) | RSS: Larnaca, Limassol, Nicosia and Paphos, any format |
| `workable` | [Jobs by Workable](https://jobs.workable.com) | Search pages: Cyprus, and remote jobs in Cyprus; the newest 20 of each |
| `ergodotisi` | [ergodotisi.com](https://ergodotisi.com) | Search pages: Software Engineering, every job in Larnaca, every remote job; plus job pages |
| `carierista` | [Carierista](https://www.carierista.com) | Search pages: every job in Larnaca, and IT jobs in Cyprus; plus job pages |
| `kariera` | [Kariera.com.cy](https://kariera.com.cy) | The newest jobs, plus job pages |
| `telegram` | [@cyithr](https://t.me/s/cyithr), [@businessjur](https://t.me/s/businessjur), [@opento_cyprus](https://t.me/s/opento_cyprus) | The public channels' web previews |

`dou_cy` and the boards below it feed the Cyprus and Bridge sections.

As the boards' API terms ask, each digest entry links to the original posting and names its board. The bot only links to postings and doesn't republish them, and it keeps to each site's robots.txt: Workable's allows no query strings, so the bot reads only the first page of each search there. Each run makes one request per feed or search page, plus at most 40 job pages, and there are four runs a day. Searches stop paging once they reach postings older than 3 days, after at most 3 pages.

To add a board, write two functions in [sources.py](job_radar/sources.py):

- `parse_x(payload) -> list[Job]`, with a test on a saved sample;
- `fetch_x(client, cfg)`, which downloads the payload and calls the parser.

Then register the board in `SOURCES` and `LABELS`.

## Limits and costs

- **GitHub Actions** is free for public repos on standard runners. In a private repo, each run bills about one minute, because GitHub rounds every job up to a full minute. Four runs a day come to roughly 124 of the Free plan's 2,000 minutes a month.
- **Scheduled runs** may start late, or be skipped, when GitHub is under load.
- **Inactive public repos:** GitHub disables scheduled workflows after 60 days without repository activity. A commit, or re-enabling the workflow, brings them back.
- **Groq free tier:** each run makes one request. Its posting text is at most `max_jobs` × `description_chars` characters, however many jobs share it, which keeps the request under the 8k tokens per minute that the free tier allows for `gpt-oss-120b`.
- **Seen-jobs state** is a few KB in the Actions cache. GitHub deletes cache entries unused for 7 days. Every run reads and writes the cache, so it only expires if the bot stops running for that long.

## Privacy

In a public repo, anyone can see `config.toml`, the run logs and the run summaries. Job postings are public anyway, but keep personal details such as your work permit or rates out of `config.toml`. Put them in the `LLM_PROFILE` secret instead; when it's set, it replaces `[profile].summary`. Note that `[cyprus].local` lists the towns near your home, so it shows roughly where you live. Write the profile in `profile.txt` (git ignores it) and upload it with `gh secret set LLM_PROFILE < profile.txt`. Secrets never appear in the logs, and the bot reports Telegram errors without the URL, which contains the token.

## Layout

| Path | What it does |
|---|---|
| [job_radar/sources.py](job_radar/sources.py) | Boards: a parser and a fetcher for each |
| [job_radar/scoring.py](job_radar/scoring.py) | Screening rules and keyword scores |
| [job_radar/llm.py](job_radar/llm.py) | LLM rating in one batched request |
| [job_radar/notify.py](job_radar/notify.py) | Telegram digest, run summary and console report |
| [job_radar/state.py](job_radar/state.py) | Jobs already handled |
| [job_radar/\_\_main\_\_.py](job_radar/__main__.py) | The pipeline |
