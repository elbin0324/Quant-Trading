from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest import TestCase

from quant.demo import synthetic
from quant.engine import Engine
from quant.model import Risk, Settings, Trade
from quant.output import quote_report
from quant.quotes import Quote
from quant.sessions import Sessions
from quant.signals import BookSignal, MinuteSignal

NOW = datetime(2026, 10, 5, 14, tzinfo=UTC)


def q(ms, bid=80000, spread=1):
    return Quote(NOW + timedelta(milliseconds=ms), bid, bid + spread, 10, 5)


class Constant:
    def __init__(self, side):
        self.side = side

    def update(self, quote):
        return self.side


def setup(side=1, **settings):
    bot = Engine(replace(Settings.fast(), **settings), Sessions())
    bot.factory = lambda: Constant(side)
    return bot


class TestEngine(TestCase):
    def test_no_signal_fill_and_committed_entry_during_widening(self):
        bot = setup()
        bot.on_quote(q(0))
        bot.on_quote(q(0))
        bot.on_quote(q(100, spread=7))
        self.assertIsNone(bot.position)
        self.assertIsNotNone(bot.pending)
        bot.on_quote(q(250, spread=8))
        self.assertEqual(bot.position.entry, 80009)
        self.assertEqual(bot.unrealized, -622)

    def test_short_costs_take_profit_and_cooldown(self):
        bot = setup(-1)
        for event in [q(0), q(300), q(500, 79970), q(750, 79972), q(1500)]:
            bot.on_quote(event)
        self.assertEqual(len(bot.trades), 1)
        trade = bot.trades[0]
        self.assertEqual(trade.reason, "target")
        self.assertEqual((trade.entry, trade.exit), (79999, 79974))
        self.assertEqual(trade.net_cents, 25 * 50 - 122)
        self.assertEqual(bot.net, sum(bot.daily.values()))
        self.assertIsNone(bot.pending)

    def test_slippage_through_stop_and_drawdown(self):
        bot = setup()
        for event in [q(0), q(300), q(500, 79986), q(1000, 79980)]:
            bot.on_quote(event)
        self.assertEqual(bot.trades[0].reason, "stop")
        self.assertEqual(bot.net, -1272)
        self.assertEqual(bot.drawdown, 1272)

    def test_signal_blocked_when_spread_wide(self):
        bot = setup()
        bot.on_quote(q(0, spread=4))
        self.assertIsNone(bot.pending)
        self.assertEqual(bot.counts["blocked_spread"], 1)

    def test_gap_cancels_entry_without_simulating_fill(self):
        bot = setup()
        bot.on_quote(q(0))
        bot.on_quote(q(5100))
        self.assertIsNone(bot.position)
        self.assertEqual(bot.counts["cancel_gap"], 1)

    def test_position_gap_poisoning_including_pending_target(self):
        bot = setup()
        for event in [q(0), q(250), q(400, 80035), q(9000, 79900), q(9250)]:
            bot.on_quote(event)
        self.assertEqual(bot.trades[0].reason, "position_gap")
        self.assertLess(bot.net, -5000)
        self.assertEqual(bot.risk.halted, "position_gap")
        self.assertIsNone(bot.pending)
        self.assertEqual(quote_report(bot, "Quote replay", "done")["verdict"], "Incomplete")

    def test_gap_while_exposed_waits_for_exit_then_resets_next_date(self):
        bot = setup()
        for event in [q(0), q(250), q(6000)]:
            bot.on_quote(event)
        self.assertEqual(bot.pending.reason, "position_gap")
        self.assertEqual(len(bot.trades), 0)
        bot.on_quote(q(6500))
        self.assertEqual(len(bot.trades), 1)
        bot.on_quote(q(86400000))
        self.assertEqual(bot.risk.count, 0)
        self.assertIsNotNone(bot.pending)
        self.assertEqual(len(bot.daily), 2)

    def test_no_lookahead_or_final_price_liquidation(self):
        bot = setup()
        bot.on_quote(q(0))
        bot.on_quote(q(255))
        report = quote_report(bot, "Quote replay", "done")
        self.assertEqual(report["verdict"], "Incomplete")
        self.assertEqual(report["position"]["ticks"], 80002)
        self.assertEqual(report["open_net_cents"], -272)
        self.assertFalse(bot.trades)
        with self.assertRaises(ValueError):
            bot.on_quote(q(0))

    def test_timeout(self):
        bot = setup(max_hold_seconds=1)
        for event in [q(0), q(250), q(1250), q(1500)]:
            bot.on_quote(event)
        self.assertEqual(bot.trades[0].reason, "timeout")
        self.assertEqual(bot.trades[0].seconds, 1.25)

    def test_closed_entry_window(self):
        bot = setup()
        # 15:11 CT is within the closing buffer, 15:16 is excluded.
        bot.on_quote(q((6 * 3600 + 11 * 60) * 1000))
        bot.on_quote(q((6 * 3600 + 16 * 60) * 1000))
        self.assertEqual(bot.counts["blocked_closing"], 1)
        self.assertEqual(bot.counts["outside_session"], 1)

    def test_marked_budget_latches_on_overshoot(self):
        bot = setup(daily_loss_cents=1000)
        for event in [q(0), q(250), q(1000, 79900), q(2000, 80005)]:
            bot.on_quote(event)
        self.assertEqual(bot.trades[0].reason, "daily_loss")
        self.assertEqual(bot.risk.halted, "daily_loss")

    def test_budget_trade_and_streak_limits(self):
        loss = Trade(NOW, NOW, NOW, 1, 80000, 79990, "stop", 122)
        for changes, reason in [
            ({"max_trades": 1}, "trade_limit"),
            ({"max_consecutive_losses": 1}, "loss_streak"),
            ({"daily_loss_cents": 1000}, "loss_budget"),
        ]:
            risk = Risk(replace(Settings.fast(), **changes))
            risk.record(loss)
            self.assertEqual(risk.block(NOW + timedelta(minutes=1), 1), reason)

    def test_signals_require_warmup(self):
        signal = MinuteSignal()
        self.assertFalse(any(signal.update(px) for px in [80000] * 15 + [80020]))
        self.assertEqual(signal.update(80015), -1)
        book = BookSignal()
        self.assertFalse(any(book.update(q(i * 1000, 80000 + i)) for i in range(30)))
        self.assertEqual(book.update(q(30000, 80030)), 1)

    def test_demo_prefix_invariance(self):
        short, long = setup(), setup()
        for i, event in enumerate(synthetic(seconds=400)):
            if i < 400:
                short.on_quote(event)
            long.on_quote(event)
        self.assertTrue(short.trades)
        self.assertEqual(short.trades, long.trades[: len(short.trades)])
