"""Telegram transport and single-message navigation in private chats."""
import http.client
import json
import mimetypes
import secrets
import threading
import time
from http.client import HTTPException
from pathlib import Path

if __package__:
    from . import ui_texts, voting
else:
    import ui_texts, voting

UPLOADS = Path(__file__).resolve().parent / 'uploads'
API_HOST = 'api.telegram.org'
SAFE_RETRY = {'getMe', 'getUpdates', 'answerCallbackQuery',
              'editMessageText', 'editMessageMedia', 'deleteMessage'}
_LOCAL = threading.local()


def _connection(timeout):
    """Return this thread's kept-alive HTTPS connection to the Bot API.

    Reusing one TLS connection avoids a fresh handshake for every button
    press; on this network new handshakes can stall for several seconds.
    """
    conn = getattr(_LOCAL, 'connection', None)
    if conn is None:
        conn = http.client.HTTPSConnection(API_HOST, timeout=timeout)
        _LOCAL.connection = conn
    else:
        conn.timeout = timeout
        if conn.sock is not None:
            conn.sock.settimeout(timeout)
    return conn


def _drop_connection(conn):
    try:
        conn.close()
    finally:
        if getattr(_LOCAL, 'connection', None) is conn:
            _LOCAL.connection = None


class TelegramError(Exception):
    def __init__(self, code, description='', retry_after=0):
        super().__init__(f'Telegram HTTP {code}')
        self.code = code
        self.description = description.lower()
        self.retry_after = retry_after


def _resolve_upload(media):
    if not isinstance(media, str) or not media.startswith('/uploads/'):
        return None
    name = media[len('/uploads/'):]
    if not name or '/' in name or '\\' in name or '..' in name:
        return None
    path = (UPLOADS / name).resolve()
    try:
        path.relative_to(UPLOADS.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


def _encode_multipart(fields, files):
    boundary = '----BotVote' + secrets.token_hex(12)
    chunks = []
    for key, value in fields.items():
        if value is None:
            continue
        encoded = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        chunks.append(
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
            f'{encoded}\r\n'.encode('utf-8')
        )
    for key, path in files.items():
        mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        chunks.append(
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="{key}"; filename="{path.name}"\r\n'
            f'Content-Type: {mime}\r\n\r\n'.encode('utf-8')
            + path.read_bytes()
            + b'\r\n'
        )
    chunks.append(f'--{boundary}--\r\n'.encode('utf-8'))
    return b''.join(chunks), f'multipart/form-data; boundary={boundary}'


def request(token, method, fields):
    if not token:
        raise RuntimeError('Токен Telegram не задан')
    files = {}
    body_fields = dict(fields)
    if 'photo' in body_fields:
        local = _resolve_upload(body_fields['photo'])
        if local:
            files['photo'] = local
            del body_fields['photo']
    if 'media' in body_fields and isinstance(body_fields['media'], dict):
        media_obj = dict(body_fields['media'])
        local = _resolve_upload(media_obj.get('media'))
        if local:
            files['photo'] = local
            media_obj['media'] = 'attach://photo'
            body_fields['media'] = media_obj
    if files:
        data, content_type = _encode_multipart(body_fields, files)
    else:
        data = json.dumps(body_fields, ensure_ascii=False).encode()
        content_type = 'application/json'
    target = '/bot' + token + '/' + method
    timeout = 40 if method == 'getUpdates' else 10
    retried = False
    while True:
        reused = getattr(_LOCAL, 'connection', None) is not None
        conn = _connection(timeout)
        try:
            conn.request('POST', target, data, {'Content-Type': content_type})
            response = conn.getresponse()
            try:
                raw = response.read()
            finally:
                response.close()
            status = response.status
            if response.will_close:
                _drop_connection(conn)
        except (OSError, HTTPException):
            _drop_connection(conn)
            if reused and not retried and method in SAFE_RETRY:
                retried = True
                continue
            raise
        break
    try:
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError
    except ValueError:
        _drop_connection(conn)
        raise TelegramError(status) from None
    if not result.get('ok'):
        raise TelegramError(result.get('error_code', status), result.get('description', ''),
                            result.get('parameters', {}).get('retry_after', 0))
    return result['result']


def answer(api, query, notice):
    payload = {'callback_query_id': query['id']}
    if notice:
        payload['text'] = notice
    try:
        api('answerCallbackQuery', **payload)
    except (TelegramError, OSError, HTTPException):
        # A callback can expire while the bot is offline. Still update the screen.
        pass


def send_view(api, uid, view):
    payload = dict(view)
    photo = payload.pop('photo', None)
    if photo:
        caption = payload.pop('text', '')
        payload.pop('link_preview_options', None)
        sent = api('sendPhoto', chat_id=uid, photo=photo, caption=caption, **payload)
        return sent['message_id']
    payload.setdefault('link_preview_options', {'is_disabled': True})
    try:
        sent = api('sendMessage', chat_id=uid, **payload)
    except TelegramError as error:
        if error.code == 400 and 'entities' in error.description and 'parse_mode' in payload:
            del payload['parse_mode']
            sent = api('sendMessage', chat_id=uid, **payload)
        else:
            raise
    return sent['message_id']


def edit(api, uid, message_id, view, *, has_photo=False):
    payload = dict(view)
    photo = payload.pop('photo', None)
    if bool(photo) != bool(has_photo):
        try:
            api('deleteMessage', chat_id=uid, message_id=message_id)
        except (TelegramError, OSError, HTTPException):
            pass
        return send_view(api, uid, view)
    if photo:
        media_obj = {'type': 'photo', 'media': photo, 'caption': payload.pop('text', '')}
        if 'parse_mode' in payload:
            media_obj['parse_mode'] = payload.pop('parse_mode')
        payload.pop('link_preview_options', None)
        try:
            api('editMessageMedia', chat_id=uid, message_id=message_id, media=media_obj, **payload)
        except TelegramError as error:
            if error.code == 400 and 'message is not modified' in error.description:
                return message_id
            if error.code == 400 and 'entities' in error.description and 'parse_mode' in media_obj:
                del media_obj['parse_mode']
                api('editMessageMedia', chat_id=uid, message_id=message_id, media=media_obj, **payload)
            else:
                raise
        return message_id
    payload.setdefault('link_preview_options', {'is_disabled': True})
    retried = False
    while True:
        try:
            api('editMessageText', chat_id=uid, message_id=message_id, **payload)
            return message_id
        except TelegramError as error:
            if error.code == 429 and not retried and 0 < error.retry_after <= 5:
                time.sleep(error.retry_after)
                retried = True
                continue
            if error.code != 400:
                raise
            if 'message is not modified' in error.description:
                return message_id
            if 'entities' in error.description and 'parse_mode' in payload:
                del payload['parse_mode']
            elif payload['link_preview_options'].get('url'):
                payload['link_preview_options'] = {'is_disabled': True}
            elif 'parse_mode' in payload:
                del payload['parse_mode']
            else:
                raise
        except (OSError, HTTPException):
            if retried:
                raise
            # Editing a specific message can be retried without duplicating it.
            retried = True


def remember(c, uid, bot_id, message_id, view):
    controls = [b['callback_data'] for row in view['reply_markup']['inline_keyboard'] for b in row]
    with c:
        c.execute('''INSERT OR REPLACE INTO bot_screens(user_id,bot_id,message_id,controls)
                     VALUES(?,?,?,?)''', (uid, bot_id, message_id, json.dumps(controls)))


def start(c, uid, bot_id, previous, api):
    view = voting.home(c)
    message_id = send_view(api, uid, view)
    remember(c, uid, bot_id, message_id, view)


def handle_update(c, update, api, bot_id):
    message = update.get('message')
    query = update.get('callback_query')
    if not message and not query:
        return
    sender = (message or query).get('from')
    if not sender or sender.get('is_bot'):
        return
    uid = str(sender['id'])
    texts = ui_texts.load(c)
    source = message or query.get('message', {})
    chat = source.get('chat', {})
    if chat.get('type', 'private') != 'private' or str(chat.get('id', uid)) != uid:
        if query:
            answer(api, query, ui_texts.fill(texts, 'notice_private'))
        return
    previous = c.execute('SELECT message_id,controls FROM bot_screens WHERE user_id=? AND bot_id=?',
                         (uid, bot_id)).fetchone()
    if message:
        with c:
            c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)', (uid,))
        raw = message.get('text', '')
        command = raw.split(maxsplit=1)
        if command and command[0].partition('@')[0] == '/start':
            with c:
                c.execute('DELETE FROM suggestion_pending WHERE user_id=? AND bot_id=?', (uid, bot_id))
            start(c, uid, bot_id, previous, api)
            return
        pending = c.execute('SELECT category_id FROM suggestion_pending WHERE user_id=? AND bot_id=?',
                            (uid, bot_id)).fetchone()
        if pending and not raw.startswith('/'):
            view, keep = voting.submit_suggestion(c, uid, pending[0], raw)
            if keep:
                row = c.execute('SELECT media FROM categories WHERE id=?', (pending[0],)).fetchone()
                has_photo = bool(row and row[0] and row[0].startswith('/uploads/'))
                message_id = (edit(api, uid, previous['message_id'], view, has_photo=has_photo)
                              if previous else send_view(api, uid, view))
            else:
                with c:
                    c.execute('DELETE FROM suggestion_pending WHERE user_id=? AND bot_id=?', (uid, bot_id))
                message_id = send_view(api, uid, view)
            remember(c, uid, bot_id, message_id, view)
        return

    message_id = source.get('message_id')
    if not message_id or (previous and previous['message_id'] != message_id):
        answer(api, query, ui_texts.fill(texts, 'notice_old_menu'))
        return
    data = query.get('data', '')
    keyboard = source.get('reply_markup', {}).get('inline_keyboard', [])
    # A queued update contains an older copy of the keyboard. Check the last
    # successfully rendered controls as well, especially when confirming a vote.
    if previous and data not in json.loads(previous['controls']) and data not in ('menu', 'home'):
        answer(api, query, ui_texts.fill(texts, 'notice_changed'))
        return
    if not previous and data.startswith('ok:'):
        view, notice = voting.menu(c, uid), ui_texts.fill(texts, 'notice_stale')
    else:
        with c:
            c.execute('DELETE FROM suggestion_pending WHERE user_id=? AND bot_id=?', (uid, bot_id))
        view, notice = voting.navigate(c, uid, data, keyboard, bot_id)
    answer(api, query, notice)
    # The message in a queued update may differ from the actual screen.
    # Telegram treats a repeated identical edit as a harmless no-op.
    has_photo = bool(source.get('photo'))
    new_message_id = edit(api, uid, message_id, view, has_photo=has_photo)
    remember(c, uid, bot_id, new_message_id, view)
