import ctypes
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from PyQt5.QtCore import QPoint, QRect
from flow import Flow
from settings import Config
from windows_flow import WindowsDesktop, _SessionInfo


class FlowTests(unittest.TestCase):
    def setUp(self):
        config = patch("flow.config", Config(TARGET1_POS="left"))
        self.config = config.start()
        self.addCleanup(config.stop)
        self.flow = Flow(Mock())
        self.flow.windows = Mock()
        self.write = Mock(return_value=True)
        self.flow.write_to_adu = self.write
        self.screen = QRect(0, 0, 1920, 1080)

    def sample(self, x=None, y=500):
        self.flow.windows.sample.return_value = (
            None if x is None else (QPoint(x, y), self.screen)
        )
        self.flow.check_mouse_position()

    def test_lock_then_unlock_at_origin(self):
        self.sample(960)
        for _ in range(10):
            self.sample()
        for _ in range(10):
            self.sample(0, 0)
        self.sample(0, 80)
        self.write.assert_not_called()
        self.sample(100)
        self.sample(0)
        self.assertEqual(self.write.call_count, 2)
        self.assertEqual(self.write.call_args_list[0].args[0][4], 0)

    def test_only_one_attempt_per_edge_visit_even_on_failure(self):
        self.write.return_value = False
        self.sample(1)
        for y in range(10):
            self.sample(0, y)
        self.assertEqual(self.write.call_count, 2)
        self.sample(1)
        self.sample(0)
        self.assertEqual(self.write.call_count, 4)

    def test_offline_keyboard(self):
        self.write.side_effect = [True, OSError("offline")]
        self.sample(400)
        self.sample(0)
        self.sample(0)
        self.assertEqual(self.write.call_count, 2)
        self.assertEqual(self.write.call_args.kwargs["max_retries"], 1)

    def test_other_monitor_and_negative_coordinates(self):
        self.sample(200)
        self.screen = QRect(-1920, 0, 1920, 1080)
        self.sample(-1920)
        self.write.assert_not_called()
        self.sample(-200)
        self.sample(-1920)
        self.assertEqual(self.write.call_count, 2)

    def test_right_edge_channel_two(self):
        self.config.TARGET2_POS = "right"
        self.sample(100)
        self.sample(1919)
        self.assertEqual(self.write.call_args_list[0].args[0][4], 1)

    @patch("flow.subprocess.run")
    def test_lock_before_send_cancels_both_devices(self, run):
        del self.flow.write_to_adu
        self.flow.windows.unlocked.return_value = False
        self.sample(100)
        self.sample(0)
        run.assert_not_called()
        self.assertIsNone(self.flow._previous)


class NativeSampleTests(unittest.TestCase):
    def setUp(self):
        self.desktop = WindowsDesktop.__new__(WindowsDesktop)
        self.session = _SessionInfo(1, 0, 12, 0, 1)

        def query(server, sid, kind, buffer, size):
            buffer._obj.value = ctypes.addressof(self.session)
            size._obj.value = ctypes.sizeof(self.session)
            return True

        self.desktop.query = query
        self.desktop.free = Mock()
        self.desktop.cursor = Mock(return_value=False)

    def test_locked_unknown_or_disconnected(self):
        for state, flags in [(0, 0), (0, -1), (4, 1)]:
            self.session.state, self.session.flags = state, flags
            self.assertIsNone(self.desktop.sample())
        self.desktop.cursor.assert_not_called()
        self.assertEqual(self.desktop.free.call_count, 3)

    def test_failed_session_query(self):
        self.desktop.query = Mock(return_value=False)
        self.assertIsNone(self.desktop.sample())
        self.desktop.cursor.assert_not_called()

    def test_failed_cursor_read(self):
        self.assertIsNone(self.desktop.sample())
        self.desktop.cursor.assert_called_once()

    def test_outside_monitor(self):
        self.desktop.cursor.return_value = True
        self.desktop.monitor = Mock(return_value=0)
        self.assertIsNone(self.desktop.sample())

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_native_windows_api(self):
        desktop = WindowsDesktop()
        active = desktop.unlocked()
        sample = desktop.sample()
        print(f"Windows runner unlocked={active}, cursor available={sample is not None}")
        if active:
            self.assertIsNotNone(sample)
        if sample is not None:
            point, rect = sample
            self.assertTrue(rect.contains(point))
