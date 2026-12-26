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

from app import access, run, ui_buttons, voting

CUSTOM = {
    'home_open': ('  К   номинациям  ', 'danger'),
    'menu_home': ('В начало', 'primary'),
    'menu_prev': ('Назад (стр.)', 'success'),
    'menu_next': ('Вперёд (стр.)', 'danger'),
    'desc_vote': ('Выбрать', 'danger'),
    'desc_change': ('Поменять', 'success'),
    'desc_suggest': ('Предложить', 'danger'),
    'suggest_back': ('В меню', 'primary'),
    'desc_back': ('К списку', 'danger'),
    'ballot_confirm': ('Зафиксировать', 'danger'),
    'ballot_back': ('Назад в меню', 'success'),
    'ballot_prev': ('Предыдущие', 'primary'),
    'ballot_next': ('Следующие', 'success'),
}
CUSTOM_NORMALIZED = {key: {'label': ' '.join(label.split()), 'style': style}
                     for key, (label, style) in CUSTOM.items()}


def flat(keyboard):
    return [button for row in keyboard for button in row]


class ButtonTests(unittest.TestCase):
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
            c.execute('INSERT INTO votes(user_id,category_id,candidate_id,is_revoked) VALUES(?,?,?,0)',
                      ('voter', self.cid, 1))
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

    def test_defaults_catalog_and_assets(self):
        state = self.state()
        self.assertEqual(state['buttons'], ui_buttons.DEFAULTS)
        self.assertEqual(state['button_layout'], ui_buttons.DEFAULT_LAYOUT)
        screens = state['button_screens']
        self.assertEqual([screen['id'] for screen in screens], ['home', 'menu', 'description', 'ballot'])
        self.assertEqual([screen['title'] for screen in screens],
                         ['Приветствие', 'Меню номинаций', 'Номинация', 'Выбор номинанта'])
        keys = [item['key'] for screen in screens for item in screen['items']]
        self.assertEqual(set(keys), set(ui_buttons.DEFAULTS))
        for screen in screens:
            self.assertEqual(screen['layout'], ui_buttons.DEFAULT_LAYOUT[screen['id']])
        self.assertEqual(len(keys), len(set(keys)))
        for screen in screens:
            self.assertTrue(screen['note'])
            self.assertIn(screen['variant'], {v['id'] for v in (
                {'home': [{'id': 'default'}], 'menu': [{'id': 'clean'}],
                 'description': [{'id': 'fresh'}], 'ballot': [{'id': 'choose'}]})[screen['id']]})
            for item in screen['items']:
                self.assertTrue(item['title'] and item['hint'])
                self.assertEqual(item['default'], ui_buttons.DEFAULTS[item['key']])
        self.assertIsNone(screens[0]['dynamic'])
        self.assertEqual(screens[1]['dynamic']['kind'], 'categories')
        self.assertEqual(screens[1]['dynamic']['href'], '#cats')
        self.assertEqual(screens[3]['dynamic']['kind'], 'candidates')
        html = self.request('/')
        for marker in ('href="#buttons"', '/buttons.js', 'id="screenTabs"', 'id="previewBody"'):
            self.assertIn(marker, html)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_buttons').fetchone()[0],
                             len(ui_buttons.DEFAULTS))

    def test_validation_and_errors(self):
        cases = [
            ('buttons', {'buttons': {}}),
            ('buttons', {'buttons': []}),
            ('buttons', {}),
            ('buttons', {'buttons': {'unknown': {'label': 'X', 'style': 'default'}}}),
            ('buttons', {'buttons': {'home_open': 'X'}}),
            ('buttons', {'buttons': {'home_open': {'label': '   ', 'style': 'default'}}}),
            ('buttons', {'buttons': {'home_open': {'label': 'x' * 65, 'style': 'default'}}}),
            ('buttons', {'buttons': {'home_open': {'label': 'a\x00b', 'style': 'default'}}}),
            ('buttons', {'buttons': {'home_open': {'label': 5, 'style': 'default'}}}),
            ('buttons', {'buttons': {'home_open': {'label': 'ok', 'style': 'gold'}}}),
            ('buttons', {'buttons': {f'k{i}': {'label': 'ok', 'style': 'default'} for i in range(14)}}),
            ('buttons', {'layout': []}),
            ('buttons', {'layout': {}}),
            ('buttons', {'layout': {'unknown': [['home_open']]}}),
            ('buttons', {'layout': {'home': []}}),
            ('buttons', {'layout': {'home': 'home_open'}}),
            ('buttons', {'layout': {'home': [['home_open'], []]}}),
            ('buttons', {'layout': {'home': [['home_open'], 'bad']}}),
            ('buttons', {'layout': {'home': [['home_open', 'menu_home', 'desc_back']]}}),
            ('buttons', {'layout': {'home': [['home_open'], ['home_open']]}}),
            ('buttons', {'layout': {'home': [['menu_home']]}}),
            ('buttons', {'layout': {'home': [[5]]}}),
            ('buttons', {'layout': {'home': [['home_open']], 'menu': [['menu_home']], 'bad': [['home_open']]}}),
            ('reset_buttons', {'keys': 'home_open'}),
            ('reset_buttons', {'keys': []}),
            ('reset_buttons', {'keys': ['unknown']}),
            ('reset_buttons', {'keys': [None]}),
            ('reset_buttons', {'keys': ['home_open', 'unknown']}),
        ]
        for operation, payload in cases:
            with self.subTest(operation=operation, payload=payload):
                result = self.post(operation, payload, 400)
                self.assertIsInstance(result.get('error'), str)
                self.assertTrue(result['error'])
        self.assertEqual(self.state()['buttons'], ui_buttons.DEFAULTS)
        self.assertEqual(self.state()['button_layout'], ui_buttons.DEFAULT_LAYOUT)
        with closing(run.db()) as c:
            rows = dict(c.execute('SELECT key,label FROM bot_buttons'))
            self.assertTrue(all(label == ui_buttons.DEFAULTS[key]['label'] for key, label in rows.items()))
        self.assertEqual(self.post('unknown_operation', {}, 404)['error'], 'Операция не найдена.')

    def test_update_persists_and_restart_keeps_values(self):
        saved = self.post('buttons', {'buttons': {
            key: {'label': label, 'style': style} for key, (label, style) in CUSTOM.items()}})
        self.assertEqual(saved['buttons'], CUSTOM_NORMALIZED)
        self.assertEqual(self.state()['buttons'], CUSTOM_NORMALIZED)
        run.init()
        self.assertEqual(self.state()['buttons'], CUSTOM_NORMALIZED)
        with closing(run.db()) as c:
            self.assertEqual(ui_buttons.load(c), CUSTOM_NORMALIZED)
            # Invalid rows in storage fall back to defaults instead of breaking the bot.
            c.execute("UPDATE bot_buttons SET label='   ' WHERE key='home_open'")
            c.commit()
            self.assertEqual(ui_buttons.load(c)['home_open'], ui_buttons.DEFAULTS['home_open'])
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE bot_buttons SET style='gold' WHERE key='menu_home'")
            c.rollback()

    def test_bot_renders_saved_labels_and_styles(self):
        self.post('buttons', {'buttons': {
            key: {'label': label, 'style': style} for key, (label, style) in CUSTOM.items()}})
        expected = CUSTOM_NORMALIZED
        with closing(run.db()) as c:
            home = voting.home(c)
            self.assertEqual(flat(home['reply_markup']['inline_keyboard']), [
                {'text': expected['home_open']['label'], 'callback_data': 'menu',
                 'style': expected['home_open']['style']}])

            first_page = voting.menu(c, 'guest')
            rows = first_page['reply_markup']['inline_keyboard']
            self.assertEqual(len(rows[0]), 1)
            self.assertEqual((rows[10][0]['text'], rows[10][0]['style'], rows[10][0]['callback_data']),
                             (expected['menu_next']['label'], expected['menu_next']['style'], 'm:1'))
            self.assertEqual((rows[11][0]['text'], rows[11][0]['style'], rows[11][0]['callback_data']),
                             (expected['menu_home']['label'], expected['menu_home']['style'], 'home'))
            self.assertIn('· 1 из 2', first_page['text'])
            second_page = voting.menu(c, 'guest', page=1)
            rows = second_page['reply_markup']['inline_keyboard']
            self.assertEqual(len(rows), 4)
            self.assertEqual((rows[2][0]['text'], rows[2][0]['style'], rows[2][0]['callback_data']),
                             (expected['menu_prev']['label'], expected['menu_prev']['style'], 'm:0'))
            self.assertEqual(rows[3][0]['text'], expected['menu_home']['label'])
            self.assertIn('· 2 из 2', second_page['text'])

            # Fresh description and transition to the ballot use the configured buttons.
            menu_kbd = first_page['reply_markup']['inline_keyboard']
            view, notice = voting.navigate(c, 'guest', f'c:{self.cid}', menu_kbd)
            self.assertEqual(notice, '')
            rows = view['reply_markup']['inline_keyboard']
            self.assertEqual([(r[0]['text'], r[0]['style'], r[0]['callback_data']) for r in rows], [
                (expected['desc_vote']['label'], expected['desc_vote']['style'], f'p:{self.cid}:0'),
                (expected['desc_back']['label'], expected['desc_back']['style'], f'back:{self.cid}')])
            fresh = voting.navigate(c, 'guest', f'p:{self.cid}:0', rows)
            self.assertEqual(fresh[1], '')
            ballot = fresh[0]
            self.assertIn('· 1 из 2', ballot['text'])
            rows = ballot['reply_markup']['inline_keyboard']
            self.assertTrue(all(b['text'].startswith('Номинант') for row in rows[:10] for b in row))
            self.assertEqual((rows[10][0]['text'], rows[10][0]['style'], rows[10][0]['callback_data']),
                             (expected['ballot_next']['label'], expected['ballot_next']['style'],
                              f'p:{self.cid}:1:0'))
            self.assertEqual((rows[11][0]['text'], rows[11][0]['style'], rows[11][0]['callback_data']),
                             (expected['ballot_back']['label'], expected['ballot_back']['style'],
                              f'back:{self.cid}'))

            # Selecting a candidate shows the configured confirmation button.
            first_choice = rows[0][0]['callback_data']
            first_name = rows[0][0]['text']
            first_pid = int(first_choice.split(':')[-1])
            selected = voting.navigate(c, 'guest', first_choice, rows)[0]
            rows = selected['reply_markup']['inline_keyboard']
            self.assertEqual((rows[0][0]['text'], rows[0][0]['style']), ('✓ ' + first_name, 'success'))
            self.assertEqual((rows[-1][0]['text'], rows[-1][0]['style'], rows[-1][0]['callback_data']),
                             (expected['ballot_confirm']['label'], expected['ballot_confirm']['style'],
                              f'ok:{self.cid}:{first_pid}'))
            self.assertIn('Ваш выбор — ' + first_name, selected['text'])

            # Confirmation saves the vote and returns to the menu with a green category.
            after, notice = voting.navigate(c, 'guest', rows[-1][0]['callback_data'], rows)
            self.assertEqual(notice, 'Ваш голос учтён')
            menu_rows = after['reply_markup']['inline_keyboard']
            self.assertEqual((menu_rows[0][0]['text'], menu_rows[0][0]['style']),
                             ('✓ Первая', 'success'))
            self.assertIn('Пройдено 1 из 12', after['text'])

            # With revote disabled the description is locked; only the configured back button remains.
            locked = voting.navigate(c, 'guest', f'c:{self.cid}', menu_rows)[0]
            rows = locked['reply_markup']['inline_keyboard']
            self.assertEqual([(r[0]['text'], r[0]['style'], r[0]['callback_data']) for r in rows], [
                (expected['desc_back']['label'], expected['desc_back']['style'], f'back:{self.cid}')])
            self.assertIn('✓ Ваш голос — ' + first_name, locked['text'])
            self.assertIn('Переголосование закрыто.', locked['text'])

            # Proposal mode replaces the vote button on the description screen only.
            c.execute("UPDATE settings SET v='true' WHERE k='suggest_mode'")
            c.commit()
            suggest_view = voting.navigate(c, 'guest', f'c:{self.cid}', menu_rows)[0]
            rows = suggest_view['reply_markup']['inline_keyboard']
            self.assertEqual([(r[0]['text'], r[0]['style'], r[0]['callback_data']) for r in rows], [
                (expected['desc_suggest']['label'], expected['desc_suggest']['style'], f'sg:{self.cid}'),
                (expected['desc_back']['label'], expected['desc_back']['style'], f'back:{self.cid}')])
            self.assertIn('✓ Ваш голос — ' + first_name, suggest_view['text'])
            prompt, notice = voting.navigate(c, 'guest', f'sg:{self.cid}', rows)
            self.assertEqual(notice, '')
            self.assertIn('Напишите, кого вы предлагаете', prompt['text'])
            self.assertEqual([(r[0]['text'], r[0]['callback_data']) for r in
                              prompt['reply_markup']['inline_keyboard']],
                             [(expected['desc_back']['label'], f'back:{self.cid}')])
            sent, keep = voting.submit_suggestion(c, 'guest', self.cid, 'Номинант')
            self.assertFalse(keep)
            self.assertEqual(sent['text'], 'Предложение отправлено')
            rows = sent['reply_markup']['inline_keyboard']
            self.assertEqual([(r[0]['text'], r[0]['style'], r[0]['callback_data']) for r in rows], [
                (expected['suggest_back']['label'], expected['suggest_back']['style'], 'menu')])
            stale, notice = voting.navigate(c, 'guest', f'p:{self.cid}:0', rows)
            self.assertTrue(notice)
            self.assertNotIn('ballot_confirm', str(stale))
            c.execute("UPDATE settings SET v='false' WHERE k='suggest_mode'")
            c.commit()

            c.execute("UPDATE settings SET v='true' WHERE k='revote'")
            c.commit()
            change_view = voting.navigate(c, 'guest', f'c:{self.cid}', menu_rows)[0]
            rows = change_view['reply_markup']['inline_keyboard']
            self.assertEqual([(r[0]['text'], r[0]['style'], r[0]['callback_data']) for r in rows], [
                (expected['desc_change']['label'], expected['desc_change']['style'], f'p:{self.cid}:0'),
                (expected['desc_back']['label'], expected['desc_back']['style'], f'back:{self.cid}')])
            paged = voting.navigate(c, 'guest', f'p:{self.cid}:1', rows)[0]
            self.assertIn('· 2 из 2', paged['text'])
            self.assertIn('Сейчас ваш голос — ' + first_name, paged['text'])
            rows = paged['reply_markup']['inline_keyboard']
            self.assertEqual(len(rows), 4)
            self.assertEqual([r[0]['callback_data'].split(':')[:3] for r in rows[:2]],
                             [[ 'v', str(self.cid), '1'], ['v', str(self.cid), '1']])
            self.assertEqual((rows[2][0]['text'], rows[2][0]['style'], rows[2][0]['callback_data']),
                             (expected['ballot_prev']['label'], expected['ballot_prev']['style'],
                              f'p:{self.cid}:0:0'))
            self.assertEqual((rows[3][0]['text'], rows[3][0]['style'], rows[3][0]['callback_data']),
                             (expected['ballot_back']['label'], expected['ballot_back']['style'],
                              f'back:{self.cid}'))
            self.assertFalse(any(b['callback_data'].startswith('s:') for b in flat(rows)))
            self.assertNotIn(expected['ballot_confirm']['label'], [b['text'] for b in flat(rows)])

            # Voting for another candidate is available and keeps the configured confirmation button.
            second_choice = rows[1][0]['callback_data']
            second_name = rows[1][0]['text']
            picked = voting.navigate(c, 'guest', second_choice, rows)[0]
            rows = picked['reply_markup']['inline_keyboard']
            self.assertEqual((rows[1][0]['text'], rows[1][0]['style']), ('✓ ' + second_name, 'success'))
            self.assertEqual((rows[-1][0]['text'], rows[-1][0]['style']),
                             (expected['ballot_confirm']['label'], expected['ballot_confirm']['style']))
            self.assertIn('Сейчас ваш голос — ' + first_name, picked['text'])
            self.assertIn('Ваш выбор — ' + second_name, picked['text'])

    def test_button_layout_persists_and_renders(self):
        layout = {
            'home': [['home_open']],
            'menu': [['menu_next', 'menu_home'], ['menu_prev']],
            'description': [['desc_vote', 'desc_back'], ['desc_change'],
                            ['desc_suggest'], ['suggest_back']],
            'ballot': [['ballot_confirm', 'ballot_back'],
                       ['ballot_prev'], ['ballot_next']],
        }
        saved = self.post('buttons', {'layout': layout})
        self.assertTrue(saved['ok'])
        self.assertEqual(saved['layout'], layout)
        self.assertEqual(self.state()['button_layout'], layout)
        run.init()
        self.assertEqual(self.state()['button_layout'], layout)
        with closing(run.db()) as c:
            home = voting.home(c)
            self.assertEqual(len(home['reply_markup']['inline_keyboard']), 1)

            menu = voting.menu(c, 'guest')
            rows = menu['reply_markup']['inline_keyboard']
            self.assertEqual([b['callback_data'] for b in rows[10]], ['m:1', 'home'])
            second = voting.menu(c, 'guest', page=1)['reply_markup']['inline_keyboard']
            self.assertEqual([b['callback_data'] for b in second[2]], ['home'])
            self.assertEqual([b['callback_data'] for b in second[3]], ['m:0'])
            self.assertEqual(len(second), 4)

            menu_kbd = menu['reply_markup']['inline_keyboard']
            description, notice = voting.navigate(c, 'guest', f'c:{self.cid}', menu_kbd)
            self.assertEqual(notice, '')
            rows = description['reply_markup']['inline_keyboard']
            self.assertEqual([[b['callback_data'] for b in row] for row in rows],
                             [[f'p:{self.cid}:0', f'back:{self.cid}']])

            ballot, notice = voting.navigate(c, 'guest', f'p:{self.cid}:0', rows)
            self.assertEqual(notice, '')
            rows = ballot['reply_markup']['inline_keyboard']
            choice = rows[0][0]['callback_data']
            selected, notice = voting.navigate(c, 'guest', choice, rows)
            self.assertEqual(notice, '')
            rows = selected['reply_markup']['inline_keyboard']
            self.assertTrue(rows[10][0]['callback_data'].startswith(f'ok:{self.cid}:'))
            self.assertEqual([b['callback_data'] for b in rows[10][1:]],
                             [f'back:{self.cid}'])
            self.assertEqual([b['callback_data'][:2] for b in rows[11]], ['p:'])

            # Corrupt saved layouts fall back to defaults per screen.
            c.execute("UPDATE bot_layout SET rows='not json' WHERE screen='menu'")
            c.execute("UPDATE bot_layout SET rows='[[\"home_open\",\"menu_home\"]]' WHERE screen='home'")
            c.commit()
            self.assertEqual(ui_buttons.load_layout(c)['menu'], ui_buttons.DEFAULT_LAYOUT['menu'])
            self.assertEqual(ui_buttons.load_layout(c)['home'], ui_buttons.DEFAULT_LAYOUT['home'])

        # Resetting one button keeps the layout; a full reset drops custom layouts.
        single = self.post('reset_buttons', {'keys': ['home_open']})
        self.assertEqual(single['layout']['description'], layout['description'])
        reset = self.post('reset_buttons', {})
        self.assertEqual(reset['layout'], ui_buttons.DEFAULT_LAYOUT)
        self.assertEqual(self.state()['button_layout'], ui_buttons.DEFAULT_LAYOUT)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_layout').fetchone()[0], 0)

    def test_nomination_media_on_ballot(self):
        with closing(run.db()) as c, c:
            c.execute("UPDATE categories SET media='/uploads/photo.jpg' WHERE id=?", (self.cid,))
        with closing(run.db()) as c:
            ballot = voting.ballot(c, 'guest', self.cid)
            self.assertEqual(ballot['photo'], '/uploads/photo.jpg')
            self.assertNotIn('link_preview_options', ballot)
            with c:
                c.execute("UPDATE categories SET media='https://example.org/photo.jpg' WHERE id=?",
                          (self.cid,))
            ballot = voting.ballot(c, 'guest', self.cid)
            self.assertNotIn('photo', ballot)
            self.assertEqual(ballot['link_preview_options']['url'],
                             'https://example.org/photo.jpg')
            view, notice = voting.navigate(
                c, 'guest', f'p:{self.cid}:0',
                [[{'callback_data': f'p:{self.cid}:0'}]])
            self.assertEqual(notice, '')
            self.assertEqual(view['link_preview_options']['url'],
                             'https://example.org/photo.jpg')

    def test_menu_media_in_state_and_menu(self):
        self.assertEqual(self.state()['menu_media'], '')
        result = self.post('menu_media', {'media': '/uploads/menu.jpg'})
        self.assertEqual(result, {'ok': True, 'media': '/uploads/menu.jpg'})
        self.assertEqual(self.state()['menu_media'], '/uploads/menu.jpg')
        with closing(run.db()) as c:
            menu = voting.menu(c, 'guest')
            self.assertEqual(menu['photo'], '/uploads/menu.jpg')
            self.assertNotIn('link_preview_options', menu)

        self.post('menu_media', {'media': 'https://example.org/menu.jpg'})
        with closing(run.db()) as c:
            menu = voting.menu(c, 'guest')
            self.assertNotIn('photo', menu)
            self.assertEqual(menu['link_preview_options']['url'],
                             'https://example.org/menu.jpg')

        self.assertEqual(self.post('menu_media', {'media': ''}), {'ok': True, 'media': ''})
        self.post('menu_media', {'media': 'ftp://example.org/menu.jpg'}, 400)
        self.assertEqual(self.state()['menu_media'], '')
        with closing(run.db()) as c:
            menu = voting.menu(c, 'guest')
            self.assertNotIn('photo', menu)
            self.assertNotIn('link_preview_options', menu)

    def test_candidate_style_and_reordering(self):
        created = self.post('candidate', {'id': self.cid, 'name': 'Новый номинант', 'style': 'primary'})
        new_id = created['id']
        candidates = self.state()['categories'][0]['candidates']
        self.assertEqual(candidates[-1],
                         {'id': new_id, 'name': 'Новый номинант', 'style': 'primary', 'votes': 0})

        self.post('edit_candidate', {'id': new_id, 'name': 'Обновлённый', 'style': 'danger'})
        candidates = self.state()['categories'][0]['candidates']
        self.assertEqual(candidates[-1]['name'], 'Обновлённый')
        self.assertEqual(candidates[-1]['style'], 'danger')
        self.post('edit_candidate', {'id': new_id, 'style': 'gold'}, 400)
        self.post('candidate', {'id': self.cid, 'name': 'Без цвета', 'style': 'gold'}, 400)
        self.assertEqual(len(self.state()['categories'][0]['candidates']), len(candidates))

        first_id = candidates[0]['id']
        self.post('reorder_candidates', {'a': new_id, 'b': first_id})
        reordered = self.state()['categories'][0]['candidates']
        self.assertEqual(reordered[0]['id'], new_id)
        self.assertEqual(reordered[1]['id'], first_id)
        with closing(run.db()) as c:
            ballot = voting.ballot(c, 'guest', self.cid)
            choice = [item for row in ballot['reply_markup']['inline_keyboard']
                      for item in row if item['callback_data'].startswith('v:')]
            self.assertEqual(choice[0]['text'], 'Обновлённый')
            self.assertEqual(choice[0]['style'], 'danger')

        other = self.post('category', {'name': 'Другая номинация'})
        foreign = self.post('candidate', {'id': other['id'], 'name': 'Чужой'})
        self.post('reorder_candidates', {'a': new_id, 'b': foreign['id']}, 400)

    def test_candidate_rows_layout_and_ballot_rows(self):
        initial = self.state()['categories'][0]
        ids = [person['id'] for person in initial['candidates']]
        layout = [
            [ids[0], ids[1], ids[2]],
            [ids[3]],
            [ids[4], ids[5], ids[6]],
            [ids[7], ids[8], ids[9]],
            [ids[10], ids[11]],
        ]
        self.assertEqual(self.post('candidate_layout', {'id': self.cid, 'rows': layout}),
                         {'ok': True, 'rows': layout})
        category = self.state()['categories'][0]
        self.assertEqual(category['candidate_rows'], layout)
        self.assertEqual([person['id'] for person in category['candidates']],
                         [pid for row in layout for pid in row])

        with closing(run.db()) as c:
            ballot = voting.ballot(c, 'guest', self.cid, page=0)
            self.assertIn('· 1 из 2', ballot['text'])
            candidate_rows = [[item['callback_data'] for item in row if item['callback_data'].startswith('v:')]
                              for row in ballot['reply_markup']['inline_keyboard']]
            candidate_rows = [row for row in candidate_rows if row]
            self.assertEqual(candidate_rows, [
                [f'v:{self.cid}:0:{pid}' for pid in layout[0]],
                [f'v:{self.cid}:0:{ids[3]}'],
                [f'v:{self.cid}:0:{pid}' for pid in layout[2]],
                [f'v:{self.cid}:0:{pid}' for pid in layout[3]],
            ])
            second = voting.ballot(c, 'guest', self.cid, page=1)
            self.assertIn('· 2 из 2', second['text'])
            second_rows = [[item['callback_data'] for item in row if item['callback_data'].startswith('v:')]
                           for row in second['reply_markup']['inline_keyboard']]
            self.assertEqual([row for row in second_rows if row], [
                [f'v:{self.cid}:1:{pid}' for pid in layout[4]],
            ])

            selected = voting.ballot(c, 'guest', self.cid, page=0, selected=ids[1])
            top = selected['reply_markup']['inline_keyboard'][0]
            self.assertEqual([(item['text'], item.get('style', 'default')) for item in top], [
                ('Номинант 01', 'default'), ('✓ Номинант 02', 'success'), ('Номинант 03', 'default'),
            ])

        bad_layouts = [
            [],
            [[]],
            [[ids[0]], [ids[0]]],
            [[ids[0]]],
            [[ids[0], 999999]],
            [['bad']],
            [[True]],
        ]
        for rows in bad_layouts:
            with self.subTest(rows=rows):
                self.post('candidate_layout', {'id': self.cid, 'rows': rows}, 400)
        self.assertEqual(self.state()['categories'][0]['candidate_rows'], layout)
        self.post('candidate_layout', {'id': self.cid, 'rows': layout}, 200)

        # Legacy reorder moves the candidate into the target row and keeps rows valid.
        self.post('reorder_candidates', {'a': ids[1], 'b': ids[4]})
        category = self.state()['categories'][0]
        self.assertEqual(category['candidate_rows'], [
            [ids[0], ids[2]],
            [ids[3]],
            [ids[1], ids[4], ids[5], ids[6]],
            [ids[7], ids[8], ids[9]],
            [ids[10], ids[11]],
        ])

        created = self.post('candidate', {'id': self.cid, 'name': 'Новый', 'style': 'primary'})
        category = self.state()['categories'][0]
        self.assertEqual(category['candidate_rows'][-1], [created['id']])
        self.assertEqual(category['candidates'][-1]['id'], created['id'])
        self.assertEqual(category['candidates'][-1]['style'], 'primary')

    def test_layout_allows_unlimited_buttons_per_row(self):
        row = ['desc_vote', 'desc_change', 'desc_suggest', 'suggest_back', 'desc_back']
        self.assertEqual(ui_buttons.clean_layout('description', [row]), [row])
        layout = {'menu': [['menu_prev', 'menu_next', 'menu_home']]}
        saved = self.post('buttons', {'layout': layout})
        self.assertEqual(saved['layout']['menu'], layout['menu'])
        self.assertEqual(self.state()['button_layout']['menu'], layout['menu'])
        with closing(run.db()) as c:
            page0 = voting.menu(c, 'guest', page=0)['reply_markup']['inline_keyboard']
            self.assertEqual([b['callback_data'] for b in page0[-1]], ['m:1', 'home'])
            page1 = voting.menu(c, 'guest', page=1)['reply_markup']['inline_keyboard']
            self.assertEqual([b['callback_data'] for b in page1[-1]], ['m:0', 'home'])

    def test_label_limit_and_reset(self):
        label64 = 'Я' * 64
        self.assertEqual(self.post('buttons', {'buttons': {
            'home_open': {'label': label64, 'style': 'success'},
            'menu_home': {'label': 'Меню', 'style': 'primary'},
            'menu_next': {'label': 'Дальше', 'style': 'danger'}}})['buttons']['home_open'],
            {'label': label64, 'style': 'success'})
        self.post('buttons', {'buttons': {'home_open': {'label': 'Я' * 65, 'style': 'success'}}}, 400)
        self.assertEqual(self.state()['buttons']['home_open']['label'], label64)

        single = self.post('reset_buttons', {'keys': ['home_open', 'home_open']})
        self.assertEqual(single['buttons']['home_open'], ui_buttons.DEFAULTS['home_open'])
        self.assertEqual(single['buttons']['menu_home'], {'label': 'Меню', 'style': 'primary'})
        self.assertEqual(single['buttons']['menu_next'], {'label': 'Дальше', 'style': 'danger'})
        with closing(run.db()) as c:
            self.assertIsNone(c.execute("SELECT 1 FROM bot_buttons WHERE key='home_open'").fetchone())
            self.assertIsNotNone(c.execute("SELECT 1 FROM bot_buttons WHERE key='menu_home'").fetchone())
            self.assertEqual(voting.home(c)['reply_markup']['inline_keyboard'][0][0],
                             {'text': 'Перейти к номинациям', 'callback_data': 'menu'})

        reset = self.post('reset_buttons', {})
        self.assertEqual(reset['buttons'], ui_buttons.DEFAULTS)
        self.assertEqual(self.state()['buttons'], ui_buttons.DEFAULTS)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_buttons').fetchone()[0], 0)
            self.assertEqual(voting.menu(c, 'guest')['reply_markup']['inline_keyboard'][-1][0]['text'],
                             '← Главное меню')
        # A restart reseeds the defaults and keeps the bot working after a reset.
        run.init()
        self.assertEqual(self.state()['buttons'], ui_buttons.DEFAULTS)
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM bot_buttons').fetchone()[0],
                             len(ui_buttons.DEFAULTS))


if __name__ == '__main__':
    unittest.main()
