"""The editor returns after a canceled picture send; no USB or device is used."""
import queue
import runpy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / 'src'
WINDOW_MODULE = runpy.run_path(str(SOURCE / 'floor_send_window.pyw'), run_name='floor_send_window_test')
Window = WINDOW_MODULE['Window']


class FakeRoot:
    def __init__(self):
        self.scheduled = []
        self.cancelled = []
        self.destroyed = False

    def after(self, delay, callback):
        self.scheduled.append((delay, callback))
        return len(self.scheduled)

    def after_cancel(self, callback_id):
        self.cancelled.append(callback_id)

    def destroy(self):
        self.destroyed = True


class SendWindowCancelTests(unittest.TestCase):
    def setUp(self):
        self.module_globals = Window.start.__globals__
        self.keep_awake = mock.patch.dict(self.module_globals, keep_awake=mock.Mock())
        self.keep_awake.start()
        self.addCleanup(self.keep_awake.stop)

    def test_cancelled_send_schedules_editor_relaunch(self):
        window = object.__new__(Window)
        window.root = FakeRoot()
        window.bar = mock.Mock()
        window.title = mock.Mock()
        window.line = mock.Mock()
        window.detail = mock.Mock()
        window.set_buttons = mock.Mock()
        window.relaunch = mock.Mock()

        window.finish({'event': 'cancelled'})

        self.assertEqual(window.last_event, 'cancelled')
        self.assertEqual(window.relaunch_after_id, 1)
        self.assertEqual(window.root.scheduled, [(2500, window.relaunch)])

    def test_resuming_cancels_the_scheduled_relaunch(self):
        window = object.__new__(Window)
        window.root = FakeRoot()
        window.root.after_cancel = mock.Mock()
        window.relaunch_after_id = 'pending'
        window.apply = True
        window.cancel_requested = threading.Event()
        window.send_started = threading.Event()
        window.args = mock.Mock(apply=True)
        window.line = mock.Mock()
        window.detail = mock.Mock()
        window.bar = mock.Mock()
        window.set_buttons = mock.Mock()

        thread = mock.Mock()
        with mock.patch.dict(self.module_globals, threading=mock.Mock(Thread=mock.Mock(return_value=thread))):
            window.start()

        window.root.after_cancel.assert_called_once_with('pending')
        self.assertIsNone(window.relaunch_after_id)
        thread.start.assert_called_once_with()

    def test_closing_during_cancel_waits_for_worker_then_relaunches(self):
        window = object.__new__(Window)
        window.root = FakeRoot()
        window.worker = mock.Mock()
        window.worker.is_alive.side_effect = (True, False)
        window.relaunch = mock.Mock()

        window.close_when_stopped()
        self.assertEqual(window.root.scheduled, [(800, window.close_when_stopped)])
        window.close_when_stopped()
        window.relaunch.assert_called_once_with()

    def test_closing_an_error_screen_reopens_the_editor(self):
        window = object.__new__(Window)
        window.running = False
        window.last_event = 'error'
        window.root = FakeRoot()
        window.relaunch = mock.Mock()

        window.close()

        window.relaunch.assert_called_once_with()
        self.assertFalse(window.root.destroyed)

    def test_explicit_close_after_success_does_not_reopen_the_editor(self):
        window = object.__new__(Window)
        window.running = False
        window.last_event = 'done'
        window.root = FakeRoot()
        window.relaunch = mock.Mock()

        window.close()

        window.relaunch.assert_not_called()
        self.assertTrue(window.root.destroyed)

    def test_cancel_during_preparation_is_preserved_at_send_start(self):
        with tempfile.TemporaryDirectory() as folder:
            window = object.__new__(Window)
            window.args = mock.Mock(record=str(Path(folder, 'floor-sent.json')))
            window.apply = False
            window.running = True
            window.send_started = threading.Event()
            window.cancel_requested = threading.Event()
            window.events = queue.Queue()
            window.line = mock.Mock()

            window.cancel()
            self.assertFalse(Path(folder, 'floor-sent.json.cancel').exists())
            window.on_tool_event({'event': 'progress', 'phase': 'start'})

            self.assertTrue(window.send_started.is_set())
            self.assertEqual(Path(folder, 'floor-sent.json.cancel').read_text(encoding='utf-8'), 'cancel')

    def test_cancel_after_send_start_writes_marker_immediately(self):
        with tempfile.TemporaryDirectory() as folder:
            window = object.__new__(Window)
            window.args = mock.Mock(record=str(Path(folder, 'floor-sent.json')))
            window.apply = False
            window.running = True
            window.send_started = threading.Event()
            window.send_started.set()
            window.cancel_requested = threading.Event()
            window.line = mock.Mock()

            window.cancel()

            self.assertEqual(Path(folder, 'floor-sent.json.cancel').read_text(encoding='utf-8'), 'cancel')


if __name__ == '__main__':
    unittest.main()