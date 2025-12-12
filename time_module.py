
#!/usr/bin/env python3
import threading
import time

class QuestionTimer:
    def __init__(self, seconds=15, on_timeout=None):
        self.seconds = seconds
        self.on_timeout = on_timeout
        self._stop_event = threading.Event()

    def start(self):
        def countdown():
            for _ in range(self.seconds, 0, -1):
                if self._stop_event.is_set():
                    return
                time.sleep(1)
            if not self._stop_event.is_set() and self.on_timeout:
                try:
                    self.on_timeout()
                except Exception:
                    # Avoid crashing timer thread if callback raises
                    pass
        t = threading.Thread(target=countdown, daemon=True)
        t.start()

    def cancel(self):
        """Stop the countdown."""
        self._stop_event.set()
