"""Run: python update_data.py [--as-of YYYY-MM-DD]. Uses the same updater as the UI."""
import argparse
from pathlib import Path
from data_sources import refresh_all

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="更新台灣50正2模擬器每日行情與 F&G")
    parser.add_argument("--as-of", help="收盤資料截止日，預設台北時間最近已收盤日")
    args = parser.parse_args()
    report = refresh_all(Path(__file__).parent / "data", args.as_of, progress=lambda s: print(s, flush=True))
    print(report.to_string(index=False))
    raise SystemExit(0 if report["同步結果"].eq("成功").all() else 1)
