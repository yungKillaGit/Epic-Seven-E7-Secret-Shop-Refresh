import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stats_window


class EtaAfterPauseTest(unittest.TestCase):
    def test_pause_does_not_slow_down_the_estimate(self):
        window = stats_window.StatsWindow.__new__(stats_window.StatsWindow)
        window.samples = []
        clock = 1_000_000

        def at(seconds, spent, silent):
            with mock.patch.object(stats_window.time, 'time', return_value=clock + seconds):
                return window.remaining(spent, 29000, 'running', silent)

        for second in range(0, 601, 6):
            at(second, 7000 + second // 2, 1)
        for second in range(601, 1500):
            text = at(second, 7300, second - 600)
        self.assertEqual(text, '')
        for second in range(1500, 1621, 6):
            text = at(second, 7300 + (second - 1500) // 2, 1)
        self.assertIn('Осталось ~12 ч 1 мин', text)


if __name__ == '__main__':
    unittest.main()
