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
            self.notices.append(data['text'])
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
        self.assertNotIn('s:1', self.controls())
        self.click('p:1:0')
        self.click('v:1:0:1')
        self.assertEqual(self.active(), [2])
        self.click('ok:1:1')
        self.assertEqual(self.active(), [1])
        with closing(run.db()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM votes WHERE is_revoked=1').fetchone()[0], 1)
        self.assertEqual(self.sent, 1)

    def test_skip_and_return_to_same_page(self):
        with closing(run.db()) as c, c:
            c.executemany('INSERT INTO categories(name) VALUES(?)', [(str(i),) for i in range(2,14)])
            c.execute("INSERT INTO candidates(category_id,name) VALUES(11,'Eleven')")
        for data in ['menu','m:1','c:11','s:11']:
            self.click(data)
        self.assertEqual(self.active(), [None])
        self.assertIn('Пройдено 1 из 13', self.source['text'])
        self.assertIn('c:11', self.controls())
        self.assertNotIn('c:1', self.controls())
        for data in ['c:11','p:11:0','v:11:0:3','ok:11:3']:
            self.click(data)
        self.assertEqual(self.active(), [3])
        self.assertIn('Пройдено 1 из 13', self.source['text'])
        self.assertIn('c:11', self.controls())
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

    def test_outdated_skip_never_erases_vote(self):
        self.click('menu')
        self.click('c:1')
        with closing(run.db()) as c, c:
            panel.modify(c, 'revote', {'value': True})
        with closing(run.db()) as c:
            voting.choose(c, self.uid, 'v', 1)
        self.click('s:1')
        self.assertEqual(self.active(), [1])

    def test_unrelated_commands_and_groups(self):
        with closing(run.db()) as c:
            run.handle_update(c, {'message': {'from': {'id':55}, 'text':'/starter'}})
            run.handle_update(c, {'message': {'from': {'id':65}, 'chat':{'type':'group','id':-1},'text':'/start'}})
            self.assertFalse(c.execute("SELECT id FROM users WHERE id='65'").fetchone())
        self.assertEqual(self.sent, 1)
