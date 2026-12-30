"""Live statistics of a shop run. Only reads the checkpoint file, never touches the game or the run."""
import ctypes
import json
import math
import os
import time
import tkinter as tk

CHECKPOINT = os.path.join('ShopRefreshHistory', 'ADB_checkpoint.json')
ITEMS = [('Mystic medal', 'Mystic Medals', 50, 280000, 0.01020388),
         ('Covenant bookmark', 'Covenant Bookmarks', 5, 184000, 0.03961505)]
STALE_SECONDS = 90
SAFE_SECONDS = 0.25
BG, FG, DIM, GOOD, WARN, BAD = '#15171c', '#eceef2', '#8d94a3', '#5fd38d', '#f2c14e', '#ff6b6b'

def changed_at(path):
    # Reads the folder entry only. os.stat() would open the file itself.
    folder, name = os.path.split(path)
    with os.scandir(folder or '.') as entries:
        return next((entry.stat().st_mtime for entry in entries if entry.name == name), None)


class CheckpointReader:
    """Windows refuses to replace a file while anyone has it open, even for reading, and the run
    replaces its checkpoint all the time. After each write it is busy tapping for at least 0.6 s,
    so the file is read only right after a write, or when the run has been silent for long."""

    def __init__(self, path=CHECKPOINT):
        self.path, self.seen, self.data, self.changed = path, None, None, None

    def poll(self):
        changed = changed_at(self.path)
        if changed is None or changed == self.seen:
            return
        self.changed = changed
        age = time.time() - changed
        if age < SAFE_SECONDS or age > STALE_SECONDS:
            with open(self.path, encoding='utf-8') as file:
                text = file.read()
            self.seen, self.data = changed, json.loads(text)


def chance_of_at_most(count, expected):
    return sum(math.exp(-expected + i * math.log(expected) - math.lgamma(i + 1)) for i in range(count + 1)) if expected else 1


def verdict(count, expected):
    if expected < 3:
        return 'пока рано судить', DIM
    chance = chance_of_at_most(count, expected)
    if chance < 0.001:
        return 'слишком мало, проверь скрипт', BAD
    if chance < 0.05:
        return 'сильно не везёт', WARN
    if chance > 0.95:
        return 'очень везёт', GOOD
    return 'в пределах нормы', GOOD


def grouped(number):
    return f'{number:,}'.replace(',', ' ')


class StatsWindow:
    def __init__(self, root):
        self.root, self.samples, self.reader, self.ticks = root, [], CheckpointReader(), 0
        root.title('Secret Shop: стата')
        root.configure(bg=BG, padx=20, pady=16)
        root.resizable(False, False)
        self.state = self.label(('Segoe UI', 11, 'bold'))
        self.progress = self.label(('Segoe UI', 16, 'bold'))
        self.bar = tk.Canvas(root, width=400, height=8, bg='#2a2e38', highlightthickness=0)
        self.bar.pack(anchor='w', pady=(4, 6))
        self.fill = self.bar.create_rectangle(0, 0, 0, 8, fill=GOOD, width=0)
        self.eta = self.label(('Segoe UI', 10), DIM)
        self.items = {}
        for key, title, *_ in ITEMS:
            self.label(('Segoe UI', 10), DIM, (14, 0))['text'] = title
            self.items[key] = (self.label(('Segoe UI', 15, 'bold')), self.label(('Segoe UI', 10), DIM))
        self.gold = self.label(('Segoe UI', 10), DIM, (14, 0))
        self.update()

    def label(self, font, color=FG, pady=0):
        widget = tk.Label(self.root, font=font, fg=color, bg=BG, anchor='w', justify='left')
        widget.pack(anchor='w', pady=pady)
        return widget

    def update(self):
        try:
            self.reader.poll()
        except (OSError, ValueError):
            pass
        if self.reader.data and self.ticks % 10 == 0:
            self.show(self.reader.data, self.reader.changed)
        elif not self.reader.data:
            self.state.config(text='● Жду данные от скрипта…', fg=DIM)
        self.ticks += 1
        self.root.after(100, self.update)

    def show(self, data, changed):
        spent, budget = data['skystone_attempted'], int(data['budget'] or 0)
        silent = time.time() - changed
        if data['status'] == 'finished':
            state, color = 'Прогон закончен', GOOD
        elif data['status'] != 'running':
            state, color = 'Скрипт прервался', BAD
        elif silent > STALE_SECONDS:
            state, color = f'Скрипт молчит уже {int(silent // 60)} мин {int(silent % 60)} с', BAD
        else:
            state, color = 'Скрипт работает', GOOD
        self.state.config(text='● ' + state, fg=color)
        share = spent / budget if budget else 0
        self.progress['text'] = f'{grouped(spent)} из {grouped(budget)} камней ({share:.0%})'
        self.bar.coords(self.fill, 0, 0, 400 * share, 8)
        self.eta['text'] = self.remaining(spent, budget, data['status'], silent)
        gold = 0
        for key, _, pack, price, rate in ITEMS:
            count, expected = data['purchases_attempted'].get(key, 0), spent / 3 * rate
            gold += count * price
            text, color = verdict(count, expected)
            main, note = self.items[key]
            main['text'] = f'{count} наб. ({grouped(count * pack)} шт.), в среднем {expected:.1f}'
            each = f'1 набор за {spent // count} камней' if count else 'пока ни одного'
            note.config(text=f'{each} · {text}', fg=color)
        self.gold['text'] = f'Потрачено gold: {grouped(gold)}'

    def remaining(self, spent, budget, status, silent):
        if status != 'running' or silent > STALE_SECONDS:
            # The time of a pause must not count into the speed after it.
            self.samples = []
            return ''
        now = time.time()
        if self.samples and spent < self.samples[-1][1]:
            self.samples = []
        self.samples = [s for s in self.samples if now - s[0] < 1800] + [(now, spent)]
        seconds, done = now - self.samples[0][0], spent - self.samples[0][1]
        if seconds < 60 or done <= 0:
            return 'Считаю, когда закончится…'
        left = (budget - spent) * seconds / done
        finish = time.strftime('%H:%M', time.localtime(now + left))
        return f'Осталось ~{int(left // 3600)} ч {int(left % 3600 // 60)} мин, закончится около {finish}'


if __name__ == '__main__':
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    window = tk.Tk()
    StatsWindow(window)
    window.mainloop()
