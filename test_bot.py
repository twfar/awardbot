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
            voting.choose(c,'3','s',1)
            menu = voting.menu(c,'3','Hi')
            self.assertIn('1 из 1',menu['text'])
            self.assertEqual(menu['reply_markup']['inline_keyboard'][0][0]['style'],'success')
            voting.choose(c,'3','v',2)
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
        for path in ('/panel.js','/panel.css','/api/state','/api/hourly','/api/rollback','/api/password','/api/category'):
            req(path,status=401)
            req(path,{},status=401)
        a,b=self.login(),self.login()
        self.assertIn('panel.js',req('/',cookie=a))
        change=dict(current='admin1234',new='test-pass',confirm='test-pass')
        req('/api/password',{**change,'current':'wrong'},a,403)
        fresh=req('/api/password',change,a)
        for token in (a,b): req('/api/state',cookie=token,status=401)
        req('/api/state',cookie=fresh)
        access.initialize()
        self.login('test-pass')
        access.initialize('console-pass')
        req('/api/state',cookie=fresh,status=401)
        token=self.login('console-pass')
        req('/logout',{},token,303)
        req('/api/state',cookie=token,status=401)
        token=self.login('console-pass')
        with patch('app.access.time.monotonic',return_value=access.time.monotonic()+1801):
            self.assertFalse(self.server.authenticated(token.split('=')[1]))
        for _ in range(5): req('/login',{'password':'wrong'},status=401)
        req('/login',{'password':'console-pass'},status=429)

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
            self.assertEqual(c.execute('SELECT count(*) FROM votes').fetchone()[0],5)
            voting.choose(c,'0','v',1)
        self.assertEqual(call('state')['total'],4)
