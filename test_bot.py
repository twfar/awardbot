import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from app import access, run, voting


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for module, name in [(run,'DB'), (access,'AUTH')]:
            p = patch.object(module,name,Path(tmp.name)/name)
            p.start()
            self.addCleanup(p.stop)
        with closing(run.db()) as c, c:
            c.executescript('''CREATE TABLE votes(user_id TEXT,category_id INTEGER,candidate_id INTEGER,PRIMARY KEY(user_id,category_id));
                CREATE TABLE categories(id INTEGER PRIMARY KEY,name TEXT,pos INTEGER DEFAULT 0,description TEXT,media TEXT);
                CREATE TABLE candidates(id INTEGER PRIMARY KEY,category_id INTEGER,name TEXT);
                INSERT INTO categories(id,name) VALUES(1,'A');
                INSERT INTO votes VALUES('old',1,1);''')
            c.executemany('INSERT INTO candidates VALUES(?,1,?)',[(i,str(i)) for i in range(1,24)])
        run.init()
        run.init()

    def test_bot(self):
        with closing(run.db()) as c:
            def order(uid):
                return [b['callback_data'] for i in range(3)
                        for row in voting.ballot(c,uid,1,i)['reply_markup']['inline_keyboard']
                        for b in row if b['callback_data'].startswith('v:')]
            self.assertEqual(order('3'),order('3'))
            self.assertNotEqual(order('3'),order('4'))
            self.assertEqual(len(set(order('3'))),23)
            self.assertEqual(len(order('3')),23)
            c.execute("UPDATE categories SET style='success'")
            c.commit()
            voting.choose(c,'3','v',2)
            menu = voting.menu(c,'3','Hi')
            self.assertIn('1 из 1',menu['text'])
            self.assertEqual(menu['reply_markup']['inline_keyboard'][0][0]['style'],'success')
            voting.choose(c,'3','v',3)
            self.assertEqual(c.execute("SELECT candidate_id FROM votes WHERE user_id='3' AND NOT is_revoked").fetchone()[0],2)

    def test_token_setup(self):
        from app import config
        env = Path(run.DB).parent / '.env'
        with patch.object(config, 'ENV', env), patch.dict('os.environ', {config.KEY:''}), \
             patch.object(config, 'getpass', return_value='123:test_token') as prompt:
            config.setup()
            config.setup()
            prompt.assert_called_once()
            self.assertEqual(config.load_token(),'123:test_token')

    def test_one_message(self):
        with closing(run.db()) as c, patch.object(run,'api') as api:
            api.return_value = {'message_id':77}
            c.execute("UPDATE categories SET description='<b>Welcome</b>',media='https://example.org/image.jpg',style='danger'")
            c.commit()
            run.handle_update(c,{'message':{'from':{'id':42},'text':'/start'}})
            self.assertEqual(api.call_args.args,('sendMessage',))
            source = {'message_id':77, 'chat':{'id':42}, **api.call_args.kwargs}
            def buttons():
                return [b for row in source['reply_markup']['inline_keyboard'] for b in row]
            def click(button):
                q = {'from':{'id':42},'message':source,'id':'abc','data':button['callback_data']}
                run.handle_update(c,{'callback_query':q})
                self.assertEqual(api.call_args.args,('editMessageText',))
                self.assertEqual(api.call_args.kwargs['message_id'],77)
                source.update(api.call_args.kwargs)
            self.assertEqual([b['text'] for b in buttons()],['Перейти к номинациям'])
            click(buttons()[0])
            self.assertEqual(buttons()[0]['style'],'danger')
            click(buttons()[0])
            self.assertEqual(source['text'],'<b>Welcome</b>')
            self.assertEqual(buttons()[0]['text'],'Голосовать')
            click(buttons()[0])
            self.assertNotIn('Подтвердить выбор',[b['text'] for b in buttons()])
            click(buttons()[0])
            self.assertEqual(buttons()[0]['style'],'success')
            click(buttons()[1])
            self.assertNotIn('style',buttons()[0])
            self.assertEqual(buttons()[1]['style'],'success')
            selected = int(buttons()[1]['callback_data'].split(':')[-1])
            click(next(b for b in buttons() if b['text']=='Далее →'))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM votes WHERE user_id='42'").fetchone()[0],0)
            self.assertEqual(buttons()[-1]['text'],'Подтвердить выбор')
            click(buttons()[-1])
            self.assertEqual(c.execute("SELECT candidate_id FROM votes WHERE user_id='42'").fetchone()[0],selected)
            self.assertEqual(buttons()[0]['callback_data'],'c:1')
            self.assertEqual(buttons()[0]['style'],'success')
            self.assertIn('1 из 1',source['text'])
            self.assertEqual(sum(call.args[0].startswith('send') for call in api.call_args_list),1)

    def request(self,path,data=None,cookie='',status=200):
        port = self.server.server_port
        with closing(HTTPConnection('127.0.0.1',port,timeout=10)) as client:
            login = path=='/login'
            body = urlencode(data) if login else json.dumps(data) if data is not None else None
            client.request('POST' if body else 'GET',path,body,{'Origin':f'http://127.0.0.1:{port}',
                'Cookie':cookie,'Content-Type':'application/x-www-form-urlencoded' if login else 'application/json'})
            r = client.getresponse()
            content = r.read().decode()
            self.assertEqual(r.status,status,content[:150])
            if r.getheader('Set-Cookie'):
                return r.getheader('Set-Cookie').split(';')[0]
            return json.loads(content) if path.startswith('/api/') else content

    def start(self):
        self.server=run.AdminServer(0,run.H)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def login(self,password='admin1234'):
        return self.request('/login',{'password':password},status=303)

    def test_auth(self):
        self.start()
        req=self.request
        self.assertNotIn('panel.js',req('/'))
        for path in ('/panel.js','/panel.css','/buttons.js','/results.js','/home.js','/api/state','/api/load','/api/token','/api/password','/api/hourly','/api/rollback','/api/category','/api/buttons','/api/reset_buttons','/api/reset_texts'):
            req(path,status=401)
            req(path,{},status=401)
        a,b=self.login(),self.login()
        html=req('/',cookie=a)
        self.assertIn('panel.js',html)
        self.assertIn('buttons.js',html)
        self.assertIn('home.js',html)
        self.assertIn('href="#home"',html)
        self.assertLess(html.index('href="#home"'),html.index('href="#overview"'))
        for marker in ('id="home"','id="homeVotes"','id="homeUsers"','id="loadChart"',
                       'id="tokenForm"','id="botToken"','id="tokenEye"'):
            self.assertIn(marker,html)
        self.assertNotIn('passwordForm',html)
        self.assertNotIn('id="current"',html)
        self.assertIn('data-text-enabled',req('/buttons.js',cookie=a))
        # Password changes are available only through change_password.py, not the panel API.
        change=dict(current='admin1234',new='test-pass',confirm='test-pass')
        self.assertTrue(req('/api/password',{**change,'current':'wrong'},a,404)['error'])
        self.assertTrue(req('/api/password',change,a,404)['error'])
        req('/api/password',change,status=401)
        # Replacing the password hash invalidates every existing session.
        access.initialize('console-pass')
        for token in (a,b): req('/api/state',cookie=token,status=401)
        token=self.login('console-pass')
        req('/api/state',cookie=token)
        req('/logout',{},token,303)
        req('/api/state',cookie=token,status=401)
        token=self.login('console-pass')
        with patch('app.access.time.monotonic',return_value=access.time.monotonic()+1801):
            self.assertFalse(self.server.authenticated(token.split('=')[1]))
        for _ in range(5): req('/login',{'password':'wrong'},status=401)
        req('/login',{'password':'console-pass'},status=429)

    def test_token_api(self):
        from app import config
        env = Path(run.DB).parent / '.env'
        env.write_text('# personal settings\nOTHER=keep\nTELEGRAM_BOT_TOKEN=111:old_token\n',
                       encoding='utf-8')
        self.start()
        cookie = self.login()
        with patch.object(config, 'ENV', env), \
             patch.object(run, 'TOKEN', '111:old_token'), \
             patch.object(run, 'BOT_STATUS', 'online'):
            run.BOT_WAKE.clear()
            state = self.request('/api/state', cookie=cookie)
            self.assertTrue(state['configured'])
            self.assertEqual(state['bot_status'], 'online')
            self.assertNotIn('111:old_token', json.dumps(state))
            for payload in ({}, {'token': ''}, {'token': 123}, {'token': 'not-a-token'},
                            {'token': '123:'}, {'token': '123:' + 'x' * 300},
                            {'token': ['123:abc']}):
                with self.subTest(payload=payload):
                    result = self.request('/api/token', payload, cookie, 400)
                    self.assertTrue(result['error'])
                    sent = payload.get('token')
                    if isinstance(sent, str) and sent.strip():
                        self.assertNotIn(sent.strip(), json.dumps(result))
            self.assertEqual(run.current_token(), '111:old_token')
            self.assertEqual(env.read_text(encoding='utf-8').count('111:old_token'), 1)
            result = self.request('/api/token', {'token': ' 222:new_token  '}, cookie)
            self.assertEqual(result, {'ok': True, 'configured': True, 'bot_status': 'connecting'})
            self.assertEqual(run.current_token(), '222:new_token')
            self.assertEqual(run.BOT_STATUS, 'connecting')
            self.assertTrue(run.BOT_WAKE.is_set())
            run.BOT_WAKE.clear()
            self.assertNotIn('222:new_token', json.dumps(result))
            content = env.read_text(encoding='utf-8')
            self.assertIn('# personal settings', content)
            self.assertIn('OTHER=keep', content)
            self.assertIn('TELEGRAM_BOT_TOKEN=222:new_token', content)
            self.assertNotIn('111:old_token', content)
            self.assertEqual(content.count('TELEGRAM_BOT_TOKEN'), 1)
            self.assertEqual(config.load_token(), '222:new_token')
            self.assertEqual(list(env.parent.glob('.env.*.tmp')), [])
            state = self.request('/api/state', cookie=cookie)
            self.assertTrue(state['configured'])
            self.assertEqual(state['bot_status'], 'connecting')
            self.assertNotIn('222:new_token', json.dumps(state))
        self.assertEqual(env.read_text(encoding='utf-8').count('TELEGRAM_BOT_TOKEN=222:new_token'), 1)

    def test_image_upload_above_small_body_limit(self):
        import base64
        self.start()
        cookie = self.login()
        raw = b'\xff\xd8\xff' + b'x' * 200_000
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, 'UPLOADS', Path(tmp)):
            result = self.request('/api/upload', {
                'filename': 'photo.jpg', 'content_type': 'image/jpeg',
                'data': base64.b64encode(raw).decode(),
            }, cookie)
            self.assertTrue(result['media'].startswith('/uploads/'))
            saved = Path(tmp) / result['media'][len('/uploads/'):]
            self.assertEqual(saved.read_bytes(), raw)

    def test_telegram_request_reuses_connection(self):
        created = []

        class Response:
            status = 200
            will_close = False

            def read(self):
                return b'{"ok":true,"result":{}}'

            def close(self):
                pass

        class Connection:
            sock = None

            def __init__(self, host, timeout=None):
                self.host = host
                self.timeout = timeout
                self.requests = []
                created.append(self)

            def request(self, method, path, body, headers):
                self.requests.append(path)

            def getresponse(self):
                return Response()

            def close(self):
                pass

        bot = run.telegram_bot
        with patch.object(bot.http.client, 'HTTPSConnection', Connection):
            bot._LOCAL.connection = None
            self.addCleanup(lambda: setattr(bot._LOCAL, 'connection', None))
            bot.request('1:token', 'getMe', {})
            bot.request('1:token', 'sendMessage', {'chat_id': 1, 'text': 'x'})
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0].requests,
                             ['/bot1:token/getMe', '/bot1:token/sendMessage'])
            bot._drop_connection(created[0])

    def test_token_api_requires_session_and_origin(self):
        self.start()
        self.request('/api/token', {'token': '222:new_token'}, status=401)
        cookie = self.login()
        port = self.server.server_port
        with closing(HTTPConnection('127.0.0.1', port, timeout=10)) as client:
            client.request('POST', '/api/token', json.dumps({'token': '222:new_token'}),
                           {'Origin': 'http://evil.example', 'Cookie': cookie,
                            'Content-Type': 'application/json'})
            self.assertEqual(client.getresponse().status, 403)

    def test_load_endpoint(self):
        from app import metrics
        self.start()
        cookie = self.login()
        monitor = metrics.Monitor(sampler=lambda: 12.34, memory=lambda: 56.78,
                                  history=3, clock=lambda: 1700000000)
        monitor.sample()
        with patch.object(metrics, 'monitor', monitor):
            data = self.request('/api/load', cookie=cookie)
        self.assertEqual(data, {'samples': [{'t': 1700000000, 'cpu': 12.3, 'ram': 56.8}],
                                'interval': 5, 'history': 3})

    def test_bot_applies_new_token_without_restart(self):
        class StopLoop(BaseException):
            pass

        calls = []
        handled = []
        old_inflight = threading.Event()
        release_old = threading.Event()
        new_started = threading.Event()

        def fake_request(token, method, fields):
            self.assertTrue(token)
            calls.append((token, method, dict(fields)))
            if method == 'getMe':
                return {}
            if method == 'getUpdates':
                if token == '1:old':
                    old_inflight.set()
                    self.assertTrue(release_old.wait(5))
                    return [{'update_id': 55, 'message': {'text': '/start'}}]
                new_started.set()
                raise StopLoop
            raise AssertionError(method)

        def target():
            try:
                run.bot()
            except StopLoop:
                pass

        with patch.object(run, 'TOKEN', ''), patch.object(run, 'BOT_STATUS', 'disabled'), \
             patch.object(run, 'handle_update', lambda *args: handled.append(args)), \
             patch.object(run.telegram_bot, 'request', fake_request):
            run.BOT_WAKE.clear()
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            try:
                # Without a token the loop sleeps and sends nothing.
                self.assertFalse(old_inflight.wait(0.15))
                self.assertEqual(calls, [])
                run.set_token('1:old')
                self.assertTrue(old_inflight.wait(3))
                self.assertEqual(run.BOT_STATUS, 'online')
                run.set_token('2:new')
                self.assertEqual(run.BOT_STATUS, 'connecting')
                release_old.set()
                self.assertTrue(new_started.wait(3))
                thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertEqual(handled, [])
                self.assertEqual(run.BOT_STATUS, 'online')
                self.assertEqual([(token, method) for token, method, _ in calls],
                                 [('1:old', 'getMe'), ('1:old', 'getUpdates'),
                                  ('2:new', 'getMe'), ('2:new', 'getUpdates')])
                self.assertEqual(calls[1][2]['offset'], 0)
                self.assertEqual(calls[3][2]['offset'], 0)
                self.assertEqual(calls[3][2]['allowed_updates'], ['message', 'callback_query'])
            finally:
                release_old.set()
                run.BOT_WAKE.set()
                thread.join(3)
                run.BOT_WAKE.clear()

    def test_rollback(self):
        self.start()
        cookie=self.login()
        def call(path,data=None,status=200):
            return self.request('/api/'+path,data,cookie,status)
        with closing(run.db()) as c,c:
            c.executemany('INSERT INTO votes(user_id,category_id,candidate_id,created_at) VALUES(?,1,?,?)',
                [(str(i),pid,f'2026-01-01T0{i}:00:00.000Z') for i,pid in enumerate([1,2,None,1])])
        filters={'category_id':1,'from':'2026-01-01T03:00+03:00','to':'2026-01-01T06:00+03:00'}
        self.assertEqual(call('state')['total'],4)
        all_votes=call('hourly',filters)
        self.assertEqual((all_votes['count'],len(all_votes['hours']),all_votes['unknown']),(2,2,1))
        single=dict(filters,candidate_id=1)
        preview=call('hourly',single)
        self.assertEqual(preview['count'],1)
        self.assertEqual(call('rollback',dict(single,preview=preview['preview']))['revoked'],1)
        call('rollback',dict(filters,preview=all_votes['preview']),409)
        self.assertEqual(call('state')['total'],3)
        with closing(run.db()) as c:
            # Revoked votes are never deleted; their count in the database is fully preserved.
            self.assertEqual(c.execute('SELECT count(*) FROM votes').fetchone()[0],5)
            self.assertEqual(c.execute('SELECT count(*) FROM votes WHERE is_revoked=1').fetchone()[0],1)
            # The affected user can vote again in that category.
            voting.choose(c,'0','v',1)
        self.assertEqual(call('state')['total'],4)
        with closing(run.db()) as c,c:
            # User '0' already voted again above, so without supersede, restore leaves their active vote and reports a conflict.
            res = voting.restore_revoked(c, 1)
            self.assertEqual(res['restored'], 0)
            self.assertEqual(res['conflicts'], 1)
            self.assertEqual(res['total_matched'], 1)
            # With supersede=True, the old vote is restored and the newer vote revoked.
            res = voting.restore_revoked(c, 1, supersede=True)
            self.assertEqual(res['restored'], 1)
            self.assertEqual(res['conflicts'], 0)
            # Add a revoked vote for user '9' who has no active vote:
            c.execute("INSERT INTO votes(user_id,category_id,candidate_id,created_at,is_revoked) VALUES('9',1,1,'2026-01-01T04:00:00.000Z',1)")
            res = voting.restore_revoked(c, 1, candidate_id=1)
            self.assertEqual(res['restored'], 1)
            self.assertEqual(res['conflicts'], 1)
            self.assertEqual(res['total_matched'], 2)
        self.assertEqual(call('state')['total'], 5)
        # Test restore_votes.py CLI listing and restoration
        import subprocess
        out = subprocess.check_output([sys.executable, '-B', 'restore_votes.py', '--db', str(run.DB), '--list'],
                                      text=True, encoding='utf-8')
        self.assertIn('Отозванные (недействительные) голоса', out)
        self.assertIn('[1] A', out)
        self.assertIn('Всего отозванных голосов: 1', out)
