import sys
import random
import time
import math
import logging
import platform  # Import platform module
import ctypes

from PyQt5.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QPushButton
from PyQt5.QtCore import QTimer, QThread, pyqtSignal, Qt
from PyQt5.QtGui import QCursor
from PyQt5.QtTest import QTest

# Set up logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

def point_dist(x1, y1, x2, y2):
    return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)

def bezier_point(control_points, t):
    """Return one point on a Bezier curve using De Casteljau's algorithm."""
    points = [(float(x), float(y)) for x, y in control_points]
    while len(points) > 1:
        points = [
            (
                (1 - t) * start[0] + t * end[0],
                (1 - t) * start[1] + t * end[1],
            )
            for start, end in zip(points, points[1:])
        ]
    return round(points[0][0]), round(points[0][1])

class MoveMouseThread(QThread):
    def __init__(self):
        super().__init__()

    def run(self):
        logger.debug("Starting mouse movement.")
        cp = random.randint(3, 5)
        x1, y1 = QCursor.pos().x(), QCursor.pos().y()
        screen_width, screen_height = QApplication.desktop().screenGeometry().width(), QApplication.desktop().screenGeometry().height()
        x2 = random.randint(0, screen_width)
        y2 = random.randint(0, screen_height)

        random_offset = 10
        control_points = []
        for index in range(cp):
            progress = index / (cp - 1)
            x = x1 + (x2 - x1) * progress
            y = y1 + (y2 - y1) * progress
            if 0 < index < cp - 1:
                x += random.randint(-random_offset, random_offset)
                y += random.randint(-random_offset, random_offset)
            control_points.append((x, y))

        duration = 0.1
        sample_count = 2 + int(point_dist(x1, y1, x2, y2) / 50.0)
        timeout = duration / sample_count

        for index in range(sample_count):
            progress = index / (sample_count - 1)
            QCursor.setPos(*bezier_point(control_points, progress))
            time.sleep(timeout)
        logger.debug("Mouse movement completed.")

class MouseEmulation:
    def __init__(self):
        self.mouse_activity_timer = QTimer()
        self.mouse_activity_timer.timeout.connect(self.check_user_activity)
        self.mouse_activity_timer.setInterval(10000)
        self.move_mouse_thread = None
        self.last_mouse_position = None
        self.user_inactive_time = 0

        self.keypress_timer = QTimer()
        self.keypress_timer.setInterval(30000)  # 30 seconds
        self.keypress_timer.timeout.connect(self.simulate_keypress)

        self.is_windows = platform.system() == 'Windows'

    def start(self):
        logger.debug("Starting MouseEmulation.")
        self.last_mouse_position = QCursor.pos()
        self.user_inactive_time = 0
        self.mouse_activity_timer.start()  # Check for user activity every 10 seconds
        self.keypress_timer.start()  # Start the keypress simulation

    def stop(self):
        logger.debug("Stopping MouseEmulation.")
        self.mouse_activity_timer.stop()
        self.keypress_timer.stop()
        if self.move_mouse_thread and self.move_mouse_thread.isRunning():
            self.move_mouse_thread.terminate()
            self.move_mouse_thread = None

    def check_user_activity(self):
        current_mouse_position = QCursor.pos()
        if self.last_mouse_position != current_mouse_position:
            logger.debug("User activity detected. Resetting inactivity timer.")
            self.user_inactive_time = 0
        else:
            self.user_inactive_time += 10  # Increment by 10 seconds
            if self.user_inactive_time >= 45:  # 45 seconds
                self.start_mouse_movement()
        self.last_mouse_position = current_mouse_position

    def start_mouse_movement(self):
        if not self.move_mouse_thread or not self.move_mouse_thread.isRunning():
            logger.debug("Starting mouse movement.")
            self.move_mouse_thread = MoveMouseThread()  # Create a new thread
            self.move_mouse_thread.start()
            self.user_inactive_time = 0

    def simulate_keypress(self):
        if self.is_windows:
            logger.debug("Simulating F15 keypress on Windows.")
            virtual_key_f15 = 0x7E
            keyeventf_keyup = 0x0002
            ctypes.windll.user32.keybd_event(virtual_key_f15, 0, 0, 0)
            ctypes.windll.user32.keybd_event(
                virtual_key_f15, 0, keyeventf_keyup, 0
            )
        else:
            logger.debug("Simulating F15 keypress.")
            QTest.keyPress(QWidget(), Qt.Key_F15)
