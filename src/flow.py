import sys
import platform
import subprocess
from PyQt5.QtCore import QTimer, QPoint
from PyQt5.QtGui import QCursor

from settings import config
from utils import get_absolute_file_data_path, creation_flags
from windows_flow import WindowsDesktop


class Flow:
    def __init__(self, desktop):
        self.desktop = desktop
        self.timer = QTimer()
        self.timer.timeout.connect(self.check_mouse_position)
        self.windows = WindowsDesktop() if sys.platform == "win32" else None
        self._previous = None

        self.offsets = {
            'left': QPoint(1, 0),
            'right': QPoint(-1, 0),
            'top': QPoint(0, 1),
            'bottom': QPoint(0, -1)
        }

    def start(self):
        self._previous = None
        self.timer.start(300)

    def stop(self):
        self.timer.stop()

    def get_hidapi_executable_full_path(self):
        # Determine the system's architecture and platform
        arch = platform.machine()
        system = platform.system().lower()

        # Select the appropriate executable
        if system == 'windows':
            executable = 'hidapitester-windows-x86_64.exe'
        elif system == 'linux':
            if arch == 'x86_64':
                executable = 'hidapitester-linux-x86_64'
            elif arch == 'armv7l':
                executable = 'hidapitester-linux-armv7l'
        elif system == 'darwin':  # macOS
            if arch == 'arm64':
                executable = 'hidapitester-macos-arm64'
            elif arch == 'x86_64':
                executable = 'hidapitester-macos-x86_64'

        return get_absolute_file_data_path('hidapitester', executable)
    def build_hidapi_command(self, msg_str): 
        exec_path = self.get_hidapi_executable_full_path()
        cmd = [exec_path, '--vidpid', f'{config.VENDOR_ID:04X}:{config.PRODUCT_ID:04X}','--usage','1','--usagePage','0xFF00','--open', '--length', '7', '--send-output']
        hex_string = ','.join(f'0x{byte:02X}' for byte in msg_str)
        cmd.append(hex_string)
        print('Build command: {}'.format(' '.join(cmd)))
        return cmd

    def write_to_adu(self, msg_str, max_retries=10, device_name='device'):
        try:
            cmd = self.build_hidapi_command(msg_str)
        except Exception as e:
            print(f'Error building {device_name} command: {e}')
            return False

        print('Writing command: {}'.format(' '.join(cmd)))
        success_msg = "wrote 7 bytes"

        for attempt in range(1, max_retries + 1):
            if self.windows and not self.windows.unlocked():
                self._previous = None
                return False
            try:
                # Run the executable with the command string as arguments
                result = subprocess.run(cmd, capture_output=True, text=True, creationflags=creation_flags)
            except Exception as e:
                print(f'Error writing {device_name} command: {e}')
                continue

            if success_msg in result.stdout:
                return True
            else:
                print(f'Attempt {attempt}: Failed to switch {device_name}')

        return False
    def get_kb_cmd(self, target_channel):
        return [0x10, config.KB_RECEIVER_SLOT, config.KEYBOARD_ID, config.KEYBOARD_SWITCH_ID, target_channel - 1, 0x00, 0x00]

    def get_ms_cmd(self, target_channel):
        return [0x10, config.MS_RECEIVER_SLOT, config.MOUSE_ID, config.MOUSE_SWITCH_ID, target_channel - 1, 0x00, 0x00]

    @staticmethod
    def _target(point, geom):
        edges = {
            "left": point.x() == geom.left(),
            "right": point.x() == geom.right(),
            "top": point.y() == geom.top(),
            "bottom": point.y() == geom.bottom(),
        }
        targets = (config.TARGET1_POS, config.TARGET2_POS, config.TARGET3_POS)
        for channel, side in enumerate(targets, 1):
            if edges.get(side):
                return channel, side
        return None

    def check_mouse_position(self):
        if self.windows:
            sample = self.windows.sample()
            previous, self._previous = self._previous, sample
            # First valid sample after start, lock or a read error is a baseline.
            if sample is None or previous is None:
                return
            point, geom = sample
            old_point, old_geom = previous
            if geom != old_geom or point == old_point:
                return
            # Re-arm only after leaving the configured edges. Do not move
            # the Windows pointer ourselves, even if a device write fails.
            if self._target(old_point, old_geom):
                return
        else:
            point = QCursor.pos()
            geom = self.desktop.screen(self.desktop.screenNumber(point)).geometry()

        target = self._target(point, geom)
        if not target:
            return
        channel, side = target
        success_ms = self.write_to_adu(self.get_ms_cmd(channel), device_name="mouse")
        if self.windows and self._previous is None:
            return

        try:
            if not self.write_to_adu(self.get_kb_cmd(channel), max_retries=1,
                                     device_name="keyboard"):
                print("Keyboard is unavailable; mouse switch is unaffected")
        except Exception as error:
            print(f"Keyboard switch failed; continuing with mouse switch: {error}")

        if success_ms and not self.windows:
            QCursor.setPos(point + self.offsets[side])
