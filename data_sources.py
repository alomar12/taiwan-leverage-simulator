"""Daily public data, explicit corporate actions, and guarded full-history updates.

Close is split adjusted; AdjClose is an ex-date cash-reinvestment total-return
series, scaled so its final value equals Close. TAIEX is a price index.
"""
from pathlib import Path
import io
import os
import tempfile

import numpy as np
import pandas as pd
import requests

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
FNG_URL = "https://raw.githubusercontent.com/whit3rabbit/fear-greed-data/main/fear-greed.csv"
STARTS = {"TAIEX": "1999-01-01", "0050": "2003-06-30", "00631L": "2014-10-31"}
MARKET_COLUMNS = ["Date", "Symbol", "Close", "AdjClose"]
FNG_COLUMNS = ["Date", "FearGreed", "Rating", "Source"]
# Official first trading dates after the split, not Yahoo's suspension-start dates.
SPLITS = {
    "0050": [("2025-06-18", 4.0)],
    "00631L": [("2026-03-31", 22.0)],
}
SUSPENSIONS = {
    "0050": [("2025-06-11", "2025-06-17")],
    "00631L": [("2026-03-25", "2026-03-30")],
}
SPLIT_SOURCES = {
    "0050": "https://wwwc.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20250617&fund=0050&seq=1&type=all",
    "00631L": "https://www.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20260330&fund=00631L&seq=1&type=all",
}


def completed_taiwan_date(now=None):
    now = pd.Timestamp.now(tz="Asia/Taipei") if now is None else pd.Timestamp(now)
    now = now.tz_localize("Asia/Taipei") if now.tzinfo is None else now.tz_convert("Asia/Taipei")
    # Conservative publication buffer; a current session is never an intraday bar.
    day = now.normalize()
    if (now.hour, now.minute) < (14, 30):
        day -= pd.Timedelta(days=1)
    return day.date().isoformat()


def atomic_csv(frame, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = frame.copy()
    for col in ["Date", "ExDate"]:
        if col in out:
            out[col] = pd.to_datetime(out[col]).dt.strftime("%Y-%m-%d")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", dir=path.parent,
                                     delete=False, suffix=".tmp") as f:
        name = f.name
        out.to_csv(f, index=False)
    try:
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load_csv(path, columns):
    if not Path(path).exists():
        return pd.DataFrame(columns=columns)
    out = pd.read_csv(path, dtype={"Symbol": str})
    if "Date" in out:
        out["Date"] = pd.to_datetime(out["Date"])
    return out


def fetch_finmind(dataset, symbol, end):
    response = requests.get(FINMIND_URL, params={
        "dataset": dataset, "data_id": symbol,
        "start_date": STARTS[symbol], "end_date": end,
    }, timeout=45)
    response.raise_for_status()
    obj = response.json()
    if obj.get("status") != 200 or not isinstance(obj.get("data"), list):
        raise ValueError(f"FinMind {symbol}/{dataset}: {obj.get('msg', '格式錯誤')}")
    return obj["data"]


def price_records(records, symbol, end):
    if not records:
        raise ValueError(f"{symbol} 無每日成交資料")
    raw = pd.DataFrame(records)
    if not {"date", "stock_id", "close"}.issubset(raw):
        raise ValueError("成交資料缺少欄位")
    if not raw["stock_id"].astype(str).eq(symbol).all():
        raise ValueError("成交資料包含其他代號")
    out = raw.rename(columns={"date": "Date", "close": "RawClose"})[["Date", "RawClose"]].copy()
    out["Date"] = pd.to_datetime(out["Date"], errors="raise")
    out["RawClose"] = pd.to_numeric(out["RawClose"], errors="raise")
    out["Symbol"] = symbol
    out = out.loc[out["Date"].between(pd.Timestamp(STARTS[symbol]), pd.Timestamp(end))]
    for a, b in SUSPENSIONS.get(symbol, []):
        out = out.loc[~out["Date"].between(a, b)]
    if out.empty or out["Date"].duplicated().any():
        raise ValueError("成交資料空白或日期重複")
    if not np.isfinite(out["RawClose"]).all() or (out["RawClose"] <= 0).any():
        raise ValueError("收盤價缺值、非有限數值或非正值")
    return out.sort_values("Date").reset_index(drop=True)


def parse_twse_month(obj, symbol):
    if obj.get("stat") != "OK" or not obj.get("data"):
        raise ValueError(f"TWSE {symbol}: {obj.get('stat', '無資料')}")
    rows = []
    for row in obj["data"]:
        y, m, d = map(int, str(row[0]).split("/"))
        value = str(row[4 if symbol == "TAIEX" else 6]).replace(",", "")
        if value in {"--", "", "---"}:
            continue  # no trade, not a zero return
        rows.append({"Date": pd.Timestamp(y + 1911, m, d), "Symbol": symbol,
                     "RawClose": float(value)})
    return pd.DataFrame(rows, columns=["Date", "Symbol", "RawClose"])


def fetch_twse_month(symbol, month):
    endpoint = "TAIEX/MI_5MINS_HIST" if symbol == "TAIEX" else "afterTrading/STOCK_DAY"
    params = {"date": pd.Timestamp(month).strftime("%Y%m01"), "response": "json"}
    if symbol != "TAIEX":
        params["stockNo"] = symbol
    r = requests.get("https://www.twse.com.tw/rwd/zh/" + endpoint, params=params,
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    return parse_twse_month(r.json(), symbol)


def overlay_official(raw, official, symbol, end):
    official = official.loc[(official["Symbol"] == symbol) &
                            (official["Date"] <= pd.Timestamp(end))]
    # This cache contains only TWSE observations, including historical Saturdays.
    result = pd.concat([raw, official], ignore_index=True)
    result = result.drop_duplicates(["Date", "Symbol"], keep="last").sort_values("Date")
    return result.reset_index(drop=True)


def dividend_events(records, symbol, end):
    rows = []
    for r in records:
        ex = pd.to_datetime(r.get("CashExDividendTradingDate", ""), errors="coerce")
        amount = float(r.get("CashEarningsDistribution", 0) or 0) + float(r.get("CashStatutorySurplus", 0) or 0)
        if pd.isna(ex) or ex > pd.Timestamp(end) or ex < pd.Timestamp(STARTS[symbol]):
            continue
        if amount < 0 or not np.isfinite(amount):
            raise ValueError("現金配息金額無效")
        if amount > 0:
            rows.append({"ExDate": ex, "Symbol": symbol, "CashPerUnit": amount})
    out = pd.DataFrame(rows, columns=["ExDate", "Symbol", "CashPerUnit"])
    if out.empty:
        if symbol == "0050":
            raise ValueError("0050 配息資料空白，不能當成零配息")
        return out
    if out.groupby("ExDate")["CashPerUnit"].nunique().gt(1).any():
        raise ValueError("同一除息日有互相矛盾的配息金額")
    return out.drop_duplicates("ExDate").sort_values("ExDate")


def build_market_history(raw, dividends, symbol, end):
    raw = raw.sort_values("Date").copy()
    if raw.empty or raw["Date"].duplicated().any():
        raise ValueError("行情空白或日期重複")
    price = raw.set_index("Date")["RawClose"].astype(float)
    if not np.isfinite(price).all() or (price <= 0).any():
        raise ValueError("收盤價無效")
    cash = pd.Series(0.0, index=price.index)
    if not dividends.empty:
        for event in dividends.itertuples(index=False):
            if event.ExDate not in price.index:
                raise ValueError(f"除息日 {event.ExDate.date()} 缺少收盤價")
            cash.loc[event.ExDate] += event.CashPerUnit
    for split_date, ratio in SPLITS.get(symbol, []):
        if pd.Timestamp(split_date) <= pd.Timestamp(end):
            mask = price.index < pd.Timestamp(split_date)
            price.loc[mask] /= ratio
            cash.loc[mask] /= ratio
    returns = (price + cash) / price.shift(1) - 1
    # Reject an unknown split or corrupted quote rather than inferring an integer.
    cap = {"0050": .11, "00631L": .25, "TAIEX": .15}[symbol]
    bad = returns.dropna().abs().gt(cap)
    # ETF suspension spanning a split may accumulate several sessions' returns.
    for resume, _ in SPLITS.get(symbol, []):
        if pd.Timestamp(resume) in bad.index:
            bad.loc[pd.Timestamp(resume)] = False
    if bad.any():
        dt = bad[bad].index[0]
        raise ValueError(f"{symbol} {dt.date()} 日報酬 {returns.loc[dt]:.2%} 異常；請核對分割／原始價格")
    if symbol == "TAIEX":
        adjusted = price.copy()
    else:
        wealth = (1 + returns.fillna(0)).cumprod()
        adjusted = wealth * price.iloc[-1] / wealth.iloc[-1]
    out = pd.DataFrame({"Date": price.index, "Symbol": symbol,
                        "Close": price.to_numpy(), "AdjClose": adjusted.to_numpy()})
    return out[MARKET_COLUMNS]


def validate_replacement(old, new, symbol, end):
    if new.empty or new["Date"].max() < pd.Timestamp(end) - pd.Timedelta(days=7):
        raise ValueError("最新來源日期過舊或空白")
    if new["Date"].max() > pd.Timestamp(end):
        raise ValueError("資料超過本次截止日期")
    if not np.isfinite(new[["Close", "AdjClose"]]).all().all() or (new[["Close", "AdjClose"]] <= 0).any().any():
        raise ValueError("價格含無效值")
    missing = pd.DatetimeIndex(old["Date"]).difference(new["Date"])
    for a, b in SUSPENSIONS.get(symbol, []):
        missing = missing[~((missing >= pd.Timestamp(a)) & (missing <= pd.Timestamp(b)))]
    if len(missing):
        raise ValueError(f"來源缺少既有 {len(missing)} 個交易日，保留原資料")


def parse_fng(csv_text, end):
    out = pd.read_csv(io.StringIO(csv_text)).rename(columns={"Fear Greed": "FearGreed"})
    if not {"Date", "FearGreed", "Rating"}.issubset(out):
        raise ValueError("F&G 欄位不完整")
    out["Date"] = pd.to_datetime(out["Date"], errors="raise")
    out["FearGreed"] = pd.to_numeric(out["FearGreed"], errors="raise")
    # US same-calendar-date close is not yet known during the Taiwan session.
    out = out.loc[out["Date"] < pd.Timestamp(end)].copy()
    if out.empty or out["Date"].duplicated().any() or not out["FearGreed"].between(0, 100).all():
        raise ValueError("F&G 空白、重複或超出 0–100")
    if out["Date"].min() > pd.Timestamp("2011-01-03") or out["Date"].max() < pd.Timestamp(end) - pd.Timedelta(days=7):
        raise ValueError("F&G 歷史不完整或最新日期過舊")
    out["Source"] = np.where(out["Date"] <= pd.Timestamp("2021-01-29"),
                             "reconstructed", "cnn_official_via_mirror")
    return out[FNG_COLUMNS].sort_values("Date").reset_index(drop=True)


def refresh_all(data_dir, as_of=None, include_fng=True, progress=None):
    """Each source commits independently only after full-series validation."""
    data_dir = Path(data_dir)
    end = str(as_of or completed_taiwan_date())
    market = load_csv(data_dir / "market_daily.csv", MARKET_COLUMNS)
    official = load_csv(data_dir / "official_prices.csv", ["Date", "Symbol", "RawClose"])
    reports = []
    for symbol in STARTS:
        if progress:
            progress(f"正在同步 {symbol} 完整日資料並核對證交所…")
        try:
            raw = price_records(fetch_finmind("TaiwanStockPrice", symbol, end), symbol, end)
            # Refresh the last two calendar months, allowing for month-start holidays.
            first = pd.Timestamp(end).replace(day=1) - pd.offsets.MonthBegin(1)
            parts = [fetch_twse_month(symbol, month) for month in pd.date_range(first, end, freq="MS")
                     if month <= raw["Date"].max()]
            candidate_official = pd.concat([official, *parts], ignore_index=True)
            candidate_official = candidate_official.drop_duplicates(["Date", "Symbol"], keep="last")
            raw = overlay_official(raw, candidate_official, symbol, end)
            dividends = pd.DataFrame(columns=["ExDate", "Symbol", "CashPerUnit"])
            if symbol != "TAIEX":
                dividends = dividend_events(fetch_finmind("TaiwanStockDividend", symbol, end), symbol, end)
            new = build_market_history(raw, dividends, symbol, end)
            validate_replacement(market.loc[market["Symbol"] == symbol], new, symbol, end)
            candidate = pd.concat([market.loc[market["Symbol"] != symbol], new], ignore_index=True)
            candidate = candidate.sort_values(["Symbol", "Date"])
            atomic_csv(candidate_official.sort_values(["Symbol", "Date"]), data_dir / "official_prices.csv")
            if symbol != "TAIEX":
                atomic_csv(dividends, data_dir / f"dividends_{symbol}.csv")
            atomic_csv(candidate, data_dir / "market_daily.csv")
            market, official = candidate, candidate_official
            reports.append((symbol, "成功", str(new["Date"].max().date())))
        except Exception as exc:
            reports.append((symbol, "保留原資料", str(exc)))
    if include_fng:
        if progress:
            progress("正在同步 CNN F&G 歷史鏡像…")
        try:
            response = requests.get(FNG_URL, timeout=30)
            response.raise_for_status()
            new = parse_fng(response.text, end)
            old = load_csv(data_dir / "fear_greed_daily.csv", FNG_COLUMNS)
            if not set(old["Date"]).issubset(set(new["Date"])):
                raise ValueError("F&G 來源缺少既有日期，保留原資料")
            atomic_csv(new, data_dir / "fear_greed_daily.csv")
            reports.append(("CNN F&G", "成功", str(new["Date"].max().date())))
        except Exception as exc:
            reports.append(("CNN F&G", "保留原資料", str(exc)))
    report = pd.DataFrame(reports, columns=["來源", "同步結果", "最新日期／說明"])
    atomic_csv(report, data_dir / "last_sync_report.csv")
    return report
