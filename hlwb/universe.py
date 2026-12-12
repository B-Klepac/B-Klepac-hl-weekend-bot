"""Classify Hyperliquid HIP-3 markets into home markets / groups (from trade.xyz's specification index,
Dec 2026). Pre-IPO, index, commodity, FX, rates and crypto-index markets are excluded from the stock study."""
from __future__ import annotations

# home-market trading hours (local time): Friday close, Monday open
MARKETS = {
    "US": dict(tz="America/New_York", close=(16, 0), open=(9, 30)),
    "KR": dict(tz="Asia/Seoul", close=(15, 30), open=(9, 0)),
    "JP": dict(tz="Asia/Tokyo", close=(15, 30), open=(9, 0)),
    "HK": dict(tz="Asia/Hong_Kong", close=(16, 0), open=(9, 30)),
    "CN": dict(tz="Asia/Shanghai", close=(15, 0), open=(9, 30)),
    "IN": dict(tz="Asia/Kolkata", close=(15, 30), open=(9, 15)),
}
PRE_IPO = {"ANT", "ANTH", "OAI", "PRL", "JIO", "OURA", "SHEIN", "UNITREE", "CXMT", "SKHY", "SPCX", "QNT", "CBRS"}
NOT_STOCKS = {"SP500", "XYZ100", "JP225", "KR200", "NIFTY", "BRENTOIL", "CL", "WTIOIL", "NATGAS", "GOLD", "SILVER",
              "PLATINUM", "PALLADIUM", "COPPER", "ALUMINIUM", "HO", "DIESEL", "EUR", "JPY", "GBP", "EURUSD", "USDJPY",
              "GBPUSD", "10Y", "2Y", "30Y", "OTHERS", "TOTAL2", "BTCD", "HYPE2", "BVIV", "ANSEM", "TREAD", "VAR"}
US_CASH_ONLY = {"BIRD", "BX", "ZM", "EBAY", "BB", "BOT", "SHAZ", "NCLD", "ICE", "URNM"}  # priced internally outside 9:30-16:00 ET
ETFS = {"EWY", "EWJ", "EWT", "DRAM", "XLE", "EWZ", "SMH", "KORU", "LYTE", "SOXL", "MAGS", "XBI", "KSTR", "SNXX", "TLT",
        "MUU", "SOXS", "TQQQ", "URNM", "NVDL", "GDX", "IGV", "DRV"}
NON_US = {"SKHX": "KR", "SMSN": "KR", "HYUNDAI": "KR", "SKHYNIX": "KR", "SAMSUNG": "KR", "KIOXIA": "JP", "SOFTBANK": "JP",
          "MINIMAX": "HK", "ZHIPU": "HK", "TCNT": "HK", "XIAOMI": "HK", "GIGADEV": "CN", "CAMBRICON": "CN", "RELIANCE": "IN"}
DISCOVERY_SET = {"xyz:NVDA", "xyz:TSLA", "xyz:GOOGL", "xyz:META", "xyz:AAPL", "xyz:MU"}  # names the rule was found on
# known corporate actions that land on a weekend/Monday: (ticker, Friday before) -> skip that weekend
CORP_ACTIONS = {("KIOXIA", "2026-09-25"), ("SNXX", "2026-12-04")}


def classify(coin: str) -> tuple[str, str] | None:
    """-> (group, home_market) or None if not a listed stock/ETF."""
    t = coin.split(":")[-1]
    if t in PRE_IPO or t in NOT_STOCKS:
        return None
    if t in NON_US:
        return {"KR": "Korea stock", "JP": "Japan stock", "HK": "Hong Kong stock", "CN": "China stock",
                "IN": "India stock"}[NON_US[t]], NON_US[t]
    if t in ETFS:
        return ("US ETF (cash hours only)" if t in US_CASH_ONLY else "US ETF"), "US"
    if t in US_CASH_ONLY:
        return "US stock (cash hours only)", "US"
    return "US stock (24/5)", "US"


def slip_bps(adv_usd: float) -> float:
    """Assumed slippage per side from average daily notional volume (thin markets cost more)."""
    for lim, s in ((20e6, 3.0), (5e6, 5.0), (1e6, 10.0), (0.25e6, 20.0)):
        if adv_usd >= lim:
            return s
    return 40.0
