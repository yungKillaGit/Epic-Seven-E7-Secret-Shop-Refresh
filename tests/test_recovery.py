import unittest
from unittest.mock import Mock, patch
import cv2
import numpy as np
from E7ADBShopRefresh import E7ADBShopRefresh, ShopStateChanged

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        with patch.object(E7ADBShopRefresh, 'checkScreenDimension'):
            self.shop = E7ADBShopRefresh(stop_refresh_key=None)
        self.shop.loop_active = True
        self.good = np.zeros((1080, 1920), dtype=np.uint8)
        title = self.shop.shop_title
        self.good[20:20+title.shape[0], 95:95+title.shape[1]] = title
        self.bad = np.zeros_like(self.good)

    def test_only_secret_shop_is_recognized(self):
        self.assertTrue(self.shop.isShopScreen(self.good))
        self.assertFalse(self.shop.isShopScreen(self.bad))

    def test_waits_without_clicking_while_wrong_screen(self):
        with patch.object(self.shop, 'takeScreenshot', side_effect=[self.bad, self.good]), patch('E7ADBShopRefresh.subprocess.run', return_value=Mock(stdout=b'1234')), patch('E7ADBShopRefresh.time.sleep'):
            self.assertIs(self.shop.waitForShop(), self.good)
            self.assertTrue(self.shop.shop_recovered)

    def test_relaunches_missing_game_then_waits_for_shop(self):
        results = [Mock(stdout=b''), Mock(stdout=b'')]
        with patch.object(self.shop, 'takeScreenshot', side_effect=[self.bad, self.good]), patch('E7ADBShopRefresh.subprocess.run', side_effect=results) as adb, patch('E7ADBShopRefresh.time.sleep'):
            self.assertIs(self.shop.waitForShop(), self.good)
        self.assertEqual(adb.call_count, 2)
        self.assertIn('monkey', adb.call_args.args[0])

    def test_purchase_animation_is_not_an_interruption(self):
        with patch.object(self.shop, 'takeScreenshot', side_effect=[self.bad, self.good]), patch('E7ADBShopRefresh.subprocess.run', return_value=Mock(stdout=b'1234')), patch('E7ADBShopRefresh.time.sleep'):
            self.assertIs(self.shop.waitForShop(timeout=10), self.good)

    def test_game_exit_during_purchase_stays_uncertain(self):
        results = [Mock(stdout=b''), Mock(stdout=b'')]
        with patch.object(self.shop, 'takeScreenshot', side_effect=[self.bad, self.good]), patch('E7ADBShopRefresh.subprocess.run', side_effect=results), patch('E7ADBShopRefresh.time.sleep'):
            with self.assertRaises(ShopStateChanged):
                self.shop.waitForShop(timeout=10)

    def test_run_saves_progress_on_failure(self):
        self.shop.refresh_count = 3
        with patch.object(self.shop, 'refreshShop', side_effect=RuntimeError('lost')), patch.object(self.shop.storage, 'writeToCSV') as save, patch.object(self.shop, 'printResult'), patch.object(self.shop, 'writeCheckpoint') as checkpoint:
            with self.assertRaises(RuntimeError): self.shop.start()
        self.assertEqual(save.call_args.kwargs['skystone_spent'], 9)
        self.assertEqual(checkpoint.call_args.args[0], 'interrupted')

    def test_refuses_action_outside_shop(self):
        with patch.object(self.shop, 'takeScreenshot', return_value=self.bad):
            with self.assertRaises(RuntimeError): self.shop.requireShop()

if __name__ == '__main__': unittest.main()
