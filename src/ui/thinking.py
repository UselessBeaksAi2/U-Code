# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import sys
import threading

from . import theme


class ThinkingView:
    def __init__(self, write=None):
        self.write = write or (lambda text: sys.stdout.write(text))
        self.text = ""
        self.active = False
        self.expanded = False
        self.finished = False

    def _status(self):
        arrow = "▾" if self.expanded else "▸"
        action = "close" if self.expanded else "open"
        return "\r\033[K" + theme.DIM + "Thinking... " + arrow + " (Tab to " + action + ")" + theme.RESET

    def on_thinking(self, piece):
        if self.finished:
            self.text = ""
            self.finished = False
        self.text += piece
        if not self.active:
            self.active = True
            self.write(self._status())
        elif self.expanded:
            self.write(theme.MUTED + piece + theme.RESET)
        else:
            self.write(self._status())

    def toggle(self):
        if not self.active:
            return
        if not self.expanded:
            self.expanded = True
            self.write("\r\033[K" + theme.DIM + "Thinking... ▾ (Tab to close)" + theme.RESET + "\n")
            self.write(theme.MUTED + self.text + theme.RESET)
        else:
            self.expanded = False
            self.write("\n" + self._status())

    def finish(self):
        if not self.active:
            return
        self.active = False
        self.finished = True
        arrow = "▾" if self.expanded else "▸"
        self.expanded = False
        self.write("\n" + theme.DIM + "Thinking... " + arrow + " (type /thinking to open)" + theme.RESET + "\n")


def _watch(keys_toggle, stop):
    try:
        if os.name == "nt":
            import msvcrt

            while not stop.is_set():
                if msvcrt.kbhit():
                    key = msvcrt.getwch()
                    if key == "\t":
                        keys_toggle()
                    elif key in ("\x00", "\xe0"):
                        second = msvcrt.getwch()
                        if hasattr(msvcrt, "ungetwch"):
                            msvcrt.ungetwch(second)
                            msvcrt.ungetwch(key)
                    elif hasattr(msvcrt, "ungetwch"):
                        msvcrt.ungetwch(key)
                else:
                    stop.wait(0.05)
        else:
            import select
            import termios
            import tty

            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            tty.setcbreak(fd)
            try:
                while not stop.is_set():
                    ready, _, _ = select.select([sys.stdin], [], [], 0.05)
                    if ready and sys.stdin.read(1) == "\t":
                        keys_toggle()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:
        pass


def start_tab_watcher(toggle, stop):
    _watch(toggle, stop)
