"""Tests for the 6MultiB technical tier (8POS positional engine)."""
import unittest

import in_technical as t


def make_series(base: float, daily_pct: float, days: int = 130):
    closes, highs, lows, volumes = [], [], [], []
    price = base
    for i in range(days):
        step = daily_pct / 100.0
        if i % 25 == 12:
            price *= (1 - 2.5 * step)
        else:
            price *= (1 + step)
        closes.append(price)
        highs.append(price * 1.01)
        lows.append(price * 0.99)
        volumes.append(500_000 + (i % 7) * 50_000)
    return closes, highs, lows, volumes


def weekly_contracting():
    n = 80
    closes, highs, lows, vols = [], [], [], []
    price = 100.0
    for i in range(n):
        price *= 1.006
        if i >= n - 3:
            rng = 0.015
        elif i >= n - 8:
            rng = 0.03
        elif i >= n - 20:
            rng = 0.05
        else:
            rng = 0.08
        closes.append(price)
        highs.append(price * (1 + rng))
        lows.append(price * (1 - rng))
        if i < n - 8:
            vols.append(600_000)
        elif i < n - 3:
            vols.append(400_000)
        else:
            vols.append(250_000)
    return closes, highs, lows, vols


def nifty_bull():
    return {"close": 25000.0, "sma30": 24000.0, "ret26": 1.02}


class WeeklyVcpTests(unittest.TestCase):
    def test_contracting_dry_series_passes_door(self):
        vcp = t.evaluate_weekly_vcp(*weekly_contracting(), nifty_bull())
        self.assertIsNotNone(vcp)
        self.assertTrue(vcp["coil"], vcp)
        self.assertTrue(vcp["dry"], vcp)
        self.assertTrue(vcp["stage2"], vcp)
        self.assertTrue(vcp["door"], vcp)
        self.assertGreaterEqual(vcp["score"], 10, vcp)
        self.assertGreaterEqual(vcp["stars"], 4, vcp)

    def test_bear_regime_loses_point(self):
        closes, highs, lows, vols = weekly_contracting()
        bull = t.evaluate_weekly_vcp(closes, highs, lows, vols, nifty_bull())
        bear = t.evaluate_weekly_vcp(
            closes, highs, lows, vols,
            {"close": 23000.0, "sma30": 24000.0, "ret26": 1.02},
        )
        self.assertEqual(bear["score"], bull["score"] - 1)  # c10 (NIFTY regime) lost


class PositionalTests(unittest.TestCase):
    def _profile(self, close=95.0, e20=96.5, e50=92.0, wave3=True, near=False, slope=0.8, vol=500_000):
        return {
            "symbol": "NSE:POSCO",
            "close": close,
            "ema20": e20,
            "ema50": e50,
            "ema50_slope_pct": slope,
            "dist_ema50_pct": round((close - e50) / e50 * 100, 2),
            "wave3": wave3,
            "wave_label": "Wave3" if wave3 else "",
            "near_50d_high": near,
            "avg_volume_20d": vol,
        }

    def test_vcp_grants_positional_with_ema50_stop(self):
        profile = self._profile(wave3=False, near=False)
        vcp = t.evaluate_weekly_vcp(*weekly_contracting(), nifty_bull())
        plan = t.classify_positional(profile, vcp)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["category"], "POSITIONAL")
        self.assertEqual(plan["stop_ema"], "EMA50")
        self.assertIn("Weekly VCP score", plan["reason"])
        self.assertLess(plan["sl"], plan["entry"])

    def test_wave3_pullback_zone_grants_positional(self):
        profile = self._profile(close=95.0, e20=96.5, e50=92.0, wave3=True)
        plan = t.classify_positional(profile, None)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["category"], "POSITIONAL")
        self.assertEqual(plan["stop_ema"], "EMA50")

    def test_5k_risk_qty_floor_10(self):
        # ₹5,000 / 2.64 pts ≈ 1893 → floor to 10-multiple
        plan = t._entry_plan(100.0, 92.0 * 0.995)
        raw = int(5000 / plan["sl_pts"] // 10 * 10)
        self.assertEqual(plan["qty"], max(10, raw))
        self.assertLessEqual(plan["qty"] * plan["sl_pts"], 5000)

    def test_min_1_5_pct_stop_floor(self):
        plan = t._entry_plan(100.0, 99.5)  # 0.5% stop → floored to 1.5%
        self.assertAlmostEqual(plan["sl"], 98.5)
        self.assertAlmostEqual(plan["sl_pts"], 1.5)

    def test_below_ema50_wave3_is_watch_only(self):
        profile = self._profile(close=90.0, e20=92.0, e50=93.0, wave3=True, slope=-0.2)
        plan = t.classify_positional(profile, None)
        self.assertIsNone(plan)
        note = t.watchlist_note(profile)
        self.assertIsNotNone(note)
        self.assertIn("EMA50 is above entry", note["note"])

    def test_low_volume_and_small_cap_rejected_in_classify_events(self):
        profile = self._profile(vol=50_000)
        self.assertIsNone(t.classify_positional(profile, None))

    def test_yahoo_symbol_mapping(self):
        self.assertEqual(t._yahoo_symbol("NSE:TCS"), "TCS.NS")
        self.assertEqual(t._yahoo_symbol("BSE:GHVINFRA"), "GHVINFRA.BO")


if __name__ == "__main__":
    unittest.main()
