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

### 2. Relaxed 7-Condition CANSLIM Fundamental Criteria
- `Net Profit latest quarter > 1.2 * Net Profit preceding quarter` (+20% QoQ Net Profit growth)
- `Sales latest quarter > 1.2 * Sales preceding quarter` (+20% QoQ Sales growth)
- `Market Capitalization > 200 AND < 10,000 Cr INR` (₹200 to ₹10,000 Cr sweet spot)
- `Price to Earning < Industry PE` (Undervalued vs. peers)
- `Return on Equity (ROE) > 15%`
- `Return on Capital Employed (ROCE) > 15%`
- `Debt to Equity < 0.5`

### 3. Chartink 797 Hyper-Momentum Rockets (`momentum-stocks-797`)
Detects liquid stocks advancing `+20% in 1 Week OR +30% in 1 Month OR +30% in 3 Months` while maintaining an `EMA50 > EMA200` uptrend. Tagged with **`• 🚀 797-MOMENTUM`** (`UNIVASTU`, `UNIPARTS`).

### 4. "Where EMA Fails, Apply Elliott" (Elliott Wave B Base Reversal)
In addition to confirmed Stage-2 uptrends (`Close > EMA50 > EMA200`), MultibaggerScreener implements an early-entry **Elliott Wave (B) Base Qualification** path:
- When there is fear in the market after a Stage-4 markdown, price trades below EMA 50 and EMA 200 (where lagging EMAs fail/reject the stock).
- If **`ROE >= 15%`**, **`ROCE >= 15%`**, **`Debt/Equity < 0.5`**, and Market Cap is within the `200–10,000 Cr` sweet spot, the stock is qualified as an elite **`⭐⭐⭐⭐⭐ 5-STAR ELLIOTT WAVE BASE BUY`** (`🌊 ELLIOTT WAVE (B) BASE BUY`).
- Protective stop-loss is logically anchored at the recent **Wave 5 / Base Low (`Price * 0.90`)** with an extended **3.5R Target** pointing toward Wave C / Wave III kickoff.

---

## ⭐ 5-Star to 3-Star Multibagger Rating Guide (0 1★/2★, 0 Oil Stocks)
We evaluate ROE, ROCE, Debt/Equity, PEG ratio, and QoQ growth to assign star ratings where **more stars = best long-term multibagger buy**. 
> **Hard Rule**: 1-Star (`⭐`) and 2-Star (`⭐⭐`) symbols are discarded immediately. Oil/OMC stocks (`OIL_BLACKLIST`) are permanently blacklisted.

- **`⭐⭐⭐⭐⭐` (5 Stars — Elite Stage-2 Multibaggers & Elliott Wave Base Buys)**: `Price > EMA50 > EMA200` + **ROE &ge; 18%** + **ROCE &ge; 15%** + **Debt/Equity &lt; 0.5** (`SRM`, `UNIVASTU`, `UNIPARTS`, `CARYSIL`, `GKENERGY`, `OSWALPUMPS`).
- **`⭐⭐⭐⭐` (4 Stars — High-Conviction Stage-2 Uptrend & Value)**: `Price > EMA50 > EMA200` + **ROE &ge; 15%** + **ROCE &ge; 15%** + **Debt/Equity &lt; 0.8**.
- **`⭐⭐⭐` (3 Stars — Confirmed Golden Trend)**: `Price > EMA50 > EMA200` + **ROE &ge; 10%** (`ROLEXRINGS`, `IZMO`, `ARTEMISMED`).

---

## 📱 TradingView 'Multibaggers' Watchlist & Telegram Alert (`@Dhan_Sandbox_bot`)
- **TradingView Custom Watchlist**: Replaces custom Watchlist **`Multibaggers`** (color flag **Orange**) across Accounts 1 to 10 (`TV_SESSIONID`, `TV_SESSIONID_2`, etc.). First line: `###Last updated: DD.MM.YY HH:MM AM/PM IST`.
- **Telegram Alert**: Sends a structured Telegram message cleanly grouped by star tier (`⭐⭐⭐⭐⭐` down to `⭐⭐⭐`) with full **Universal 5K Risk Rule** position sizing (`sl_pts = math.ceil(...)`, `qty = int(...)`) and crisp single-line Swiggy/Zerodha formatting (zero HTML bold tags around symbol names in pick lines).
- **PKScreener Deprecated**: All screening logic from PKScreener has been permanently consolidated into `MultibaggerScreener`. PKScreener is no longer required.
