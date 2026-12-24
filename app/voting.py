"""Voting transactions, Telegram views and hourly reports."""
import hashlib
import html
import random
import re
from datetime import datetime, timezone

PAGE_SIZE = 10
_TAG_RE = re.compile(r'<(/?)(b|i|u|strong|em|ins)\s*>', re.IGNORECASE)
_TAG_MAP = {'b': 'b', 'strong': 'b', 'i': 'i', 'em': 'i', 'u': 'u', 'ins': 'u'}


def format_html(text):
    """Normalize b/i/u tags, balance nesting, and escape stray HTML for Telegram."""
    if not text:
        return ''
    out = []
    stack = []
    pos = 0
    for match in _TAG_RE.finditer(text):
        out.append(html.escape(text[pos:match.start()], quote=False))
        closing, raw_tag = match.group(1), match.group(2).lower()
        tag = _TAG_MAP[raw_tag]
        if not closing:
            if tag not in stack:
                stack.append(tag)
                out.append(f'<{tag}>')
        else:
            if tag in stack:
                while stack:
                    open_tag = stack.pop()
                    out.append(f'</{open_tag}>')
                    if open_tag == tag:
                        break
        pos = match.end()
    out.append(html.escape(text[pos:], quote=False))
    while stack:
        out.append(f'</{stack.pop()}>')
    return ''.join(out)


def revote_enabled(c):
    return c.execute("SELECT v FROM settings WHERE k='revote'").fetchone()[0] == 'true'


def choose(c, uid, action, target, category=None):
    """Recheck eligibility under the write lock, even for an old confirmation."""
    with c:
        c.execute('BEGIN IMMEDIATE')
        if action == 's':
            row = c.execute('SELECT id FROM categories WHERE id=?', (target,)).fetchone()
            pid = None
        elif action == 'v':
            row = c.execute('SELECT category_id FROM candidates WHERE id=?', (target,)).fetchone()
            pid = target
        else:
            raise ValueError('Неизвестное действие')
        if not row or (category is not None and row[0] != category):
            return 'Выбор больше недоступен'
        cid = row[0]
        old = c.execute('''SELECT id,candidate_id FROM votes
                           WHERE user_id=? AND category_id=? AND is_revoked=0''', (uid, cid)).fetchone()
        if old:
            if old[1] is not None and (pid is None or pid == old[1] or not revote_enabled(c)):
                return 'Вы уже голосовали в этой номинации'
            if old[1] is None and pid is None:
                return 'Номинация уже пропущена'
            c.execute('UPDATE votes SET is_revoked=1 WHERE id=?', (old[0],))
        c.execute('INSERT INTO votes(user_id,category_id,candidate_id) VALUES(?,?,?)', (uid, cid, pid))
        return 'Номинация пропущена' if pid is None else 'Ваш голос учтён'


def button(text, data, style='default'):
    result = dict(text=text, callback_data=data)
    if style != 'default':
        result['style'] = style
    return result


def screen(text, rows, **options):
    return dict(text=text, reply_markup={'inline_keyboard': rows}, **options)


def home(c):
    settings = dict(c.execute("SELECT k,v FROM settings WHERE k IN ('welcome','welcome_media')"))
    welcome = settings.get('welcome', '')
    media = settings.get('welcome_media', '')
    options = {'parse_mode': 'HTML'}
    if media:
        if media.startswith('/uploads/'):
            options['photo'] = media
        else:
            options['link_preview_options'] = dict(url=media, prefer_large_media=True, show_above_text=True)
    return screen(format_html(welcome), [[button('Перейти к номинациям', 'menu')]], **options)


def page_info(total, page):
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    return page, pages, slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)


def arrows(page, pages, callback):
    return [button(label, callback(i)) for i, label in [(page-1, '← Назад'), (page+1, 'Далее →')]
            if 0 <= i < pages]


def menu(c, uid, message='Номинации', *, focus=None, page=0):
    items = c.execute('''SELECT c.id,c.name,c.style,v.id,v.candidate_id
        FROM categories c LEFT JOIN votes v ON v.category_id=c.id AND v.user_id=? AND v.is_revoked=0
        ORDER BY c.pos,c.id''', (uid,)).fetchall()
    done = sum(item[3] is not None for item in items)
    if focus is not None:
        page = next((i // PAGE_SIZE for i, item in enumerate(items) if item[0] == focus), 0)
    page, pages, visible = page_info(len(items), page)
    rows = []
    for cid, name, style, vid, pid in items[visible]:
        if pid is not None:
            name, style = '✓ ' + name, 'success'
        elif vid is not None:
            name = '↷ ' + name
        rows.append([button(name, f'c:{cid}', style)])
    if pages > 1:
        message += f' · {page+1} из {pages}'
        rows.append(arrows(page, pages, lambda i: f'm:{i}'))
    rows.append([button('← Главное меню', 'home')])
    progress = f'Пройдено {done} из {len(items)}' if items else 'Номинации пока не добавлены.'
    return screen(f'{message}\n\n{progress}', rows)


def description(cat, current=None, locked=False):
    options = {}
    text = format_html(cat['description']) if cat['description'] else cat['name']
    if cat['description']:
        options['parse_mode'] = 'HTML'
    if cat['media']:
        if cat['media'].startswith('/uploads/'):
            options['photo'] = cat['media']
        else:
            options['link_preview_options'] = dict(url=cat['media'], prefer_large_media=True, show_above_text=True)
    cid = cat['id']
    rows = []
    if current:
        name = html.escape(current) if cat['description'] else current
        status = f'✓ Ваш голос — {name}'
        if locked:
            status += '\nПереголосование закрыто.'
        if len(text) + len(status) + 2 <= 4096:
            text += '\n\n' + status
        else:
            rows.append([button('✓ ' + current, f'back:{cid}', 'success')])
    if not locked:
        rows.append([button('Изменить выбор' if current else 'Голосовать', f'p:{cid}:0', 'primary')])
    if not current:
        rows.append([button('Пропустить', f's:{cid}')])
    rows.append([button('← К номинациям', f'back:{cid}')])
    return screen(text, rows, **options)


def ballot(c, uid, cid, page=0, selected=0, *, category_name='', current=None):
    people = c.execute('SELECT id,name FROM candidates WHERE category_id=? ORDER BY id', (cid,)).fetchall()
    random.Random(f'{uid}_{cid}').shuffle(people)
    page, pages, visible = page_info(len(people), page)
    names = dict(people)
    if selected not in names:
        selected = 0
    rows = []
    for pid, name in people[visible]:
        data = f'v:{cid}:{page}:{pid}'
        rows.append([button('✓ ' + name, data, 'success') if pid == selected else button(name, data)])
    title = 'Выберите номинанта' if people else 'Пока нет номинантов'
    if category_name:
        title = f'{category_name}\n\n{title}'
    if pages > 1:
        title += f' · {page+1} из {pages}'
        rows.append(arrows(page, pages, lambda i: f'p:{cid}:{i}:{selected}'))
    if current:
        title += '\n\nСейчас ваш голос — ' + current
    else:
        rows.append([button('Пропустить', f's:{cid}')])
    rows.append([button('← К номинациям', f'back:{cid}')])
    if selected:
        title += '\n\nВаш выбор — ' + names[selected]
        rows.append([button('Подтвердить выбор', f'ok:{cid}:{selected}', 'primary')])
    return screen(title, rows)


def navigate(c, uid, data, keyboard):
    if data == 'home':
        return home(c), ''
    if data == 'menu':
        return menu(c, uid), ''
    action, *parts = data.split(':')
    if not parts or any(not p.isascii() or not p.isdigit() or len(p) > 18 for p in parts):
        return menu(c, uid), 'Откройте номинацию заново'
    cid, *args = map(int, parts)
    if action == 'm':
        return menu(c, uid, page=cid), ''
    if action == 'back':
        return menu(c, uid, focus=cid), ''
    cat = c.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not cat:
        return menu(c, uid), 'Номинация недоступна'
    if action in ('s', 'ok'):
        if len(args) != int(action == 'ok') or not any(
                b.get('callback_data') == data for row in keyboard for b in row):
            return menu(c, uid, focus=cid), 'Откройте номинацию заново'
        notice = choose(c, uid, 'v', args[0], cid) if action == 'ok' else choose(c, uid, 's', cid)
        return menu(c, uid, focus=cid), notice
    vote = c.execute('''SELECT p.name FROM votes v JOIN candidates p ON p.id=v.candidate_id
                         WHERE v.user_id=? AND v.category_id=? AND v.is_revoked=0''', (uid, cid)).fetchone()
    current = vote[0] if vote else None
    locked = bool(current) and not revote_enabled(c)
    if action == 'c' or locked:
        return description(cat, current, locked), ''
    if (action == 'p' and len(args) in (1, 2)) or (action == 'v' and len(args) == 2):
        return ballot(c, uid, cid, *args, category_name=cat['name'], current=current), ''
    return menu(c, uid), 'Откройте номинацию заново'


def instant(value):
    if not isinstance(value, str):
        raise ValueError('Invalid date')
    dt = datetime.fromisoformat(value.replace('Z','+00:00'))
    if not dt.tzinfo or dt.microsecond % 1000:
        raise ValueError('Expected date with timezone and millisecond precision')
    return dt.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')


def report(c, data, rollback=False):
    cid, pid = data.get('category_id'), data.get('candidate_id')
    start, end = instant(data.get('from')), instant(data.get('to'))
    if start >= end or type(cid) is not int:
        raise ValueError('Invalid interval or category')
    c.execute('BEGIN IMMEDIATE' if rollback else 'BEGIN')
    category = c.execute('SELECT name FROM categories WHERE id=?',(cid,)).fetchone()
    if not category:
        raise ValueError('Unknown category')
    labels = [category[0]]
    where = 'category_id=? AND candidate_id IS NOT NULL AND is_revoked=0'
    args = [cid]
    if pid is not None:
        if type(pid) is not int:
            raise ValueError('Invalid candidate')
        person = c.execute('SELECT name FROM candidates WHERE id=? AND category_id=?',(pid,cid)).fetchone()
        if not person:
            raise ValueError('Invalid candidate')
        labels.append(person[0])
        where += ' AND candidate_id=?'
        args.append(pid)
    unknown = c.execute(f'SELECT count(*) FROM votes WHERE {where} AND created_at IS NULL',args).fetchone()[0]
    where += ' AND created_at>=? AND created_at<?'
    args.extend([start,end])
    hours = {}
    digest = hashlib.sha256(repr((args, labels)).encode())
    for vid,stamp in c.execute(f'SELECT id,created_at FROM votes WHERE {where} ORDER BY id',args):
        digest.update(f'{vid},'.encode())
        hour = stamp[:13]+':00:00Z'
        hours[hour] = hours.get(hour,0)+1
    if rollback:
        if data.get('preview') != digest.hexdigest():
            return {'error':'Список голосов изменился. Обновите график.'},409
        count = c.execute(f'UPDATE votes SET is_revoked=1 WHERE {where}',args).rowcount
        return {'revoked':count},200
    return dict(hours=hours,count=sum(hours.values()),unknown=unknown,preview=digest.hexdigest()),200
