"""Admin panel queries. Only return information meant for the browser."""
import json
from urllib.parse import urlsplit

try:
    from . import ui_buttons, ui_texts
except ImportError:
    import ui_buttons, ui_texts


class InvalidInput(ValueError):
    pass


def text(data, field, length=4096, *, optional=False):
    value = data.get(field)
    if not isinstance(value, str) or '\x00' in value or (not optional and not value.strip()):
        raise InvalidInput('Заполните обязательные поля.')
    if len(value) > length:
        raise InvalidInput(f'Превышена максимальная длина поля ({length}).')
    return value


def positive_id(data, field='id'):
    value = data.get(field)
    if type(value) is not int or not 0 < value < 2**63:
        raise InvalidInput('Выберите номинацию или номинанта.')
    return value


def label(data, length):
    return ' '.join(text(data, 'name', length).split())


def validate_media(media):
    if not media:
        return ''
    if media.startswith('/uploads/'):
        name = media[len('/uploads/'):]
        if not name or '/' in name or '\\' in name or '..' in name or any(x.isspace() for x in name):
            raise InvalidInput('Некорректный путь к загруженному фото.')
        return media
    parsed = urlsplit(media)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or any(x.isspace() for x in media):
        raise InvalidInput('Укажите полную ссылку на фото через http или https или загрузите файл.')
    return media


def state(c):
    c.execute('BEGIN')
    categories = {cat['id']: dict(cat, candidates=[], candidate_rows=[], total=0)
                  for cat in c.execute('SELECT * FROM categories ORDER BY pos,id')}
    last_rows = {}
    for pid, cid, name, style, row_idx, count in c.execute('''
            SELECT p.id,p.category_id,p.name,p.style,p.row_idx,COUNT(v.id) FROM candidates p
            LEFT JOIN votes v ON v.candidate_id=p.id AND v.category_id=p.category_id AND v.is_revoked=0
            GROUP BY p.id ORDER BY p.category_id,p.pos,p.id'''):
        categories[cid]['candidates'].append(dict(id=pid, name=name, style=style, votes=count))
        rows = categories[cid]['candidate_rows']
        if row_idx is None or cid not in last_rows or last_rows[cid] != row_idx or not rows:
            rows.append([])
        rows[-1].append(pid)
        last_rows[cid] = row_idx
        categories[cid]['total'] += count
    settings = dict(c.execute('SELECT k,v FROM settings'))
    users = c.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    texts = ui_texts.load(c)
    return dict(users=users, categories=list(categories.values()), welcome=settings['welcome'],
                welcome_media=settings.get('welcome_media', ''),
                menu_media=settings.get('menu_media', ''),
                revote=settings['revote'] == 'true', total=sum(x['total'] for x in categories.values()),
                suggest=settings.get('suggest_mode') == 'true',
                suggest_once=settings.get('suggest_once') == 'true', suggestions=suggestions(c),
                buttons=ui_buttons.load(c), button_screens=ui_buttons.catalog(),
                button_layout=ui_buttons.load_layout(c),
                texts=dict(texts), texts_disabled=sorted(texts.disabled),
                text_screens=ui_texts.catalog())


def suggestions(c):
    groups = {}
    for sid, cid, category, name in c.execute('''SELECT s.id, s.category_id, c.name, s.name
                                                FROM suggestions s
                                                JOIN categories c ON c.id=s.category_id
                                                ORDER BY c.pos, c.id, s.id'''):
        group = groups.setdefault(cid, {'id': cid, 'name': category, 'items': []})
        group['items'].append({'id': sid, 'name': name})
    return list(groups.values())


def modify(c, operation, data):
    c.execute('BEGIN IMMEDIATE')
    if operation == 'category':
        row = c.execute('''INSERT INTO categories(name,pos)
                           VALUES(?,(SELECT COALESCE(MAX(pos),-1)+1 FROM categories))''', (label(data, 80),))
        return {'ok': True, 'id': row.lastrowid}
    if operation == 'candidate':
        cid = positive_id(data)
        style = data.get('style', 'default')
        if style not in ('default', 'success', 'danger', 'primary'):
            raise InvalidInput('Выберите цвет кнопки из списка.')
        row = c.execute('''INSERT INTO candidates(category_id,name,pos,row_idx,style)
                           VALUES(?,?,
                               (SELECT COALESCE(MAX(pos),-1)+1 FROM candidates WHERE category_id=?),
                               CASE WHEN EXISTS(SELECT 1 FROM candidates
                                                WHERE category_id=? AND row_idx IS NULL)
                                    THEN NULL
                                    ELSE (SELECT COALESCE(MAX(row_idx),-1)+1 FROM candidates
                                          WHERE category_id=?) END,
                               ?)''',
                        (cid, label(data, 100), cid, cid, cid, style))
        return {'ok': True, 'id': row.lastrowid}
    if operation == 'delete_category':
        row = c.execute('DELETE FROM categories WHERE id=?', (positive_id(data),))
    elif operation == 'delete_candidate':
        row = c.execute('DELETE FROM candidates WHERE id=?', (positive_id(data),))
    elif operation == 'edit_candidate':
        name = label(data, 100) if 'name' in data else None
        style = data.get('style')
        if style is not None and style not in ('default', 'success', 'danger', 'primary'):
            raise InvalidInput('Выберите цвет кнопки из списка.')
        if name is None and style is None:
            raise InvalidInput('Нет изменений для сохранения.')
        row = c.execute('''UPDATE candidates SET name=COALESCE(?,name),style=COALESCE(?,style)
                           WHERE id=?''', (name, style, positive_id(data)))
    elif operation == 'edit_category':
        name = label(data, 80) if 'name' in data else None
        desc = text(data, 'description', optional=True).strip()
        media = validate_media(text(data, 'media', 2048, optional=True).strip())
        style = data.get('style')
        if style not in (None, 'default', 'success', 'danger', 'primary'):
            raise InvalidInput('Выберите цвет кнопки из списка.')
        row = c.execute('''UPDATE categories SET name=COALESCE(?,name),description=?,media=?,
                           style=COALESCE(?,style) WHERE id=?''', (name, desc, media, style, positive_id(data)))
    elif operation == 'welcome':
        value = text(data, 'value')
        row = c.execute("UPDATE settings SET v=? WHERE k='welcome'", (value,))
        if 'media' in data:
            media = validate_media(text(data, 'media', 2048, optional=True).strip())
            c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('welcome_media',?)", (media,))
    elif operation == 'menu_media':
        media = validate_media(text(data, 'media', 2048, optional=True).strip())
        c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('menu_media',?)", (media,))
        return {'ok': True, 'media': media}
    elif operation == 'revote':
        if type(data.get('value')) is not bool:
            raise InvalidInput('Выберите режим переголосования.')
        row = c.execute("UPDATE settings SET v=? WHERE k='revote'", ('true' if data['value'] else 'false',))
    elif operation == 'suggest':
        if type(data.get('value')) is not bool:
            raise InvalidInput('Выберите режим предложки.')
        row = c.execute("UPDATE settings SET v=? WHERE k='suggest_mode'",
                        ('true' if data['value'] else 'false',))
    elif operation == 'suggest_once':
        if type(data.get('value')) is not bool:
            raise InvalidInput('Выберите настройку повторных предложений.')
        row = c.execute("UPDATE settings SET v=? WHERE k='suggest_once'",
                        ('true' if data['value'] else 'false',))
    elif operation == 'delete_suggestion':
        row = c.execute('DELETE FROM suggestions WHERE id=?', (positive_id(data),))
    elif operation == 'buttons':
        items, text_items = data.get('buttons'), data.get('texts')
        layout = data.get('layout')
        for part in (items, text_items, layout):
            if part is not None and not isinstance(part, dict):
                raise InvalidInput('Проверьте формат данных.')
        if not items and not text_items and not layout:
            raise InvalidInput('Нет изменений для сохранения.')
        clean, clean_texts, clean_layout = [], [], []
        if items:
            if len(items) > len(ui_buttons.DEFAULTS):
                raise InvalidInput('Слишком много кнопок в одном запросе.')
            for key, item in items.items():
                if key not in ui_buttons.DEFAULTS:
                    raise InvalidInput('Неизвестная кнопка. Обновите страницу.')
                if not isinstance(item, dict):
                    raise InvalidInput('Проверьте формат данных кнопки.')
                raw, style = item.get('label'), item.get('style')
                if not isinstance(raw, str) or '\x00' in raw:
                    raise InvalidInput('Введите текст кнопки.')
                value = ' '.join(raw.split())
                if not value:
                    raise InvalidInput('Текст кнопки не может быть пустым.')
                if len(value) > ui_buttons.LABEL_LIMIT:
                    raise InvalidInput(f'Текст кнопки — не больше {ui_buttons.LABEL_LIMIT} символов.')
                if style not in ui_buttons.STYLES:
                    raise InvalidInput('Выберите цвет кнопки из списка.')
                clean.append((key, value, style))
        if layout:
            if len(layout) > len(ui_buttons.DEFAULT_LAYOUT):
                raise InvalidInput('Слишком много экранов в одном запросе.')
            for screen_id, rows in layout.items():
                try:
                    clean_layout.append((screen_id, json.dumps(
                        ui_buttons.clean_layout(screen_id, rows), ensure_ascii=False)))
                except ValueError as error:
                    raise InvalidInput(str(error)) from None
        if text_items:
            if len(text_items) > len(ui_texts.DEFAULTS):
                raise InvalidInput('Слишком много текстов в одном запросе.')
            hidden = ui_texts.load(c).disabled
            for key, item in text_items.items():
                if isinstance(item, dict):
                    if set(item) - {'value', 'enabled'}:
                        raise InvalidInput('Проверьте формат данных.')
                    value = item.get('value')
                    enabled = item.get('enabled', key not in hidden)
                    if type(enabled) is not bool:
                        raise InvalidInput('Проверьте формат данных.')
                else:
                    value, enabled = item, key not in hidden
                try:
                    clean_texts.append((key, ui_texts.check(key, value, enabled), 1 if enabled else 0))
                except ValueError as error:
                    raise InvalidInput(str(error)) from None
        c.executemany('''INSERT INTO bot_buttons(key,label,style) VALUES(?,?,?)
                         ON CONFLICT(key) DO UPDATE SET label=excluded.label,style=excluded.style''', clean)
        c.executemany('''INSERT INTO bot_layout(screen,rows) VALUES(?,?)
                         ON CONFLICT(screen) DO UPDATE SET rows=excluded.rows''', clean_layout)
        c.executemany('''INSERT INTO bot_texts(key,value,enabled) VALUES(?,?,?)
                         ON CONFLICT(key) DO UPDATE SET value=excluded.value,enabled=excluded.enabled''', clean_texts)
        texts = ui_texts.load(c)
        return {'ok': True, 'buttons': ui_buttons.load(c), 'layout': ui_buttons.load_layout(c),
                'texts': dict(texts), 'texts_disabled': sorted(texts.disabled)}
    elif operation == 'reset_buttons':
        keys = data.get('keys')
        if keys is None:
            clean = list(ui_buttons.DEFAULTS)
        elif (isinstance(keys, list) and 0 < len(keys) <= len(ui_buttons.DEFAULTS)
              and all(isinstance(key, str) for key in keys)):
            if any(key not in ui_buttons.DEFAULTS for key in keys):
                raise InvalidInput('Неизвестная кнопка. Обновите страницу.')
            clean = list(dict.fromkeys(keys))
        else:
            raise InvalidInput('Проверьте список кнопок.')
        c.executemany('DELETE FROM bot_buttons WHERE key=?', [(key,) for key in clean])
        if keys is None:
            c.execute('DELETE FROM bot_layout')
        return {'ok': True, 'buttons': ui_buttons.load(c), 'layout': ui_buttons.load_layout(c)}
    elif operation == 'reset_texts':
        keys = data.get('keys')
        if keys is None:
            clean = list(ui_texts.DEFAULTS)
        elif (isinstance(keys, list) and 0 < len(keys) <= len(ui_texts.DEFAULTS)
              and all(isinstance(key, str) for key in keys)):
            if any(key not in ui_texts.DEFAULTS for key in keys):
                raise InvalidInput('Неизвестный текст. Обновите страницу.')
            clean = list(dict.fromkeys(keys))
        else:
            raise InvalidInput('Проверьте список текстов.')
        c.executemany('DELETE FROM bot_texts WHERE key=?', [(key,) for key in clean])
        texts = ui_texts.load(c)
        return {'ok': True, 'texts': dict(texts), 'texts_disabled': sorted(texts.disabled)}
    elif operation == 'reorder':
        ids = [r[0] for r in c.execute('SELECT id FROM categories ORDER BY pos,id')]
        a, b = positive_id(data, 'a'), positive_id(data, 'b')
        if a not in ids or b not in ids:
            raise InvalidInput('Список номинаций изменился. Обновите данные.')
        dest = ids.index(b)
        ids.remove(a)
        ids.insert(dest, a)
        c.executemany('UPDATE categories SET pos=? WHERE id=?', enumerate(ids))
        return {'ok': True}
    elif operation == 'candidate_layout':
        cid = positive_id(data)
        rows = data.get('rows')
        if not isinstance(rows, list) or not rows:
            raise InvalidInput('Проверьте раскладку кнопок номинантов.')
        expected = [r[0] for r in c.execute(
            'SELECT id FROM candidates WHERE category_id=? ORDER BY pos,id', (cid,))]
        expected_set = set(expected)
        if not expected:
            raise InvalidInput('Список номинантов изменился. Обновите данные.')
        seen = []
        clean = []
        for row in rows:
            if not isinstance(row, list) or not row:
                raise InvalidInput('В каждом ряду должна быть хотя бы одна кнопка.')
            clean_row = []
            for pid in row:
                if type(pid) is not int or not 0 < pid < 2**63:
                    raise InvalidInput('Проверьте раскладку кнопок номинантов.')
                if pid in seen:
                    raise InvalidInput('Номинант встречается в раскладке дважды.')
                if pid not in expected_set:
                    raise InvalidInput('Список номинантов изменился. Обновите данные.')
                seen.append(pid)
                clean_row.append(pid)
            clean.append(clean_row)
        if set(seen) != expected_set:
            raise InvalidInput('Список номинантов изменился. Обновите данные.')
        updates = []
        order = 0
        for row_index, row in enumerate(clean):
            for pid in row:
                updates.append((row_index, order, pid, cid))
                order += 1
        c.executemany('UPDATE candidates SET row_idx=?,pos=? WHERE id=? AND category_id=?', updates)
        return {'ok': True, 'rows': clean}
    elif operation == 'reorder_candidates':
        a, b = positive_id(data, 'a'), positive_id(data, 'b')
        row_a = c.execute('SELECT category_id FROM candidates WHERE id=?', (a,)).fetchone()
        row_b = c.execute('SELECT category_id FROM candidates WHERE id=?', (b,)).fetchone()
        if not row_a or not row_b or row_a[0] != row_b[0]:
            raise InvalidInput('Список номинантов изменился. Обновите данные.')
        if a != b:
            cid = row_a[0]
            rows = []
            last_idx = None
            has_group = False
            for pid, row_idx in c.execute(
                    'SELECT id,row_idx FROM candidates WHERE category_id=? ORDER BY pos,id', (cid,)):
                if row_idx is None or not has_group or row_idx != last_idx:
                    rows.append([])
                rows[-1].append(pid)
                last_idx = row_idx
                has_group = row_idx is not None
            if any(a in row for row in rows) and any(b in row for row in rows):
                for row in rows:
                    if a in row:
                        row.remove(a)
                        break
                rows = [row for row in rows if row]
                for row in rows:
                    if b in row:
                        row.insert(row.index(b), a)
                        break
                updates = []
                order = 0
                for row_index, row in enumerate(rows):
                    for pid in row:
                        updates.append((row_index, order, pid, cid))
                        order += 1
                c.executemany('UPDATE candidates SET row_idx=?,pos=? WHERE id=? AND category_id=?', updates)
        return {'ok': True}
    else:
        raise KeyError(operation)
    if not row.rowcount:
        raise InvalidInput('Запись уже удалена. Обновите данные.')
    return {'ok': True}
