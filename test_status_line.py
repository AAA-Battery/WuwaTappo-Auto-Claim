import logging
import queue
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import main

STATUS = ('status', {'balance': 247808, 'gross': 6236808, 'consumed': 5989000, 'left': 60, 'right': 60})
NETWORK_ERROR = ('network_error', {'detail': 'Connection lost or timeout; will check status again.'})


class StatusLineTests(unittest.TestCase):
    """The status line must follow the server even while Tappo's UI cannot be synchronized."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        # Keep tick() away from the flag and status files of a tool that is really running.
        for name, value in (('STOP_FILE', folder / 'stop.flag'), ('SHOW_FILE', folder / 'show.flag'),
                            ('STATUS_FILE', folder / 'status.json'), ('DATA_DIR', folder)):
            patcher = mock.patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def make_app(self, active=True, warned=True, restarting=False):
        app = main.TrayApp.__new__(main.TrayApp)
        app.stopping = False
        app.pairing = False
        app.active = threading.Event()
        if active:
            app.active.set()
        app.messages = queue.Queue()
        app.log = logging.getLogger('test-status-line')
        app.countdowns = None
        app.claim_count = 0
        app.last_server_click_totals = None
        app.tappo_click_sync_pending = False
        app.tappo_click_sync_inflight = False
        app.ui_sync_warned = warned
        app.ui_restart_running = restarting
        app.shown = []
        app.ui = types.SimpleNamespace(
            set_status=lambda text, state: app.shown.append((text, state)),
            set_available_clicks=lambda value: None,
            set_timers=lambda left, right: None,
        )
        app.root = types.SimpleNamespace(after=lambda *args: None, winfo_height=lambda: 600,
                                         winfo_reqheight=lambda: 600)
        app.status_text = ''
        return app

    def deliver(self, app, *events):
        for event in events:
            app.messages.put(event)
            app.tick()
        return app.shown[-1] if app.shown else None

    def test_connection_error_clears_after_the_server_answers_again(self):
        text, state = self.deliver(self.make_app(), NETWORK_ERROR, STATUS)
        self.assertNotIn('Connection error', text)
        self.assertIn('Waiting for server cooldown', text)
        self.assertEqual(state, 'waiting')

    def test_checking_server_time_clears_after_the_server_answers(self):
        app = self.make_app()
        app.set_status('Checking server time...', 'waiting')
        text, _ = self.deliver(app, STATUS)
        self.assertIn('Waiting for server cooldown', text)

    def test_ui_sync_problem_stays_visible(self):
        text, _ = self.deliver(self.make_app(), STATUS)
        self.assertIn('Re-sync Tappo UI', text)

    def test_running_restart_does_not_ask_for_a_manual_resync(self):
        text, _ = self.deliver(self.make_app(restarting=True), STATUS)
        self.assertIn('Waiting for server cooldown', text)
        self.assertNotIn('Re-sync Tappo UI', text)

    def test_normal_text_is_unchanged_when_ui_sync_works(self):
        self.assertEqual(self.deliver(self.make_app(warned=False), STATUS),
                         ('Waiting for server cooldown...', 'waiting'))

    def test_late_server_answer_does_not_overwrite_paused(self):
        self.assertIsNone(self.deliver(self.make_app(active=False), STATUS))

    def test_new_connection_error_is_still_shown(self):
        text, state = self.deliver(self.make_app(), STATUS, NETWORK_ERROR)
        self.assertIn('Connection error', text)
        self.assertEqual(state, 'error')


if __name__ == '__main__':
    unittest.main(verbosity=2)
