"""Voting transactions, Telegram views and hourly reports."""
import hashlib
import html
import re
from datetime import datetime, timezone

if __package__:
    from . import ui_buttons, ui_texts
else:
    import ui_buttons, ui_texts

PAGE_SIZE = 10
SUGGESTION_LIMIT = 100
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


def compose(*parts):
    """Join non-empty paragraphs; Telegram does not accept an empty message text."""
    return '\n\n'.join(part for part in parts if part) or '\u200b'


def revote_enabled(c):
    return c.execute("SELECT v FROM settings WHERE k='revote'").fetchone()[0] == 'true'


def suggest_mode(c):
    row = c.execute("SELECT v FROM settings WHERE k='suggest_mode'").fetchone()
    return bool(row and row[0] == 'true')


def suggest_once(c):
    row = c.execute("SELECT v FROM settings WHERE k='suggest_once'").fetchone()
    return bool(row and row[0] == 'true')


def user_vote(c, uid, category_id):
    row = c.execute('''SELECT p.name FROM votes v JOIN candidates p ON p.id=v.candidate_id
                       WHERE v.user_id=? AND v.category_id=? AND v.is_revoked=0''',
                    (uid, category_id)).fetchone()
    return row[0] if row else None


def user_suggestion(c, uid, category_id):
    row = c.execute('''SELECT name FROM suggestions
                       WHERE user_id=? AND category_id=? ORDER BY id DESC LIMIT 1''',
                    (uid, category_id)).fetchone()
    return row[0] if row else None


def normalize_suggestion(value):
    if not isinstance(value, str) or '\x00' in value:
        return ''
    return ' '.join(value.split())


def choose(c, uid, action, target, category=None):
    """Recheck eligibility under the write lock, even for an old confirmation."""
    texts = ui_texts.load(c)
    with c:
        c.execute('BEGIN IMMEDIATE')
        if action != 'v':
            raise ValueError('Неизвестное действие')
        row = c.execute('SELECT category_id FROM candidates WHERE id=?', (target,)).fetchone()
        if not row or (category is not None and row[0] != category):
            return ui_texts.fill(texts, 'notice_gone')
        cid = row[0]
        old = c.execute('''SELECT id,candidate_id FROM votes
                           WHERE user_id=? AND category_id=? AND is_revoked=0''', (uid, cid)).fetchone()
        if old:
            if old[1] is not None and (target == old[1] or not revote_enabled(c)):
                return ui_texts.fill(texts, 'notice_already_voted')
            c.execute('UPDATE votes SET is_revoked=1 WHERE id=?', (old[0],))
        c.execute('INSERT INTO votes(user_id,category_id,candidate_id) VALUES(?,?,?)', (uid, cid, target))
        return ui_texts.fill(texts, 'notice_voted')


def button(text, data, style='default'):
    result = dict(text=text, callback_data=data)
    if style != 'default':
        result['style'] = style
    return result


def screen(text, rows, **options):
    return dict(text=text, reply_markup={'inline_keyboard': rows}, **options)


def media_options(media, options=None):
    options = dict(options or {})
    if media:
        if media.startswith('/uploads/'):
            options['photo'] = media
        else:
            options['link_preview_options'] = dict(url=media, prefer_large_media=True, show_above_text=True)
    return options


def layout_rows(layout, builders):
    """Render fixed buttons in the configured rows, skipping unavailable ones."""
    rows = []
    for row in layout:
        keys = [builders[key] for key in row if builders.get(key)]
        if keys:
            rows.append(keys)
    return rows


def home(c):
    cfg = ui_buttons.load(c)
    layout = ui_buttons.load_layout(c)['home']
    settings = dict(c.execute("SELECT k,v FROM settings WHERE k IN ('welcome','welcome_media')"))
    welcome = settings.get('welcome', '')
    options = media_options(settings.get('welcome_media', ''), {'parse_mode': 'HTML'})
    item = cfg['home_open']
    rows = layout_rows(layout, {'home_open': button(item['label'], 'menu', item['style'])})
    return screen(format_html(welcome), rows, **options)


def page_info(total, page):
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    return page, pages, slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)


def arrows(page, pages, callback, previous, following):
    rows = []
    if page > 0:
        rows.append(button(previous['label'], callback(page-1), previous['style']))
    if page + 1 < pages:
        rows.append(button(following['label'], callback(page+1), following['style']))
    return rows


def menu(c, uid, message=None, *, focus=None, page=0):
    cfg = ui_buttons.load(c)
    layout = ui_buttons.load_layout(c)['menu']
    texts = ui_texts.load(c)
    items = c.execute('''SELECT c.id,c.name,c.style,v.candidate_id
        FROM categories c LEFT JOIN votes v ON v.category_id=c.id AND v.user_id=? AND v.is_revoked=0
        ORDER BY c.pos,c.id''', (uid,)).fetchall()
    done = sum(item[3] is not None for item in items)
    if focus is not None:
        page = next((i // PAGE_SIZE for i, item in enumerate(items) if item[0] == focus), 0)
    page, pages, visible = page_info(len(items), page)
    heading = ui_texts.fill(texts, 'menu_title') if message is None else message
    rows = []
    for cid, name, style, pid in items[visible]:
        if pid is not None:
            name, style = '✓ ' + name, 'success'
        rows.append([button(name, f'c:{cid}', style)])
    if pages > 1:
        heading += ui_texts.fill(texts, 'pager', page=page + 1, pages=pages)
    builders = {
        'menu_prev': button(cfg['menu_prev']['label'], f'm:{page - 1}', cfg['menu_prev']['style'])
        if page > 0 else None,
        'menu_next': button(cfg['menu_next']['label'], f'm:{page + 1}', cfg['menu_next']['style'])
        if page + 1 < pages else None,
        'menu_home': button(cfg['menu_home']['label'], 'home', cfg['menu_home']['style']),
    }
    rows.extend(layout_rows(layout, builders))
    progress = (ui_texts.fill(texts, 'menu_progress', done=done, total=len(items))
                if items else ui_texts.fill(texts, 'menu_empty'))
    media = c.execute("SELECT v FROM settings WHERE k='menu_media'").fetchone()
    return screen(compose(heading, progress), rows,
                  **media_options(media[0] if media else ''))


def description(cat, current=None, locked=False, cfg=None, texts=None, suggest=False,
                suggested=None, suggest_locked=False, layout=None):
    cfg = cfg or ui_buttons.DEFAULTS
    texts = texts or ui_texts.DEFAULTS
    layout = layout or ui_buttons.DEFAULT_LAYOUT['description']
    options = {}
    text = format_html(cat['description']) if cat['description'] else cat['name']
    if cat['description']:
        options['parse_mode'] = 'HTML'
    options = media_options(cat['media'], options)
    cid = cat['id']
    rows = []
    statuses = []
    if current:
        name = html.escape(current) if cat['description'] else current
        lines = [ui_texts.fill(texts, 'desc_voted', name=name)]
        if locked:
            lines.append(ui_texts.fill(texts, 'desc_locked'))
        status = '\n'.join(part for part in lines if part)
        if status:
            statuses.append((current, status))
    if suggested:
        name = html.escape(suggested) if cat['description'] else suggested
        lines = [ui_texts.fill(texts, 'desc_suggested', name=name)]
        if suggest_locked:
            lines.append(ui_texts.fill(texts, 'desc_suggest_locked'))
        status = '\n'.join(part for part in lines if part)
        if status:
            statuses.append((suggested, status))
    for fallback, status in statuses:
        if len(text) + len(status) + 2 <= 4096:
            text += '\n\n' + status
        else:
            rows.append([button('✓ ' + fallback, f'back:{cid}', 'success')])
    builders = {
        'desc_back': button(cfg['desc_back']['label'], f'back:{cid}', cfg['desc_back']['style']),
    }
    if suggest:
        if not suggest_locked:
            item = cfg['desc_suggest']
            builders['desc_suggest'] = button(item['label'], f'sg:{cid}', item['style'])
    elif not locked:
        key = 'desc_change' if current else 'desc_vote'
        builders[key] = button(cfg[key]['label'], f'p:{cid}:0', cfg[key]['style'])
    rows.extend(layout_rows(layout, builders))
    return screen(text, rows, **options)


def suggestion_prompt(cat, cfg=None, texts=None, error='', layout=None):
    cfg = cfg or ui_buttons.DEFAULTS
    texts = texts or ui_texts.DEFAULTS
    layout = layout or ui_buttons.DEFAULT_LAYOUT['description']
    prompt = ui_texts.fill(texts, 'suggest_prompt', category=cat['name'])
    text = compose(prompt or cat['name'], error)
    options = media_options(cat['media'])
    item = cfg['desc_back']
    rows = layout_rows(layout, {
        'desc_back': button(item['label'], f'back:{cat["id"]}', item['style']),
    })
    return screen(text, rows, **options)


def suggestion_sent(cat, cfg=None, texts=None, layout=None):
    cfg = cfg or ui_buttons.DEFAULTS
    texts = texts or ui_texts.DEFAULTS
    layout = layout or ui_buttons.DEFAULT_LAYOUT['description']
    text = ui_texts.fill(texts, 'suggest_sent') or 'Предложение отправлено'
    item = cfg['suggest_back']
    rows = layout_rows(layout, {
        'suggest_back': button(item['label'], 'menu', item['style']),
    })
    return screen(text, rows)


def submit_suggestion(c, uid, category_id, value):
    """Save a typed proposal and return its screen plus whether to keep waiting for input."""
    texts = ui_texts.load(c)
    cfg = ui_buttons.load(c)
    layout = ui_buttons.load_layout(c)['description']
    cat = c.execute('SELECT * FROM categories WHERE id=?', (category_id,)).fetchone()
    if not cat:
        view = menu(c, uid)
        notice = ui_texts.fill(texts, 'notice_category_gone')
        if notice:
            view['text'] = compose(notice, view['text'])
        return view, False
    if not suggest_mode(c):
        view = menu(c, uid, focus=category_id)
        notice = ui_texts.fill(texts, 'notice_stale')
        if notice:
            view['text'] = compose(notice, view['text'])
        return view, False
    name = normalize_suggestion(value)
    if not name or len(name) > SUGGESTION_LIMIT:
        key = 'notice_suggest_empty' if not name else 'notice_suggest_too_long'
        return suggestion_prompt(cat, cfg=cfg, texts=texts,
                                 error=ui_texts.fill(texts, key), layout=layout), True
    duplicate = False
    with c:
        c.execute('BEGIN IMMEDIATE')
        if suggest_once(c) and user_suggestion(c, uid, category_id):
            duplicate = True
        else:
            c.execute('INSERT INTO suggestions(user_id,category_id,name,name_key) VALUES(?,?,?,?)',
                      (uid, category_id, name, name.casefold()))
    if duplicate:
        view = menu(c, uid, focus=category_id)
        notice = ui_texts.fill(texts, 'notice_suggest_already')
        if notice:
            view['text'] = compose(notice, view['text'])
        return view, False
    return suggestion_sent(cat, cfg=cfg, texts=texts, layout=layout), False


def page_rows(rows, page, limit=PAGE_SIZE):
    """Paginate rows of candidate buttons without splitting a row."""
    pages = []
    current = []
    count = 0
    for row in rows:
        if current and count + len(row) > limit:
            pages.append(current)
            current = []
            count = 0
        current.append(row)
        count += len(row)
    if current:
        pages.append(current)
    pages_count = max(1, len(pages))
    page = min(max(page, 0), pages_count - 1)
    return page, pages_count, (pages[page] if pages else [])


def ballot(c, uid, cid, page=0, selected=0, *, category_name='', current=None, cfg=None, texts=None,
           layout=None, media=None):
    cfg = cfg or ui_buttons.DEFAULTS
    texts = texts or ui_texts.DEFAULTS
    layout = layout or ui_buttons.DEFAULT_LAYOUT['ballot']
    if media is None:
        row = c.execute('SELECT media FROM categories WHERE id=?', (cid,)).fetchone()
        media = row[0] if row else ''
    people = c.execute('''SELECT id,name,style,row_idx FROM candidates
                          WHERE category_id=? ORDER BY pos,id''', (cid,)).fetchall()
    grouped = []
    last_idx = None
    has_group = False
    for pid, name, style, row_idx in people:
        if row_idx is None or not has_group or row_idx != last_idx:
            grouped.append([])
        grouped[-1].append((pid, name, style))
        last_idx = row_idx
        has_group = row_idx is not None
    page, pages, visible = page_rows(grouped, page)
    names = {pid: name for pid, name, *_ in people}
    if selected not in names:
        selected = 0
    rows = []
    for group in visible:
        row = []
        for pid, name, style in group:
            data = f'v:{cid}:{page}:{pid}'
            row.append(button('✓ ' + name, data, 'success') if pid == selected
                       else button(name, data, style))
        rows.append(row)
    parts = [category_name] if category_name else []
    parts.append(ui_texts.fill(texts, 'ballot_title' if people else 'ballot_empty'))
    title = compose(*parts)
    if pages > 1:
        title += ui_texts.fill(texts, 'pager', page=page + 1, pages=pages)
    if current:
        hint = ui_texts.fill(texts, 'ballot_current', name=current)
        if hint:
            title += '\n\n' + hint
    builders = {
        'ballot_prev': button(cfg['ballot_prev']['label'], f'p:{cid}:{page - 1}:{selected}',
                              cfg['ballot_prev']['style']) if page > 0 else None,
        'ballot_next': button(cfg['ballot_next']['label'], f'p:{cid}:{page + 1}:{selected}',
                              cfg['ballot_next']['style']) if page + 1 < pages else None,
        'ballot_back': button(cfg['ballot_back']['label'], f'back:{cid}', cfg['ballot_back']['style']),
        'ballot_confirm': None,
    }
    if selected:
        hint = ui_texts.fill(texts, 'ballot_pick', name=names[selected])
        if hint:
            title += '\n\n' + hint
        builders['ballot_confirm'] = button(cfg['ballot_confirm']['label'], f'ok:{cid}:{selected}',
                                            cfg['ballot_confirm']['style'])
    rows.extend(layout_rows(layout, builders))
    return screen(title, rows, **media_options(media))


def navigate(c, uid, data, keyboard, bot_id=''):
    texts = ui_texts.load(c)
    if data == 'home':
        return home(c), ''
    if data == 'menu':
        return menu(c, uid), ''
    action, *parts = data.split(':')
    if not parts or any(not p.isascii() or not p.isdigit() or len(p) > 18 for p in parts):
        return menu(c, uid), ui_texts.fill(texts, 'notice_stale')
    cid, *args = map(int, parts)
    if action == 'm':
        return menu(c, uid, page=cid), ''
    if action == 'back':
        return menu(c, uid, focus=cid), ''
    cat = c.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not cat:
        return menu(c, uid), ui_texts.fill(texts, 'notice_category_gone')
    vote = c.execute('''SELECT p.name FROM votes v JOIN candidates p ON p.id=v.candidate_id
                         WHERE v.user_id=? AND v.category_id=? AND v.is_revoked=0''', (uid, cid)).fetchone()
    current = vote[0] if vote else None
    locked = bool(current) and not revote_enabled(c)
    suggesting = suggest_mode(c)
    cfg = ui_buttons.load(c)
    layout = ui_buttons.load_layout(c)
    suggested = user_suggestion(c, uid, cid) if suggesting else None
    suggest_locked = bool(suggested) and suggest_once(c)
    if action == 'sg':
        if len(args) != 0 or not any(
                b.get('callback_data') == data for row in keyboard for b in row):
            return menu(c, uid, focus=cid), ui_texts.fill(texts, 'notice_stale')
        if not suggesting:
            return description(cat, current, locked, cfg=cfg, texts=texts,
                               layout=layout['description']), ui_texts.fill(texts, 'notice_stale')
        if suggest_locked:
            return description(cat, current, locked, cfg=cfg, texts=texts, suggest=True,
                               suggested=suggested, suggest_locked=True,
                               layout=layout['description']), ui_texts.fill(texts, 'notice_suggest_already')
        with c:
            c.execute('''INSERT INTO suggestion_pending(user_id,bot_id,category_id) VALUES(?,?,?)
                         ON CONFLICT(user_id,bot_id) DO UPDATE SET category_id=excluded.category_id''',
                      (uid, bot_id, cid))
        return suggestion_prompt(cat, cfg=cfg, texts=texts, layout=layout['description']), ''
    if suggesting and action in ('p', 'v', 'ok'):
        return description(cat, current, locked, cfg=cfg, texts=texts, suggest=True,
                           suggested=suggested, suggest_locked=suggest_locked,
                           layout=layout['description']), ui_texts.fill(texts, 'notice_stale')
    if action == 'ok':
        if len(args) != 1 or not any(
                b.get('callback_data') == data for row in keyboard for b in row):
            return menu(c, uid, focus=cid), ui_texts.fill(texts, 'notice_stale')
        notice = choose(c, uid, 'v', args[0], cid)
        return menu(c, uid, focus=cid), notice
    if action == 'c' or locked:
        return description(cat, current, locked, cfg=cfg, texts=texts, suggest=suggesting,
                           suggested=suggested, suggest_locked=suggest_locked,
                           layout=layout['description']), ''
    if (action == 'p' and len(args) in (1, 2)) or (action == 'v' and len(args) == 2):
        return ballot(c, uid, cid, *args, category_name=cat['name'], current=current,
                      cfg=cfg, texts=texts, layout=layout['ballot'], media=cat['media']), ''
    return menu(c, uid), ui_texts.fill(texts, 'notice_stale')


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
    if not c.in_transaction:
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


def restore_revoked(c, category_id, candidate_id=None, start=None, end=None, *, supersede=False):
    """Restore previously revoked votes, preserving unique active choice constraint."""
    if type(category_id) is not int:
        raise ValueError('Invalid category')
    where = 'category_id=? AND is_revoked=1 AND candidate_id IS NOT NULL'
    args = [category_id]
    if candidate_id is not None:
        if type(candidate_id) is not int:
            raise ValueError('Invalid candidate')
        where += ' AND candidate_id=?'
        args.append(candidate_id)
    if start is not None:
        where += ' AND created_at>=?'
        args.append(instant(start) if isinstance(start, str) else start)
    if end is not None:
        where += ' AND created_at<?'
        args.append(instant(end) if isinstance(end, str) else end)
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')
    rows = c.execute(f'''SELECT id, user_id, category_id, candidate_id
                        FROM votes WHERE {where} ORDER BY id''', args).fetchall()
    restored = 0
    conflicts = 0
    for vid, uid, cid, _ in rows:
        active = c.execute('SELECT id FROM votes WHERE user_id=? AND category_id=? AND is_revoked=0',
                           (uid, cid)).fetchone()
        if active:
            if not supersede:
                conflicts += 1
                continue
            c.execute('UPDATE votes SET is_revoked=1 WHERE id=?', (active[0],))
        c.execute('UPDATE votes SET is_revoked=0 WHERE id=?', (vid,))
        restored += 1
    return {'restored': restored, 'conflicts': conflicts, 'total_matched': len(rows)}

