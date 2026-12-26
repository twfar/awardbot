"""Private Telegram flow without a real chat, credentials or network."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import run, voting, panel
from app.telegram_bot import TelegramError


class Chat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for field, value in [('DB', Path(tmp.name) / 'test.db'), ('TOKEN', '1:test'), ('api', self.api)]:
            p = patch.object(run, field, value)
            p.start()
            self.addCleanup(p.stop)
        run.init()
        self.uid = '42'
        self.source = None
        self.sent = 0
        self.notices = []
        self.edits = 0
        with closing(run.db()) as c, c:
            c.execute("INSERT INTO categories(name,description) VALUES ('Category','<b>Hello</b>')")
            c.executemany('INSERT INTO candidates(category_id,name) VALUES(1,?)', [('A',),('B & C',)])
        self.start()

    def api(self, method, **data):
        if method == 'answerCallbackQuery':
            self.notices.append(data.get('text', ''))
            return True
        if method == 'sendMessage':
            self.sent += 1
            self.source = {'chat': {'id': 42, 'type': 'private'}, 'message_id': self.sent}
        else:
            self.assertEqual(method, 'editMessageText')
            if not self.source:
                raise TelegramError(400, 'Bad Request: message to edit not found')
            self.assertEqual(data['message_id'], self.source['message_id'])
            self.edits += 1
            if self.source['text'] == data['text'] and self.source['reply_markup'] == data['reply_markup']:
                raise TelegramError(400, 'Bad Request: message is not modified')
        self.source.update(data)
        return deepcopy(self.source)

    def start(self):
        with closing(run.db()) as c:
            run.handle_update(c, {'message': {'from': {'id':42}, 'text':'/start'}})

    def controls(self):
        return [b['callback_data'] for row in self.source['reply_markup']['inline_keyboard'] for b in row]

    def click(self, data, source=None):
        with closing(run.db()) as c:
            run.handle_update(c, {'callback_query': {'from':{'id':42}, 'id':'x',
                              'message':deepcopy(source or self.source), 'data':data}})

    def active(self):
        with closing(run.db()) as c:
            return [row[0] for row in c.execute('SELECT candidate_id FROM votes WHERE is_revoked=0')]

    def test_restart_and_deleted_message(self):
        self.click('menu')
        old = deepcopy(self.source)
        run.init()
        self.start()
        self.assertEqual(self.sent, 2)
        self.assertEqual(self.controls(), ['menu'])
        self.click('c:1', old)
        self.assertIn('старое', self.notices[-1])
        self.assertEqual(self.controls(), ['menu'])
        self.start()
        self.assertEqual(self.sent, 3)
        self.assertEqual(self.controls(), ['menu'])
        self.source = None
        self.start()
        self.assertEqual(self.sent, 4)
        self.click('c:1', old)
        self.assertIn('старое', self.notices[-1])
        self.assertEqual(self.controls(), ['menu'])
        with patch.object(run,'api',side_effect=TelegramError(503)) as api:
            with self.assertRaises(TelegramError):
                self.start()
            self.assertEqual(api.call_count,1)
            self.assertEqual(api.call_args.args[0],'sendMessage')

    def test_rapid_taps_lock_and_revote(self):
        for data in ['menu','c:1','p:1:0','v:1:0:1']:
            self.click(data)
        old = deepcopy(self.source)
        self.click('v:1:0:2')
        self.click('ok:1:1', old)
        self.assertEqual(self.active(), [])
        self.assertIn('ok:1:2', self.controls())
        confirmed = deepcopy(self.source)
        self.click('ok:1:2')
        self.click('ok:1:2', confirmed)
        self.assertEqual(self.active(), [2])
        self.click('c:1')
        self.assertIn('B &amp; C', self.source['text'])
        self.assertEqual(self.controls(), ['back:1'])
        with closing(run.db()) as c, c:
            panel.modify(c, 'revote', {'value': True})
        self.click('back:1')
        self.click('c:1')
        self.assertFalse(any(control.startswith('s:') for control in self.controls()))
        self.click('p:1:0')
        self.click('v:1:0:1')
        self.assertEqual(self.active(), [2])
        self.click('ok:1:1')
        self.assertEqual(self.active(), [1])
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM votes WHERE is_revoked=1').fetchone()[0], 1)
        self.assertEqual(self.sent, 1)

    def test_vote_and_return_to_same_page(self):
        with closing(run.db()) as c, c:
            c.executemany('INSERT INTO categories(name) VALUES(?)', [(str(i),) for i in range(2,14)])
            c.execute("INSERT INTO candidates(category_id,name) VALUES(11,'Eleven')")
        for data in ['menu','m:1','c:11','p:11:0','v:11:0:3','ok:11:3']:
            self.click(data)
        self.assertEqual(self.active(), [3])
        self.assertIn('Пройдено 1 из 13', self.source['text'])
        self.assertIn('c:11', self.controls())
        self.assertNotIn('c:1', self.controls())
        self.assertEqual(self.source['reply_markup']['inline_keyboard'][0][0]['style'], 'success')
        self.assertEqual(self.sent, 1)

    def test_deleted_id_cannot_be_reassigned(self):
        for data in ['menu','c:1','p:1:0','v:1:0:2']:
            self.click(data)
        with closing(run.db()) as c, c:
            panel.modify(c, 'delete_candidate', {'id':2})
        run.init()
        with closing(run.db()) as c, c:
            added = panel.modify(c, 'candidate', {'id':1,'name':'New'})
        self.assertGreater(added['id'], 2)
        self.click('ok:1:2')
        self.assertEqual(self.active(), [])
        self.assertIn('недоступен',self.notices[-1])
        with closing(run.db()) as c, c:
            panel.modify(c, 'delete_category', {'id':1})
        with closing(run.db()) as c, c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM candidates').fetchone()[0],0)
            added = panel.modify(c, 'category', {'name':'Other'})
        self.assertGreater(added['id'],1)
        self.click('c:1')
        self.assertIn('недоступна',self.notices[-1])

    def test_removed_skip_callback_is_ignored(self):
        self.click('menu')
        self.click('c:1')
        old = deepcopy(self.source)
        with closing(run.db()) as c, c:
            panel.modify(c, 'revote', {'value': True})
        with closing(run.db()) as c:
            voting.choose(c, self.uid, 'v', 1)
        self.click('s:1', old)
        self.assertEqual(self.active(), [1])

    def test_proposal_mode_input_and_admin_counter(self):
        with closing(run.db()) as c, c:
            panel.modify(c, 'suggest', {'value': True})
        for data in ['menu', 'c:1']:
            self.click(data)
        self.assertIn('sg:1', self.controls())
        self.assertNotIn('p:1:0', self.controls())
        self.click('sg:1')
        self.assertIn('Напишите, кого вы предлагаете', self.source['text'])
        self.assertEqual(self.controls(), ['back:1'])

        def send(text):
            with closing(run.db()) as c:
                run.handle_update(c, {'message': {'from': {'id': 42},
                                                  'chat': {'id': 42, 'type': 'private'},
                                                  'text': text}})

        send('   ')
        self.assertIn('Введите название номинанта', self.source['text'])
        self.assertEqual(self.controls(), ['back:1'])
        send('И' * 101)
        self.assertIn('не больше 100', self.source['text'])
        self.assertEqual(self.controls(), ['back:1'])
        old_message = deepcopy(self.source)
        edits_before = self.edits
        send('  Иван   Петров ')
        self.assertEqual(self.source['text'], 'Предложение отправлено')
        self.assertEqual(self.controls(), ['menu'])
        self.assertEqual(self.sent, 2)
        self.assertEqual(self.edits, edits_before)
        self.assertNotIn('Предложение отправлено', old_message['text'])
        # The pending input is consumed: the next ordinary message is ignored.
        before = self.source['text']
        send('Ещё одно имя')
        self.assertEqual(self.source['text'], before)
        self.click('menu')
        self.assertIn('c:1', self.controls())
        with closing(run.db()) as c:
            rows = c.execute('SELECT category_id,name,name_key FROM suggestions').fetchall()
            self.assertEqual([tuple(row) for row in rows], [(1, 'Иван Петров', 'иван петров')])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM suggestion_pending').fetchone()[0], 0)
            # Runtime switch back restores voting immediately.
            panel.modify(c, 'suggest', {'value': False})
            c.commit()
        self.click('c:1')
        self.assertIn('p:1:0', self.controls())
        self.assertNotIn('sg:1', self.controls())
        with closing(run.db()) as c, c:
            panel.modify(c, 'suggest', {'value': True})
            for name in ('иван петров', 'Пётр', 'Пётр', 'Анна'):
                c.execute('INSERT INTO suggestions(user_id,category_id,name,name_key) VALUES(?,?,?,?)',
                          ('7', 1, name, name.casefold()))
            for i in range(2, 5):
                c.execute('INSERT INTO categories(name) VALUES(?)', (f'Категория {i}',))
            c.execute("INSERT INTO suggestions(user_id,category_id,name,name_key) VALUES('8',2,'Анна','анна')")
        with closing(run.db()) as c:
            stats = panel.state(c)['suggestions']
            self.assertEqual(stats, [
                {'id': 1, 'name': 'Category', 'items': [
                    {'id': 1, 'name': 'Иван Петров'},
                    {'id': 2, 'name': 'иван петров'},
                    {'id': 3, 'name': 'Пётр'},
                    {'id': 4, 'name': 'Пётр'},
                    {'id': 5, 'name': 'Анна'}]},
                {'id': 2, 'name': 'Категория 2', 'items': [
                    {'id': 6, 'name': 'Анна'}]}])
        self.assertEqual(self.sent, 2)

    def test_suggestion_once_and_delete(self):
        with closing(run.db()) as c, c:
            panel.modify(c, 'suggest', {'value': True})
        for data in ['menu', 'c:1']:
            self.click(data)
        self.click('sg:1')
        with closing(run.db()) as c:
            run.handle_update(c, {'message': {'from': {'id': 42},
                                              'chat': {'id': 42, 'type': 'private'},
                                              'text': 'Иван'}})
        self.assertEqual(self.source['text'], 'Предложение отправлено')
        self.click('menu')
        self.click('c:1')
        self.assertIn('✓ Ваше предложение — Иван', self.source['text'])
        self.assertIn('Повторное предложение недоступно.', self.source['text'])
        self.assertEqual(self.controls(), ['back:1'])
        with closing(run.db()) as c:
            view, notice = voting.navigate(c, self.uid, 'sg:1', [[{'callback_data': 'sg:1'}]],
                                           bot_id='1')
            self.assertIn('уже предложили', notice)
            self.assertNotIn('sg:1', [b['callback_data'] for row in
                                      view['reply_markup']['inline_keyboard'] for b in row])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM suggestion_pending').fetchone()[0], 0)
        with closing(run.db()) as c, c:
            c.execute("INSERT INTO suggestion_pending(user_id,bot_id,category_id) VALUES(?,?,1)",
                      (self.uid, '1'))
        with closing(run.db()) as c:
            view, keep = voting.submit_suggestion(c, self.uid, 1, 'Пётр')
            self.assertFalse(keep)
            self.assertIn('уже предложили', view['text'])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM suggestions').fetchone()[0], 1)
        with closing(run.db()) as c, c:
            panel.modify(c, 'suggest_once', {'value': False})
        self.click('back:1')
        self.click('c:1')
        self.assertIn('sg:1', self.controls())
        self.assertIn('✓ Ваше предложение — Иван', self.source['text'])
        self.click('sg:1')
        with closing(run.db()) as c:
            run.handle_update(c, {'message': {'from': {'id': 42},
                                              'chat': {'id': 42, 'type': 'private'},
                                              'text': 'Пётр'}})
        self.assertEqual(self.source['text'], 'Предложение отправлено')
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM suggestions').fetchone()[0], 2)
        with closing(run.db()) as c:
            groups = panel.state(c)['suggestions']
            self.assertEqual([item['name'] for item in groups[0]['items']], ['Иван', 'Пётр'])
            first, second = [item['id'] for item in groups[0]['items']]
        with closing(run.db()) as c, c:
            self.assertEqual(panel.modify(c, 'delete_suggestion', {'id': first}), {'ok': True})
        with closing(run.db()) as c:
            self.assertEqual(panel.state(c)['suggestions'],
                             [{'id': 1, 'name': 'Category',
                               'items': [{'id': second, 'name': 'Пётр'}]}])
        with closing(run.db()) as c, c:
            self.assertEqual(panel.modify(c, 'delete_suggestion', {'id': second}), {'ok': True})
        with closing(run.db()) as c:
            self.assertEqual(panel.state(c)['suggestions'], [])
        with closing(run.db()) as c, c:
            with self.assertRaises(panel.InvalidInput):
                panel.modify(c, 'delete_suggestion', {'id': first})

    def test_proposal_prompt_keeps_nomination_media(self):
        with closing(run.db()) as c, c:
            c.execute("UPDATE categories SET media='/uploads/photo.jpg' WHERE id=1")
            c.execute("UPDATE settings SET v='true' WHERE k='suggest_mode'")
        with closing(run.db()) as c:
            view, notice = voting.navigate(c, '99', 'sg:1', [[{'callback_data': 'sg:1'}]], bot_id='1')
            self.assertEqual(notice, '')
            self.assertEqual(view['photo'], '/uploads/photo.jpg')
            with patch.object(run, 'api') as api:
                api.return_value = True
                update = {'callback_query': {
                    'from': {'id': 99}, 'id': 'q', 'data': 'sg:1',
                    'message': {'message_id': 5, 'chat': {'id': 99, 'type': 'private'},
                                'photo': [{'file_id': 'x'}],
                                'reply_markup': {'inline_keyboard': [
                                    [{'text': 'Предложить', 'callback_data': 'sg:1'}]]}}}}
                run.handle_update(c, update)
                self.assertEqual(api.call_args.args[0], 'editMessageMedia')
                self.assertEqual(api.call_args.kwargs['message_id'], 5)

    def test_unrelated_commands_and_groups(self):
        with closing(run.db()) as c:
            run.handle_update(c, {'message': {'from': {'id':55}, 'text':'/starter'}})
            run.handle_update(c, {'message': {'from': {'id':65}, 'chat':{'type':'group','id':-1},'text':'/start'}})
            self.assertFalse(c.execute("SELECT id FROM users WHERE id='65'").fetchone())
        self.assertEqual(self.sent, 1)
