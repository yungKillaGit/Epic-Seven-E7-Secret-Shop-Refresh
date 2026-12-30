import unittest
from unittest.mock import patch
from E7ADBShopRefresh import E7ADBShopRefresh

class RecoveryTests(unittest.TestCase):
    def test_run_saves_progress_on_failure(self):
        with patch.object(E7ADBShopRefresh, 'checkScreenDimension'):
            shop = E7ADBShopRefresh(stop_refresh_key=None)
        shop.refresh_count = 3
        with patch.object(shop, 'refreshShop', side_effect=RuntimeError('lost')), patch.object(shop.storage, 'writeToCSV') as save, patch.object(shop, 'printResult'), patch.object(shop, 'writeCheckpoint') as checkpoint:
            with self.assertRaises(RuntimeError): shop.start()
        self.assertEqual(save.call_args.kwargs['skystone_spent'], 9)
        self.assertEqual(checkpoint.call_args.args[0], 'interrupted')

if __name__ == '__main__': unittest.main()
