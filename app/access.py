"""Persistent password and browser access for the loopback-only admin server."""
from collections import deque
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
from contextlib import closing
import hashlib
import os
import secrets
import threading
import time
from urllib.parse import parse_qs

WEB = Path(__file__).resolve().parent / 'web'
IDLE = 30 * 60
LIFETIME = 8 * 3600
WINDOW = 60
MAX_FAILURES = 5
MAX_BODY_BYTES = 65536
MAX_UPLOAD_BODY_BYTES = 7 * 1024 * 1024  # 5 MiB image in Base64 plus the JSON envelope
ALLOWED_HOSTS = {
    host.strip() for host in os.getenv('ALLOWED_HOSTS', 'panel.csproject.org').split(',')
    if host.strip()
}


AUTH = WEB.parent / 'admin_auth.sqlite3'


def derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000)


def write_password(c, password):
    if not isinstance(password, str) or not password.strip() or len(password.encode()) > 256:
        raise ValueError('Введите непустой пароль до 256 байт')
    salt = secrets.token_bytes(16)
    c.execute('INSERT OR REPLACE INTO admin VALUES(1,?,?)', (salt, derive(password, salt)))
    return salt


def initialize(password=None):
    with closing(sqlite3.connect(AUTH)) as c, c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('CREATE TABLE IF NOT EXISTS admin(id INTEGER PRIMARY KEY,salt BLOB,digest BLOB)')
        if password is not None or not c.execute('SELECT 1 FROM admin').fetchone():
            write_password(c, password if password is not None else 'admin1234')


class AdminServer(ThreadingHTTPServer):
    def __init__(self, port, handler):
        super().__init__(('127.0.0.1', port), handler)
        self.lock = threading.Lock()
        self.failures = deque()
        self.sessions = {}
        initialize()
        self.cookie = f'award_admin_{self.server_port}'
        print(f'Panel http://127.0.0.1:{self.server_port}/', flush=True)

    def login(self, password):
        with self.lock, closing(sqlite3.connect(AUTH)) as c, c:
            c.execute('BEGIN IMMEDIATE')
            salt, digest = c.execute('SELECT salt,digest FROM admin').fetchone()
            now = time.monotonic()
            while self.failures and self.failures[0] <= now - WINDOW:
                self.failures.popleft()
            if len(self.failures) >= MAX_FAILURES:
                return 429, None
            if not secrets.compare_digest(derive(password, salt), digest):
                self.failures.append(now)
                return 401, None
            self.failures.clear()
            self.sessions = {key: times for key, times in self.sessions.items()
                             if min(times[:2]) > now}
            if len(self.sessions) >= 16:
                self.sessions.pop(next(iter(self.sessions)))
            token = secrets.token_urlsafe(32)
            self.sessions[token] = (now + LIFETIME, now + IDLE, salt)
            return 303, token

    def valid_session(self, token, now, salt):
        absolute, idle, version = self.sessions.get(token, (0, 0, None))
        return now < min(absolute, idle) and version == salt

    def authenticated(self, token):
        with self.lock:
            now = time.monotonic()
            if token not in self.sessions:
                return False
            with closing(sqlite3.connect(AUTH)) as c:
                salt = c.execute('SELECT salt FROM admin').fetchone()[0]
            if not self.valid_session(token, now, salt):
                self.sessions.pop(token, None)
                return False
            self.sessions[token] = (self.sessions[token][0], now + IDLE, salt)
            return True


class AdminHandler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; object-src 'none'; base-uri 'none'; "
                         "frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'")
        super().end_headers()

    def valid_host(self):
        port = self.server.server_port
        hosts = self.headers.get_all('Host', [])
        return hosts in ([f'127.0.0.1:{port}'], [f'localhost:{port}']) or (
            len(hosts) == 1 and hosts[0] in ALLOWED_HOSTS
        )

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', '')).get(self.server.cookie)
            return cookie.value if cookie else ''
        except CookieError:
            return ''

    def login_form(self, status=200):
        message = {401: 'Неверный пароль. Попробуйте ещё раз.',
                   429: 'Слишком много попыток. Подождите минуту.'}.get(status, '')
        page = (WEB / 'login.html').read_text(encoding='utf-8')
        body = page.replace('<!--error-->', message).encode()
        self.send_response(status)
        if status == 429:
            self.send_header('Retry-After', str(WINDOW))
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def set_cookie(self, token):
        cookie = f'{self.server.cookie}={token}; HttpOnly; SameSite=Strict; Path=/'
        if self.headers.get('X-Forwarded-Proto') == 'https':
            cookie += '; Secure'
        self.send_header('Set-Cookie', cookie if token else cookie + '; Max-Age=0')

    def redirect(self, token=''):
        self.send_response(303)
        self.send_header('Location', '/')
        self.set_cookie(token)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        if not self.server.authenticated(self.token()):
            if self.path.split('?', 1)[0] == '/':
                return self.login_form()
            return self.jout({'error': 'Login required'}, 401)
        self.panel_get()

    def do_POST(self):
        if not self.valid_host():
            return self.send_error(403)
        token = self.token()
        if self.path != '/login' and not self.server.authenticated(token):
            return self.jout({'error': 'Login required'}, 401)
        host = self.headers.get('Host', '')
        if self.headers.get_all('Origin', []) not in ([f'http://{host}'], [f'https://{host}']):
            return self.send_error(403)
        if self.path == '/logout':
            with self.server.lock:
                self.server.sessions.pop(token, None)
            return self.redirect()
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.send_error(400)
        limit = {'/login': 1024, '/api/upload': MAX_UPLOAD_BODY_BYTES}.get(self.path, MAX_BODY_BYTES)
        if not 0 < length <= limit:
            return self.send_error(413)
        if self.path == '/login':
            if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                return self.send_error(415)
            try:
                fields = parse_qs(self.rfile.read(length).decode(), max_num_fields=2)
            except ValueError:
                return self.send_error(400)
            status, new_token = self.server.login(fields.get('password', [''])[0])
            if not new_token:
                return self.login_form(status)
            with self.server.lock:
                self.server.sessions.pop(token, None)
            return self.redirect(new_token)
        if not self.path.startswith('/api/'):
            return self.send_error(404)
        if self.headers.get_content_type() != 'application/json':
            return self.send_error(415)
        self.panel_post()
