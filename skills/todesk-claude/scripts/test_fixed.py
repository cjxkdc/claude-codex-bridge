"""Offline tests: no ToDesk, no shell, no real Claude."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import base64, hashlib, zlib
import unittest
import uuid, json, importlib.util
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('remote',Path(__file__).with_name('remote.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
worker.emit = lambda *a: None

class TestChat(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.env={'CLAUDE_CONFIG_DIR':tmp.name}
        self.calls=[]
        self.sid=self.act('init')['session_id']
        self.file=self.root/'projects'/'fixture'/(self.sid+'.jsonl')

    def cli(self,args,text,timeout,cwd):
        self.calls.append((args,text,cwd))
        self.file.parent.mkdir(parents=True,exist_ok=True)
        self.file.write_text(json.dumps(dict(type='assistant',sessionId=self.sid,cwd=str(cwd),
                                             message={'stop_reason':'end_turn'})),encoding='utf-8')
        return {'session_id':self.sid, 'result':'已收到🌿','modelUsage':{'test':{}}}

    def act(self,action,fn=None,**kw):
        return worker.fixed_chat(dict(fixed=action,**kw),[],self.env,fn or self.cli,self.root/'state')

    def send(self,n,fn=None,text='你好🌿',**kw):
        kw.setdefault('session_id',self.sid)
        return self.act('send',fn,request_id='test-turn-'+str(n),prompt=text,timeout_ms=1000,**kw)

    def test_send_requires_explicit_target(self):
        for invalid in (None,'not-a-uuid',str(uuid.uuid4())):
            with self.assertRaisesRegex(RuntimeError,'session_id|changed'):
                self.send(1,session_id=invalid)
        self.assertEqual(self.calls,[])

    def test_original_busy_and_privacy(self):
        self.send(1)
        self.file.write_text(json.dumps(dict(type='user',sessionId=self.sid,cwd=str(self.root/'state'/'project'),
                                             message={'content':'private'})),encoding='utf-8')
        listed=self.act('list')
        self.assertNotIn('private',str(listed))
        self.assertEqual(listed['chats'][0]['source'],'untitled')
        with self.assertRaisesRegex(RuntimeError,'active'):
            self.send(2)
        self.assertEqual(len(self.calls),1)

    def test_cli_failure_does_not_expose_output(self):
        with patch.object(worker.Path,'is_file',return_value=True), \
             patch.object(worker.subprocess,'run') as run:
            run.return_value.returncode=1
            run.return_value.stdout=b'{"result": "sensitive detail"}'
            with self.assertRaisesRegex(RuntimeError,'Claude CLI failed') as error:
                worker.run()
        self.assertNotIn('sensitive detail',str(error.exception))

    def test_read_only_discussion(self):
        blob=zlib.compress(json.dumps({'prompt':'test'}).encode())
        frames=['1.'+hashlib.sha256(blob).hexdigest(),base64.b64encode(blob).decode()]
        with patch.object(worker.Path,'is_file',return_value=True), \
             patch.object(worker.subprocess,'run') as run, \
             patch.dict(worker.os.environ,{'ANTHROPIC_API_KEY':'fixture','OPENAI_API_KEY':'fixture'}), \
             patch('builtins.input',side_effect=frames):
            run.side_effect=[
                SimpleNamespace(returncode=0,stdout=b'{"loggedIn":true,"authMethod":"oauth"}'),
                SimpleNamespace(returncode=0,stdout=b'{"result":"ok"}')
            ]
            self.assertEqual(worker.run()['result'],'ok')
        login,discussion=run.call_args_list
        self.assertEqual(login.args[0][1:],['auth','status'])
        self.assertEqual(discussion.kwargs['input'],b'test')
        env=discussion.kwargs['env']
        self.assertNotIn('ANTHROPIC_API_KEY',env)
        self.assertNotIn('OPENAI_API_KEY',env)
        self.assertEqual(env['AGENT_PEER_DEPTH'],'1')
        args=discussion.args[0]
        for flag in ('--strict-mcp-config','--disable-slash-commands','--no-session-persistence','--safe-mode','--restricted'):
            self.assertIn(flag,args)
        self.assertEqual(args[args.index('--tools')+1],'')
        self.assertEqual(args[args.index('--disallowedTools')+1],'mcp__*')

    def test_resume(self):
        self.assertEqual(self.act('init')['session_id'],self.sid)
        self.send(1,model='opus',effort='high')
        self.assertTrue(self.send(1,model='opus',effort='high')['replayed'])
        with self.assertRaisesRegex(RuntimeError,'already used'):
            self.send(1,text='different')
        for i in range(2,24):
            self.send(i,text=str(i))
        self.assertEqual(len(self.calls),23)
        self.assertIn('--session-id',self.calls[0][0])
        for args,text,cwd in self.calls[1:]:
            self.assertEqual(args[-2:],['--resume',self.sid])
            self.assertIn('opus',args)
            self.assertIn('high',args)
            self.assertTrue(text.isdigit())
            self.assertEqual(cwd,self.calls[0][2])
        self.assertEqual(self.act('status')['received'],23)
        self.assertEqual([r['seq'] for r in self.act('history',limit=2,before=4)['turns']],[2,3])
        self.assertEqual(self.act('history',request_id='test-turn-1')['turns'][0]['reply'],'已收到🌿')
        self.file.unlink()
        self.assertEqual(self.act('status')['status'],'missing')
        with self.assertRaisesRegex(RuntimeError,'Native session missing'):
            self.send(24)

    def test_lock_and_uncertainty(self):
        def interrupted(*args):
            with self.assertRaisesRegex(RuntimeError,'busy'):
                self.send(2)
            return {'session_id':'different','result':'oops'}
        with self.assertRaisesRegex(RuntimeError,'different session'):
            self.send(1,interrupted)
        self.assertEqual(self.act('status')['pending'],'test-turn-1')
        with self.assertRaisesRegex(RuntimeError,'Unconfirmed'):
            self.send(1)
        with self.assertRaisesRegex(RuntimeError,'Unresolved'):
            self.send(2)
        with self.assertRaisesRegex(RuntimeError,'session_id'):
            self.act('acknowledge',request_id='test-turn-1',confirmed=True)
        with self.assertRaisesRegex(RuntimeError,'confirmation'):
            self.act('acknowledge',session_id=self.sid,request_id='test-turn-1')
        with self.assertRaisesRegex(RuntimeError,'changed'):
            self.act('acknowledge',session_id=str(uuid.uuid4()),request_id='test-turn-1',confirmed=True)
        self.assertEqual(self.act('status')['pending'],'test-turn-1')
        self.act('acknowledge',session_id=self.sid,request_id='test-turn-1',confirmed=True)
        self.assertEqual(self.act('history')['turns'][0]['status'],'unconfirmed')
        self.assertEqual(len(self.calls),0)

    def test_native_bind_resume_and_return(self):
        self.send(1)
        (self.root/'original').mkdir()
        project=self.root/'other'
        project.mkdir()
        other=str(uuid.uuid4())
        f=self.file.with_name(other+'.jsonl')
        def write(file,sid,cwd,busy=False):
            lines=[dict(type='custom-title',customTitle='同名'),dict(type='user',sessionId=sid,cwd=str(cwd),message={'content':'private'})]
            if not busy:
                lines.append(dict(type='assistant',sessionId=sid,message={'stop_reason':'end_turn'}))
            file.write_text(''.join(json.dumps(r)+'\n' for r in lines))
        write(self.file,self.sid,self.root/'state'/'project')
        write(f,other,project)
        listed=self.act('list')
        self.assertEqual(listed['total'],2)
        self.assertNotIn('private',str(listed))
        self.assertEqual(self.act('inspect',session_id=other)['title'],'同名')
        self.assertEqual(self.act('status')['session_id'],self.sid)
        with self.assertRaisesRegex(RuntimeError,'human'):
            self.act('bind',session_id=other)
        def bind(sid):return self.act('bind',session_id=sid,confirmed=True)
        write(f,other,project,True)
        with self.assertRaisesRegex(RuntimeError,'active'):bind(other)
        write(f,other,project)
        self.assertEqual(bind(other)['session_id'],other)
        self.assertEqual(self.act('history')['turns'],[])
        with self.assertRaisesRegex(RuntimeError,'changed'):self.send(2,session_id=self.sid)
        with self.assertRaisesRegex(RuntimeError,'Include'):self.send(2,session_id=None)
        write(f,other,project,True)
        with self.assertRaisesRegex(RuntimeError,'active'):self.send(2,session_id=other)
        write(f,other,self.root)
        with self.assertRaisesRegex(RuntimeError,'project changed'):self.send(2,session_id=other)
        write(f,other,project)
        def resumed(args,text,timeout,cwd):
            self.assertEqual(args[-2:],['--resume',other])
            self.assertNotIn('--session-id',args)
            self.assertEqual(cwd,project)
            self.assertEqual(text,'仅当轮')
            return dict(session_id=other,result='第二个会话')
        self.send(2,resumed,'仅当轮',session_id=other)
        bind(self.sid)
        self.assertEqual(self.act('history')['turns'][0]['reply'],'已收到🌿')
        bind(other)
        self.assertEqual(self.act('history')['turns'][0]['reply'],'第二个会话')
        f.unlink()
        with self.assertRaisesRegex(RuntimeError,'missing'):self.send(3,session_id=other)
        self.assertEqual(len(self.calls),1)

if __name__=='__main__':
    unittest.main()
