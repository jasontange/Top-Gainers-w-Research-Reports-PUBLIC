# Ask Edgar Research Report Monitor

## Project Overview

This is a single-file Python tkinter desktop app (`das_monitor.py`) that runs as an always-on-top overlay for day traders. It has two panels:

- **Left panel**: Top pre-market/intraday gainers from TradingView (real-time with session cookie), filtered to 2-4 letter uppercase common stock tickers, enriched with Ask Edgar dilution risk badges
- **Right panel**: Dilution risk badges, offering ability summary, and the short research report text for the selected ticker
- **Search box**: Manual ticker entry at the top

Tickers change by clicking a top gainer row or typing in the search box. There is no window monitoring.

## Audience

Users are primarily **day traders who are new to coding** ("vibe coders"). They may not know how to:

- Install Python or git
- Use the command line
- Edit `.env` files correctly
- Install pip packages
- Debug import errors or missing dependencies

When helping users, provide clear step-by-step guidance. Offer to execute commands on their behalf when possible. If something fails, explain what went wrong in plain language.

## Setup Requirements

### API Keys & Cookies (stored in `.env`)

| Variable | Source | Purpose |
|---|---|---|
| `ASKEDGAR_API_KEY` | [askedgar.io/api-trial](https://www.askedgar.io/api-trial) | Dilution rating, screener, and research report endpoints |
| `TRADINGVIEW_SESSION_ID` | Chrome DevTools (see below) | Real-time price data from TradingView (optional — falls back to 15-min delayed without it) |

The `.env` file should be in the project root alongside `das_monitor.py`. It is git-ignored.

#### Getting the TradingView session cookie:
1. Log into TradingView in Chrome
2. Press F12 → Application tab → Cookies → `https://www.tradingview.com`
3. Copy the `sessionid` value
4. Paste into `.env` as `TRADINGVIEW_SESSION_ID=your_value`

The cookie lasts for months — only needs to be redone if you log out of TradingView.

### Python Dependencies

Listed in `requirements.txt`. Install with `pip install -r requirements.txt`. Key packages:

- `requests` — HTTP client for API calls
- `python-dotenv` — Loads `.env` file
- `tradingview-screener` — TradingView scanner API for real-time top gainers

### Platform

Cross-platform (no platform-specific dependencies). Tested on Windows.

## Architecture

Everything is in `das_monitor.py` (~600 lines). No separate modules, no frameworks.

### Key sections:

1. **Config & constants** — API URLs, key, colors, fonts
2. **API cache** — `_cached_fetch()` caches Ask Edgar responses for 30 minutes
3. **API fetch functions** — `fetch_dilution_data()`, `fetch_screener_data()`, `fetch_research_report()`, `fetch_top_gainers()`
4. **`DilutionOverlay` class** — The main tkinter app
5. **Card rendering methods** — `_add_badge_grid()`, `_add_offering_ability_card()`, `_add_research_report_card()`

### Data flow:

1. User clicks a top gainer or submits a ticker via the search box
2. `_on_ticker_change()` spawns a background thread
3. Thread fetches dilution rating, screener data, and research report in parallel via `ThreadPoolExecutor`
4. Results are passed back to the UI thread via `root.after(0, ...)`
5. UI clears and rebuilds the right panel

### Top gainers data flow:

1. `fetch_top_gainers()` uses `tradingview-screener` package to query TradingView scanner API
2. If `TRADINGVIEW_SESSION_ID` is set, passes cookies for real-time data; otherwise falls back to 15-min delayed
3. Filters to 2-4 letter tickers with `premarket_change > MIN_GAINER_PCT` (15%)
4. Enriches the top 10 in parallel with screener (float/mcap/sector/country) and dilution risk

### Right panel layout (top to bottom):

1. Header: ticker + dilution risk badge + float/MC/sector/country line
2. Risk badges grid (Overall Risk, Offering, Dilution, Frequency, Cash Need, Warrants)
3. Offering Ability card
4. Research Report card (text from `/v1/research-reports-short`)

### Ask Edgar API endpoints used:

| Endpoint | Function |
|---|---|
| `/enterprise/v1/dilution-rating` | `fetch_dilution_data()` |
| `/enterprise/v1/screener` | `fetch_screener_data()` |
| `/v1/research-reports-short` | `fetch_research_report()` |

All Ask Edgar endpoints use the same API key via `API-KEY` header.

### API Caching:

All Ask Edgar endpoints are cached for 30 minutes per ticker using `_cached_fetch()`. Cache is in-memory only — cleared on app restart. Failed requests (returning `None`) are also cached so they don't retry endlessly within the TTL.

## Common Issues

- **"ASKEDGAR_API_KEY not set"** — The `.env` file is missing or the key is blank. Create `.env` from `.env.example` and paste the API key.
- **`ModuleNotFoundError: tradingview_screener`** — Run `pip install tradingview-screener`.
- **Top gainers show delayed data** — Add `TRADINGVIEW_SESSION_ID` to `.env` for real-time data. See setup instructions above.
- **"No research report available"** — Reports are generated within minutes of a ticker hitting +40% on the day. Tickers below that threshold won't have one.

## Running the App

```bash
python das_monitor.py
```

Or double-click `run.bat`.

## Customization

This is designed to be modified by AI coding assistants. Common requests:

- Changing window size, colors, fonts
- Adding/removing data cards
- Changing the gainers refresh interval
- Modifying how data is displayed
