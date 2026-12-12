"""Local wake-phrase worker; microphone ownership is coordinated by Voice."""
import threading
import time

from .platform_windows import WakePaused


class WakeListener:
    def __init__(self, voice, callback, *, retry_delay=2, allowed=lambda:True):
        self.voice, self.callback = voice, callback
        self.allowed=allowed
        self.lock = threading.RLock()
        self.changed = threading.Event()
        self.closed = threading.Event()
        self.enabled = False
        self.language = ''
        self.generation = 0
        self.retry_delay=max(.01,float(retry_delay))
        self.thread = threading.Thread(target=self._loop, name='max-wake-word', daemon=True)
        self.thread.start()

    def configure(self, enabled, language=''):
        with self.lock:
            self.enabled = bool(enabled and self.allowed())
            self.language = language
            self.generation += 1
            # Cancel an old-language process as well as disabling on Stop.
            self.voice.enable_wake(False)
            self.voice.enable_wake(self.enabled)
            self.changed.set()

    def is_current(self, ticket):
        with self.lock:
            return self.enabled and self.allowed() and not self.closed.is_set() and ticket == self.generation

    def _loop(self):
        failures=0;last_ticket=None
        while not self.closed.is_set():
            with self.lock:
                enabled, language, ticket = self.enabled, self.language, self.generation
            if ticket!=last_ticket:failures=0;last_ticket=ticket
            if not enabled or not self.allowed():
                self.changed.wait(0.2)
                self.changed.clear()
                continue
            try:
                detected = self.voice.wait_for_wake(language, on_ready=lambda: self.callback('ready', ticket, None))
                failures=0
                if detected and self.is_current(ticket):
                    done = threading.Event()
                    self.callback('wake', ticket, done)
                    # One wake -> one command. Never re-arm during its approval or reply.
                    while self.is_current(ticket) and not done.wait(0.2):
                        pass
            except WakePaused:
                self.changed.wait(0.15)
                self.changed.clear()
            except Exception as exc:
                if self.is_current(ticket):
                    failures+=1;delay=min(30,self.retry_delay*2**min(failures-1,5))
                    self.callback('retry',ticket,{'seconds':delay,'error_type':type(exc).__name__})
                    deadline=time.monotonic()+delay
                    while self.is_current(ticket) and time.monotonic()<deadline:
                        self.changed.wait(min(.2,max(0,deadline-time.monotonic())));self.changed.clear()

    def close(self):
        self.closed.set()
        self.configure(False, self.language)
        self.thread.join(timeout=3)
