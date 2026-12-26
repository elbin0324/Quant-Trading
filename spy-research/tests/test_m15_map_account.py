"""Synthetic cash and timestamp checks. No inference about returns."""

import unittest

from quant.m15_map_account import Book, paired

DAY, NEXT = "2027-03-01", "2027-03-02"


def signal(side=1, s=0, es=100):
    return dict(
        status="signal",
        s=s,
        side=side,
        level=es - 2 * side,
        target=es + 7 * side,
        stop=es - 3 * side,
        kind="hold",
    )


def window(book, intent=None, *, day=DAY, start=0, shift=None, missing=(), es=100):
    book.start(day, start, start + 40)
    for s in range(start, start + 41):
        if s in missing:
            continue
        mark = (shift or {}).get(s, es)
        q = dict(s=s, es=mark, bid=mark, ask=mark + 0.25)
        book.step(q, intent if intent and intent["s"] == s else None)
    return book.finish()


class DelayedBook(unittest.TestCase):
    def test_quote_sides_barrier_and_adverse_exit_after_trigger(self):
        for side in (1, -1):
            run = window(Book(), signal(side), shift={10: 100 + 7 * side, 16: 100 + 3 * side})
            self.assertEqual((run["status"], run["reason"]), ("settled", "target"))
            self.assertEqual((run["entry_s"], run["trigger_s"], run["exit_s"]), (6, 10, 16))
            self.assertEqual(run["entry"], 100.25 if side == 1 else 100)
            self.assertEqual(run["exit"], 103 if side == 1 else 97.25)
            self.assertEqual((run["gross"], run["net"], run["balance"]), (13.75, 12.53, 30012.53))
            self.assertEqual(run["planned_risk"], 17.47)

    def test_pre_entry_stop_is_binding_even_if_price_recovers(self):
        a = window(Book(), signal(), shift={3: 96.5, 12: 99})
        self.assertEqual(
            (a["reason"], a["trigger_s"], a["entry_s"], a["exit_s"]), ("stop", 3, 6, 12)
        )
        self.assertEqual(a["net"], -7.47)
        b = window(Book(), signal(-1), shift={6: 103, 12: 108})
        # The short sells at the 103 bid, then buys back at the 108.25 ask.
        self.assertEqual((b["reason"], b["exit_s"], b["net"]), ("stop", 12, -27.47))
        self.assertGreater(-b["net"], b["planned_risk"])

    def test_deadline_adverse_ticks_and_late_signals(self):
        for side in (1, -1):
            for stress in (False, True):
                lag = 12 if stress else 6
                a = window(Book(stress), signal(side))
                self.assertEqual((a["entry_s"], a["trigger_s"], a["exit_s"]), (lag, 40 - lag, 40))
                self.assertEqual(a["net"], -4.97 if stress else -2.47)
                late = window(Book(stress), signal(side, s=40 - 2 * lag))
                self.assertEqual(
                    (late["status"], late["reason"], late["net"]), ("declined", "too_late", 0)
                )

    def test_risk_and_capital_carry_across_windows_and_dates(self):
        big = window(Book(), dict(signal(), stop=75))
        self.assertEqual(big["reason"], "risk")
        b = Book()
        # The delayed forced exit slips through the entire daily loss budget.
        loss = window(b, signal(), shift={40: 40})
        self.assertEqual(loss["net"], -302.47)
        self.assertEqual(window(b, signal(s=50), start=50)["reason"], "risk")
        next_day = window(b, signal(), day=NEXT)
        self.assertEqual(next_day["balance"], 29695.06)
        c = Book()
        window(c, signal(es=2100), es=2100, shift={40: 100})
        self.assertEqual(window(c, signal(), day=NEXT)["reason"], "reserve")

    def test_missing_before_and_after_commitment_and_terminal_decisions(self):
        for gap in (1, 6, 20, 40):
            b = Book()
            row = window(b, signal(), missing=[gap])
            self.assertEqual(row["status"], "unresolved")
            self.assertIsNone(row["net"])
            self.assertIsNone(row["balance"])
            self.assertEqual(window(b, signal(), day=NEXT)["reason"], "prior_unresolved")
        b = Book()
        self.assertEqual(window(b, signal(s=3), missing=[1])["status"], "missing")
        self.assertEqual(window(b, signal(s=50), start=50)["reason"], "prior_gap")
        self.assertEqual(window(b, signal(), day=NEXT)["status"], "settled")
        self.assertEqual(window(Book(), signal(), shift={8: 108}, missing=[39])["net"], -2.47)
        veto = window(Book(), dict(s=5, status="invalidated"), missing=[12])
        self.assertEqual((veto["status"], veto["net"]), ("declined", 0))

    def test_paired_date_includes_idle_and_refuses_incomplete_totals(self):
        p, e = Book(), Book()
        for b in (p, e):
            window(b, signal())
            window(b, signal(s=50) if b is e else None, start=50)
            window(b, day=NEXT)
        r = paired(p, e)
        self.assertEqual((r["n"], r["known"], len(r["windows"])), (2, 2, 3))
        self.assertEqual((r["price_net"], r["exposure_net"], r["delta"]), (-2.47, -4.94, -2.47))
        self.assertEqual(r["per_day"], -2.47 / 2)
        first, idle = r["daily"]
        self.assertEqual((first["price_trades"], first["exposure_trades"]), (1, 2))
        self.assertEqual((first["changed_entries"], idle["changed_entries"]), (1, 0))
        self.assertEqual(r["known_days_with_entry_change"], 1)
        window(p, signal(s=50), start=50, day=NEXT)
        window(e, signal(s=50), start=50, day=NEXT, missing=[70])
        r = paired(p, e)
        self.assertEqual((r["complete"], r["known"], r["known_delta"]), (False, 1, -2.47))
        self.assertIsNone(r["daily"][1]["delta"])
        self.assertIsNone(r["daily"][1]["changed_entries"])
        self.assertIsNone(r["delta"])
        self.assertIsNone(r["per_day"])

    def test_reject_future_intent_mismatched_calendars_and_overlap(self):
        p, e = Book(), Book()
        window(p)
        window(e, day=NEXT)
        with self.assertRaises(ValueError):
            paired(p, e)
        with self.assertRaises(ValueError):
            p.start(DAY, 40, 100)
        p.start(NEXT, 0, 40)
        with self.assertRaises(ValueError):
            p.step(dict(s=0, es=100, bid=100, ask=100.25), signal(s=1))
