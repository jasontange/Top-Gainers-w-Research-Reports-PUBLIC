# Ask Edgar — Top Gainers + Research Report Monitor

A small always-on-top desktop overlay for day traders. The left panel shows the top pre-market / intraday gainers in real time; click a ticker (or type one in the search box) and the right panel loads its dilution rating, offering ability, and the latest [Ask Edgar](https://askedgar.io) short research report.

![overview](https://img.shields.io/badge/python-3.10%2B-blue) ![platform](https://img.shields.io/badge/platform-Windows%20%7C%20Mac%20%7C%20Linux-lightgrey)

## What it shows

**Left panel — Top Gainers**
- Top tickers up >15% pre-market, sourced from TradingView (real-time when you supply a `sessionid`, 15-min delayed otherwise)
- Filtered to common stocks + ADRs (no ETFs, funds, structured products)
- Each row shows: ticker, % change, price, volume, exchange, plus float / market cap / sector / country
- The top 10 gainers also get an Ask Edgar dilution risk badge (High / Medium / Low)

**Right panel — Selected ticker**
- Header: ticker symbol, dilution risk badge, float / outstanding / market cap / sector / country
- Risk badge grid: Overall Risk, Offering, Dilution, Frequency, Cash Need, Warrants
- Offering Ability card: shelf / ATM / equity-line capacity, pending S-1 / F-1 detection
- Research Report card: the short Ask Edgar research note for the day, with colored-circle bullets preserved
- If no report exists for today (i.e. the ticker hasn't hit +50% on the day), a red banner says so and the latest historical report is shown instead

Click the Research Report card to open the full ticker page on Ask Edgar.

## I just want to run it (non-technical setup)

If you're new to coding, the easiest path is to let an AI assistant handle setup for you.

1. Install [VS Code](https://code.visualstudio.com/)
2. Install the **Claude Code** extension from the VS Code marketplace
3. Open Claude Code and tell it:

   > Clone and set up this repo for me: `https://github.com/jasontange/Top-Gainers-w-Research-Reports-PUBLIC`

Claude will install Git and Python if you don't have them, clone the repo, install dependencies, walk you through getting your API key, and launch the app. The `CLAUDE.md` file in this repo has step-by-step instructions Claude follows so non-technical users don't get stuck.

You'll need two things during setup — the AI will prompt you for them:

- **Ask Edgar API key** — request a free trial at [askedgar.io/api-trial](https://www.askedgar.io/api-trial). One key powers all three endpoints (dilution rating, screener, research reports).
- **TradingView session cookie** *(optional, for real-time prices)* — walkthrough video: [loom.com/share/a473bf8a4eb6405e83e19cf37c0add2f](https://www.loom.com/share/a473bf8a4eb6405e83e19cf37c0add2f). Without it the gainers panel uses 15-minute delayed data.

## Manual setup

<details>
<summary>Click to expand</summary>

### 1. Install Python

Download from [python.org/downloads](https://www.python.org/downloads/). **Check "Add Python to PATH"** during installation — without that, the `python` command won't work in your terminal.

### 2. Clone or download this repo

```bash
git clone https://github.com/jasontange/Top-Gainers-w-Research-Reports-PUBLIC.git
cd Top-Gainers-w-Research-Reports-PUBLIC
```

Or click the green **Code** button → **Download ZIP** and extract it.

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Create your `.env` file

Copy `.env.example` to `.env` and fill in:

```
ASKEDGAR_API_KEY=your_real_key_here
TRADINGVIEW_SESSION_ID=your_session_id_or_blank
```

- **Ask Edgar key** — [askedgar.io/api-trial](https://www.askedgar.io/api-trial)
- **TradingView sessionid** — [walkthrough video](https://www.loom.com/share/a473bf8a4eb6405e83e19cf37c0add2f), or manually: F12 → Application → Cookies → `https://www.tradingview.com` → copy the `sessionid` value. Lasts months, only redo if you log out.

### 5. Run

```bash
python das_monitor.py
```

Or on Windows, double-click `run.bat`.

</details>

## How it minimizes API costs

The Ask Edgar dilution-rating and screener endpoints are cached **until midnight** for every ticker. The top-10 gainer enrichment hits each endpoint once per day per ticker, and clicking that ticker's row reuses the cached response — zero extra calls. Untouched (rank 11–30) gainers don't get enriched at all unless you click them.

## Customization

The whole app is a single Python file (`das_monitor.py`, ~600 lines). No frameworks, no build step. AI assistants can read and modify it easily — common requests:

- "Make the window wider"
- "Change the gainer threshold from 15% to 10%"
- "Add a fourth card showing recent SEC filings"
- "Use a different color palette"

## Tech stack

- Python 3.10+ with `tkinter` (built-in GUI)
- `tradingview-screener` for the gainers list
- `requests` for Ask Edgar API calls
- `python-dotenv` for `.env` loading

Cross-platform — no platform-specific dependencies.

## License

MIT.
