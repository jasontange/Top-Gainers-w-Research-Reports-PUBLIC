# Ask Edgar — Top Gainers + Research Report Monitor

## Project overview

Single-file Python tkinter desktop app (`das_monitor.py`, ~600 lines) that runs as an always-on-top overlay.

**Left panel (top gainers):** TradingView pre-market / intraday gainers >15%, filtered to common stock + ADR types. Top 10 enriched with Ask Edgar dilution risk + screener data; ranks 11–30 fall back to TradingView mcap / sector / country.

**Right panel (selected ticker):**
1. Header: ticker + dilution risk badge + float / OS / mcap / sector / country line
2. 6-badge dilution risk grid (Overall, Offering, Dilution, Frequency, Cash Need, Warrants)
3. Offering Ability card (shelf / ATM / equity-line capacity, pending S-1/F-1 detection)
4. Research Report card — short Ask Edgar research note for the day, with colored-circle bullets rendered via `tk.Text` color tags (Tk on Windows can't render Windows' color emoji font, so we swap each colored-circle emoji for `⬤` and apply a per-tag foreground color)

If today's research report doesn't exist, a red banner says "NO RESEARCH REPORT TODAY — ticker did not hit +50%" and the latest historical report (if any) renders below it.

Tickers change by clicking a top gainer row or typing in the search box. There is **no** window monitoring of trading platforms.

## Audience — IMPORTANT

Most users of this repo are **day traders who are new to coding** ("vibe coders"). They may not have:

- Git installed
- Python installed
- A terminal / command line they're comfortable with
- Familiarity with editing text files like `.env`
- Any idea what `pip install` means

**You will need to walk them through every step** — install Git, install Python, clone the repo, install dependencies, get their API key, set up `.env`, launch the app. Use plain language. Offer to execute commands on their behalf. When something fails, explain what went wrong without jargon.

## First-time onboarding flow

When a user clones this repo and asks for help setting it up, work through these steps **in order**, only moving to the next once the prior step succeeds. Verify each step rather than assuming it worked.

### Step 1 — Verify Git is installed

```bash
git --version
```

If not installed, on Windows: `winget install --id Git.Git -e --silent --accept-source-agreements --accept-package-agreements`. On Mac: it'll prompt to install Xcode Command Line Tools when first run, or use Homebrew. Linux: `sudo apt install git` (or distro equivalent).

### Step 2 — Verify Python is installed

```bash
python --version
```

If not installed, send them to https://www.python.org/downloads/ and tell them **explicitly** to check the "Add Python to PATH" checkbox in the installer's first screen — without that, `python` won't work in their terminal. Wait for them to confirm install is complete, then verify.

### Step 3 — Clone the repo (if not already cloned)

```bash
git clone https://github.com/jasontange/Top-Gainers-w-Research-Reports-PUBLIC.git
cd Top-Gainers-w-Research-Reports-PUBLIC
```

### Step 4 — Install dependencies

```bash
pip install -r requirements.txt
```

If this fails with "pip not found," fall back to `python -m pip install -r requirements.txt`.

### Step 5 — Get the Ask Edgar API key

Tell the user: "You need an Ask Edgar API key. Go to https://www.askedgar.io/api-trial and request a free trial — it should arrive in your email within a minute or two. Paste the key here when you have it."

Once they paste it, validate it loosely (starts with `ask-live-` or similar) and write it into `.env`. **Never log or echo the key back to them.**

### Step 6 — Get the TradingView session cookie (optional)

This is optional — without it, top gainers data is 15 minutes delayed. With it, real-time. Tell them:

> "There's a video walkthrough here: https://www.loom.com/share/a473bf8a4eb6405e83e19cf37c0add2f
>
> Or follow these steps:
> 1. Go to tradingview.com in Chrome and log in
> 2. Press F12 to open DevTools
> 3. Click the **Application** tab at the top
> 4. In the left sidebar, expand **Cookies** and click `https://www.tradingview.com`
> 5. Find the row where Name = `sessionid`
> 6. Copy the **Value** (a long string of letters/numbers)
> 7. Paste it here"

If they don't want to bother, leave `TRADINGVIEW_SESSION_ID` blank in `.env` — the app handles that gracefully.

### Step 7 — Create the `.env` file

Copy `.env.example` to `.env` and substitute the values they gave you. Confirm the file exists with the right values (without echoing the key).

### Step 8 — Launch

```bash
python das_monitor.py
```

Or double-click `run.bat` on Windows. Verify a window opens. If it errors out, read the error and explain it in plain language.

## Common errors users hit

| Error | What it means | Fix |
|---|---|---|
| `python: command not found` / "Python was not found; run without arguments to install from the Microsoft Store" | Python isn't installed, or wasn't added to PATH | Install Python from python.org with "Add to PATH" checked. The Microsoft Store stub redirect is misleading — they need the real installer. |
| `pip: command not found` | Old Python install | Use `python -m pip install -r requirements.txt` |
| `ModuleNotFoundError: tradingview_screener` | Dependencies not installed | `pip install -r requirements.txt` |
| `ASKEDGAR_API_KEY not set` | `.env` missing or key blank | Create `.env` from `.env.example` and paste their key |
| Top gainers list is empty | Pre-market hasn't started, or all gainers are <15% | Normal pre-9:30am ET on slow days. The threshold (`MIN_GAINER_PCT`) can be lowered if needed. |
| Top gainers data is 15 minutes delayed | No TradingView session cookie | Walk them through getting one (Step 6) — it's optional but worth it. |
| "No research report available" / red banner shown | Ticker hasn't hit +50% on the day, so no report has been generated | Expected — the report endpoint is only triggered for stocks up >40% on the day. Banner shows the latest historical report instead. |
| App opens then immediately disappears | Likely a Python error before tkinter init | Run from a terminal (not double-click) so they can see the traceback. |

## Architecture notes for code changes

### Files
- `das_monitor.py` — the entire app
- `requirements.txt` — `requests`, `python-dotenv`, `tradingview-screener`
- `.env.example` → user copies to `.env`
- `run.bat`, `setup.bat` — Windows convenience scripts

### Key code sections in `das_monitor.py`
1. Config & constants — API URLs, key, palette, fonts, `EMOJI_COLORS` mapping for report bullets
2. `_cached_fetch` — generic in-memory cache with absolute expiry; defaults to caching until next local midnight
3. `fetch_top_gainers` — TradingView scanner query, top-10 enriched in parallel via `ThreadPoolExecutor`
4. `fetch_dilution_data`, `fetch_screener_data`, `fetch_research_report` — Ask Edgar API calls
5. `DilutionOverlay` — main tkinter app, builds UI in `_build_ui`, handles ticker changes in `_on_ticker_change`
6. Card renderers: `_add_badge_grid`, `_add_offering_ability_card`, `_add_research_report_card`

### Ask Edgar endpoints used
| Endpoint | Function | Cache |
|---|---|---|
| `/enterprise/v1/dilution-rating` | `fetch_dilution_data` | until midnight |
| `/enterprise/v1/screener` | `fetch_screener_data` | until midnight |
| `/v1/research-reports-short` | `fetch_research_report` | 30 min |

All use the `API-KEY` HTTP header.

### Design choices to preserve when modifying
- **One file, no abstractions.** Keep it readable for non-technical users to skim.
- **Cache aggressively.** Day traders run this for hours; minimize repeat API calls.
- **Cross-platform.** No `pywin32` or platform-specific imports. Tkinter only.
- **Click-anywhere-to-link.** Cards are clickable to open the matching Ask Edgar page.

## Customization requests you'll likely get

- "Make the window wider / taller / move it" — geometry string in `DilutionOverlay.__init__`
- "Change the gainer threshold" — `MIN_GAINER_PCT`
- "Add another card" — copy `_add_offering_ability_card` as a template, add a fetch function, call it from `_show_data`
- "Different colors" — palette constants at the top
- "Refresh the gainers more often" — `GAINERS_REFRESH_SECS`
