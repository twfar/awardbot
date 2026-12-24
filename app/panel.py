"""Admin panel queries. Only return information meant for the browser."""
from urllib.parse import urlsplit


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
    categories = {cat['id']: dict(cat, candidates=[], total=0, skipped=0)
                  for cat in c.execute('SELECT * FROM categories ORDER BY pos,id')}
    for pid, cid, name, count in c.execute('''
            SELECT p.id,p.category_id,p.name,COUNT(v.id) FROM candidates p
            LEFT JOIN votes v ON v.candidate_id=p.id AND v.category_id=p.category_id AND v.is_revoked=0
            GROUP BY p.id ORDER BY p.id'''):
        categories[cid]['candidates'].append(dict(id=pid, name=name, votes=count))
        categories[cid]['total'] += count
    for cid, count in c.execute('''SELECT category_id,COUNT(*) FROM votes
                                   WHERE is_revoked=0 AND candidate_id IS NULL GROUP BY category_id'''):
        categories[cid]['skipped'] = count
    settings = dict(c.execute('SELECT k,v FROM settings'))
    users = c.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    return dict(users=users, categories=list(categories.values()), welcome=settings['welcome'],
                welcome_media=settings.get('welcome_media', ''),
                revote=settings['revote'] == 'true', total=sum(x['total'] for x in categories.values()))


def modify(c, operation, data):
    c.execute('BEGIN IMMEDIATE')
    if operation == 'category':
        row = c.execute('''INSERT INTO categories(name,pos)
                           VALUES(?,(SELECT COALESCE(MAX(pos),-1)+1 FROM categories))''', (label(data, 80),))
        return {'ok': True, 'id': row.lastrowid}
    if operation == 'candidate':
        row = c.execute('INSERT INTO candidates(category_id,name) VALUES(?,?)',
                        (positive_id(data), label(data, 100)))
        return {'ok': True, 'id': row.lastrowid}
    if operation == 'delete_category':
        row = c.execute('DELETE FROM categories WHERE id=?', (positive_id(data),))
    elif operation == 'delete_candidate':
        row = c.execute('DELETE FROM candidates WHERE id=?', (positive_id(data),))
    elif operation == 'edit_candidate':
        row = c.execute('UPDATE candidates SET name=? WHERE id=?', (label(data, 100), positive_id(data)))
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
    elif operation == 'revote':
        if type(data.get('value')) is not bool:
            raise InvalidInput('Выберите режим переголосования.')
        row = c.execute("UPDATE settings SET v=? WHERE k='revote'", ('true' if data['value'] else 'false',))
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
    else:
        raise KeyError(operation)
    if not row.rowcount:
        raise InvalidInput('Запись уже удалена. Обновите данные.')
    return {'ok': True}
