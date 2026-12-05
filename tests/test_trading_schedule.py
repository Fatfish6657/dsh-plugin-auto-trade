"""Trading session clock and wake planning (P5 scaffolding, disabled)."""

import unittest

from dsh_auto_trade import schedule

# 2026-10-30 is a Friday; 2026-10-31 a Saturday.
FRIDAY_0920 = 1793323200  # 09:20
FRIDAY_1000 = 1793325600  # 10:00
FRIDAY_1200 = 1793332800  # 12:00
FRIDAY_1400 = 1793340000  # 14:00
FRIDAY_1600 = 1793347200  # 16:00


class SessionClockTests(unittest.TestCase):
    def test_friday_windows(self):
        self.assertTrue(schedule.is_trading_day(FRIDAY_1000))
        self.assertTrue(schedule.is_open(FRIDAY_1000))
        self.assertTrue(schedule.is_open(FRIDAY_1400))
        self.assertFalse(schedule.is_open(FRIDAY_1200))
        self.assertFalse(schedule.is_open(FRIDAY_1600))
        self.assertFalse(schedule.is_open(FRIDAY_0920))

    def test_weekend_is_closed_and_next_open_is_monday(self):
        saturday = FRIDAY_1000 + 86400
        self.assertFalse(schedule.is_trading_day(saturday))
        self.assertFalse(schedule.is_open(saturday))
        wait = schedule.next_open(saturday)
        self.assertGreater(wait, 24 * 3600)

    def test_seconds_to_close_counts_down_inside_session(self):
        self.assertEqual(schedule.seconds_to_close(FRIDAY_0920), 0)
        self.assertGreater(schedule.seconds_to_close(FRIDAY_1000), 0)
        self.assertGreater(schedule.seconds_to_close(FRIDAY_1400), 0)


class PlanTests(unittest.TestCase):
    def test_disabled_by_default(self):
        value = schedule.plan(FRIDAY_1000, enabled=False, owner_intent=True)
        self.assertFalse(value["wake"])
        self.assertEqual(value["reason"], "disabled")

    def test_requires_owner_intent(self):
        value = schedule.plan(FRIDAY_1000, enabled=True, owner_intent=False)
        self.assertFalse(value["wake"])
        self.assertEqual(value["reason"], "no_owner_intent")

    def test_wakes_inside_session(self):
        value = schedule.plan(FRIDAY_1000, enabled=True, owner_intent=True)
        self.assertTrue(value["wake"])
        self.assertEqual(value["reason"], "market_open")

    def test_never_wakes_on_weekend(self):
        saturday = FRIDAY_1000 + 86400
        value = schedule.plan(saturday, enabled=True, owner_intent=True)
        self.assertFalse(value["wake"])
        self.assertEqual(value["reason"], "not_a_trading_day")

    def test_interval_guard(self):
        value = schedule.plan(FRIDAY_1000, enabled=True, owner_intent=True,
                              last_wakeup=FRIDAY_1000 - 60)
        self.assertFalse(value["wake"])
        self.assertEqual(value["reason"], "interval_not_elapsed")

    def test_lunch_break_reports_between_sessions(self):
        value = schedule.plan(FRIDAY_1200, enabled=True, owner_intent=True)
        self.assertFalse(value["wake"])
        self.assertEqual(value["reason"], "between_sessions")
        self.assertIsNotNone(value["in_seconds"])


if __name__ == "__main__":
    unittest.main()
