import unittest
from unittest.mock import patch
import cv2
import numpy as np
from E7ADBShopRefresh import E7ADBShopRefresh

class BottomRowTests(unittest.TestCase):
    def setUp(self):
        with patch.object(E7ADBShopRefresh, 'checkScreenDimension'):
            self.shop = E7ADBShopRefresh(stop_refresh_key=None)

    def screen(self, key, y, available=True):
        image = np.zeros((1080,1920),dtype=np.uint8)
        template = self.shop.storage.inventory[key].image
        image[y:y+template.shape[0],831:831+template.shape[1]] = template
        center=int(y+108)
        image[max(0,center-30):min(1080,center+30),1600:1860] = 60 if available else 10
        return image

    def test_detects_both_items_on_last_visible_row(self):
        for key in ('Covenant bookmark','Mystic medal'):
            with self.subTest(item=key):
                image=self.screen(key,905)
                self.assertIsNotNone(self.shop.findItemPosition(image,self.shop.storage.inventory[key].image))

    def test_rejects_sold_out_bottom_item(self):
        for key in ('Covenant bookmark','Mystic medal'):
            with self.subTest(item=key):
                image=self.screen(key,905,available=False)
                self.assertIsNone(self.shop.findItemPosition(image,self.shop.storage.inventory[key].image))

    def test_one_row_is_attempted_only_once_even_if_unchanged(self):
        key='Mystic medal'
        self.shop.loop_active=True
        screen=self.screen(key,905)
        with patch.object(self.shop,'clickBuy') as buy, patch.object(self.shop,'takeScreenshot',return_value=screen), patch.object(self.shop,'writeCheckpoint'):
            self.shop.buyVisibleItems(screen)
        self.assertEqual(buy.call_count,1)
        self.assertEqual(self.shop.storage.inventory[key].count,1)

if __name__ == '__main__': unittest.main()
