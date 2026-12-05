"""Review slots: midday, close, weekly."""

from datetime import datetime
import unittest

from dsh_auto_trade import review_schedule as rs, schedule


def at(year, month, day, hour, minute):
    return datetime(year, month, day, hour, minute, tzinfo=schedule.EXCHANGE).timestamp()


FRIDAY_1200 = at(2026, 10, 30, 12, 0)
FRIDAY_2200 = at(2026, 10, 30, 22, 0)
FRIDAY_1500 = at(2026, 10, 30, 15, 0)
SATURDAY_2200 = at(2026, 10, 31, 22, 0)
SUNDAY_2200 = at(2026, 11, 1, 22, 0)
MONDAY_0900 = at(2026, 11, 2, 9, 0)


class KindTests(unittest.TestCase):
    def test_trading_day_slots(self):
        self.assertEqual(rs.kind_for(FRIDAY_1200), rs.KIND_MIDDAY)
        self.assertEqual(rs.kind_for(FRIDAY_2200), rs.KIND_CLOSE)
        self.assertIsNone(rs.kind_for(FRIDAY_1500))

    def test_saturday_is_silent(self):
        self.assertIsNone(rs.kind_for(SATURDAY_2200))

    def test_sunday_evening_is_the_weekly(self):
        self.assertEqual(rs.kind_for(SUNDAY_2200), rs.KIND_WEEKLY)

    def test_monday_morning_is_not_a_weekly(self):
        self.assertIsNone(rs.kind_for(MONDAY_0900))


class NextSlotTests(unittest.TestCase):
    def test_morning_points_at_midday(self):
        value = rs.next_slot(at(2026, 10, 30, 9, 0))
        self.assertEqual(value["kind"], rs.KIND_MIDDAY)
        self.assertEqual(value["at"], "2026-10-30 12:00")

    def test_friday_late_points_at_weekly(self):
        value = rs.next_slot(at(2026, 10, 30, 23, 0))
        self.assertEqual(value["kind"], rs.KIND_WEEKLY)
        self.assertEqual(value["at"], "2026-11-01 22:00")


class DueTests(unittest.TestCase):
    def test_due_at_slot(self):
        self.assertTrue(rs.due(FRIDAY_1200)["due"])
        self.assertEqual(rs.due(FRIDAY_1200)["kind"], rs.KIND_MIDDAY)

    def test_not_due_between_slots(self):
        self.assertEqual(rs.due(FRIDAY_1500)["reason"], "no_slot")

    def test_already_ran_is_skipped(self):
        self.assertEqual(rs.due(FRIDAY_1200, last_run=FRIDAY_1200 - 10)["reason"], "already_ran")

    def test_kind_filter(self):
        self.assertEqual(rs.due(FRIDAY_2200, kind=rs.KIND_MIDDAY)["reason"], "other_slot")


if __name__ == "__main__":
    unittest.main()
