"""Control the VLC instance started by Sweety and check its actual playback state."""
import base64
import json
import secrets
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from pathlib import Path

import psutil


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class VlcPlayback:
    def __init__(self):
        self.process = None

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
        self.process = None

    def _request(self, **query):
        url = f'http://127.0.0.1:{self.port}/requests/status.json'
        request = Request(url + ('?' + urlencode(query) if query else ''),
                          headers={'Authorization': 'Basic ' + self.authorization})
        with self.opener.open(request, timeout=2) as response:
            return json.loads(response.read(128000))

    def _wait(self, stopped, predicate, message):
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            if stopped() or self.process.poll() is not None:
                raise RuntimeError('VLC action stopped or player closed.')
            try:
                current = self._request()
            except (URLError, OSError, ValueError):
                pass
            else:
                if predicate(current):
                    return current
            time.sleep(.15)
        raise RuntimeError(message)

    def change(self, executable, action, media, stopped):
        if action not in ('play', 'pause') or (media is not None and action != 'play'):
            raise ValueError('Choose VLC play or pause.')
        if stopped():
            raise RuntimeError('VLC action stopped.')
        started = self.process is None or self.process.poll() is not None
        if started:
            if media is None:
                raise ValueError('Pehle Sweety se VLC mein video file play karwao.')
            if any(p.info['exe'] and Path(p.info['exe']) == executable for p in psutil.process_iter(['exe'])):
                raise RuntimeError('VLC pehle se khula hai. Use band karke Sweety se video play karwao.')
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                self.port = listener.getsockname()[1]
            password = secrets.token_urlsafe(24)
            self.authorization = base64.b64encode((':' + password).encode('ascii')).decode('ascii')
            self.opener = build_opener(ProxyHandler({}), NoRedirect())
            self.process = subprocess.Popen([
                str(executable), '--no-one-instance', '--extraintf=http', '--http-host=127.0.0.1',
                f'--http-port={self.port}', f'--http-password={password}', str(media),
            ])
        expected = 'playing' if action == 'play' else 'paused'
        try:
            state = self._wait(stopped, lambda _: True, 'VLC playback connection verify nahi hui.')
        except RuntimeError:
            if started:
                self.close()
            raise
        if not started:
            if stopped():
                raise RuntimeError('VLC action stopped.')
            if media is not None:
                self._request(command='in_play', input=media.as_uri())
            elif state.get('state') != expected:
                if state.get('state') not in ('playing', 'paused'):
                    raise ValueError('VLC mein koi video active nahi hai.')
                self._request(command='pl_force' + ('resume' if action == 'play' else 'pause'))
        def verified(status):
            meta = status.get('information', {}).get('category', {}).get('meta', {})
            return status.get('state') == expected and (media is None or meta.get('filename') == media.name)

        self._wait(stopped, verified, f'VLC ka {expected} state verify nahi hua.')
        return {'state': expected, 'verified': True}
