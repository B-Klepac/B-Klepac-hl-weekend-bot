"""The markets the headline bot may trade, and simulated fills against live Hyperliquid order books."""
from __future__ import annotations
from datetime import datetime
from .hl import HL

# trade.xyz (HIP-3) markets the bot knows how to describe. Anything not listed here is left out on purpose:
# Asian stocks (their weekend moves reversed at the local open in the first bot's research), leveraged and
# inverse ETFs (sign mistakes), FX and rates (direction conventions), names priced only in US cash hours,
# and tickers whose company we can't name with confidence.
_STOCKS = {
    "NVDA": "NVIDIA", "MU": "Micron Technology", "SNDK": "SanDisk", "GOOGL": "Alphabet (Google)", "GOOG": "Alphabet (Google)",
    "META": "Meta Platforms", "AAPL": "Apple", "TSLA": "Tesla", "AMZN": "Amazon", "MSFT": "Microsoft",
    "AMD": "Advanced Micro Devices", "INTC": "Intel", "ORCL": "Oracle", "AVGO": "Broadcom", "MRVL": "Marvell Technology",
    "TSM": "Taiwan Semiconductor (US ADR)", "ARM": "Arm Holdings", "QCOM": "Qualcomm", "DELL": "Dell Technologies",
    "WDC": "Western Digital", "STX": "Seagate", "IBM": "IBM", "NOW": "ServiceNow", "CRWD": "CrowdStrike", "NET": "Cloudflare",
    "PLTR": "Palantir", "SNOW": "Snowflake", "ADBE": "Adobe", "CRM": "Salesforce", "SHOP": "Shopify", "UBER": "Uber",
    "NFLX": "Netflix", "DIS": "Walt Disney", "COST": "Costco", "WMT": "Walmart", "LLY": "Eli Lilly", "NVO": "Novo Nordisk (US ADR)",
    "PFE": "Pfizer", "UNH": "UnitedHealth", "MRNA": "Moderna", "HIMS": "Hims & Hers Health", "TTWO": "Take-Two Interactive",
    "BABA": "Alibaba (US ADR)", "PDD": "PDD Holdings (Temu)", "JPM": "JPMorgan Chase", "GS": "Goldman Sachs", "BAC": "Bank of America",
    "XOM": "Exxon Mobil", "CVX": "Chevron", "BA": "Boeing", "LMT": "Lockheed Martin", "RTX": "RTX (Raytheon)",
    "COIN": "Coinbase", "HOOD": "Robinhood", "MSTR": "Strategy (MicroStrategy, holds bitcoin)", "CRCL": "Circle (USDC issuer)",
    "MARA": "MARA Holdings (bitcoin miner)", "RIOT": "Riot Platforms (bitcoin miner)", "IREN": "IREN (bitcoin miner / AI cloud)",
    "CRWV": "CoreWeave (AI cloud)", "NBIS": "Nebius Group (AI cloud)", "SMCI": "Super Micro Computer", "BE": "Bloom Energy",
    "LITE": "Lumentum", "AAOI": "Applied Optoelectronics", "RKLB": "Rocket Lab", "USAR": "USA Rare Earth", "MP": "MP Materials",
    "GME": "GameStop", "RIVN": "Rivian", "SOFI": "SoFi Technologies", "OKLO": "Oklo (nuclear)", "VST": "Vistra", "CEG": "Constellation Energy",
}
_ETFS = {
    "EWY": "iShares MSCI South Korea ETF", "EWJ": "iShares MSCI Japan ETF", "EWT": "iShares MSCI Taiwan ETF",
    "EWZ": "iShares MSCI Brazil ETF", "SMH": "VanEck Semiconductor ETF", "XLE": "Energy Select Sector SPDR ETF",
    "XBI": "SPDR S&P Biotech ETF", "GDX": "VanEck Gold Miners ETF", "TLT": "iShares 20+ Year Treasury Bond ETF",
    "IGV": "iShares Expanded Tech-Software ETF", "MAGS": "Roundhill Magnificent Seven ETF",
}
_OTHER = {
    "XYZ100": ("index", "Nasdaq-100 index"), "SP500": ("index", "S&P 500 index"),
    "GOLD": ("commodity", "gold"), "SILVER": ("commodity", "silver"), "CL": ("commodity", "WTI crude oil"),
    "WTIOIL": ("commodity", "WTI crude oil"), "BRENTOIL": ("commodity", "Brent crude oil"),
    "NATGAS": ("commodity", "US natural gas"), "COPPER": ("commodity", "copper"), "PLATINUM": ("commodity", "platinum"),
    "PALLADIUM": ("commodity", "palladium"),
    "ANT": ("pre_ipo", "Anthropic (private; pre-IPO valuation perp, always priced by its own order book)"),
    "OAI": ("pre_ipo", "OpenAI (private; pre-IPO valuation perp, always priced by its own order book)"),
    "SPCX": ("pre_ipo", "SpaceX (private; pre-IPO valuation perp, always priced by its own order book)"),
}
XYZ_KNOWN: dict[str, tuple[str, str]] = {k: ("us_stock", v) for k, v in _STOCKS.items()}
XYZ_KNOWN |= {k: ("us_etf", v) for k, v in _ETFS.items()}
XYZ_KNOWN |= _OTHER
NOT_CRYPTO = {"PAXG"}  # tokenized gold: keep it out of the crypto bucket's "weekend crypto" logic


def build_universe(hl: HL, cfg: dict) -> dict[str, dict]:
    """{symbol: {cls, desc, adv_usd}} for markets liquid enough to trade. Frozen once per weekend."""
    u = {}
    for a in hl.asset_ctxs():
        if a["adv_usd"] >= cfg["crypto_min_adv_usd"] and a["name"] not in NOT_CRYPTO:
            u[a["name"]] = {"cls": "crypto", "desc": "", "adv_usd": round(a["adv_usd"])}
    for dex in cfg["dexes"]:
        for a in hl.asset_ctxs(dex):
            tick = a["name"].split(":")[-1]
            if tick in XYZ_KNOWN and a["adv_usd"] >= cfg["hip3_min_adv_usd"]:
                cls, desc = XYZ_KNOWN[tick]
                u[a["name"]] = {"cls": cls, "desc": desc, "adv_usd": round(a["adv_usd"])}
    return u


def unknown_hip3(hl: HL, cfg: dict) -> list[str]:
    """Liquid trade.xyz markets that were left out because they're not in XYZ_KNOWN (shown on the status page)."""
    out = []
    for dex in cfg["dexes"]:
        out += [f"{a['name']} (${a['adv_usd'] / 1e6:.0f}M/day)" for a in hl.asset_ctxs(dex)
                if a["name"].split(":")[-1] not in XYZ_KNOWN and a["adv_usd"] >= cfg["hip3_min_adv_usd"]]
    return out


def fee_bps(symbol: str, trading: dict) -> float:
    return trading["taker_bps"]["hip3" if ":" in symbol else "native"]


def walk_book(levels: list[tuple[float, float]], notional_usd: float) -> float | None:
    """Average price for a market order of `notional_usd` against one side of the book, or None if too thin."""
    left, qty = notional_usd, 0.0
    for px, sz in levels:
        take = min(px * sz, left)
        qty += take / px
        left -= take
        if left <= 1e-9:
            return notional_usd / qty
    return None


def fill(hl: HL, symbol: str, side: int, notional_usd: float) -> tuple[float, float, float] | None:
    """Simulated taker fill: (avg price, mid, slippage vs mid in bps). side +1 buys, -1 sells."""
    bids, asks = hl.book(symbol)
    if not bids or not asks:
        return None
    mid = (bids[0][0] + asks[0][0]) / 2
    px = walk_book(asks if side > 0 else bids, notional_usd)
    if px is None:
        return None
    return px, mid, side * (px / mid - 1) * 1e4


def price_at(hl: HL, symbol: str, t: datetime) -> float | None:
    """Price just before time t: the open of the 5-minute bar containing t (5m bars only go back ~17 days)."""
    t_ms = int(t.timestamp() * 1000)
    bars = hl.candles(symbol, "5m", t_ms - 600_000, t_ms + 300_000)
    inside = [b for b in bars if b["t"] <= t_ms < b["t"] + 300_000]
    if inside:
        return inside[-1]["o"]
    before = [b for b in bars if b["t"] <= t_ms]
    return before[-1]["c"] if before else None
