import unittest
from datetime import datetime

import bot


class QuietHoursTest(unittest.TestCase):
    def test_quiet_hours_across_midnight(self) -> None:
        original_start = bot.QUIET_HOURS_START
        original_end = bot.QUIET_HOURS_END
        try:
            bot.QUIET_HOURS_START = "22:00"
            bot.QUIET_HOURS_END = "09:00"

            self.assertTrue(bot._is_quiet_time(datetime(2026, 7, 9, 23, 0)))
            self.assertTrue(bot._is_quiet_time(datetime(2026, 7, 9, 8, 30)))
            self.assertFalse(bot._is_quiet_time(datetime(2026, 7, 9, 12, 0)))
        finally:
            bot.QUIET_HOURS_START = original_start
            bot.QUIET_HOURS_END = original_end

    def test_equal_quiet_hours_disable_quiet_mode(self) -> None:
        original_start = bot.QUIET_HOURS_START
        original_end = bot.QUIET_HOURS_END
        try:
            bot.QUIET_HOURS_START = "09:00"
            bot.QUIET_HOURS_END = "09:00"

            self.assertFalse(bot._is_quiet_time(datetime(2026, 7, 9, 3, 0)))
        finally:
            bot.QUIET_HOURS_START = original_start
            bot.QUIET_HOURS_END = original_end


if __name__ == "__main__":
    unittest.main()
