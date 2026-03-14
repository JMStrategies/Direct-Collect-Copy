# -----------------------------------------------------------------------------
#  Purpose: This script part of donation editing and will view a
#           specified image.
# -----------------------------------------------------------------------------
#  Copyright (C) 2024 Light Castle, LLC. All Rights Reserved.
# -----------------------------------------------------------------------------
#  Permission to use, copy, modify, and distribute this software and its
#  documentation for use by Light Castle customers, without fee and without
#  a signed licensing agreement, is hereby granted, provided that the above
#  copyright notice, this paragraph appear in all copies, modifications,
#  and distributions.
#
#  Contact Light Castle, LLC, located in Orlando, FL, (407) 925-7076, for
#  other commercial licensing opportunities.
# -----------------------------------------------------------------------------

import argparse
import os
import sys
import platform
import subprocess
import pygetwindow as gw

from PySide6.QtGui import QTransform
from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

class ImageViewer(QWidget):
    def __init__(self, image_path):
        super().__init__()
        self.image_path = image_path
        self.zoom_factor = 1.0
        self.original_pixmap = None
        self.init_ui()
        self.show_image(initial=True)

    def init_ui(self):
        self.setWindowTitle("Direct Collect Image Viewer")
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidget(self.image_label)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignCenter)

        self.zoom_in_button = QPushButton("Zoom In", self)
        self.zoom_in_button.clicked.connect(self.zoom_in)
        self.zoom_out_button = QPushButton("Zoom Out", self)
        self.zoom_out_button.clicked.connect(self.zoom_out)
        self.fit_button = QPushButton("Fit to Window", self)
        self.fit_button.clicked.connect(lambda: self.show_image(fit_to_window=True))

        # New button for flipping the image vertically
        self.flip_vertical_button = QPushButton("Rotate Image", self)
        self.flip_vertical_button.clicked.connect(self.flip_image_vertically)

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.zoom_in_button)
        button_layout.addWidget(self.zoom_out_button)
        button_layout.addWidget(self.fit_button)
        button_layout.addWidget(self.flip_vertical_button)  # Add the new button to the layout

        main_layout = QVBoxLayout()
        main_layout.addWidget(self.scroll_area)
        main_layout.addLayout(button_layout)

        self.setLayout(main_layout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_image(fit_to_window=True)

    def switch_focus_to_terminal(self):
        if platform.system() == "Windows":
            try:
                # Find windows containing "OCA" in their titles (case-insensitive)
                windows = [w for w in gw.getAllTitles() if "oca" in w.lower()]
                if windows:
                    # Activate the first matching window
                    cmd_window = gw.getWindowsWithTitle(windows[0])[0]
                    cmd_window.activate()
                else:
                    print("OCA window not found.")
            except Exception as e:
                print(f"Error switching focus to terminal on Windows: {e}")
        elif platform.system() == "Darwin":  # macOS
            try:
                script = """
                tell application "iTerm2"
                    activate
                end tell
                """
                subprocess.run(["osascript", "-e", script], check=True)
                print("Switched focus to iTerm2 application.")
            except subprocess.CalledProcessError as e:
                print("Error: Warp application not found or cannot be activated.")
            except Exception as e:
                print(f"Error switching focus to terminal on macOS: {e}")

    def show_image(self, initial=False, fit_to_window=False):
        if not os.path.exists(self.image_path):
            self.image_label.setText("Image file not found.")
            return

        if initial or self.original_pixmap is None:
            reader = QImageReader(self.image_path)
            reader.setAllocationLimit(1024 * 256)  # 256 MB
            self.original_pixmap = QPixmap.fromImage(reader.read())

            if self.original_pixmap.isNull():
                self.image_label.setText(
                    "Failed to load image: exceeds memory allocation limit or file is corrupted."
                )
                return

        if fit_to_window:
            scroll_area_size = self.scroll_area.size()
            image_size = self.original_pixmap.size()
            zoom_factor_x = scroll_area_size.width() / image_size.width()
            zoom_factor_y = scroll_area_size.height() / image_size.height()
            self.zoom_factor = min(zoom_factor_x, zoom_factor_y)

        scaled_pixmap = self.original_pixmap.scaled(
            self.original_pixmap.size() * self.zoom_factor,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )

        self.image_label.setPixmap(scaled_pixmap)
        self.image_label.resize(scaled_pixmap.size())

        # Switch focus to terminal after displaying the image
        self.switch_focus_to_terminal()

    def zoom_in(self):
        self.zoom_factor *= 1.5
        self.show_image()

    def zoom_out(self):
        self.zoom_factor = max(0.1, self.zoom_factor / 1.5)
        self.show_image()

    def flip_image_vertically(self):
        if self.original_pixmap:
            transform = QTransform().rotate(180)  # Rotate 180 degrees
            flipped_pixmap = self.original_pixmap.transformed(transform, Qt.SmoothTransformation)
            self.original_pixmap = flipped_pixmap  # Update to rotated version
            self.show_image()


def main():
    parser = argparse.ArgumentParser(description="Image Viewer Application")
    parser.add_argument(
        "-i", "--image", required=True, help="Path to the image file to display"
    )
    args = parser.parse_args()

    image_path = args.image
    if not os.path.isfile(image_path):
        print(f"The specified path '{image_path}' is not a file.")
        sys.exit(1)

    app = QApplication(sys.argv)
    viewer = ImageViewer(image_path)
    viewer.showMaximized()  # Start maximized for full window view
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
