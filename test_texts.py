import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from app import access, run, storage, telegram_bot, ui_buttons, ui_texts, voting

CUSTOM_TEXTS = {
    'menu_title': 'Награди',
    'menu_progress': 'Готово: {done}/{total}',
    'pager': ' · стр. {page}/{pages}',
    'menu_empty': 'Список пуст.',
    'desc_voted': '✓ Вы выбрали {name}',
    'desc_locked': 'Изменение закрыто.',
    'ballot_title': 'Ваш кандидат',
    'ballot_empty': 'Никого нет',
    'ballot_current': 'Сейчас: {name}',
    'ballot_pick': 'Отмечен: {name}',
    'suggest_prompt': 'Кого предложить в «{category}»?',
    'suggest_sent': 'Заявка принята',
    'notice_voted': 'Голос принят',
    'notice_suggest_empty': 'Напишите имя',
    'notice_suggest_too_long': 'Слишком длинно',
}


class TextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for module, name in [(run, 'DB'), (access, 'AUTH')]:
            p = patch.object(module, name, Path(tmp.name) / name)
            p.start()
            self.addCleanup(p.stop)
        run.init()
        run.init()
        with closing(run.db()) as c, c:
            self.cid = c.execute(
                "INSERT INTO categories(name,pos,style) VALUES('Первая',0,'primary')").lastrowid
            for i in range(2, 13):
                c.execute('INSERT INTO categories(name,pos) VALUES(?,?)', (f'Категория {i}', i - 1))
            c.executemany('INSERT INTO candidates(category_id,name) VALUES(?,?)',
                          [(self.cid, f'Номинант {i:02d}') for i in range(1, 13)])
        run.init()
        self.server = run.AdminServer(0, run.H)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.cookie = self.request('/login', {'password': 'admin1234'}, status=303)

    def request(self, path, data=None, status=200):
        port = self.server.server_port
        with closing(HTTPConnection('127.0.0.1', port, timeout=10)) as client:
            login = path == '/login'
            body = urlencode(data) if login else json.dumps(data) if data is not None else None
            client.request('POST' if body else 'GET', path, body, {
                'Origin': f'http://127.0.0.1:{port}', 'Cookie': getattr(self, 'cookie', ''),
                'Content-Type': 'application/x-www-form-urlencoded' if login else 'application/json'})
            response = client.getresponse()
            content = response.read().decode()
            self.assertEqual(response.status, status, content[:200])
            if login:
                return response.getheader('Set-Cookie').split(';')[0]
            return json.loads(content) if path.startswith('/api/') else content

    def post(self, operation, data, status=200):
        return self.request('/api/' + operation, data, status)

    def state(self):
        return self.request('/api/state')

    def save(self, texts, status=200):
        return self.post('buttons', {'texts': texts}, status)

    def test_catalog_defaults_and_assets(self):
        state = self.state()
        self.assertEqual(state['texts'], ui_texts.DEFAULTS)
        self.assertEqual(state['texts_disabled'], [])
        screens = state['text_screens']
        self.assertEqual([screen['id'] for screen in screens],
                         ['menu', 'description', 'ballot', 'notices'])
        keys = [item['key'] for screen in screens for item in screen['items']]
        self.assertEqual(set(keys), set(ui_texts.DEFAULTS))
        self.assertEqual(len(keys), len(set(keys)))
        notices = screens[3]
        self.assertEqual(notices['title'], 'Уведомления')
        self.assertEqual(notices['icon'], 'bell')
        self.assertTrue(notices['note'] and notices['texts_title'])
        self.assertEqual(set(item['key'] for item in notices['items']),
                         {key for key in ui_texts.DEFAULTS if key.startswith('notice_')})
        for screen in screens:
            self.assertTrue(screen['note'] and screen['variant'] and screen['texts_title'])
            for item in screen['items']:
                self.assertTrue(item['title'] and item['hint'])
                self.assertGreater(item['limit'], 0)
                self.assertEqual(item['default'], ui_texts.DEFAULTS[item['key']])
                self.assertTrue(item['variant'])
                self.assertEqual([entry['name'] for entry in item['variables']],
                                 list(ui_texts.INFO[item['key']][2]))
                for entry in item['variables']:
                    self.assertTrue(entry['label'])
        # The editor tab set is the union of button screens and text groups.
        self.assertEqual({screen['id'] for screen in state['button_screens']},
                         {'home', 'menu', 'description', 'ballot'})
        self.assertEqual(state['suggest'], False)
        self.assertEqual(state['suggestions'], [])
        html = self.request('/')
        self.assertIn('Кнопки и тексты', html)
        self.assertIn('id="screenTabs"', html)
        self.assertIn('href="#suggestions"', html)
        self.assertIn('id="suggest"', html)
        self.assertIn('id="suggestOnce"', html)
        self.assertIn('id="suggestGroups"', html)
        self.assertNotIn('id="suggestTop"', html)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_texts').fetchone()[0],
                             len(ui_texts.DEFAULTS))

    def test_validation_and_errors(self):
        cases = [
            {'texts': {}},
            {'texts': 'x'},
            {'texts': ['menu_title']},
            {'texts': {'unknown': 'X'}},
            {'texts': {'menu_title': 5}},
            {'texts': {'menu_title': '   '}},
            {'texts': {'menu_title': 'x' * 65}},
            {'texts': {'menu_progress': 'Прогресс'}},
            {'texts': {'menu_progress': 'Пройдено {done} из {n}'}},
            {'texts': {'menu_progress': 'Пройдено {done!r} из {total}'}},
            {'texts': {'menu_progress': 'Пройдено {done} из total}'}},
            {'texts': {'menu_progress': 'Пройдено {done} {{из}} {total}'}},
            {'texts': {f'k{i}': 'X' for i in range(len(ui_texts.DEFAULTS) + 1)}},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                result = self.save(payload, 400)
                self.assertIsInstance(result.get('error'), str)
                self.assertTrue(result['error'])
        for payload in ({'keys': 'menu_title'}, {'keys': []}, {'keys': ['unknown']},
                        {'keys': [None]}, {'keys': 'все'}):
            with self.subTest(payload=payload):
                result = self.post('reset_texts', payload, 400)
                self.assertTrue(result['error'])
        self.assertEqual(self.state()['texts'], ui_texts.DEFAULTS)
        # A valid custom progress keeps both required variables.
        saved = self.save({'menu_progress': 'Готово: {done}/{total}'})
        self.assertEqual(saved['texts']['menu_progress'], 'Готово: {done}/{total}')
        self.assertEqual(saved['texts']['menu_title'], ui_texts.DEFAULTS['menu_title'])
        # Savebar-style empty button payload is still rejected.
        self.post('buttons', {}, 400)

    def test_update_renders_texts_and_survives_restart(self):
        self.save(CUSTOM_TEXTS)
        expected = dict(ui_texts.DEFAULTS, **CUSTOM_TEXTS)
        self.assertEqual(self.state()['texts'], expected)
        with closing(run.db()) as c:
            texts = ui_texts.load(c)

            menu = voting.menu(c, 'guest')
            self.assertIn('Награди', menu['text'])
            self.assertIn('Готово: 0/12', menu['text'])
            paged = voting.menu(c, 'guest', page=1)
            self.assertIn('стр. 2/2', paged['text'])

            self.assertEqual(voting.choose(c, 'guest', 'v', 1), 'Голос принят')
            menu = voting.menu(c, 'guest')
            self.assertIn('Готово: 1/12', menu['text'])
            rows = menu['reply_markup']['inline_keyboard']
            self.assertEqual((rows[0][0]['text'], rows[0][0]['style']), ('✓ Первая', 'success'))

            cat = c.execute('SELECT * FROM categories WHERE id=?', (self.cid,)).fetchone()
            locked = voting.description(cat, 'Номинант 01', True, texts=texts)
            self.assertIn('✓ Вы выбрали Номинант 01', locked['text'])
            self.assertIn('Изменение закрыто.', locked['text'])

            # navigate() loads texts itself, including the notices it returns.
            view, notice = voting.navigate(c, 'guest', f'c:{self.cid}', rows)
            self.assertEqual(notice, '')
            self.assertIn('✓ Вы выбрали Номинант 01', view['text'])
            self.assertIn('Изменение закрыто.', view['text'])
            self.assertEqual(voting.navigate(c, 'guest', 'c:999', rows)[1], 'Номинация недоступна')
            # An unknown action with a fresh user falls through to the stale notice;
            # a locked user would legitimately see the description again instead.
            self.assertEqual(voting.navigate(c, 'guest3', 'z:1', rows)[1], 'Откройте номинацию заново')

            ballot = voting.ballot(c, 'guest', self.cid, 0, 1,
                                   category_name='Первая', current='Номинант 01', texts=texts)
            self.assertIn('Ваш кандидат', ballot['text'])
            self.assertIn('Сейчас: Номинант 01', ballot['text'])
            self.assertIn('Отмечен: ', ballot['text'])

            # Proposal mode texts render prompt, validation errors, and notices.
            with c:
                c.execute("UPDATE settings SET v='true' WHERE k='suggest_mode'")
            desc = voting.navigate(c, 'guest', f'c:{self.cid}', rows)[0]
            self.assertEqual(desc['reply_markup']['inline_keyboard'][0][0]['callback_data'],
                             f'sg:{self.cid}')
            prompt, notice = voting.navigate(c, 'guest', f'sg:{self.cid}',
                                             desc['reply_markup']['inline_keyboard'], bot_id='1')
            self.assertEqual(notice, '')
            self.assertEqual(prompt['text'], 'Кого предложить в «Первая»?')
            view, keep = voting.submit_suggestion(c, 'guest', self.cid, '   ')
            self.assertTrue(keep)
            self.assertIn('Напишите имя', view['text'])
            view, keep = voting.submit_suggestion(c, 'guest', self.cid, 'И' * 101)
            self.assertTrue(keep)
            self.assertIn('Слишком длинно', view['text'])
            view, keep = voting.submit_suggestion(c, 'guest', self.cid, '  Анна  ')
            self.assertFalse(keep)
            self.assertEqual(view['text'], 'Заявка принята')
            self.assertEqual(view['reply_markup']['inline_keyboard'][0][0]['callback_data'], 'menu')
            with c:
                c.execute("UPDATE settings SET v='false' WHERE k='suggest_mode'")

        # Values survive a restart and invalid rows fall back to defaults.
        run.init()
        self.assertEqual(self.state()['texts'], expected)
        with closing(run.db()) as c:
            c.execute("UPDATE bot_texts SET value='без переменных' WHERE key='menu_progress'")
            c.commit()
            self.assertEqual(ui_texts.load(c)['menu_progress'], ui_texts.DEFAULTS['menu_progress'])
            self.assertEqual(ui_texts.load(c)['menu_title'], expected['menu_title'])

    def test_menu_empty_text(self):
        self.save({'menu_empty': 'Список пуст.'})
        with closing(run.db()) as c, c:
            for row in c.execute('SELECT id FROM categories'):
                c.execute('DELETE FROM categories WHERE id=?', (row[0],))
        with closing(run.db()) as c:
            menu = voting.menu(c, 'guest')
            self.assertIn('Список пуст.', menu['text'])
            rows = menu['reply_markup']['inline_keyboard']
            self.assertEqual([b['callback_data'] for row in rows for b in row], ['home'])

    def test_reset_and_combined_save(self):
        self.save(CUSTOM_TEXTS)
        single = self.post('reset_texts', {'keys': ['menu_title', 'menu_title']})
        self.assertEqual(single['texts']['menu_title'], ui_texts.DEFAULTS['menu_title'])
        self.assertEqual(single['texts']['menu_progress'], CUSTOM_TEXTS['menu_progress'])
        with closing(run.db()) as c:
            self.assertIsNone(c.execute("SELECT 1 FROM bot_texts WHERE key='menu_title'").fetchone())
            self.assertIsNotNone(c.execute("SELECT 1 FROM bot_texts WHERE key='menu_progress'").fetchone())

        combined = self.post('buttons', {
            'buttons': {'home_open': {'label': 'К номинациям', 'style': 'primary'}},
            'texts': {'menu_title': 'Награды'}})
        self.assertEqual(combined['buttons']['home_open'],
                         {'label': 'К номинациям', 'style': 'primary'})
        self.assertEqual(combined['texts']['menu_title'], 'Награды')
        self.assertEqual(combined['texts']['menu_progress'], CUSTOM_TEXTS['menu_progress'])

        reset = self.post('reset_texts', {})
        self.assertEqual(reset['texts'], ui_texts.DEFAULTS)
        self.assertEqual(self.state()['texts'], ui_texts.DEFAULTS)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_texts').fetchone()[0], 0)
        # A restart reseeds the defaults, as it does for buttons.
        run.init()
        self.assertEqual(self.state()['texts'], ui_texts.DEFAULTS)

    def test_disable_texts_api_and_validation(self):
        saved = self.save({'menu_title': {'value': 'Награди', 'enabled': False}})
        self.assertEqual(saved['texts']['menu_title'], 'Награди')
        self.assertEqual(saved['texts_disabled'], ['menu_title'])
        self.assertEqual(self.state()['texts_disabled'], ['menu_title'])
        # A plain string keeps the current disabled state.
        saved = self.save({'menu_title': 'Новое меню'})
        self.assertEqual(saved['texts']['menu_title'], 'Новое меню')
        self.assertEqual(saved['texts_disabled'], ['menu_title'])
        # Disabled texts may be empty and omit required variables; the limit still applies.
        saved = self.save({'menu_progress': {'value': 'Без переменных', 'enabled': False},
                           'menu_empty': {'value': '', 'enabled': False}})
        self.assertEqual(saved['texts']['menu_progress'], 'Без переменных')
        self.assertEqual(saved['texts']['menu_empty'], '')
        self.assertEqual(saved['texts_disabled'], ['menu_empty', 'menu_progress', 'menu_title'])
        for payload in (
            {'menu_title': {'value': '', 'enabled': True}},
            {'menu_title': {'value': 'x' * 65, 'enabled': False}},
            {'menu_title': {'value': None, 'enabled': False}},
            {'menu_title': {'value': 42, 'enabled': False}},
            {'menu_title': {'value': 'X', 'enabled': 'false'}},
            {'menu_title': {'value': 'X', 'enabled': 0}},
            {'menu_title': {'value': 'X', 'extra': 1}},
            {'menu_title': {'enabled': False}},
        ):
            with self.subTest(payload=payload):
                result = self.save(payload, 400)
                self.assertTrue(result['error'])
        # Re-enabling requires a valid text again.
        result = self.save({'menu_progress': {'value': 'Без переменных', 'enabled': True}}, 400)
        self.assertIn('{done}', result['error'])
        self.assertEqual(self.state()['texts_disabled'], ['menu_empty', 'menu_progress', 'menu_title'])
        # Reset returns the disabled state to the default as well.
        reset = self.post('reset_texts', {'keys': ['menu_title']})
        self.assertEqual(reset['texts']['menu_title'], ui_texts.DEFAULTS['menu_title'])
        self.assertNotIn('menu_title', reset['texts_disabled'])
        self.assertIn('menu_progress', reset['texts_disabled'])
        with closing(run.db()) as c:
            self.assertEqual(ui_texts.load(c).disabled, {'menu_empty', 'menu_progress'})
        reset = self.post('reset_texts', {})
        self.assertEqual(reset['texts_disabled'], [])
        self.assertEqual(reset['texts'], ui_texts.DEFAULTS)
        self.assertEqual(self.state()['texts_disabled'], [])

    def test_disabled_texts_are_omitted_from_bot_views(self):
        self.save({
            'menu_title': {'value': 'Награди', 'enabled': False},
            'menu_progress': {'value': ui_texts.DEFAULTS['menu_progress'], 'enabled': False},
            'pager': {'value': ui_texts.DEFAULTS['pager'], 'enabled': False},
            'notice_voted': {'value': 'Голос принят', 'enabled': False},
            'notice_stale': {'value': 'Экран устарел', 'enabled': False},
            'notice_category_gone': {'value': 'Номинация недоступна', 'enabled': False},
            'desc_voted': {'value': '✓ Вы выбрали {name}', 'enabled': False},
            'desc_locked': {'value': 'Изменение закрыто.', 'enabled': False},
            'ballot_title': {'value': 'Ваш кандидат', 'enabled': False},
            'ballot_current': {'value': 'Сейчас: {name}', 'enabled': False},
        })
        with closing(run.db()) as c:
            texts = ui_texts.load(c)
            self.assertIsInstance(texts, dict)
            self.assertEqual(texts['menu_title'], 'Награди')
            self.assertEqual(texts.disabled, {'menu_title', 'menu_progress', 'pager',
                                              'notice_voted',
                                              'notice_stale', 'notice_category_gone',
                                              'desc_voted', 'desc_locked',
                                              'ballot_title', 'ballot_current'})
            self.assertEqual(ui_texts.fill(texts, 'menu_title'), '')
            self.assertEqual(ui_texts.fill(texts, 'ballot_title'), '')
            self.assertEqual(voting.menu(c, 'guest')['text'], '\u200b')
            self.assertEqual(voting.choose(c, 'guest', 'v', 1), '')
            self.assertEqual(voting.navigate(c, 'guest', 'c:999', [])[1], '')
            self.assertEqual(voting.navigate(c, 'guest', 'z:1', [])[1], '')
            cat = c.execute('SELECT * FROM categories WHERE id=?', (self.cid,)).fetchone()
            desc = voting.description(cat, 'Номинант 01', True, texts=texts)
            self.assertEqual(desc['text'], 'Первая')
            ballot = voting.ballot(c, 'guest', self.cid, 0, 0, category_name='Первая',
                                   current='Номинант 01', texts=texts)
            self.assertEqual(ballot['text'], 'Первая')
        # An empty notice is omitted from answerCallbackQuery instead of sending empty text.
        calls = []
        telegram_bot.answer(lambda method, **fields: calls.append((method, fields)),
                            {'id': 'q'}, '')
        self.assertEqual(calls, [('answerCallbackQuery', {'callback_query_id': 'q'})])
        telegram_bot.answer(lambda method, **fields: calls.append((method, fields)),
                            {'id': 'q'}, 'Готово')
        self.assertEqual(calls[-1], ('answerCallbackQuery', {'callback_query_id': 'q', 'text': 'Готово'}))
        with closing(run.db()) as c:
            api_calls = []

            def fake_api(method, **fields):
                api_calls.append((method, fields))
                return {'message_id': 5} if method == 'editMessageText' else True

            update = {'callback_query': {
                'from': {'id': 42}, 'id': 'q', 'data': 'z:1',
                'message': {'message_id': 5, 'chat': {'id': 42, 'type': 'private'},
                            'reply_markup': {'inline_keyboard': [[
                                {'text': 'Меню', 'callback_data': 'menu'}]]}}}}
            with patch.object(run, 'api', fake_api):
                run.handle_update(c, update)
            answers = [fields for method, fields in api_calls if method == 'answerCallbackQuery']
            self.assertEqual(answers, [{'callback_query_id': 'q'}])
            self.assertEqual([method for method, _ in api_calls],
                             ['answerCallbackQuery', 'editMessageText'])
        # Re-enabling brings the saved text back without a restart.
        saved = self.save({'menu_title': {'value': 'Награди', 'enabled': True}})
        self.assertNotIn('menu_title', saved['texts_disabled'])
        with closing(run.db()) as c:
            self.assertEqual(voting.menu(c, 'guest')['text'], 'Награди')

    def test_only_locked_line_shows_when_current_vote_text_is_disabled(self):
        self.save({'desc_voted': {'value': ui_texts.DEFAULTS['desc_voted'], 'enabled': False}})
        with closing(run.db()) as c:
            cat = c.execute('SELECT * FROM categories WHERE id=?', (self.cid,)).fetchone()
            view = voting.description(cat, 'Номинант 01', True, texts=ui_texts.load(c))
        self.assertTrue(view['text'].startswith('Первая\n\n'))
        self.assertIn('Переголосование закрыто.', view['text'])
        self.assertNotIn('✓', view['text'])

    def test_old_database_migration_keeps_texts_enabled(self):
        old = Path(run.DB).parent / 'legacy.sqlite3'
        with closing(sqlite3.connect(old)) as c, c:
            c.execute('CREATE TABLE bot_texts (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            c.execute("INSERT INTO bot_texts VALUES('menu_title','Старое меню')")
        with closing(sqlite3.connect(old)) as c:
            self.assertNotIn('enabled', {r[1] for r in c.execute('PRAGMA table_info(bot_texts)')})
            storage.initialize(c)
            self.assertIn('enabled', {r[1] for r in c.execute('PRAGMA table_info(bot_texts)')})
            row = c.execute("SELECT value,enabled FROM bot_texts WHERE key='menu_title'").fetchone()
            self.assertEqual(tuple(row), ('Старое меню', 1))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_texts').fetchone()[0],
                             len(ui_texts.DEFAULTS))
            texts = ui_texts.load(c)
            self.assertEqual(texts['menu_title'], 'Старое меню')
            self.assertEqual(texts.disabled, set())
            # Running the migration again is harmless and keeps the saved value.
            storage.initialize(c)
            self.assertEqual(c.execute("SELECT value FROM bot_texts WHERE key='menu_title'").fetchone()[0],
                             'Старое меню')

    def test_suggestion_once_toggle_and_delete_api(self):
        self.assertTrue(self.state()['suggest_once'])
        self.assertEqual(self.post('suggest_once', {'value': False}), {'ok': True})
        self.assertFalse(self.state()['suggest_once'])
        for payload in ({}, {'value': 1}, {'value': 'false'}):
            result = self.post('suggest_once', payload, 400)
            self.assertTrue(result['error'])
        with closing(run.db()) as c, c:
            sid = c.execute('''INSERT INTO suggestions(user_id,category_id,name,name_key)
                               VALUES('u',?,?,?)''', (self.cid, 'Анна', 'анна')).lastrowid
        self.assertEqual(self.state()['suggestions'], [
            {'id': self.cid, 'name': 'Первая', 'items': [{'id': sid, 'name': 'Анна'}]}])
        self.assertEqual(self.post('delete_suggestion', {'id': sid}), {'ok': True})
        self.assertEqual(self.state()['suggestions'], [])
        for payload in ({'id': sid}, {'id': 'x'}, {}):
            result = self.post('delete_suggestion', payload, 400)
            self.assertTrue(result['error'])

    def test_failed_text_rolls_back_buttons(self):
        result = self.post('buttons', {
            'buttons': {'home_open': {'label': 'Кнопка', 'style': 'primary'}},
            'texts': {'menu_title': 'x' * 65}}, 400)
        self.assertTrue(result['error'])
        state = self.state()
        self.assertEqual(state['buttons']['home_open'], ui_buttons.DEFAULTS['home_open'])
        self.assertEqual(state['texts'], ui_texts.DEFAULTS)


if __name__ == '__main__':
    unittest.main()
