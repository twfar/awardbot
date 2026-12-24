"""Telegram transport and single-message navigation in private chats."""
import json
import mimetypes
import secrets
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path

if __package__:
    from . import voting
else:
    import voting

UPLOADS = Path(__file__).resolve().parent / 'uploads'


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
    req = urllib.request.Request(
        'https://api.telegram.org/bot' + token + '/' + method,
        data=data,
        headers={'Content-Type': content_type},
    )
    try:
        with urllib.request.urlopen(req, timeout=40 if method == 'getUpdates' else 10) as r:
            result = json.load(r)
    except urllib.error.HTTPError as error:
        with error:
            try:
                result = json.load(error)
            except ValueError:
                raise TelegramError(error.code) from None
            result.setdefault('error_code', error.code)
    if not result.get('ok'):
        raise TelegramError(result.get('error_code', 0), result.get('description', ''),
                            result.get('parameters', {}).get('retry_after', 0))
    return result['result']


def answer(api, query, notice):
    try:
        api('answerCallbackQuery', callback_query_id=query['id'], text=notice)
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
    source = message or query.get('message', {})
    chat = source.get('chat', {})
    if chat.get('type', 'private') != 'private' or str(chat.get('id', uid)) != uid:
        if query:
            answer(api, query, 'Откройте личный чат с ботом')
        return
    previous = c.execute('SELECT message_id,controls FROM bot_screens WHERE user_id=? AND bot_id=?',
                         (uid, bot_id)).fetchone()
    if message:
        with c:
            c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)', (uid,))
        command = message.get('text', '').split(maxsplit=1)
        if command and command[0].partition('@')[0] == '/start':
            start(c, uid, bot_id, previous, api)
        return

    message_id = source.get('message_id')
    if not message_id or (previous and previous['message_id'] != message_id):
        answer(api, query, 'Это старое меню. Откройте текущее через /start.')
        return
    data = query.get('data', '')
    keyboard = source.get('reply_markup', {}).get('inline_keyboard', [])
    # A queued update contains an older copy of the keyboard. Check the last
    # successfully rendered controls as well, especially when confirming a vote.
    if previous and data not in json.loads(previous['controls']) and data not in ('menu', 'home'):
        answer(api, query, 'Экран уже изменился. Используйте текущие кнопки.')
        return
    if not previous and data.startswith(('s:', 'ok:')):
        view, notice = voting.menu(c, uid), 'Откройте номинацию заново'
    else:
        view, notice = voting.navigate(c, uid, data, keyboard)
    answer(api, query, notice)
    # The message in a queued update may differ from the actual screen.
    # Telegram treats a repeated identical edit as a harmless no-op.
    has_photo = bool(source.get('photo'))
    new_message_id = edit(api, uid, message_id, view, has_photo=has_photo)
    remember(c, uid, bot_id, new_message_id, view)
