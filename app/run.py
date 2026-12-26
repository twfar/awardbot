"""Start the local admin panel and, if configured, the Telegram bot."""
import base64
import json
import mimetypes
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import config, metrics, panel, storage, telegram_bot, voting
    from .access import AdminHandler, AdminServer
else:
    import config, metrics, panel, storage, telegram_bot, voting
    from access import AdminHandler, AdminServer


BASE = Path(__file__).resolve().parent
DB = BASE / 'votes.sqlite3'
WEB = BASE / 'web'
UPLOADS = BASE / 'uploads'
ALLOWED_IMAGE_TYPES = {
    'image/jpeg': '.jpg',
    'image/png': '.png',
    'image/webp': '.webp',
    'image/gif': '.gif',
}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
TOKEN = config.load_token()
BOT_STATUS = 'connecting' if TOKEN else 'disabled'
if TOKEN and not config.valid(TOKEN):
    BOT_STATUS = 'invalid'
TOKEN_LOCK = threading.Lock()
BOT_WAKE = threading.Event()
BROADCAST_LOCK = threading.Lock()
ASSETS = {'/': ('index.html', 'text/html'), '/panel.css': ('panel.css', 'text/css'),
          '/panel.js': ('panel.js', 'text/javascript'), '/buttons.js': ('buttons.js', 'text/javascript'),
          '/results.js': ('results.js', 'text/javascript'), '/home.js': ('home.js', 'text/javascript')}
for font in (WEB / 'fonts').glob('*.woff2'):
    ASSETS['/fonts/' + font.name] = ('fonts/' + font.name, 'font/woff2')


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c


def init():
    with closing(db()) as c:
        storage.initialize(c)


def current_token():
    with TOKEN_LOCK:
        return TOKEN


def set_token(token):
    """Apply a freshly saved token to the running bot without a restart."""
    global TOKEN, BOT_STATUS
    with TOKEN_LOCK:
        TOKEN = token
        BOT_STATUS = 'connecting' if token else 'disabled'
    BOT_WAKE.set()


def api(method, **fields):
    return telegram_bot.request(current_token(), method, fields)


def handle_update(c, update, token=None):
    token = current_token() if token is None else token
    bot_id = token.partition(':')[0] if ':' in token else ''
    telegram_bot.handle_update(c, update, api, bot_id)


def bot():
    global BOT_STATUS
    offset = 0
    delay = 2
    token = None
    while True:
        active = current_token()
        if active != token:
            token = active
            offset = 0
            delay = 2
            BOT_STATUS = 'connecting' if token else 'disabled'
        if not token:
            BOT_WAKE.wait(60)
            BOT_WAKE.clear()
            continue
        try:
            if BOT_STATUS != 'online':
                telegram_bot.request(token, 'getMe', {})
                if current_token() != token:
                    continue
                BOT_STATUS = 'online'
            updates = telegram_bot.request(token, 'getUpdates', {
                'offset': offset, 'timeout': 25,
                'allowed_updates': ['message', 'callback_query']})
            if current_token() != token:
                continue  # A token saved mid-request takes over from the next iteration.
            delay = 2
        except (telegram_bot.TelegramError, HTTPException, OSError, ValueError) as error:
            if current_token() != token:
                continue
            code = getattr(error, 'code', None)
            BOT_STATUS = {401:'invalid', 404:'invalid', 409:'conflict'}.get(code, 'offline')
            delay = max(delay, getattr(error, 'retry_after', 0), 60 if BOT_STATUS == 'invalid' else 0)
            print('Telegram:', BOT_STATUS, code or type(error).__name__, flush=True)
            BOT_WAKE.wait(delay)
            BOT_WAKE.clear()
            if current_token() == token:
                delay = min(60, delay * 2)
            continue
        for update in updates:
            offset = update['update_id'] + 1
            try:
                with closing(db()) as c:
                    handle_update(c, update, token)
            except Exception as error:
                # An unavailable chat must not block the next participant.
                # Network exception strings may include the token-bearing URL.
                print('Telegram update:', type(error).__name__, getattr(error, 'code', ''), flush=True)


def broadcast(data):
    message = panel.text(data, 'text')
    token = current_token()
    if not token or BOT_STATUS == 'invalid':
        return {'error': 'Проверьте токен Telegram в настройках.'}, 400
    if not BROADCAST_LOCK.acquire(blocking=False):
        return {'error': 'Рассылка уже выполняется.'}, 409
    try:
        with closing(db()) as c:
            ids = [r[0] for r in c.execute('SELECT id FROM users')]
        sent = 0
        for uid in ids:
            try:
                try:
                    telegram_bot.request(token, 'sendMessage', {'chat_id': uid, 'text': message})
                except telegram_bot.TelegramError as error:
                    if error.code != 429 or not 0 < error.retry_after <= 60:
                        raise
                    time.sleep(error.retry_after)
                    telegram_bot.request(token, 'sendMessage', {'chat_id': uid, 'text': message})
                sent += 1
            except telegram_bot.TelegramError as error:
                if error.code not in (400, 403):
                    break
            except (HTTPException, OSError, ValueError):
                break
        return {'sent': sent, 'total': len(ids)}, 200
    finally:
        BROADCAST_LOCK.release()


class H(AdminHandler):
    def reply(self, body, mime, status=200, token=None):
        self.send_response(status)
        if token:
            self.set_cookie(token)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def jout(self, data, status=200, token=None):
        self.reply(json.dumps(data, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status, token)

    def panel_get(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            filename, mime = ASSETS[path]
            self.reply((WEB / filename).read_bytes(), mime + ('; charset=utf-8' if mime.startswith('text/') else ''))
        elif path.startswith('/uploads/'):
            name = path[len('/uploads/'):]
            if not name or '/' in name or '\\' in name or '..' in name:
                return self.jout({'error': 'Файл не найден.'}, 404)
            target = (UPLOADS / name).resolve()
            try:
                target.relative_to(UPLOADS.resolve())
            except ValueError:
                return self.jout({'error': 'Файл не найден.'}, 404)
            if not target.is_file():
                return self.jout({'error': 'Файл не найден.'}, 404)
            mime = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
            self.reply(target.read_bytes(), mime)
        elif path == '/api/state':
            try:
                with closing(db()) as c, c:
                    result = panel.state(c)
            except sqlite3.Error:
                return self.jout({'error': 'Не удалось прочитать базу. Повторите запрос.'}, 503)
            self.jout(dict(result, configured=bool(current_token()), bot_status=BOT_STATUS))
        elif path == '/api/load':
            self.jout({'samples': metrics.monitor.snapshot(),
                       'interval': metrics.monitor.interval, 'history': metrics.monitor.history})
        else:
            self.jout({'error': 'Страница не найдена.'}, 404)

    def panel_post(self):
        operation = self.path[5:]
        try:
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if not isinstance(data, dict):
                raise panel.InvalidInput('Ожидается объект JSON.')
            if operation == 'activity':
                return self.jout({'ok': True})
            if operation == 'token':
                token = data.get('token')
                if not isinstance(token, str) or not config.valid(token.strip()):
                    raise panel.InvalidInput('Проверьте формат токена: он должен иметь вид 123456789:AAA…')
                try:
                    config.save_token(token)
                except OSError:
                    return self.jout({'error': 'Не удалось сохранить токен в .env. Проверьте доступ к файлу.'}, 503)
                set_token(token.strip())
                return self.jout({'ok': True, 'configured': True, 'bot_status': BOT_STATUS})
            if operation == 'upload':
                content_type = str(data.get('content_type', '')).lower().split(';')[0].strip()
                ext = ALLOWED_IMAGE_TYPES.get(content_type)
                if not ext:
                    raise panel.InvalidInput('Поддерживаются только изображения PNG, JPEG, WebP и GIF.')
                raw = data.get('data')
                if not isinstance(raw, str) or not raw:
                    raise panel.InvalidInput('Файл не выбран.')
                try:
                    blob = base64.b64decode(raw, validate=True)
                except ValueError:
                    raise panel.InvalidInput('Не удалось прочитать файл изображения.') from None
                if not blob or len(blob) > MAX_UPLOAD_BYTES:
                    raise panel.InvalidInput('Размер изображения должен быть не больше 5 МБ.')
                UPLOADS.mkdir(parents=True, exist_ok=True)
                filename = secrets.token_hex(16) + ext
                (UPLOADS / filename).write_bytes(blob)
                return self.jout({'media': f'/uploads/{filename}'})
            if operation == 'broadcast':
                result, status = broadcast(data)
            else:
                with closing(db()) as c, c:
                    if operation in ('hourly', 'rollback'):
                        result, status = voting.report(c, data, operation == 'rollback')
                    else:
                        result, status = panel.modify(c, operation, data), 200
        except panel.InvalidInput as error:
            return self.jout({'error': str(error)}, 400)
        except KeyError:
            return self.jout({'error': 'Операция не найдена.'}, 404)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return self.jout({'error': 'Проверьте формат введённых данных.'}, 400)
        except sqlite3.IntegrityError:
            return self.jout({'error': 'Данные изменились. Обновите страницу и повторите действие.'}, 409)
        except sqlite3.Error:
            return self.jout({'error': 'База данных недоступна. Повторите запрос.'}, 503)
        self.jout(result, status)


def main():
    init()
    port = int(os.getenv('PORT', '8000'))
    try:
        server = AdminServer(port, H)
    except OSError as error:
        raise SystemExit(f'Не удалось открыть порт {port}. Проверьте, не запущена ли уже панель.') from error
    with server:
        metrics.monitor.start()
        if BOT_STATUS == 'invalid':
            print('Проверьте формат токена. Заменить его можно в «Настройках» панели или командой python app/config.py --replace', flush=True)
        elif not TOKEN:
            print('Запущена только панель. Токен бота можно добавить в «Настройках» панели, через start.bat или python app/config.py.', flush=True)
        threading.Thread(target=bot, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
