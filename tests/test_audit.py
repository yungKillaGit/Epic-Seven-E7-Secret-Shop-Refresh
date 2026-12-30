import csv
import os
import tempfile
import unittest
from unittest.mock import Mock, patch
import cv2
import numpy as np
import E7ADBShopRefresh as module
from E7ADBShopRefresh import E7ADBShopRefresh, E7Inventory

class AuditTests(unittest.TestCase):
    def setUp(self):
        with patch.object(E7ADBShopRefresh, 'checkScreenDimension'):
            self.shop = E7ADBShopRefresh(stop_refresh_key=None)
        self.shop.loop_active = True
        self.normal = np.zeros((1080,1920), dtype=np.uint8)
        title=self.shop.shop_title
        self.normal[20:20+title.shape[0],95:95+title.shape[1]]=title

    def test_budget_rejects_unbounded_values(self):
        for budget in (float('nan'),float('inf'),-1):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                E7ADBShopRefresh(budget=budget)

    def test_list_devices_does_not_drop_last_line(self):
        result=Mock(stdout='List of devices attached\n127.0.0.1:5556\tdevice\n127.0.0.1:5557\toffline')
        with patch.object(module,'adb_path','adb',create=True), patch.object(module.subprocess,'run',return_value=result):
            self.assertEqual(module.getDevices(False),['127.0.0.1:5556'])

    def test_legacy_csv_header_gets_all_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            old=os.getcwd()
            try:
                os.chdir(directory)
                os.mkdir('ShopRefreshHistory')
                path=os.path.join('ShopRefreshHistory','ADB_History.csv')
                header=['Duration','Skystone spent','Gold spent','Covenant bookmark','Mystic medal','Friendship points']
                with open(path,'w',newline='',encoding='utf-8') as f: csv.writer(f).writerow(header)
                inventory=E7Inventory()
                inventory.inventory={key: module.E7Item(count=1) for key in ('Covenant bookmark','Mystic medal')}
                inventory.writeToCSV(1,3)
                with open(path,newline='',encoding='utf-8') as f: rows=list(csv.reader(f))
                self.assertEqual(len(rows[0]),len(rows[1]))
                self.assertEqual(rows[1][-1],'')
            finally: os.chdir(old)

if __name__ == '__main__': unittest.main()
