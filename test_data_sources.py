import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import data_sources as ds


class DataSourceTests(unittest.TestCase):
    def test_split_and_suspension_are_not_losses_or_trades(self):
        rows = [{"date": d, "stock_id": "00631L", "close": v} for d, v in
                [("2026-03-24", 443.15), ("2026-03-25", 443.15), ("2026-03-31", 19.26)]]
        raw = ds.price_records(rows, "00631L", "2026-03-31")
        data = ds.build_market_history(raw, pd.DataFrame(), "00631L", "2026-03-31")
        self.assertEqual(len(data), 2)
        self.assertAlmostEqual(data.Close.iloc[0], 443.15 / 22)
        self.assertAlmostEqual(data.Close.pct_change().iloc[-1], 19.26 / (443.15 / 22) - 1)

    def test_cash_reinvestment_and_split_units(self):
        raw = pd.DataFrame({"Date": pd.to_datetime(["2025-06-10", "2025-06-18", "2025-07-21"]),
                            "Symbol": "0050", "RawClose": [100., 25., 24.]})
        dividends = pd.DataFrame({"ExDate": pd.to_datetime(["2025-07-21"]),
                                  "Symbol": "0050", "CashPerUnit": [1.]})
        data = ds.build_market_history(raw, dividends, "0050", "2025-07-21")
        np.testing.assert_allclose(data.Close, [25, 25, 24])
        np.testing.assert_allclose(data.AdjClose.pct_change().dropna(), [0, 0], atol=1e-12)

    def test_fng_excludes_unavailable_us_day(self):
        text = "Date,Fear Greed,Rating\n2011-01-03,68,greed\n2026-11-27,24.8,extreme fear\n2026-11-30,50,neutral\n"
        data = ds.parse_fng(text, "2026-11-30")
        self.assertEqual(data.Date.max(), pd.Timestamp("2026-11-27"))
        self.assertEqual(data.Source.iloc[0], "reconstructed")
        self.assertEqual(data.Source.iloc[-1], "cnn_official_via_mirror")

    def test_invalid_or_short_replacement_rejected(self):
        old = pd.DataFrame({"Date": pd.to_datetime(["2026-11-27", "2026-11-30"]),
                            "Symbol": "0050", "Close": [92.4, 96.9], "AdjClose": [92.4, 96.9]})
        with self.assertRaises(ValueError):
            ds.validate_replacement(old, old.iloc[1:], "0050", "2026-11-30")
        bad = old.copy(); bad.loc[0, "AdjClose"] = np.nan
        with self.assertRaises(ValueError):
            ds.validate_replacement(old, bad, "0050", "2026-11-30")

    def test_failed_downloads_preserve_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            market = "Date,Symbol,Close,AdjClose\n2026-11-27,0050,92.4,92.4\n"
            fng = "Date,FearGreed,Rating,Source\n2026-11-27,24.8,extreme fear,cnn_official_via_mirror\n"
            (root / "market_daily.csv").write_text(market)
            (root / "fear_greed_daily.csv").write_text(fng)
            with patch.object(ds, "fetch_finmind", side_effect=RuntimeError("offline")), \
                 patch.object(ds.requests, "get", side_effect=RuntimeError("offline")):
                report = ds.refresh_all(root, "2026-11-30")
            self.assertTrue(report["同步結果"].eq("保留原資料").all())
            self.assertEqual((root / "market_daily.csv").read_text(), market)
            self.assertEqual((root / "fear_greed_daily.csv").read_text(), fng)

    def test_intraday_cutoff_uses_taipei_time(self):
        self.assertEqual(ds.completed_taiwan_date("2026-11-30T03:00:00Z"), "2026-11-29")
        self.assertEqual(ds.completed_taiwan_date("2026-11-30T06:30:00Z"), "2026-11-30")

    def test_delivered_history_has_real_trading_dates(self):
        data = ds.load_csv(Path(__file__).parent / "data/market_daily.csv", ds.MARKET_COLUMNS)
        self.assertFalse(data.duplicated(["Date", "Symbol"]).any())
        self.assertTrue(np.isfinite(data[["Close", "AdjClose"]]).all().all())
        for symbol, intervals in ds.SUSPENSIONS.items():
            x = data.loc[data.Symbol == symbol].set_index("Date")
            for start, end in intervals:
                self.assertTrue(x.loc[start:end].empty)
        lev = data.loc[data.Symbol == "00631L"].set_index("Date")
        # Official 2015-08-21 and 2015-08-24 closes; Yahoo contained a false -33.64%.
        self.assertAlmostEqual(lev.Close.loc["2015-08-24"] / lev.Close.loc["2015-08-21"] - 1,
                               14.44 / 16.15 - 1)


if __name__ == "__main__":
    unittest.main()
