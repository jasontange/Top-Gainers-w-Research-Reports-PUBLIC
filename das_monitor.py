"""
Ask Edgar Research Report Monitor
---------------------------------
Always-on-top overlay showing top pre-market gainers (left) and the
Ask Edgar dilution rating + offering ability + short research report
for the selected ticker (right).

Tickers are changed by clicking a gainer or typing in the search box.
"""

import os
import threading
import time
import webbrowser
import requests
import tkinter as tk
import re
from concurrent.futures import ThreadPoolExecutor

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Config ──────────────────────────────────────────────────────────────────
ASKEDGAR_API_KEY = os.environ.get("ASKEDGAR_API_KEY", "")

DILUTION_API_URL = "https://eapi.askedgar.io/enterprise/v1/dilution-rating"
SCREENER_API_URL = "https://eapi.askedgar.io/enterprise/v1/screener"
RESEARCH_REPORT_URL = "https://eapi.askedgar.io/v1/research-reports-short"
NEWS_API_URL = "https://eapi.askedgar.io/v1/news-basic"

TRADINGVIEW_SESSION_ID = os.environ.get("TRADINGVIEW_SESSION_ID", "")
GAINERS_REFRESH_SECS = 60
MIN_GAINER_PCT = 15

# ── API cache ──────────────────────────────────────────────────────────────
CACHE_TTL_SECS = 1800  # default 30 min
CACHE_TTL_MISS_SECS = 300  # cache "no data" results for 5 min
_api_cache = {}  # key -> (expiry_ts, data)
_CACHE_SENTINEL = "__no_data__"


def _seconds_until_midnight() -> int:
    """Seconds until next local midnight."""
    from datetime import datetime, timedelta
    now = datetime.now()
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds())


def _cached_fetch(cache_key: str, fetch_fn, ttl: int | None = None, miss_ttl: int | None = None):
    """Cache result with absolute expiry. ttl=None caches until midnight.
    miss_ttl: shorter TTL for None results so fresh data is picked up sooner."""
    if ttl is None:
        ttl = _seconds_until_midnight()
    now = time.time()
    if cache_key in _api_cache:
        expiry, data = _api_cache[cache_key]
        if now < expiry:
            return None if data is _CACHE_SENTINEL else data
    data = fetch_fn()
    effective_ttl = ttl if data is not None else (miss_ttl if miss_ttl is not None else ttl)
    _api_cache[cache_key] = (now + effective_ttl, _CACHE_SENTINEL if data is None else data)
    return data


if not ASKEDGAR_API_KEY:
    print("ERROR: Missing API key. Copy .env.example to .env and fill in your key.")
    print("  ASKEDGAR_API_KEY - request trial at https://www.askedgar.io/api-trial")

TICKER_RE = re.compile(r'^[A-Z]{2,4}$')

# ── Visual Style ────────────────────────────────────────────────────────────
BG = "#0D1014"
BG_CARD = "#151A20"
BG_ROW = "#1B2128"
BG_ROW_ALT = "#181D24"
BG_SELECTED = "#1A2A3A"
BORDER = "#232A33"
BORDER_INNER = "#20262E"
BORDER_ACCENT = "#63D3FF"
FG = "#E6EAF0"
FG_DIM = "#8B949E"
FG_INFO = "#B7C0CC"
ACCENT = "#63D3FF"
GREEN = "#4CAF50"
RED = "#FF4444"

RISK_BG = {
    "High": "#A93232",
    "Medium": "#B96A16",
    "Low": "#2F7D57",
    "N/A": "#4A525C",
}

# Tk on Windows can't render Windows' color emoji font, so report-text bullets
# render monochrome. We swap each colored-circle emoji for ● and tag it with the
# matching color so it visually matches the original report.
EMOJI_COLORS = {
    "🔴": "#FF4444",
    "🟢": "#4CAF50",
    "🟡": "#FFD600",
    "🟠": "#FF9800",
    "🔵": "#63D3FF",
    "⚪": "#CCCCCC",
    "⚫": "#8B949E",
    "🟣": "#A864D9",
    "🟤": "#8B5A2B",
}
EMOJI_RE = re.compile("(" + "|".join(re.escape(e) for e in EMOJI_COLORS) + ")")

FONT_UI = ("Segoe UI", 10)
FONT_UI_BOLD = ("Segoe UI Semibold", 10)
FONT_HEADER = ("Segoe UI Semibold", 13)
FONT_TICKER = ("Segoe UI Semibold", 24)
FONT_MONO = ("Consolas", 9)
FONT_MONO_BOLD = ("Consolas", 9, "bold")
FONT_REPORT = ("Segoe UI", 11)
FONT_GAINER_TICKER = ("Segoe UI Semibold", 12)
FONT_GAINER_PCT = ("Consolas", 11, "bold")
FONT_GAINER_DETAIL = ("Consolas", 8)

LEFT_PANEL_WIDTH = 260


def risk_bg(level: str) -> str:
    return RISK_BG.get(level, "#555555")


def fmt_millions(val) -> str:
    if val is None:
        return "N/A"
    m = val / 1_000_000
    if m >= 1:
        return f"{m:.2f}M"
    return f"{val / 1000:.0f}K"


def fmt_volume(val) -> str:
    if val is None or val == 0:
        return "0"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return str(int(val))


def fmt_price(val) -> str:
    if val is None or val == 0:
        return "$0.00"
    if val >= 1:
        return f"${val:.2f}"
    return f"${val:.4f}"


# ── Market Data ─────────────────────────────────────────────────────────────
def _tv_cookies():
    jar = requests.cookies.RequestsCookieJar()
    if TRADINGVIEW_SESSION_ID:
        jar.set("sessionid", TRADINGVIEW_SESSION_ID, domain=".tradingview.com")
    return jar


def fetch_top_gainers() -> list[dict]:
    """Top premarket gainers from TradingView, enriched with Ask Edgar data."""
    try:
        from tradingview_screener import Query, col
    except ImportError:
        print("tradingview-screener not installed. Run: pip install tradingview-screener")
        return []

    try:
        cookies = _tv_cookies()
        _, df = (Query()
            .select("name", "close", "premarket_change", "premarket_close",
                    "premarket_volume", "volume", "market_cap_basic",
                    "sector", "country")
            .where(
                col("premarket_change") > MIN_GAINER_PCT,
                col("type").isin(["stock", "dr"]),
            )
            .order_by("premarket_change", ascending=False)
            .limit(30)
            .get_scanner_data(cookies=cookies if TRADINGVIEW_SESSION_ID else None))
    except Exception as e:
        print(f"TradingView scanner error: {e}")
        return []

    tickers_data = []
    for _, row in df.iterrows():
        ticker = row.get("name", "")
        if not TICKER_RE.match(ticker):
            continue
        exchange = ""
        full_ticker = row.get("ticker", "")
        if ":" in full_ticker:
            exchange = full_ticker.split(":")[0]
        pct = row.get("premarket_change") or 0
        tickers_data.append({
            "ticker": ticker,
            "_exchange": exchange,
            "todaysChangePerc": pct,
            "price": row.get("premarket_close") or row.get("close") or 0,
            "volume": int(row.get("premarket_volume") or row.get("volume") or 0),
            "_tv_mcap": row.get("market_cap_basic") or 0,
            "_tv_sector": row.get("sector") or "",
            "_tv_country": row.get("country") or "",
        })

    def enrich(item, include_enrichment=False):
        if not include_enrichment:
            return item
        ticker = item["ticker"]
        sdata = fetch_screener_data(ticker)
        if sdata:
            item["_float"] = sdata.get("tradable_float")
            item["_mcap"] = sdata.get("market_cap")
            item["_sector"] = sdata.get("sector", "")
            item["_country"] = sdata.get("country", "")
        ddata = fetch_dilution_data(ticker)
        if ddata:
            item["_risk"] = ddata.get("overall_offering_risk", "")
        return item

    enriched = []
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(enrich, item, i < 10): item
                   for i, item in enumerate(tickers_data[:30])}
        for future in futures:
            result = future.result()
            if result is not None:
                enriched.append(result)

    enriched.sort(key=lambda x: x.get("todaysChangePerc", 0), reverse=True)
    return enriched


# ── Ask Edgar APIs ──────────────────────────────────────────────────────────
def fetch_dilution_data(ticker: str) -> dict | None:
    def _fetch():
        try:
            resp = requests.get(
                DILUTION_API_URL,
                headers={"API-KEY": ASKEDGAR_API_KEY, "Content-Type": "application/json"},
                params={"ticker": ticker, "offset": 0, "limit": 10},
                timeout=10,
            )
            data = resp.json()
            if data.get("status") == "success" and data.get("results"):
                return data["results"][0]
            print(f"Dilution API [{resp.status_code}] {ticker}: {data}")
        except Exception as e:
            print(f"Dilution API error for {ticker}: {e}")
        return None
    return _cached_fetch(f"dilution:{ticker}", _fetch)


def fetch_screener_data(ticker: str) -> dict | None:
    def _fetch():
        try:
            resp = requests.get(
                SCREENER_API_URL,
                headers={"API-KEY": ASKEDGAR_API_KEY, "Content-Type": "application/json"},
                params={"ticker": ticker},
                timeout=10,
            )
            data = resp.json()
            if data.get("status") == "success" and data.get("results"):
                return data["results"][0]
            print(f"Screener API [{resp.status_code}] {ticker}: {data}")
        except Exception as e:
            print(f"Screener API error for {ticker}: {e}")
        return None
    return _cached_fetch(f"screener:{ticker}", _fetch)


def fetch_research_report(ticker: str) -> dict | None:
    """Fetch the latest short research report for a ticker."""
    def _fetch():
        try:
            resp = requests.get(
                RESEARCH_REPORT_URL,
                headers={"API-KEY": ASKEDGAR_API_KEY, "Content-Type": "application/json"},
                params={"ticker": ticker, "page": 1, "limit": 1},
                timeout=15,
            )
            data = resp.json()
            if data.get("status") == "success" and data.get("results"):
                return data["results"][0]
            print(f"Research report API [{resp.status_code}] {ticker}: {data}")
        except Exception as e:
            print(f"Research report API error for {ticker}: {e}")
        return None
    return _cached_fetch(f"research:{ticker}", _fetch, ttl=CACHE_TTL_SECS, miss_ttl=CACHE_TTL_MISS_SECS)


def fetch_news(ticker: str) -> list[dict] | None:
    """Fetch raw news/filings list for a ticker (cached 5 min)."""
    def _fetch():
        try:
            resp = requests.get(
                NEWS_API_URL,
                headers={"API-KEY": ASKEDGAR_API_KEY, "Content-Type": "application/json"},
                params={"ticker": ticker, "offset": 0, "limit": 100},
                timeout=10,
            )
            data = resp.json()
            if data.get("status") == "success":
                return data.get("results", [])
            print(f"News API [{resp.status_code}] {ticker}: {data}")
        except Exception as e:
            print(f"News API error for {ticker}: {e}")
        return None
    return _cached_fetch(f"news:{ticker}", _fetch, ttl=CACHE_TTL_MISS_SECS)


def extract_news_items(results: list[dict]) -> tuple[list[dict], str | None, str | None, str | None]:
    """Parse raw news results into (headlines[:2], grok_line, grok_date, grok_url)."""
    headlines = []
    grok_line = grok_date = grok_url = None
    if not results:
        return headlines, grok_line, grok_date, grok_url
    for r in results:
        ft = r.get("form_type")
        if ft in ("news", "8-K", "6-K") and len(headlines) < 2:
            headlines.append(r)
        if ft == "grok" and grok_line is None:
            summary = r.get("summary", "")
            for line in summary.split("\n"):
                line = line.strip().lstrip("-").strip()
                if line:
                    grok_line = line[:240] + ("..." if len(line) > 240 else "")
                    break
            grok_date = r.get("created_at") or r.get("filed_at", "")
            grok_url = r.get("url") or r.get("document_url")
    return headlines, grok_line, grok_date, grok_url


def _news_headline(item: dict) -> str:
    if item.get("title"):
        return item["title"]
    summary = item.get("summary", "")
    if summary.startswith("HEADLINE:"):
        return summary.split("HEADLINE:")[1].split("\n")[0].strip()
    return f"{item.get('form_type', '')} Filing"


# ── Overlay UI ──────────────────────────────────────────────────────────────
class DilutionOverlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Ask Edgar - Research Report Monitor")
        self.root.attributes("-topmost", True)
        self.root.attributes("-toolwindow", False)
        self.root.configure(bg=BG)
        self.root.resizable(True, True)
        self.root.geometry("780x700+50+50")
        self.root.minsize(650, 400)

        self._drag_data = {"x": 0, "y": 0}
        self.current_ticker = None
        self._gainers_data: list[dict] = []
        self._selected_gainer: str | None = None
        self._build_ui()
        self._schedule_gainers_refresh()

    def _build_ui(self):
        # ── Search bar ──
        search_frame = tk.Frame(self.root, bg=BG_CARD,
                                highlightbackground=BORDER, highlightthickness=1)
        search_frame.pack(fill="x", padx=8, pady=(8, 0))

        search_inner = tk.Frame(search_frame, bg=BG_CARD, padx=10, pady=8)
        search_inner.pack(fill="x")
        search_inner.bind("<Button-1>", self._start_drag)
        search_inner.bind("<B1-Motion>", self._on_drag)

        tk.Label(search_inner, text="TICKER:", fg=FG_DIM, bg=BG_CARD,
                 font=FONT_UI_BOLD).pack(side="left", padx=(0, 6))

        self.search_entry = tk.Entry(
            search_inner, bg=BG_ROW, fg=FG, insertbackground=FG,
            font=FONT_UI_BOLD, width=10, relief="flat",
            highlightbackground=BORDER, highlightthickness=1,
        )
        self.search_entry.pack(side="left", padx=(0, 6), ipady=3)
        self.search_entry.bind("<Return>", self._on_search)

        go_btn = tk.Label(
            search_inner, text="  GO  ", fg=BG, bg=ACCENT,
            font=FONT_UI_BOLD, padx=8, pady=2, cursor="hand2",
        )
        go_btn.pack(side="left")
        go_btn.bind("<Button-1>", self._on_search)

        title_lbl = tk.Label(search_inner, text="Ask Edgar Research Report Monitor",
                             fg=FG_DIM, bg=BG_CARD, font=FONT_UI)
        title_lbl.pack(side="right")
        title_lbl.bind("<Button-1>", self._start_drag)
        title_lbl.bind("<B1-Motion>", self._on_drag)

        # ── Main body ──
        main_body = tk.Frame(self.root, bg=BG)
        main_body.pack(fill="both", expand=True)

        # ── Left panel (gainers) ──
        left_panel = tk.Frame(main_body, bg=BG, width=LEFT_PANEL_WIDTH)
        left_panel.pack(side="left", fill="y", padx=(8, 0), pady=(6, 8))
        left_panel.pack_propagate(False)

        gh_frame = tk.Frame(left_panel, bg=BG_CARD,
                            highlightbackground=BORDER, highlightthickness=1)
        gh_frame.pack(fill="x")
        gh_inner = tk.Frame(gh_frame, bg=BG_CARD, padx=10, pady=8)
        gh_inner.pack(fill="x")

        tk.Label(gh_inner, text="TOP GAINERS", fg=ACCENT, bg=BG_CARD,
                 font=FONT_HEADER).pack(side="left")

        self._gainers_status = tk.Label(gh_inner, text="", fg=FG_DIM, bg=BG_CARD,
                                        font=FONT_MONO)
        self._gainers_status.pack(side="right")

        refresh_btn = tk.Label(gh_inner, text=" ↻ ", fg=ACCENT, bg=BG_CARD,
                               font=("Segoe UI", 14), cursor="hand2")
        refresh_btn.pack(side="right", padx=(0, 4))
        refresh_btn.bind("<Button-1>", lambda e: self._trigger_gainers_refresh())

        gainers_container = tk.Frame(left_panel, bg=BG)
        gainers_container.pack(fill="both", expand=True, pady=(2, 0))

        self._gainers_canvas = tk.Canvas(gainers_container, bg=BG,
                                         highlightthickness=0,
                                         width=LEFT_PANEL_WIDTH - 16)
        gainers_sb = tk.Scrollbar(gainers_container, orient="vertical",
                                  command=self._gainers_canvas.yview)
        self._gainers_frame = tk.Frame(self._gainers_canvas, bg=BG)

        self._gainers_frame.bind(
            "<Configure>",
            lambda e: self._gainers_canvas.configure(
                scrollregion=self._gainers_canvas.bbox("all")
            ),
        )
        self._gainers_canvas_window = self._gainers_canvas.create_window(
            (0, 0), window=self._gainers_frame, anchor="nw"
        )
        self._gainers_canvas.configure(yscrollcommand=gainers_sb.set)

        def _on_gainers_canvas_resize(event):
            self._gainers_canvas.itemconfig(self._gainers_canvas_window,
                                            width=event.width)
        self._gainers_canvas.bind("<Configure>", _on_gainers_canvas_resize)

        self._gainers_canvas.pack(side="left", fill="both", expand=True)
        gainers_sb.pack(side="right", fill="y")

        # ── Right panel ──
        right_panel = tk.Frame(main_body, bg=BG)
        right_panel.pack(side="left", fill="both", expand=True,
                         padx=(4, 8), pady=(6, 8))

        header_card = tk.Frame(right_panel, bg=BG_CARD,
                               highlightbackground=BORDER, highlightthickness=1)
        header_card.pack(fill="x")
        header_card.bind("<Button-1>", self._start_drag)
        header_card.bind("<B1-Motion>", self._on_drag)

        header_inner = tk.Frame(header_card, bg=BG_CARD, padx=14, pady=12)
        header_inner.pack(fill="x")
        header_inner.bind("<Button-1>", self._start_drag)
        header_inner.bind("<B1-Motion>", self._on_drag)

        self.ticker_label = tk.Label(
            header_inner, text="Waiting...", fg=ACCENT,
            bg=BG_CARD, font=FONT_TICKER,
        )
        self.ticker_label.pack(side="left")

        self.overall_badge = tk.Label(
            header_inner, text="", fg="white", bg="#4A525C",
            font=FONT_UI_BOLD, padx=12, pady=6,
        )
        self.overall_badge.pack(side="right")

        self.info_label = tk.Label(
            header_card, text="", fg=FG_INFO, bg=BG_CARD,
            font=FONT_UI, anchor="w",
        )
        self.info_label.pack(fill="x", padx=14, pady=(0, 10))

        container = tk.Frame(right_panel, bg=BG)
        container.pack(fill="both", expand=True, pady=(4, 0))

        canvas = tk.Canvas(container, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(container, orient="vertical", command=canvas.yview)
        self.content_frame = tk.Frame(canvas, bg=BG)

        self.content_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        self._canvas_window = canvas.create_window(
            (0, 0), window=self.content_frame, anchor="nw"
        )
        canvas.configure(yscrollcommand=scrollbar.set)

        def _on_canvas_resize(event):
            canvas.itemconfig(self._canvas_window, width=event.width)
        canvas.bind("<Configure>", _on_canvas_resize)

        def _on_mousewheel(event):
            x = event.x_root - self.root.winfo_rootx()
            if x < LEFT_PANEL_WIDTH + 12:
                self._gainers_canvas.yview_scroll(
                    int(-1 * (event.delta / 120)), "units"
                )
            else:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.canvas = canvas

        self._show_waiting()

    # ── Display states ──────────────────────────────────────────────────────
    def _clear(self):
        for w in self.content_frame.winfo_children():
            w.destroy()

    def _show_waiting(self):
        self._clear()
        tk.Label(
            self.content_frame,
            text="Click a top gainer or search above\nto load a research report.",
            fg="#4A525C", bg=BG, font=("Segoe UI", 12), justify="center",
        ).pack(pady=60)

    def _show_loading(self, ticker: str):
        self._clear()
        self.ticker_label.config(text=ticker)
        self.overall_badge.config(text="...", bg="#4A525C")
        self.info_label.config(text="Loading...")
        tk.Label(
            self.content_frame,
            text=f"Fetching data for {ticker}...",
            fg=ACCENT, bg=BG, font=("Segoe UI", 12),
        ).pack(pady=60)
        self.root.update_idletasks()

    def _make_card(self, parent, title: str = None) -> tk.Frame:
        card = tk.Frame(parent, bg=BG_CARD,
                        highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", padx=8, pady=(6, 0))
        if title:
            hdr = tk.Label(card, text=title, fg=ACCENT, bg=BG_CARD,
                           font=FONT_HEADER, anchor="w", padx=14, pady=10)
            hdr.pack(fill="x")
            tk.Frame(card, bg=BORDER, height=1).pack(fill="x")
        return card

    def _bind_card_click(self, card, url: str):
        def _bind(w, u=url):
            w.bind("<Button-1>", lambda e, u=u: webbrowser.open(u))
            w.config(cursor="hand2")
        def _bind_all(widget):
            if getattr(widget, "_no_card_click", False):
                return
            _bind(widget)
            for child in widget.winfo_children():
                _bind_all(child)
        _bind_all(card)

    def _show_data(self, ticker: str, dilution: dict, screener: dict | None,
                   report: dict | None, news_headlines: list | None = None,
                   grok_line: str | None = None, grok_date: str | None = None,
                   grok_url: str | None = None):
        self._clear()

        dilution_url = f"https://app.askedgar.io/ticker/{ticker}/dilution"
        has_dilution = bool(dilution and dilution.get("overall_offering_risk"))

        if has_dilution:
            risk = dilution.get("overall_offering_risk", "N/A")
            self.overall_badge.config(text=f"RISK: {risk}", bg=risk_bg(risk))
        else:
            self.overall_badge.config(text="NO DATA", bg="#4A525C")

        if screener:
            flt = fmt_millions(screener.get("tradable_float"))
            outs = fmt_millions(screener.get("outstanding"))
            mc = fmt_millions(screener.get("market_cap"))
            sector = screener.get("sector", "")
            country = screener.get("country", "")
            self.info_label.config(
                text=f"Float/OS: {flt}/{outs}  |  MC: {mc}  |  {sector}  |  {country}"
            )
        else:
            self.info_label.config(text="")

        # ── News & Filings card ──
        if news_headlines or grok_line:
            self._add_news_card(news_headlines or [], grok_line, grok_date, grok_url)

        # ── Risk badges grid ──
        if has_dilution:
            risk = dilution.get("overall_offering_risk", "N/A")
            badges_card = self._make_card(self.content_frame)
            badges_inner = tk.Frame(badges_card, bg=BG_CARD, padx=8, pady=8, cursor="hand2")
            badges_inner.pack(fill="x")
            badges_inner.bind("<Button-1>", lambda e, u=dilution_url: webbrowser.open(u))

            badge_items = [
                ("Overall Risk", risk),
                ("Offering", dilution.get("offering_ability", "N/A")),
                ("Dilution", dilution.get("dilution", "N/A")),
                ("Frequency", dilution.get("offering_frequency", "N/A")),
                ("Cash Need", dilution.get("cash_need", "N/A")),
                ("Warrants", dilution.get("warrant_exercise", "N/A")),
            ]
            for i, (label, level) in enumerate(badge_items):
                self._add_badge_grid(badges_inner, label, level, dilution_url,
                                     row=i // 3, col=i % 3)
            badges_inner.columnconfigure((0, 1, 2), weight=1)

        # ── Offering Ability card ──
        offering_desc = dilution.get("offering_ability_desc") if has_dilution else None
        if offering_desc:
            self._add_offering_ability_card(offering_desc, url=dilution_url)

        # ── Research Report card ──
        self._add_research_report_card(ticker, report)

    def _add_badge_grid(self, parent, label: str, level: str,
                        url: str | None = None, row: int = 0, col: int = 0):
        frame = tk.Frame(parent, bg=BG_CARD, padx=4, pady=4, cursor="hand2")
        frame.grid(row=row, column=col, padx=4, pady=2, sticky="ew")

        lbl = tk.Label(
            frame, text=label, fg=FG_DIM, bg=BG_CARD,
            font=FONT_MONO, cursor="hand2",
        )
        lbl.pack()

        badge = tk.Label(
            frame, text=f" {level} ", fg="white", bg=risk_bg(level),
            font=FONT_UI_BOLD, padx=8, pady=3, cursor="hand2",
        )
        badge.pack()

        if url:
            for w in (frame, lbl, badge):
                w.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))

    def _add_offering_ability_card(self, desc: str, url: str = ""):
        card = self._make_card(self.content_frame, title="Offering Ability")
        body = tk.Frame(card, bg=BG_CARD, padx=14, pady=14)
        body.pack(fill="x")

        for part in (p.strip() for p in desc.split(",")):
            part_lower = part.lower()
            if "pending s-1" in part_lower or "pending f-1" in part_lower:
                color, bold = "#4CAF50", True
            elif ("shelf capacity" in part_lower or "atm capacity" in part_lower
                  or "equity line capacity" in part_lower):
                if "$0.00" in part:
                    color, bold = "#FF4444", False
                else:
                    color, bold = "#4CAF50", True
            else:
                color, bold = FG, False

            font = ("Segoe UI Semibold", 10) if bold else FONT_UI
            tk.Label(
                body, text=part, fg=color, bg=BG_CARD,
                font=font, anchor="w",
            ).pack(fill="x")

        if url:
            self._bind_card_click(card, url)

    def _add_news_card(self, headlines: list[dict], grok_line: str | None,
                       grok_date: str | None, grok_url: str | None):
        """News/filings feed card with colored source stripes."""
        SOURCE_COLORS = {
            "news": "#1F8FB3",
            "8-K": "#A85C14",
            "6-K": "#A85C14",
            "grok": "#7B3FA0",
        }
        card = self._make_card(self.content_frame, title="News & Filings")
        body = tk.Frame(card, bg=BG_CARD, padx=8, pady=8)
        body.pack(fill="x")

        def _add_feed_row(parent, form_type, text, url, date=""):
            source_color = SOURCE_COLORS.get(form_type, "#555555")
            tag = form_type.upper() if form_type != "news" else "NEWS"

            row = tk.Frame(parent, bg=BG_ROW,
                           highlightbackground=BORDER_INNER, highlightthickness=1)
            row.pack(fill="x", pady=2)

            stripe = tk.Label(
                row, text=tag, fg="white", bg=source_color,
                font=("Consolas", 8, "bold"), width=5, padx=4, pady=8,
            )
            stripe.pack(side="left", fill="y")

            content = tk.Frame(row, bg=BG_ROW, padx=10, pady=6)
            content.pack(side="left", fill="both", expand=True)

            if date:
                tk.Label(content, text=date, fg=FG_DIM, bg=BG_ROW,
                         font=FONT_MONO, anchor="w").pack(fill="x")

            hl = tk.Label(content, text=text, fg="white", bg=BG_ROW,
                          font=FONT_UI_BOLD, anchor="w", wraplength=200,
                          justify="left")
            hl.pack(fill="x")

            def _rewrap(event, lbl=hl):
                lbl.config(wraplength=max(event.width - 30, 100))
            content.bind("<Configure>", _rewrap)

            if url:
                row.config(cursor="hand2")
                for w in (row, stripe, content, hl):
                    w.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
                    w.config(cursor="hand2")
                for child in content.winfo_children():
                    child.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
                    child.config(cursor="hand2")

        for item in headlines:
            headline = _news_headline(item)
            url = item.get("url") or item.get("document_url")
            form = item.get("form_type", "")
            raw_date = item.get("created_at") or item.get("filed_at", "")
            date = raw_date[:16].replace("T", " ")
            _add_feed_row(body, form, headline, url, date)

        if grok_line:
            grok_date_str = (grok_date or "")[:16].replace("T", " ")
            _add_feed_row(body, "grok", grok_line, grok_url, grok_date_str)

    def _add_research_report_card(self, ticker: str, report: dict | None):
        """Show the research report text, or a placeholder if none available."""
        card = self._make_card(self.content_frame, title="Research Report")
        body = tk.Frame(card, bg=BG_CARD, padx=14, pady=14)
        body.pack(fill="x")

        ticker_url = f"https://app.askedgar.io/ticker/{ticker}"

        from datetime import datetime
        today_str = datetime.now().strftime("%Y-%m-%d")
        has_text = bool(report and report.get("report_text"))
        report_date = ""
        if has_text:
            report_date = (report.get("created_at") or report.get("last_updated") or "")[:10]
        is_stale = report_date != today_str

        if is_stale:
            tk.Label(
                body,
                text="NO RESEARCH REPORT TODAY — ticker did not hit +50%",
                fg="white", bg="#A93232",
                font=FONT_UI_BOLD, padx=10, pady=6, anchor="w",
            ).pack(fill="x")

            def _refresh_report(t=ticker):
                _api_cache.pop(f"research:{t}", None)
                self._on_ticker_change(t)

            refresh_btn = tk.Label(
                body, text=" ↻ Check for Today's Report ", fg=ACCENT, bg=BG_ROW,
                font=FONT_UI_BOLD, padx=10, pady=6, cursor="hand2",
            )
            refresh_btn.pack(fill="x", pady=(4, 8))
            refresh_btn._no_card_click = True
            refresh_btn.bind("<Button-1>", lambda e: _refresh_report())

        if not has_text:
            self._bind_card_click(card, ticker_url)
            return

        # Meta line
        meta_parts = []
        gain = report.get("gain_percentage")
        if gain is not None:
            meta_parts.append(f"+{gain:.0f}%")
        last_updated = (report.get("last_updated") or report.get("created_at") or "")[:16].replace("T", " ")
        if last_updated:
            meta_parts.append(last_updated)
        industry = report.get("industry")
        if industry:
            meta_parts.append(industry)
        country = report.get("country")
        if country:
            meta_parts.append(country)
        if meta_parts:
            tk.Label(
                body, text=" | ".join(meta_parts), fg=FG_DIM, bg=BG_CARD,
                font=FONT_MONO, anchor="w",
            ).pack(fill="x", pady=(0, 8))

        # Text widget so we can color-tag emoji bullets that Tk would otherwise
        # render as monochrome glyphs.
        text = tk.Text(
            body, bg=BG_CARD, fg=FG, font=FONT_REPORT,
            wrap="word", relief="flat", highlightthickness=0,
            bd=0, padx=0, pady=0, height=4, cursor="arrow", takefocus=0,
        )
        text.pack(fill="x")

        bullet_font = ("Segoe UI Symbol", 13)
        for emoji, color in EMOJI_COLORS.items():
            text.tag_configure(emoji, foreground=color, font=bullet_font)

        clean_text = re.sub(r' *<https?://[^>]+>', '', report["report_text"])
        for part in EMOJI_RE.split(clean_text):
            if part in EMOJI_COLORS:
                text.insert("end", "⬤", part)
            else:
                text.insert("end", part)
        text.config(state="disabled")

        # Auto-size height to wrapped content (re-runs on width change)
        last_h = [0]
        def _resize(_event=None):
            try:
                text.update_idletasks()
                res = text.count("1.0", "end-1c", "displaylines")
                if not res:
                    return
                new_h = max(int(res[0]), 1)
                if new_h != last_h[0]:
                    last_h[0] = new_h
                    text.config(height=new_h)
            except Exception:
                pass
        text.bind("<Configure>", _resize)
        self.root.after(50, _resize)

        # Don't let the Text widget swallow the parent canvas wheel scroll
        text.bind("<MouseWheel>",
                  lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        self._bind_card_click(card, ticker_url)

    # ── Gainers panel ───────────────────────────────────────────────────────
    def _schedule_gainers_refresh(self):
        self._trigger_gainers_refresh()

    def _trigger_gainers_refresh(self):
        self._gainers_status.config(text="loading...")

        def _fetch():
            gainers = fetch_top_gainers()
            self.root.after(0, self._update_gainers_ui, gainers)

        threading.Thread(target=_fetch, daemon=True).start()

    def _update_gainers_ui(self, gainers: list[dict]):
        self._gainers_data = gainers
        self._gainers_status.config(text=str(len(gainers)))

        for w in self._gainers_frame.winfo_children():
            w.destroy()

        if not gainers:
            tk.Label(self._gainers_frame, text="No gainers found",
                     fg=FG_DIM, bg=BG, font=FONT_UI).pack(pady=20)
        else:
            for item in gainers:
                self._build_gainer_row(item)

        self.root.after(GAINERS_REFRESH_SECS * 1000, self._trigger_gainers_refresh)

    def _build_gainer_row(self, item: dict):
        ticker = item.get("ticker", "")
        change_pct = item.get("todaysChangePerc", 0)
        price = item.get("price", 0) or 0
        volume = item.get("volume", 0) or 0

        is_selected = (ticker == self._selected_gainer)
        row_bg = BG_SELECTED if is_selected else BG_CARD
        border_color = BORDER_ACCENT if is_selected else BORDER

        row = tk.Frame(self._gainers_frame, bg=row_bg,
                       highlightbackground=border_color, highlightthickness=1,
                       cursor="hand2")
        row.pack(fill="x", padx=4, pady=2)

        inner = tk.Frame(row, bg=row_bg, padx=10, pady=6)
        inner.pack(fill="x")

        top = tk.Frame(inner, bg=row_bg)
        top.pack(fill="x")

        tk.Label(top, text=ticker, fg=ACCENT, bg=row_bg,
                 font=FONT_GAINER_TICKER, cursor="hand2").pack(side="left")

        risk_level = item.get("_risk", "")
        if risk_level:
            tk.Label(top, text=f" {risk_level} ", fg="white",
                     bg=risk_bg(risk_level), font=("Consolas", 7, "bold"),
                     padx=4, pady=1, cursor="hand2").pack(side="left", padx=(6, 0))
        pct_text = f"+{change_pct:.1f}%" if change_pct >= 0 else f"{change_pct:.1f}%"
        pct_color = GREEN if change_pct >= 0 else RED
        tk.Label(top, text=pct_text, fg=pct_color, bg=row_bg,
                 font=FONT_GAINER_PCT, cursor="hand2").pack(side="right")

        mid = tk.Frame(inner, bg=row_bg)
        mid.pack(fill="x")

        tk.Label(mid, text=fmt_price(price), fg=FG, bg=row_bg,
                 font=FONT_GAINER_DETAIL, cursor="hand2").pack(side="left")
        exchange = item.get("_exchange", "")
        if exchange:
            tk.Label(mid, text=f" {exchange}", fg=FG_DIM, bg=row_bg,
                     font=("Consolas", 7), cursor="hand2").pack(side="left")
        tk.Label(mid, text=f"Vol {fmt_volume(volume)}", fg=FG_DIM, bg=row_bg,
                 font=FONT_GAINER_DETAIL, cursor="hand2").pack(side="right")

        flt = item.get("_float")
        mcap = item.get("_mcap") or item.get("_tv_mcap")
        sector = item.get("_sector") or item.get("_tv_sector", "")
        country = item.get("_country") or item.get("_tv_country", "")
        sector_short = {
            "Healthcare": "Health", "Technology": "Tech",
            "Industrials": "Indust", "Consumer Cyclical": "Cons Cyc",
            "Consumer Defensive": "Cons Def", "Communication Services": "Comms",
            "Financial Services": "Financ", "Basic Materials": "Materials",
            "Real Estate": "RE",
        }.get(sector, sector)
        info_parts = []
        if flt:
            info_parts.append(fmt_millions(flt))
        if mcap:
            info_parts.append(fmt_millions(mcap))
        if sector_short:
            info_parts.append(sector_short)
        if country:
            info_parts.append(country)
        bot = None
        if info_parts:
            bot = tk.Frame(inner, bg=row_bg)
            bot.pack(fill="x")
            tk.Label(bot, text=" | ".join(info_parts), fg=FG_DIM, bg=row_bg,
                     font=FONT_GAINER_DETAIL, cursor="hand2").pack(side="left")

        def on_click(e, t=ticker):
            self._on_gainer_click(t)

        click_targets = [row, inner, top, mid]
        if bot:
            click_targets.append(bot)
        for widget in click_targets:
            widget.bind("<Button-1>", on_click)
        for widget in (list(top.winfo_children()) + list(mid.winfo_children())
                       + (list(bot.winfo_children()) if bot else [])):
            widget.bind("<Button-1>", on_click)

    def _on_gainer_click(self, ticker: str):
        self._selected_gainer = ticker
        self._rebuild_gainers_list()
        self._on_ticker_change(ticker)

    def _rebuild_gainers_list(self):
        for w in self._gainers_frame.winfo_children():
            w.destroy()
        for item in self._gainers_data:
            self._build_gainer_row(item)

    def _on_search(self, event=None):
        ticker = self.search_entry.get().strip().upper()
        if ticker:
            self.search_entry.delete(0, "end")
            self._selected_gainer = None
            self._rebuild_gainers_list()
            self._on_ticker_change(ticker)

    # ── Dragging ──
    def _start_drag(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y

    def _on_drag(self, event):
        dx = event.x - self._drag_data["x"]
        dy = event.y - self._drag_data["y"]
        x = self.root.winfo_x() + dx
        y = self.root.winfo_y() + dy
        self.root.geometry(f"+{x}+{y}")

    # ── Ticker change ──
    def _on_ticker_change(self, ticker: str):
        self.current_ticker = ticker
        self._show_loading(ticker)

        def fetch():
            with ThreadPoolExecutor(max_workers=4) as ex:
                f_dilution = ex.submit(fetch_dilution_data, ticker)
                f_screener = ex.submit(fetch_screener_data, ticker)
                f_report = ex.submit(fetch_research_report, ticker)
                f_news = ex.submit(fetch_news, ticker)
                dilution = f_dilution.result()
                screener = f_screener.result()
                report = f_report.result()
                news_results = f_news.result()
            headlines, grok_line, grok_date, grok_url = extract_news_items(news_results or [])
            self.root.after(0, self._show_data, ticker, dilution or {}, screener,
                            report, headlines, grok_line, grok_date, grok_url)

        threading.Thread(target=fetch, daemon=True).start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = DilutionOverlay()
    app.run()
