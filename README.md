# MultibaggerScreener — Unified NSE/BSE Multibagger & EMA 50/200 Engine

**MultibaggerScreener** (`n2mu2/MultibaggerScreener`) is our master quantitative screening engine tailored for your **`MyScreen.csv`** universe of 962 Indian Small/Mid-Cap Companies (₹500 to ₹5,000 Crore Market Cap).

It merges **9-Point CANSLIM Fundamentals**, **Hard EMA 50 & EMA 200 Stage-2 Trend Filtering**, and **Chartink 797 Hyper-Momentum Rocket Detection** into a single 2-second automated workflow.

---

## 🚀 3 Core Screening Pillars

### 1. Hard Technical Rule: EMA 50 & EMA 200 Golden Trend
Every qualified stock must be in a confirmed **Stage-2 Long-Term Uptrend**:
```
Close > EMA50 AND Close > EMA200 AND EMA50 > EMA200
```
Any stock trading below its 50-day or 200-day EMA is automatically rejected.

### 2. 9-Point CANSLIM Fundamental & Valuation Criteria
- `Net Profit latest quarter > 1.2 * Net Profit preceding quarter` (+20% QoQ Net Profit growth)
- `Sales latest quarter > 1.2 * Sales preceding quarter` (+20% QoQ Sales growth)
- `Market Capitalization > 200 AND < 10,000 Cr INR` (₹500 to ₹5,000 Cr sweet spot)
- `Price to Earning < Industry PE` (Undervalued vs. peers)
- `PEG Ratio < 1.5`
- `Return on Equity (ROE) > 15%` & `Return on Capital Employed (ROCE) > 15%`
- `Debt to Equity < 0.5`
- `Profit growth 3Years > Profit growth 5Years` (Earnings acceleration)

### 3. Chartink 797 Hyper-Momentum Rockets (`momentum-stocks-797`)
Detects liquid stocks advancing `+20% in 1 Week OR +30% in 1 Month OR +30% in 3 Months` while maintaining an `EMA50 > EMA200` uptrend. Tagged with **`• 🚀 797-MOMENTUM`** (`UNIVASTU`, `UNIPARTS`).

### 4. Dual-Path Elliott Wave (B) Base Qualification ("The Rajooeng Rule")
In addition to confirmed Stage-2 uptrends (`Close > EMA50 > EMA200`), MultibaggerScreener implements an early-entry **Elliott Wave (B) Base Qualification** path:
- Even if price is below EMA50 or EMA200 (coiling after a Wave 5 terminal low):
- If **`ROE >= 15%`**, **`ROCE >= 15%`**, **`Debt/Equity < 0.5`**, and Market Cap is within the `500–5,000 Cr` sweet spot, the stock is qualified as an elite **`⭐⭐⭐⭐⭐ 5-STAR ELLIOTT WAVE BASE BUY`** (`🌊 ELLIOTT WAVE (B) BASE BUY`).
- Protective stop-loss is logically anchored at the recent **Wave 5 / Base Low (`Price * 0.90`)** with an extended **3.5R Target** pointing toward Wave C / Wave III kickoff.

---

## ⭐ 5-Star to 1-Star Multibagger Rating Guide
We evaluate ROE, ROCE, Debt/Equity, PEG ratio, and QoQ growth to assign star ratings where **more stars = best long-term multibagger buy**:
- **`⭐⭐⭐⭐⭐` (5 Stars — Elite Stage-2 Multibaggers)**: `Price > EMA50 > EMA200` + **ROE &ge; 18%** + **ROCE &ge; 15%** + **Debt/Equity &lt; 0.5** + **PEG &lt; 1.5** (`SRM`, `UNIVASTU`, `UNIPARTS`, `CARYSIL`).
- **`⭐⭐⭐⭐` (4 Stars — High-Conviction Stage-2 Uptrend & Value)**: `Price > EMA50 > EMA200` + **ROE &ge; 15%** + **ROCE &ge; 15%** + **Debt/Equity &lt; 0.8**.
- **`⭐⭐⭐` (3 Stars — Confirmed Golden Trend)**: `Price > EMA50 > EMA200` + **ROE &ge; 10%** (`ROLEXRINGS`, `IZMO`, `ARTEMISMED`).
- **`⭐⭐` (2 Stars — Moderate EMA50 Support Pullbacks)**: Above EMA200, testing EMA50 support.
- **`⭐` (1 Star — Speculative EMA200 Rebounds)**: Above EMA200, below EMA50 resistance.

---

## 📱 Telegram Alert Delivery (`@Dhan_Sandbox_bot`)
Whenever the workflow runs (`on: workflow_dispatch:` only), it sends a structured Telegram message cleanly grouped by star tier (`⭐⭐⭐⭐⭐` down to `⭐`) with full **Universal 5K Risk Rule** position sizing (`sl_pts = math.ceil(...)`, `qty = int(...)`) and crisp, single-line formatting.
