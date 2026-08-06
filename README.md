# MultibaggerScreener — NSE/BSE Fundamental & Quarterly Result Screener

**MultibaggerScreener** is a production-ready fundamental and earnings growth screening engine that monitors NSE & BSE corporate financial result filings and identifies high-growth CANSLIM multibagger candidates.

## 9-Point Multibagger Screening Criteria
A stock must simultaneously satisfy all 9 rigorous fundamental and quarterly growth conditions:
1. **Quarterly Net Profit Growth**: `Net Profit latest quarter > 1.2 * Net Profit preceding quarter` (QoQ Net Profit Growth > +20%)
2. **Quarterly Sales Growth**: `Sales latest quarter > 1.2 * Sales preceding quarter` (QoQ Revenue Growth > +20%)
3. **Market Capitalization**: `> 200 Cr AND < 10000 Cr` (₹200 Crore to ₹10,000 Crore Small/Mid-Cap Multibagger sweet spot)
4. **Valuation (PE vs Industry PE)**: `Price to Earning < Industry PE`
5. **PEG Ratio**: `PEG Ratio < 1.5`
6. **Return on Equity (ROE)**: `ROE > 15%`
7. **Return on Capital Employed (ROCE)**: `ROCE > 15%`
8. **Balance Sheet Strength**: `Debt to Equity < 0.5`
9. **Earnings Growth Acceleration**: `Profit growth 3Years > Profit growth 5Years`

## Live Telegram Result Alerts
Whenever a qualifying company declares quarterly results matching these 9 criteria, an instant structured alert is sent to **Telegram (`@Dhan_Sandbox_bot` / Chat ID `616293710`)**:
- Displays full breakdown of QoQ Sales & Profit growth, ROE, ROCE, P/E, Industry P/E, PEG ratio, and Debt/Equity.
- Includes **Universal 5K Risk Rule** position sizing (`sl_pts = math.ceil(...)`, `qty = int(...)`).
