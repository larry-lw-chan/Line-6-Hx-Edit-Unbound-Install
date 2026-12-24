"""Send to Floor's own window: waits for HX Edit to let go of the Floor's USB link, sends every picture (floor_send /
hx-unbound-floor floor_look.py send), with a progress bar, time left, Cancel and Resume, then opens HX Edit Unbound again.

  pythonw floor_send_window.pyw --store floor-send.json --record floor-sent.json [--relaunch JSON list] [--apply | --check]
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_send  # noqa: E402

WAIT_FOR_LINK = 180              # seconds to wait for HX Edit to close and let go of the USB link
BG, FG, MUTED, ACCENT = '#16181c', '#e8eaed', '#9aa1ab', '#e8692c'


def keep_awake(on):
    """Windows must not sleep in the middle of a send (ES_CONTINUOUS | ES_SYSTEM_REQUIRED)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
    except (AttributeError, OSError):
        pass


def estimate(store_path):
    """"About 40 min" for the send this file asks for (floor_send.send_minutes), or '' when the file can't be read."""
    try:
        store = json.loads(Path(store_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return ''
    return f'About {floor_send.send_minutes(floor_send.send_bytes(store))} min'


def took(seconds):
    """How long a send took, as a person says it: "39 min", "1 h 5 min", "under a minute"."""
    whole = round((seconds or 0) / 60)
    if whole < 1:
        return 'under a minute'
    return f'{whole // 60} h {whole % 60} min' if whole >= 60 else f'{whole} min'


def sent_words(last):
    """The done screen's small line: "Sent and checked in 39 min: 520 pictures and 25 scenes." (scenes as Art packs says;
    the chain icons go without saying). The tool's own words when its line lacks the numbers."""
    if isinstance(last.get('seconds'), (int, float)) and last.get('pictures') is not None:
        scenes = last.get('backgrounds')
        what = f"{last['pictures']} pictures" + (f' and {scenes} scene' + ('' if scenes == 1 else 's') if scenes else '')
        return f'Sent and checked in {took(last["seconds"])}: {what}.'
    return (last.get('message') or '').replace(' Restart the Floor to see them.', '')


def minutes(seconds):
    if seconds is None:
        return ''
    if seconds < 90:
        return 'under 2 min left'
    return f'about {round(seconds / 60)} min left'


class Window:
    def __init__(self, args):
        self.args = args
        self.events = queue.Queue()
        self.running = False
        self.worker = None
        self.relaunch_after_id = None
        self.last_event = None
        self.cancel_requested = threading.Event()
        self.send_started = threading.Event()
        self.root = root = tk.Tk()
        self.apply = args.apply or args.check        # (both short: an indeterminate bar, then HX Edit opens again)
        self.check = args.check
        root.title(('Floor look' if self.apply else 'Send to Floor') + ' · HX Unbound')
        root.configure(bg=BG)
        root.geometry('520x250')
        root.resizable(False, False)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('Send.Horizontal.TProgressbar', troughcolor='#2c3036', background=ACCENT, bordercolor=BG,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        font = ('Segoe UI', 10)
        self.title = tk.Label(root, text='Reading your Floor' if self.check else 'Putting the look on the Floor' if self.apply else
                              'Send to Floor', bg=BG, fg=FG, font=('Segoe UI Semibold', 14), anchor='w')
        self.title.pack(fill='x', padx=20, pady=(18, 4))
        self.line = tk.Label(root, text='', bg=BG, fg=FG, font=font, anchor='w', justify='left', wraplength=480)
        self.line.pack(fill='x', padx=20)
        self.bar = ttk.Progressbar(root, style='Send.Horizontal.TProgressbar', maximum=1000, length=480)
        self.bar.pack(padx=20, pady=(14, 6))
        self.detail = tk.Label(root, text='', bg=BG, fg=MUTED, font=('Segoe UI', 9), anchor='w', justify='left', wraplength=480)
        self.detail.pack(fill='x', padx=20)
        buttons = tk.Frame(root, bg=BG)
        buttons.pack(side='bottom', fill='x', padx=20, pady=16)
        self.buttons = buttons
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.start()
        root.after(100, self.pump)

    def set_buttons(self, *specs):
        for child in self.buttons.winfo_children():
            child.destroy()
        for k, (text, command) in enumerate(specs):
            first = k == 0
            tk.Button(self.buttons, text=text, command=command, bg=ACCENT if first else '#2c3036', fg='#ffffff' if first else FG,
                      activebackground=ACCENT, relief='flat', padx=14, pady=4, font=('Segoe UI', 10)).pack(side='right', padx=(8, 0))

    # ---- the work, in a thread; the window reads its events ------------------------------------------------------------

    def start(self):
        if self.relaunch_after_id is not None:
            self.root.after_cancel(self.relaunch_after_id)
            self.relaunch_after_id = None
        self.cancel_requested.clear()
        self.send_started.clear()
        self.running = True
        self.line.config(text='Waiting for HX Edit to close ...')
        # (the time first, before any progress: the whole send, from what it writes)
        about = '' if self.apply else estimate(self.args.store)
        self.detail.config(text=(about + ' once it starts. ' if about else '') + 'HX Edit and the Floor tools share one USB link. Close HX Edit if it is still open '
                                '(choose Don\'t save unless you want to keep a change).')
        self.set_buttons(('Cancel', self.cancel))
        if self.apply:
            self.bar.config(mode='indeterminate')
            self.bar.start(12)
        keep_awake(True)
        self.worker = threading.Thread(target=self.work, daemon=True)
        self.worker.start()

    def work(self):
        settings = floor_send._settings()
        if not self.check and not floor_send.live_json(settings):     # (a reading needs no .live.json)
            self.events.put({'event': 'need-live'})
            return
        deadline = time.time() + WAIT_FOR_LINK
        while True:
            if self.check:                            # Art packs' Check the Floor again: a reading, kept for the tab
                last = floor_send.run_tool('status', None, self.args.record, on_event=self.on_tool_event, settings=settings,
                                           command=floor_send.status_command(self.args.record, settings))
            else:
                last = floor_send.run_tool('look' if self.apply else 'send', self.args.store, self.args.record,
                                           on_event=self.on_tool_event, settings=settings)
            if last.get('event') == 'error' and last.get('busy') and time.time() < deadline and self.running:
                self.events.put({'event': 'waiting'})
                time.sleep(3)
                continue
            break
        if self.cancel_requested.is_set() and last.get('event') not in ('done', 'look', 'cancelled'):
            last = {'event': 'cancelled', 'message': 'Stopped.'}
        if self.check and not (last.get('event') == 'error' and last.get('busy')):
            floor_send.keep_reading(last, Path(self.args.record).parent)
            last = {'event': 'look', 'message': {'status': 'Your Floor was read.'}.get(last.get('event'),
                                                 last.get('message') or 'Your Floor could not be read.')}
        elif last.get('event') == 'done':
            floor_send.note_send(last, Path(self.args.record).parent)
        elif self.apply and floor_send.missing_slots(last) is not None:
            # (the Floor holds no picture for a slot: a picture of one's own, or a Floor sent before the whole set)
            store = None
            try:
                store = json.loads(Path(self.args.store).read_text(encoding='utf-8'))
                floor_send.note_missing(store, Path(self.args.record).parent, last)
            except (OSError, ValueError):
                pass
            # (Floor tools of CONTRACT 2: the rest of the look went on; its line carries the manifest it wrote)
            floor_send.note_look(last, Path(self.args.record).parent)
            last = {'event': 'missing', 'slots': floor_send.missing_slots(last, store), 'rest': last.get('event') == 'look'}
        elif self.apply and last.get('event') == 'look':
            floor_send.note_look(last, Path(self.args.record).parent)
        if last.get('event') in ('done', 'look') and not self.check:
            try:
                store = json.loads(Path(self.args.store).read_text(encoding='utf-8'))
                floor_send.mark_applied(store, Path(self.args.record).parent)
            except (OSError, ValueError):
                pass
        self.events.put({'event': 'finished', 'last': last})

    def on_tool_event(self, event):
        if not self.apply and event.get('event') == 'progress' and event.get('phase') == 'start':
            self.send_started.set()
            if self.cancel_requested.is_set():
                Path(str(self.args.record) + '.cancel').write_text('cancel', encoding='utf-8')
        self.events.put(event)

    def pump(self):
        try:
            while True:
                self.handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def handle(self, event):
        kind = event.get('event')
        if kind == 'waiting':
            self.line.config(text='Waiting for HX Edit to let go of the Floor ...')
        elif kind == 'progress' and self.apply:
            self.line.config(text='Writing the new look ...')
            self.bar.config(mode='indeterminate')
            self.bar.start(12)
        elif kind == 'progress':
            done, total = event.get('done') or 0, event.get('total') or 0
            if event.get('phase') == 'prepare':
                self.line.config(text='Getting the pictures ready (about a minute) ...')
                about = estimate(self.args.store)
                if about:
                    self.detail.config(text=f'Then {about[0].lower()}{about[1:]} of sending.')
            elif event.get('phase') == 'start':
                what = f"{event.get('pictures')} pictures and {event.get('backgrounds')} scenes, {total / 1e6:.0f} MB"
                self.line.config(text=('Going on where it stopped: ' if event.get('resumed') else 'Sending ') + what)
                # (the tool's own total: what is left to write, at the Floor's USB speed)
                left = floor_send.send_minutes(max(0, total - done)) if total else None
                self.detail.config(text=(f'About {left} min. ' if left else '') + 'Keep the Floor on and the cable in. You can use the Floor meanwhile; '
                                        'Focus View may show odd pictures until it is done.')
            elif event.get('phase') == 'check':
                self.line.config(text='Checking what was written ...')
            if total:
                self.bar['value'] = 1000 * done / total
                eta = event.get('eta')
                if event.get('phase') not in ('prepare', 'start', 'check'):
                    self.detail.config(text=f'{done / 1e6:.1f} of {total / 1e6:.1f} MB · {minutes(eta)}')
        elif kind == 'need-live':
            self.ask_live()
        elif kind == 'finished':
            self.finish(event['last'])

    def ask_live(self):
        self.line.config(text='Choose the .live.json file that came with your firmware')
        self.detail.config(text='It is the small ".live.json" file the firmware builder gave you with your firmware '
                                '(its "Developer file (.live.json)"), often in Downloads. It tells these tools where '
                                'things are in your firmware.')
        self.set_buttons(('Choose ...', self.choose_live), ('Close', self.close))

    def choose_live(self):
        path = filedialog.askopenfilename(title='The .live.json file that came with your firmware',
                                          filetypes=[('.live.json file', '*.live.json'), ('JSON', '*.json')])
        if path:
            from nam_catalog import save_setting
            save_setting('floorLiveJson', path)
            self.start()

    def finish(self, last):
        self.running = False
        self.last_event = last.get('event')
        keep_awake(False)
        self.bar.stop()
        self.bar.config(mode='determinate')
        kind = last.get('event')
        if kind == 'look':
            self.bar['value'] = 1000
            self.title.config(text='Restart your Floor to see the new look' if last.get('ram') == 'restart' else 'Done')
            # (hx-unbound-floor #48: the chain icons keep their own slot table; when they loaded an older store, a restart)
            later = (' The chain icons show the new capture pictures after a restart.'
                     if last.get('icons_ram') == 'restart' and last.get('ram') != 'restart' else '')
            self.line.config(text=last.get('message', '') + later)
            self.detail.config(text='Opening HX Edit Unbound again ...')
            self.set_buttons(('Open HX Edit Unbound', self.relaunch))
            self.root.after(2500, self.relaunch)
        elif kind == 'missing':
            slots = last.get('slots') or []
            self.title.config(text='Needs Update your Floor')
            self.line.config(text=(('Slot ' if len(slots) == 1 else 'Slots ') + ', '.join(slots) +
                                   (' shows a picture' if len(slots) == 1 else ' show pictures') if slots else
                                   'This look uses a picture') + " your Floor doesn't hold yet.")
            self.detail.config(text='Apply now links pictures the Floor already has. Update your Floor (in Art packs) puts '
                                    'every capture picture there; ' +
                                    ('the rest of the look is on your Floor now.' if last.get('rest') else 'nothing else changed.'))
            self.set_buttons(('Open HX Edit Unbound', self.relaunch))
        elif kind == 'done':
            self.bar['value'] = 1000
            # (the firmware reads the pictures once, at start: the restart is the one thing left, said biggest)
            self.title.config(text='Restart your Floor to see the new pictures')
            self.line.config(text='Everything is on your Floor now. Turn it off and on once.')
            self.detail.config(text=sent_words(last))
            self.set_buttons(('Open HX Edit Unbound', self.relaunch), ('Close', self.close))
        elif kind == 'cancelled':
            self.title.config(text='Stopped')
            self.line.config(text='Nothing is lost: Resume goes on where it stopped.')
            self.detail.config(text='Opening HX Edit Unbound again ...')
            self.set_buttons(('Resume', self.start), ('Open HX Edit Unbound', self.relaunch))
            self.relaunch_after_id = self.root.after(2500, self.relaunch)
        else:
            self.title.config(text='Not finished')
            self.line.config(text=last.get('message') or 'The send stopped.')
            self.detail.config(text='Resume goes on where it stopped. If the Floor stopped answering, turn it off and on first.')
            self.set_buttons(('Resume', self.start), ('Open HX Edit Unbound', self.relaunch))

    def cancel(self):
        if self.running:
            self.cancel_requested.set()
            if not self.apply and self.send_started.is_set():
                Path(str(self.args.record) + '.cancel').write_text('cancel', encoding='utf-8')
            self.line.config(text='Stopping after this piece ...' if self.send_started.is_set() else
                              'Stopping before the send starts ...')
            self.running = False

    def relaunch(self):
        if getattr(self, 'relaunched', False):
            return
        self.relaunched = True
        self.relaunch_after_id = None
        command = json.loads(self.args.relaunch or '[]')
        if command:
            try:
                subprocess.Popen(command, cwd=str(Path(__file__).resolve().parent),
                                 creationflags=getattr(subprocess, 'DETACHED_PROCESS', 0))
            except OSError:
                pass
        self.root.destroy()

    def close(self):
        if self.running:
            self.cancel()
            self.root.after(800, self.close_when_stopped)
            return
        keep_awake(False)
        if self.last_event == 'done':
            self.root.destroy()
        else:
            self.relaunch()

    def close_when_stopped(self):
        if self.worker is not None and self.worker.is_alive():
            self.root.after(800, self.close_when_stopped)
            return
        keep_awake(False)
        self.relaunch()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--store', required=True)
    ap.add_argument('--record', required=True)
    ap.add_argument('--relaunch', default='[]')
    ap.add_argument('--apply', action='store_true', help='the look only (floor_look.py look), then open HX Edit Unbound')
    ap.add_argument('--check', action='store_true', help='read the Floor (floor_look.py status), then open HX Edit Unbound')
    window = Window(ap.parse_args())
    window.root.mainloop()


if __name__ == '__main__':
    main()
