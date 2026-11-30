# 2026-11-30 資料更新說明

這份快照採實際下載的公開資料，不使用分析師預估。

## 來源

- 完整台股日成交與配息：[FinMind API](https://api.finmindtrade.com/api/v4/data)，資料集 `TaiwanStockPrice`、`TaiwanStockDividend`。[官方說明](https://finmind.github.io/tutor/TaiwanMarket/DataList/)。FinMind 是第三方整理服務，不等同證交所原始發布端。
- 官方指數月資料：[證交所 MI_5MINS_HIST](https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date=20261101&response=json)。加權指數為價格指數，不含股息。
- 官方 ETF 日成交：[證交所 STOCK_DAY](https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date=20261101&stockNo=0050&response=json)。官方核對資料保留於 `data/official_prices.csv`；相同日期優先採官方值。
- [0050 分割公告](https://wwwc.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20250617&fund=0050&seq=1&type=all)：2025/6/10 最後交易；6/11–6/17 停牌；6/18 以1拆4後的單位恢復交易。
- [00631L 分割公告](https://www.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20260330&fund=00631L&seq=1&type=all)：2026/3/24 最後交易；3/25–3/30 停牌；3/31 以1拆22後的單位恢復交易。
- F&G：[whit3rabbit/fear-greed-data](https://github.com/whit3rabbit/fear-greed-data)、[CSV](https://raw.githubusercontent.com/whit3rabbit/fear-greed-data/main/fear-greed.csv)。2011/1/3–2021/1/29 為第三方重建；2021/2/1 後為該專案擷取 CNN 端點的鏡像，不宣稱這是整段 CNN 官方原始歷史。

## 為何換掉 Yahoo ETF 價格

本次下載時有實際可核對的不一致，而不只是小數點差異。例如：

| 日期／標的 | Yahoo 下載值 | 證交所當時未還原收盤 | 正確統一單位方式 |
|---|---:|---:|---|
| 2014-12-31／00631L | 19.049999 | 21.53 | 21.53 / 22 |
| 2015-01-05／00631L | 0.869090 | 21.37 | 21.37 / 22 |
| 2015-08-21／00631L | 0.989090 | 16.15 | 16.15 / 22 |
| 2015-08-24／00631L | 0.656360 | 14.44 | 14.44 / 22 |

Yahoo 序列在2015/8/24形成約 -33.64% 的跌幅；以官方成交價格計算應為 `14.44 / 16.15 - 1`，約 -10.59%。因此不能僅對看起來像整數倍的跳價做猜測修補。本版改採逐日成交價與明確分割事件，避免將來源錯誤當成股災。

FinMind 全部歷史未逐日向原始交易所再下載一次；已核對的官方月份保留於附檔。第三方資料未來仍可能更正；本版在來源格式、日期、價格與報酬異常時拒絕覆蓋，不能因此視為完全沒有資料風險。

## 還原與時點

- 先以所有已生效分割比率，將較早價格與每單位現金配息換成相同單位。分割本身不產生投資損益。
- 含息日報酬為 `(當日分割還原收盤 + 當日分割還原現金配息) / 前一日分割還原收盤 - 1`。將其連乘得到含息序列，再縮放到末日價格；這個縮放不改變任何期間報酬。
- 採除息日再投資的總報酬假設，不是等配息入帳才買回。交易成本仍依模擬器設定；配息稅負未另計。
- 0050 與00631L 的實際策略回測依原程式使用共同交易日；較早的長期壓力測試仍屬以指數報酬及偏差模型建立的合成正2，不冒充真實 ETF 績效。
- 本版不使用同一曆日的美國 F&G 對台灣當日交易發出訊號。來源日必須嚴格早於台灣交易日，且沿用不超過7曆日。
- 截止台灣2026/11/30的資料，最新可用 F&G 來源日為2026/11/27；不能把它標成11/30的美國收盤情緒。
- 本次改正歷史輸入與含息計算後，回測結果可能與舊版不同；應重新計算舊有參數比較。

## 檔案

- `market_daily.csv`：三項台股歷史日資料，共15,616列。
- `fear_greed_daily.csv`：3,978列，保留來源分類。
- `official_prices.csv`：已取得的證交所原始收盤，供未來同步時優先採用。
- `dividends_0050.csv`、`dividends_00631L.csv`：配息事件；00631L 本次來源無配息事件。
- `last_sync_report.csv`：最近一次執行的逐來源結果。
- `snapshot_20261130.json`：這份交付快照的日期範圍、來源網址及檔案雜湊。日後同步後內容會變動，快照紀錄僅描述本次交付。
