"""SQLite schema and transactional upgrades for the voting bot."""

CATEGORIES = """CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    pos INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    media TEXT NOT NULL DEFAULT '',
    style TEXT NOT NULL DEFAULT 'default' CHECK(style IN ('default','primary','success','danger'))
)"""
CANDIDATES = """CREATE TABLE candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    name TEXT NOT NULL
)"""
VOTES = """CREATE TABLE votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    candidate_id INTEGER REFERENCES candidates(id) ON DELETE CASCADE,
    created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE CHECK(is_revoked IN (0,1))
)"""


def upgrade(c, name, ddl, defaults):
    """Keep IDs referenced by old Telegram buttons. Deleted IDs must never be reused."""
    schema = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    if schema is None:
        c.execute(ddl)
        return
    fields = {r[1] for r in c.execute(f'PRAGMA table_info({name})')}
    if 'AUTOINCREMENT' in schema[0].upper() and fields.issuperset(defaults):
        return
    # All names and expressions here are schema constants, never form values.
    tmp = f'new_{name}'
    c.execute(ddl.replace(f'CREATE TABLE {name}', f'CREATE TABLE {tmp}', 1))
    columns = [r[1] for r in c.execute(f'PRAGMA table_info({tmp})')]
    if fields.difference(columns):
        raise RuntimeError(f'Неизвестные поля в {name}. Исходная база сохранена.')
    expressions = []
    for key in columns:
        if key not in fields:
            expressions.append(defaults[key])
        elif key in defaults and defaults[key] != 'NULL':
            expressions.append(f'COALESCE({key},{defaults[key]})')
        else:
            expressions.append(key)
    c.execute(f"INSERT INTO {tmp} ({','.join(columns)}) SELECT {','.join(expressions)} FROM {name}")
    c.execute(f'DROP TABLE {name}')
    c.execute(f'ALTER TABLE {tmp} RENAME TO {name}')


def initialize(c):
    # SQLite requires disabling cascades before rebuilding referenced tables.
    # Run the consistency check inside the same transaction, before committing.
    c.execute('PRAGMA foreign_keys=OFF')
    try:
        with c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)')
            c.executemany('INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)', [
                ('welcome', 'Добро пожаловать на премию!'), ('welcome_media', ''), ('revote', 'false')])
            c.execute('CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY)')
            upgrade(c, 'categories', CATEGORIES, {
                'pos': '0', 'description': "''", 'media': "''", 'style': "'default'"})
            upgrade(c, 'candidates', CANDIDATES, {})
            # Votes predating timestamp support must stay undated.
            upgrade(c, 'votes', VOTES, {'id':'NULL', 'created_at':'NULL', 'is_revoked':'0'})
            c.execute('CREATE INDEX IF NOT EXISTS candidate_list ON candidates(category_id,id)')
            c.execute('CREATE UNIQUE INDEX IF NOT EXISTS active_choice ON votes(user_id,category_id) WHERE is_revoked=0')
            c.execute('CREATE INDEX IF NOT EXISTS active_totals ON votes(candidate_id,category_id) WHERE is_revoked=0')
            for key in ('category_id', 'candidate_id'):
                c.execute(f'CREATE INDEX IF NOT EXISTS votes_{key}_time ON votes({key},created_at)')
            c.execute('''CREATE TABLE IF NOT EXISTS bot_screens (
                user_id TEXT NOT NULL, bot_id TEXT NOT NULL, message_id INTEGER NOT NULL,
                controls TEXT NOT NULL, PRIMARY KEY(user_id,bot_id))''')
            if c.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('Нарушены связи между голосами и номинациями. Обновление отменено.')
    finally:
        c.execute('PRAGMA foreign_keys=ON')
