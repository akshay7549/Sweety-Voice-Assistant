from __future__ import annotations

import datetime as dt
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import queue
import secrets
import socket
import ssl
import threading
import time


def create_tls(directory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    cert_path, key_path = directory / 'server.crt', directory / 'server.key'
    if not cert_path.exists() or not key_path.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Sweety paired desktop')])
        now = dt.datetime.now(dt.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
                .not_valid_after(now + dt.timedelta(days=365))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), critical=False)
                .sign(key, hashes.SHA256()))
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    fingerprint = cert.fingerprint(hashes.SHA256()).hex()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_path, key_path)
    return context, fingerprint


def lan_addresses():
    addresses = set()
    try:
        for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = entry[4][0]
            if ipaddress.ip_address(address).is_private and not address.startswith('127.'):
                addresses.add(address)
    except OSError:
        pass
    return sorted(addresses) or ['127.0.0.1']


class Bridge:
    def __init__(self, store, submit, emergency=None):
        self.store, self.submit = store, submit
        self.server = None
        self.thread = None
        self.lock = threading.RLock()
        self.code = ''
        self.expires = 0
        self.attempts = 0
        self.devices = {}
        self.jobs = {}
        self.fingerprint = ''
        self.emergency = emergency
        self.events=None
        self.event_times={}

    def start(self, host='0.0.0.0', port=8765):
        if self.server:
            return
        context, self.fingerprint = create_tls(self.store.directory)
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(65)

            def log_message(self, *_):
                pass

            def respond(self, code, payload):
                data = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)

            def handle_request(self):
                if self.headers.get('Origin'):
                    return self.respond(403, {'error': 'Browser origins are not allowed'})
                body = {}
                if self.command == 'POST':
                    if self.headers.get('Transfer-Encoding'):
                        return self.respond(400, {'error': 'Unsupported transfer encoding'})
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 20000:
                        return self.respond(413, {'error': 'Invalid body size'})
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise ValueError('JSON object required')
                if self.path == '/pair' and self.command == 'POST':
                    with bridge.lock:
                        if not bridge.code or time.monotonic() > bridge.expires or bridge.attempts >= 5:
                            return self.respond(403, {'error': 'Pairing closed. Generate a new code on PC.'})
                        bridge.attempts += 1
                        if not secrets.compare_digest(str(body.get('code', '')), bridge.code):
                            return self.respond(403, {'error': 'Incorrect code'})
                        device = str(body.get('device', 'Android'))[:80]
                        token = bridge.store.new_token(device)
                        bridge.code = ''  # Single-use code.
                    return self.respond(200, {'token': token, 'device': device})
                authorization = self.headers.get('Authorization', '')
                token = authorization[7:] if authorization.startswith('Bearer ') else ''
                device = bridge.store.identify(token)
                if not device:
                    return self.respond(401, {'error': 'Pair this device first'})
                identity = hashlib.sha256(token.encode()).hexdigest()
                with bridge.lock:
                    bridge.devices[identity] = {'name': device, 'seen': time.monotonic()}
                if self.path == '/stop' and self.command == 'POST':
                    if bridge.emergency:
                        bridge.emergency()
                    return self.respond(200, {'ok': True, 'result': 'Stop requested on desktop'})
                if self.path == '/status' and self.command == 'GET':
                    return self.respond(200, {'name': 'Sweety desktop', 'protocol': 1})
                if self.path == '/events/notification' and self.command=='POST':
                    with bridge.lock:
                        now=time.monotonic();recent=[t for t in bridge.event_times.get(identity,[]) if now-t<60]
                        if len(recent)>=60:return self.respond(429,{'error':'Notification rate limit'})
                        recent.append(now);bridge.event_times[identity]=recent
                    accepted=bridge.events(device+'#'+identity[:8],body) if bridge.events else False
                    return self.respond(200,{'ok':True,'accepted':bool(accepted)})
                if self.path == '/command' and self.command == 'POST':
                    text = body.get('text')
                    if not isinstance(text, str) or not 0 < len(text) <= 4000:
                        raise ValueError('Command must have 1–4000 characters')
                    result = bridge.submit(text, f'phone:{device}')
                    return self.respond(200, result)
                if self.path == '/phone/next' and self.command == 'GET':
                    with bridge.lock:
                        for job_id, job in list(bridge.jobs.items()):
                            if job['expires'] < time.monotonic():
                                job['queue'].put({'ok': False, 'error': 'Phone command expired'})
                                del bridge.jobs[job_id]
                            elif job['device'] == identity and not job['sent']:
                                job['sent'] = True
                                return self.respond(200, {'id': job_id, 'text': job['text']})
                    return self.respond(200, {})
                if self.path == '/phone/result' and self.command == 'POST':
                    with bridge.lock:
                        job = bridge.jobs.get(str(body.get('id', '')))
                        if not job or job['device'] != identity:
                            return self.respond(404, {'error': 'Unknown job'})
                        job['queue'].put({'ok': bool(body.get('ok')), 'result': str(body.get('result', ''))[:12000]})
                        del bridge.jobs[str(body['id'])]
                    return self.respond(200, {'ok': True})
                return self.respond(404, {'error': 'Unknown endpoint'})

            def do_GET(self):
                self.safe_request()

            def do_POST(self):
                self.safe_request()

            def safe_request(self):
                try:
                    self.handle_request()
                except (ValueError, KeyError, json.JSONDecodeError) as exc:
                    self.respond(400, {'error': str(exc)[:300]})
                except (OSError, TimeoutError):
                    pass
                except Exception:
                    try:
                        self.respond(500, {'error': 'Desktop request failed; check desktop activity'})
                    except OSError:
                        pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 8
            def get_request(self):
                sock, address = super().get_request()
                sock.settimeout(5)
                try:
                    wrapped = context.wrap_socket(sock, server_side=True)
                    return wrapped, address
                except Exception:
                    sock.close()
                    raise

        self.server = Server((host, port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def pairing_code(self):
        if not self.server:
            raise ValueError('Start bridge first')
        with self.lock:
            self.code = f'{secrets.randbelow(1000000):06d}'
            self.expires = time.monotonic() + 120
            self.attempts = 0
            return self.code

    def send_phone(self, text, device_id):
        result_queue = queue.Queue(maxsize=1)
        job_id = secrets.token_urlsafe(16)
        with self.lock:
            # At most one outstanding job per phone; avoid duplicate effects on retries.
            if any(job['device'] == device_id for job in self.jobs.values()):
                raise RuntimeError('Phone par pehle se ek command pending hai')
            self.jobs[job_id] = {'device': device_id, 'text': text, 'sent': False,
                                 'expires': time.monotonic() + 55, 'queue': result_queue}
        try:
            return result_queue.get(timeout=56)
        except queue.Empty:
            return {'ok': False, 'error': 'Phone result nahi mila. App open rakho; action outcome unknown.'}
        finally:
            with self.lock:
                self.jobs.pop(job_id, None)

    def stop(self):
        with self.lock:
            self.code = ''
            for job in self.jobs.values():
                try:
                    job['queue'].put_nowait({'ok': False, 'error': 'Desktop stopped'})
                except queue.Full:
                    pass
            self.jobs.clear()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
