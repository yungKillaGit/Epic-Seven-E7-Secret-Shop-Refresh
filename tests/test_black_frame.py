import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
import E7ADBShopRefresh as module


def frame(value):
    return Mock(stdout=cv2.imencode('.png', np.full((1080, 1920), value, np.uint8))[1].tobytes())


class BlackFrameTests(unittest.TestCase):
    def setUp(self):
        self.shop = object.__new__(module.E7ADBShopRefresh)
        self.shop.adb_path, self.shop.device_args = 'adb', []

    def test_black_frame_is_captured_again(self):
        with patch.object(module.subprocess, 'run', side_effect=[frame(0), frame(50)]), patch.object(module.time, 'sleep'):
            self.assertEqual(self.shop.takeScreenshot().max(), 50)

    def test_repeated_black_frames_do_not_stop_the_run(self):
        with patch.object(module.subprocess, 'run', return_value=frame(0)) as run, patch.object(module.time, 'sleep'):
            self.assertEqual(self.shop.takeScreenshot().max(), 0)
        self.assertEqual(run.call_count, 4)


if __name__ == '__main__':
    unittest.main()
