import subprocess
import os
import sys
from io import BytesIO
import time
import csv

from PIL import Image
import threading
import cv2
import numpy as np
import keyboard
import random
import configparser
import json
import ctypes
import math

class ShopStateChanged(Exception):
    """The shop reappeared after an action whose outcome is unknown."""

class E7Item:
    def __init__(self, image=None, price=0, count=0):
        self.image=image
        self.price=price
        self.count=count

    def __repr__(self):
        return f'ShopItem(image={self.image}, price={self.price}, count={self.count})'

class E7Inventory:
    def __init__(self):
        self.inventory = dict()

    def addItem(self, path:str, name='', price=0, count=0):
        image = cv2.imread(os.path.join('adb-assets', path))
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        # cv2.imshow('test', image)
        # cv2.waitKey(0)
        # cv2.destroyAllWindows()
        newItem = E7Item(image, price, count)
        self.inventory[name] = newItem

    def getStatusString(self):
        status_string = ''
        for key, value in self.inventory.items():
            status_string += key[0:4] + ': ' + str(value.count) + ' '
        return status_string

    def getName(self):
        res = []
        for key in self.inventory.keys():
            res.append(key)
        return res
    
    def getCount(self):
        res = []
        for value in self.inventory.values():
            res.append(value.count)
        return res
    
    def getTotalCost(self):
        sum = 0
        for value in self.inventory.values():
            sum += value.price * value.count
        return sum

    def writeToCSV(self, duration, skystone_spent):
        duration = round(duration, 2)

        res_folder = 'ShopRefreshHistory'
        if not os.path.exists(res_folder):
            os.makedirs(res_folder)

        history_file = 'ADB_History.csv'

        path = os.path.join(res_folder, history_file)
        columns = ['Duration', 'Skystone spent', 'Gold spent'] + self.getName()
        if os.path.isfile(path):
            with open(path, 'r', newline='', encoding='utf-8') as file:
                header = next(csv.reader(file), None)
            if not header or not set(columns).issubset(header):
                raise RuntimeError('History columns do not match current items; preserve the existing file and choose a new history file.')
        else:
            header = columns
            with open(path, 'w', newline='', encoding='utf-8') as file:
                csv.writer(file).writerow(header)
        row = {'Duration': duration, 'Skystone spent': skystone_spent, 'Gold spent': self.getTotalCost()}
        row.update({name: item.count for name, item in self.inventory.items()})
        with open(path, 'a', newline='', encoding='utf-8') as file:
            csv.DictWriter(file, fieldnames=header).writerow(row)

class E7ADBShopRefresh:
    def __init__(self, tap_sleep:float = 0.3, budget=None, ip_port=None, stop_refresh_key='esc', random_offset = False, debug=False):
        self.loop_active = False
        self.end_of_refresh = True
        self.tap_sleep = tap_sleep
        if budget is not None and (not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget < 0):
            raise ValueError('Budget must be a finite non-negative number')
        self.budget = budget
        self.ip_port = ip_port
        self.stop_refresh_key = stop_refresh_key

        #random offset
        self.random_offset = random_offset
        self.x_offset = 75 if random_offset else 0
        self.y_offset = 25 if random_offset else 0

        self.debug = debug
        self.device_args = [] if ip_port is None else ['-s', ip_port]
        self.refresh_count = 0
        self.pending_action = None
        self.shop_recovered = False
        self.keyboard_thread = (threading.Thread(target=self.checkKeyPress, daemon=True)
                                if self.stop_refresh_key else None)
        self.adb_path = os.path.join('adb-assets','platform-tools', 'adb')
        self.storage = E7Inventory()
        self.screenwidth = 1920
        self.screenheight = 1080
        self.checkScreenDimension()

        self.storage.addItem('cov.png', 'Covenant bookmark', 184000)
        self.storage.addItem('mys.png', 'Mystic medal', 280000)
        self.shop_title = cv2.imread(os.path.join('adb-assets', 'shop-title.png'), cv2.IMREAD_GRAYSCALE)
        if self.shop_title is None:
            raise RuntimeError('Missing shop-title.png')

    def start(self):
        self.loop_active = True
        self.end_of_refresh = False
        if self.keyboard_thread is not None:
            self.keyboard_thread.start()
        start_time = time.monotonic()
        self.writeCheckpoint('running')
        # Keep Windows awake only for the lifetime of this run.
        if os.name == 'nt':
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        completed = False
        try:
            self.refreshShop()
            completed = True
        finally:
            self.loop_active = False
            self.end_of_refresh = True
            if os.name == 'nt':
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            if self.keyboard_thread is not None:
                self.keyboard_thread.join()
            self.writeCheckpoint('finished' if completed else 'interrupted')
            self.storage.writeToCSV(duration=time.monotonic()-start_time, skystone_spent=self.refresh_count*3)
            self.printResult()

    #threads
    def checkKeyPress(self):
        while self.loop_active and not self.end_of_refresh:
            if keyboard.is_pressed(self.stop_refresh_key):
                self.loop_active = False
                print(f'Stop key pressed: {self.stop_refresh_key}')
                break
            time.sleep(0.05)

    def refreshShop(self):
        self.waitForShop()
        self.shop_recovered = False
        # Normalize the starting position only once; refreshing resets the list.
        if self.loop_active:
            self.scrollShop(to_bottom=False)
        #time needed for item to drop in after refresh (0.5 second loading + drop 1 second)
        sliding_time = 1.5
        milestone = self.budget//10 if self.budget is not None else 0
        #refresh loop
        while self.loop_active:

            time.sleep(sliding_time)

            if not self.loop_active: break
            screenshot = self.waitForShop()
            if screenshot is None: break
            if self.shop_recovered:
                self.shop_recovered = False
                self.scrollShop(to_bottom=False)
                continue
            self.buyVisibleItems(screenshot)
            if not self.loop_active: break

            # The last row is included in the full-height search area.
            self.scrollShop(to_bottom=True)
            screenshot = self.waitForShop()
            if screenshot is None: break
            if self.shop_recovered:
                self.shop_recovered = False
                self.scrollShop(to_bottom=False)
                continue
            self.buyVisibleItems(screenshot)

            #print every 10% progress
            if self.budget is not None and self.budget >= 30 and self.refresh_count*3 >= milestone and not self.debug:
                sys.stdout.write(' ' * 80 + '\r')
                sys.stdout.write(f'{int(milestone/self.budget*100)}% {self.storage.getStatusString()}\r')
                sys.stdout.flush()
                milestone += self.budget//10
            
            if not self.loop_active: break
            if self.budget is not None and (self.refresh_count + 1) * 3 > self.budget:
                break

            self.pending_action = 'refresh'
            self.writeCheckpoint('running')
            if self.clickRefresh():
                self.refresh_count += 1
                self.pending_action = None
                self.writeCheckpoint('running')
        
        self.end_of_refresh = True
        self.loop_active = False
        if self.budget is not None and self.refresh_count * 3 >= self.budget - 2: print('100%') 
    
    def scrollShop(self, to_bottom):
        self.requireShop()
        xoff, yoff = self.generateOffset()
        x = int(self.screenwidth * 0.625 + xoff)
        start = int(self.screenheight * (0.7481 if to_bottom else 0.3629) + yoff)
        end = int(self.screenheight * (0.3629 if to_bottom else 0.7481) + yoff)
        subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'swipe', str(x), str(start), str(x), str(end), '400'], check=True, timeout=30)
        time.sleep(1)

    def buyVisibleItems(self, screenshot):
        for key, item in self.storage.inventory.items():
            while self.loop_active:
                pos = self.findItemPosition(screenshot, item.image)
                if pos is None:
                    break
                self.pending_action = f'buy {key}'
                self.writeCheckpoint('running')
                self.clickBuy(pos)
                screenshot = self.waitForShop(timeout=10)
                if screenshot is None:
                    raise RuntimeError('Stopped during purchase; check the last action.')
                y = int(pos[1])
                button = screenshot[max(0, y-30):min(self.screenheight, y+30), 1600:1860]
                if not button.size or np.mean(button) >= 35:
                    raise RuntimeError(f'Could not verify purchase of {key}; check the game before resuming.')
                item.count += 1
                self.pending_action = None
                self.writeCheckpoint('running')

    def writeCheckpoint(self, status):
        folder = 'ShopRefreshHistory'
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'ADB_checkpoint.json')
        temporary = path + '.tmp'
        data = {'status': status, 'budget': self.budget,
                'skystone_attempted': self.refresh_count * 3,
                'purchases_attempted': {key: value.count for key, value in self.storage.inventory.items()},
                'pending_action': self.pending_action}
        with open(temporary, 'w', encoding='utf-8') as file:
            json.dump(data, file, indent=2)
        os.replace(temporary, path)

    #helper function
    def printResult(self):
        print('\n---Result---')
        for key, value in self.storage.inventory.items():
            print(key, ':', value.count)
        print('Skystone spent:', self.refresh_count*3)

    def checkScreenDimension(self):
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['exec-out', 'screencap','-p'], stdout=subprocess.PIPE, check=True, timeout=30)
        byte_image = BytesIO(adb_process.stdout)
        pil_image = Image.open(byte_image)
        pil_image = np.array(pil_image)
        y, x, _ = pil_image.shape
        # self.screenwidth = x
        # self.screenheight = y
        if self.screenwidth != x or self.screenheight != y:
            print(f'current dimension {x} x {y} does not match {self.screenwidth} x {self.screenheight}')
            input('press enter to exit...')
            sys.exit(0)

    def takeScreenshot(self):
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['exec-out', 'screencap','-p'], stdout=subprocess.PIPE, check=True, timeout=30)
        img_array = np.frombuffer(adb_process.stdout, dtype=np.uint8)
        screenshot = cv2.imdecode(img_array, cv2.IMREAD_GRAYSCALE)
        # ims = cv2.resize(screenshot, (960, 540))
        # cv2.imshow('image window', ims)
        # cv2.waitKey(0)
        # cv2.destroyAllWindows()
        if screenshot is None:
            raise RuntimeError('ADB returned an invalid screenshot')
        return screenshot
    
    def isShopScreen(self, screenshot, allow_dialog=False):
        if screenshot is None or screenshot.shape != (self.screenheight, self.screenwidth):
            return False
        region = screenshot[0:100, 60:340]
        result = cv2.matchTemplate(region, self.shop_title, cv2.TM_CCOEFF_NORMED)
        title_visible = cv2.minMaxLoc(result)[1] >= 0.85
        return title_visible and (allow_dialog or np.mean(screenshot[20:78, 95:315]) >= 40)

    def requireShop(self, allow_dialog=False):
        screenshot = self.takeScreenshot()
        if not self.isShopScreen(screenshot, allow_dialog=allow_dialog):
            raise RuntimeError('Shop is not visible. Stopped before sending another action; verify the last action and budget before resuming.')
        return screenshot

    def waitForShop(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        last_launch = 0
        waiting = False
        game_interrupted = False
        while self.loop_active:
            if deadline is not None and time.monotonic() >= deadline:
                raise RuntimeError('Shop did not return after the action; check the last action before restarting.')
            try:
                screenshot = self.takeScreenshot()
                if self.isShopScreen(screenshot):
                    if waiting:
                        if timeout is not None:
                            if game_interrupted:
                                raise ShopStateChanged('Shop returned after an interrupted action; check the action before resuming.')
                        else:
                            self.shop_recovered = True
                            print('Shop is visible again; rechecking from the top.')
                    return screenshot
                if not waiting:
                    print('Shop is not visible; paused. Open Secret Shop to resume.')
                    waiting = True
                if time.monotonic() - last_launch >= 30:
                    result = subprocess.run([self.adb_path] + self.device_args + ['shell', 'pidof', 'com.stove.epic7.google'], capture_output=True, timeout=30)
                    if not result.stdout.strip():
                        game_interrupted = True
                        print('Game is not running; requesting launch. Return to Secret Shop to resume.')
                        subprocess.run([self.adb_path] + self.device_args + ['shell', 'monkey', '-p', 'com.stove.epic7.google', '1'], capture_output=True, timeout=30)
                    last_launch = time.monotonic()
            except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
                game_interrupted = True
                if not waiting:
                    print(f'Waiting for ADB / shop: {exc}')
                    waiting = True
                if self.ip_port and time.monotonic() - last_launch >= 30:
                    subprocess.run([self.adb_path, 'connect', self.ip_port], capture_output=True, timeout=30)
                    last_launch = time.monotonic()
            time.sleep(0.3 if timeout is not None else 3)
        return None

    def showOffsetArea(self, x, y, imshow_title = "Debug", text_desc = ''):

        #Grab a color image
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['exec-out', 'screencap','-p'], stdout=subprocess.PIPE, check=True, timeout=30)
        img_array = np.frombuffer(adb_process.stdout, dtype=np.uint8)
        ims = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        cv2.rectangle(ims, (int(x-self.x_offset), int(y-self.y_offset)), (int(x+self.x_offset), int(y+self.y_offset)), (0, 0, 255), 2)
        
        # show text tip
        if text_desc:
            (text_width, text_height), baseline = cv2.getTextSize(text_desc, cv2.FONT_HERSHEY_SIMPLEX, 1, 2)
            text_x = int(x-self.x_offset + ((x+self.x_offset) - (x-self.x_offset) -  text_width)/2)
            text_y = int(y+self.y_offset + text_height + baseline)

            text_props = {
                'text': text_desc,
                'org': (text_x, text_y),
                'fontFace': cv2.FONT_HERSHEY_SIMPLEX,
                'fontScale': 1,
                'color': (0, 0, 255),
                'thickness': 2,
            }

            #border  
            text_border = {
                'text': text_desc,
                'org': (text_x, text_y),
                'fontFace': cv2.FONT_HERSHEY_SIMPLEX,
                'fontScale': 1,
                'color': (0, 0, 0),
                'thickness': 6,
            }
            ims = cv2.putText(ims, **text_border)
            ims = cv2.putText(ims, **text_props)
        
        ims = cv2.resize(ims, (960, 540))
        cv2.imshow(imshow_title + f' - press {self.stop_refresh_key} to stop debug', ims)
        print('check image - find it in taskbar')
        cv2.waitKey(0)
        cv2.destroyAllWindows()

    def generateOffset(self):
        if self.random_offset:
            generate_x_offset = random.randint(-self.x_offset, self.x_offset)
            generate_y_offset = random.randint(-self.y_offset, self.y_offset)
            return (generate_x_offset, generate_y_offset)
        return (0, 0)

    def findItemPosition(self, screen_image, item_image):
        # Search only the item column so reward popups cannot be mistaken for shop rows.
        x1, y1, x2, y2 = 780, 110, 1000, self.screenheight
        area = screen_image[y1:y2, x1:x2]
        result = cv2.matchTemplate(area, item_image, cv2.TM_CCOEFF_NORMED)
        while True:
            _, score, _, (x, y) = cv2.minMaxLoc(result)
            if score < 0.75:
                return None
            item_x, item_y = x + x1, y + y1
            click_x = item_x + self.screenwidth * 0.4718
            click_y = item_y + self.screenheight * 0.1000
            # Sold-out buttons are dark; never buy from a partial or dimmed row.
            top, bottom = int(click_y - 30), int(click_y + 30)
            if top >= 110 and bottom <= self.screenheight and 0 <= item_x < 1000:
                button = screen_image[top:bottom, 1600:1860]
                if button.size and np.mean(button) >= 35:
                    return (click_x, click_y)
            # Suppress nearby matches for the same row before trying another.
            left, right = max(0, x - 70), min(result.shape[1], x + 71)
            top, bottom = max(0, y - 70), min(result.shape[0], y + 71)
            result[top:bottom, left:right] = -1

    #macro
    def clickShop(self):
        #newshop
        x = self.screenwidth * 0.0411
        y = self.screenheight * 0.3835
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x), str(y)], check=True, timeout=30)
        time.sleep(0.5)

        #oldshop
        x = self.screenwidth * 0.4406
        y = self.screenheight * 0.2462
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x), str(y)], check=True, timeout=30)
        time.sleep(0.5)

        #newshop
        x = self.screenwidth * 0.0411
        y = self.screenheight * 0.3835
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x), str(y)], check=True, timeout=30)
        time.sleep(0.5)

    def clickBuy(self, pos):
        if pos is None:
            return False
        
        x, y = pos
        xoff, yoff = self.generateOffset() 

        #debug
        if self.debug: self.showOffsetArea(x, y, "Please check if red rectangle is within buy button's border", "click buy area")

        self.requireShop()
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x+xoff), str(y+yoff)], check=True, timeout=30)
        time.sleep(self.tap_sleep)

        #confirm
        x = self.screenwidth * 0.5677
        y = self.screenheight * 0.7037
        xoff, yoff = self.generateOffset() 

        #debug
        if self.debug: self.showOffsetArea(x, y, "Please check if red rectangle is within buy button's border", "click buy area")

        self.requireShop(allow_dialog=True)
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x+xoff), str(y+yoff)], check=True, timeout=30)
        time.sleep(self.tap_sleep)
        #loading sleep
        time.sleep(1)
    
    def clickRefresh(self):
        x = self.screenwidth * 0.1698
        y = self.screenheight * 0.9138
        xoff, yoff = self.generateOffset()
        
        #debug
        if self.debug: self.showOffsetArea(x, y, "Please check if red rectangle is within refresh button's border", 'click refresh area')

        self.requireShop()
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x+xoff), str(y+yoff)], check=True, timeout=30)
        time.sleep(self.tap_sleep)

        if not self.loop_active: return
        #confirm
        x = self.screenwidth * 0.5828
        y = self.screenheight * 0.6411
        xoff, yoff = self.generateOffset()
        
        #debug
        if self.debug: self.showOffsetArea(x, y, "Please check if red rectangle is within buy confirm's border", 'click confirm area')
        
        self.requireShop(allow_dialog=True)
        adb_process = subprocess.run([self.adb_path] + self.device_args + ['shell', 'input', 'tap', str(x+xoff), str(y+yoff)], check=True, timeout=30)
        time.sleep(self.tap_sleep)
        return True

def getDevices(print_output):
    check_devices = subprocess.run([adb_path, 'devices'], capture_output=True, text=True, check=True, timeout=30)
    if print_output:
        print(check_devices.stdout)
    return [parts[0] for line in check_devices.stdout.splitlines()[1:]
            if len(parts := line.split()) >= 2 and parts[1] == 'device']

CONFIG_FILE = "ADBconfig.ini"

def saveConfigFile(tap_sleep, budget, stop_refresh_key, random_offset):
    config = configparser.ConfigParser()
    config["Settings"] = {
        "tap_sleep": str(tap_sleep),
        "budget": str(budget),
        "stop_refresh_key": str(stop_refresh_key),
        "random_offset": str(random_offset)
    }
    with open(CONFIG_FILE, "w") as f:
        config.write(f)
    print('Setting saved')

if __name__ == '__main__':

    #intro
    print('Epic Seven Shop Refresh with ADB')
    print('Before launching this application')
    print('Make sure Epic Seven is opened and that ADB is turned on')
    print('Ingame resolution should be set to 1920 x 1080')
    print('(relaunch this application if the above conditions are not met)')
    print()
    print('It is normal for adb to take a few second to respond')
    input('when you finish reading, press enter to continue!')

    print()

    if not os.path.isdir(os.path.join('adb-assets')):
        print('adb-assets folder is missing!')
        input('Press enter to exit ...')
        sys.exit(0)

    ip_port = None
    adb_path = os.path.join('adb-assets', 'platform-tools', 'adb')
    #use below to test ip port on google beta developer
    #subprocess.run([adb_path, 'kill-server'])
    devices = getDevices(False)

    while(len(devices) == 0 or len(devices) > 1):
        
        print('ADB Setup')
        devices = getDevices(True)
        print('Type the ip and port of the device that you want to select or add')
        print('By leaving it blank it wil default to 127.0.0.1:5555')
        user_choice = input('Device: ') or 'localhost:5555'
        if user_choice in devices:
            ip_port = user_choice
            break
        else:
            test_connection = subprocess.run([adb_path, 'connect', user_choice], capture_output=True, text=True)
            print(test_connection.stdout)
            test_res = test_connection.stdout.split(' ')
            if test_res[0] == 'connected' and test_res[1] == 'to':
                ip_port = user_choice
                break
            else:
                print('Fail to connect, try again')
    
    if os.path.exists(CONFIG_FILE):
        config = configparser.ConfigParser()
        config.read(CONFIG_FILE)
        print("Last Saved Setting:")
        for section in config.sections():
            for key, value in config[section].items():
                print(f'{key} = {value}')
        print()
        print('Use last saved setting?')
        if input('leave blank for yes, or type (yes/no): ') == 'no':
            print()
            print('Update setting')
            print()
        else:
            #print statistic
            if config.getfloat("Settings", "budget") >= 1000:
                ev_cost = 1691.04536 * config.getfloat("Settings", "budget") * 2
                ev_cov = 0.006602509 * config.getfloat("Settings", "budget") * 2
                ev_mys = 0.001700646 * config.getfloat("Settings", "budget") * 2
                print()
                print('Approximation(EV) based on current budget:')
                print(f'Cost: {int(ev_cost):,} (make sure you have at least this much gold)')
                print(f'Cov: {ev_cov:.1f}')
                print(f'mys: {ev_mys:.1f}')
                print()
            
            #Run refresh based on config file
            input('Press enter to start!')
            print(f'Press "{config["Settings"]["stop_refresh_key"]}" to terminate anytime!')
            print()
            print('Progress:')
            ADBSHOP = E7ADBShopRefresh(tap_sleep=config.getfloat("Settings", "tap_sleep"),
                                    budget=config.getfloat("Settings", "budget"),
                                    ip_port=ip_port,
                                    stop_refresh_key=config["Settings"]["stop_refresh_key"],
                                    random_offset=config.getboolean("Settings", "random_offset"),
                                    debug=False)
            ADBSHOP.start()
            print()
            input('press enter to exit...')
            sys.exit(0)


    debug = False
    print('First time user should always launch in debug mode')
    if input('Launch in debug mode? leave bank for no (yes/no): ').lower() == 'yes':
        debug = True
        print()
        print('Debug mode:')
        print('Debug mode can buy covenant bookmarks and mystic medals and spend skystones')
        print('It will pause to generate a image window - will show up in the taskbar')
        print('If the click area shown is not within the UI button, do not use the randomize click feature')
        print('Closing the image window will continue to refresh action')
    else:
        print('Running as normal')
        print()

    #setting
    stop_refresh_key = 'esc'
    if debug:
        print('Check the displayed click areas; the program may buy target items')
        print('Use "esc" key to exit in debug mode')
    else:
        print("Input the key that you want to use to stop refresh (0-9 a-z /.,';[]) ")
        print('Leave blank to use "esc" key')
        stop_refresh_key = input('Key: ')
        
        if stop_refresh_key:
            print(f'"{stop_refresh_key}" key will be use to stop refresh')
        else:
            stop_refresh_key = 'esc'
            print('Default "esc" key to stop refresh')
    print()
    
    random_offset = False
    print('Only enable randomize click after going through a full loop of buying something in debug mode')
    if debug:
        random_offset = True
        print('Automatically enable randomize click due to debug mode')
    elif input('Enable randomize click (yes/no): ').lower() == 'yes':
        random_offset = True
        print('Randomize click enabled')
    else:
        print('Randomize click disabled')
    print()
    

    try:
        tap_sleep = float(input('Tap sleep(in seconds) Recommend - leave blank for 0.3 sec : '))
        tap_sleep = max(0.3, tap_sleep)
    except:
        print('Default to tap sleep of 0.3 second')
        tap_sleep = 0.3
    print()
    try:
        budget = 100
        if debug:
            print('Default to 100 skystone for debug testing')
        else:
            budget = float(input('Amount of skystone that you want to spend: '))
    except (ValueError, OverflowError):
        print('Invalid budget; no refresh started.')
        sys.exit(1)
    if not math.isfinite(budget) or budget < 0:
        print('Budget must be a finite non-negative number; no refresh started.')
        sys.exit(1)

    if not debug:
        print()
        saveConfigFile(tap_sleep=tap_sleep, budget=budget, stop_refresh_key=stop_refresh_key, random_offset=random_offset)
        print()

    if budget >= 1000:
            ev_cost = 1691.04536 * int(budget) * 2
            ev_cov = 0.006602509 * int(budget) * 2
            ev_mys = 0.001700646 * int(budget) * 2
            print('Approximation(EV) based on current budget:')
            print(f'Cost: {int(ev_cost):,} (make sure you have at least this much gold)')
            print(f'Cov: {ev_cov:.1f}')
            print(f'mys: {ev_mys:.1f}')
            print()
    input('Press enter to start!')
    print(f'Press "{stop_refresh_key}" to terminate anytime!')
    print()
    print('Progress:')
    ADBSHOP = E7ADBShopRefresh(tap_sleep=tap_sleep,
                               budget=budget,
                               ip_port=ip_port,
                               stop_refresh_key=stop_refresh_key,
                               random_offset=random_offset,
                               debug=debug)
    ADBSHOP.start()
    print()
    input('press enter to exit...')