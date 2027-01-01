"""One framed request on the verified workstation. Never retry a delivery."""
import os, sys, json, base64, zlib, hashlib, tempfile, subprocess, re
import threading, sqlite3, uuid
from contextlib import closing, ExitStack
from datetime import datetime, timezone
from pathlib import Path

def emit(tag, body=''):
    print('~TD.' + tag + ':' + str(body) + '~', flush=True)

def configure(args, model, effort, env):
    if model:
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._:/+\[\]-]{0,159}',model):
            raise RuntimeError('Invalid model')
        args.extend(['--model',model])
    if effort:
        if effort not in ('low','medium','high','xhigh','max'):
            raise RuntimeError('Invalid effort')
        env.pop('CLAUDE_CODE_EFFORT_LEVEL',None)
        args.extend(['--effort',effort])

def session_files(env, pattern='*.jsonl'):
    root = Path(env.get('CLAUDE_CONFIG_DIR') or Path.home()/'.claude')/'projects'
    if not root.exists():
        return
    for directory in root.iterdir():
        if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
            continue
        for file in directory.glob(pattern):
            if file.is_file() and not file.is_symlink() and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',file.stem):
                yield file

def native_file(sid, env):
    matches = list(session_files(env,sid+'.jsonl'))
    if len(matches)>1:
        raise RuntimeError('Ambiguous native session. No message sent.')
    return matches[0] if matches else None

def usable_project(cwd):
    return bool(cwd and re.match(r'^[A-Za-z]:[\\/]',cwd) and Path(cwd).is_dir())

def describe(file):
    stat=file.stat()
    cwd=custom=auto=''
    busy=seen=False
    with file.open('rb') as stream:
        for line in stream:
            if len(line)>8*1024*1024:
                continue
            try:
                row=json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if not isinstance(row,dict) or row.get('isSidechain'):
                continue
            kind=row.get('type')
            if kind=='custom-title':
                custom=row.get('customTitle','')
            elif kind=='ai-title':
                auto=row.get('aiTitle','')
            if row.get('sessionId')!=file.stem or kind not in ('user','assistant','cost-state'):
                continue
            seen=True
            cwd=cwd or row.get('cwd','')
            msg=row.get('message') or {}
            if kind=='user' and not row.get('isMeta') and not row.get('toolUseResult'):
                content=msg.get('content','')
                if isinstance(content,list):
                    content=' '.join(x.get('text','') for x in content if x.get('type')=='text')
                if content and not content.startswith(('<local-command','<command-name>','<system-reminder>')):
                    busy=True
            if kind=='cost-state' or (kind=='assistant' and msg.get('stop_reason') in ('end_turn','stop_sequence','max_tokens')):
                busy=False
    if not seen:
        return None
    # Listing sessions must not expose message bodies as fallback titles.
    title=custom or auto or 'Untitled'
    title=' '.join(title.split())[:100]
    if re.search(r'(?i)(?:sk-|gh[pousr]_|github_pat_|eyJ[A-Za-z0-9_-]{10}|bearer\s|token|password|密钥|密码|api[_ -]?key)',title):
        title='Sensitive title hidden'
    return dict(session_id=file.stem,title=title,source='title' if custom or auto else 'untitled',
                project=cwd,updated=datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),
                busy=busy,available=usable_project(cwd))

def list_chats(req,env):
    chats=[]
    skipped=0
    for file in session_files(env):
        try:
            info=describe(file)
        except (OSError,ValueError,TypeError,AttributeError):
            info=None
        if info:
            chats.append(info)
        else:
            skipped+=1
    chats.sort(key=lambda x:(x['updated'],x['session_id']),reverse=True)
    offset=req.get('offset',0)
    if type(offset)!=int or offset<0:
        raise RuntimeError('Invalid offset')
    return dict(status='listed',total=len(chats),skipped=skipped,chats=chats[offset:offset+60])

def target_info(sid,env):
    file=native_file(sid,env)
    if not file:
        raise RuntimeError('Native session missing. No replacement created.')
    before=file.stat()
    info=describe(file)
    if not info or info['session_id']!=sid:
        raise RuntimeError('Target ID does not match the native transcript')
    if (before.st_size,before.st_mtime_ns)!=(file.stat().st_size,file.stat().st_mtime_ns):
        raise RuntimeError('Target changed during check, wait and retry')
    return info,file,before

def require_idle(info):
    if not info['available']:
        raise RuntimeError('Original project is unavailable. No fallback.')
    if info['busy']:
        raise RuntimeError('Target may still be active. No message sent.')

def create_store(db,sid):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS pin (id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT NOT NULL, model TEXT, effort TEXT);
        CREATE TABLE IF NOT EXISTS turns (seq INTEGER PRIMARY KEY, request_id TEXT UNIQUE, created TEXT,
            fingerprint TEXT, message TEXT, model TEXT, effort TEXT, status TEXT, reply TEXT, models TEXT);
    """)
    db.execute('INSERT OR IGNORE INTO pin(id,sid) VALUES (1,?)',(sid,))
    db.commit()

def current_route(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='binding'").fetchone():
        row=db.execute('SELECT sid,project FROM binding WHERE id=1').fetchone()
        if not row:
            raise RuntimeError('Chat binding incomplete. Check before sending.')
        return row
    return None

def fixed_chat(req, args, env, call, base):
    action = req['fixed']
    if action=='list':
        emit('RUN')
        return list_chats(req,env)
    if action not in ('init','status','history','send','acknowledge','inspect','bind'):
        raise RuntimeError('Unknown fixed chat action')
    asked=req.get('session_id')
    if action in ('inspect','bind','send','acknowledge') or asked is not None:
        if not isinstance(asked,str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',asked):
            raise RuntimeError('Include the full session_id from status or list')
    if action=='inspect':
        emit('RUN')
        return dict(target_info(asked,env)[0],status='inspected')
    if action=='bind' and req.get('confirmed') is not True:
        raise RuntimeError('A human must choose the session before binding')
    if action=='acknowledge' and req.get('confirmed') is not True:
        raise RuntimeError('Explicit confirmation is required to acknowledge uncertain delivery')
    rid = req.get('request_id')
    if rid is not None or action in ('send','acknowledge'):
        if not isinstance(rid,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{7,95}',rid):
            raise RuntimeError('Invalid request_id')
    dbfile = base/'chat.sqlite3'
    project = base/'project'
    if action=='init':
        project.mkdir(parents=True,exist_ok=True)
    elif not dbfile.is_file():
        raise RuntimeError('Fixed chat state missing. Check workstation before initializing.')
    # Separate SQLite lock survives across commits but is released on process death.
    with closing(sqlite3.connect(base/'writer.lock',timeout=0)) as lock, closing(sqlite3.connect(dbfile)) as primary, ExitStack() as stack:
        if action not in ('status','history'):
            try:
                lock.execute('BEGIN IMMEDIATE')
            except sqlite3.OperationalError:
                raise RuntimeError('Fixed chat busy. Check status later.')
        primary.row_factory=sqlite3.Row
        if action=='init':
            create_store(primary,str(uuid.uuid4()))
        original=str(uuid.UUID(primary.execute('SELECT sid FROM pin WHERE id=1').fetchone()[0]))
        route=current_route(primary)
        active=str(uuid.UUID(route['sid'])) if route else original
        sid=asked or active
        if action!='bind' and sid!=active:
            raise RuntimeError('Bound session changed. Inspect and bind the intended chat before sending.')
        if action=='bind':
            emit('RUN')
            info,_,_=target_info(sid,env)
            require_idle(info)
            if sid==original and Path(info['project'])!=project:
                raise RuntimeError('Original chat project mismatch')
            if active!=sid:
                oldfile=base/('linked-'+active+'.sqlite3') if active!=original else dbfile
                if not oldfile.is_file():
                    raise RuntimeError('Current receipts missing; cannot safely switch')
                with closing(sqlite3.connect(oldfile)) as previous:
                    if previous.execute("SELECT 1 FROM turns WHERE status='pending'").fetchone():
                        raise RuntimeError('Resolve the pending turn before switching')
        db=primary
        if sid!=original:
            store=base/('linked-'+sid+'.sqlite3')
            if action!='bind' and not store.is_file():
                raise RuntimeError('Linked chat state missing. No message sent.')
            db=stack.enter_context(closing(sqlite3.connect(store)))
            db.row_factory=sqlite3.Row
            if action=='bind':
                create_store(db,sid)
        pin=db.execute('SELECT * FROM pin WHERE id=1').fetchone()
        if not pin or pin['sid']!=sid:
            raise RuntimeError('Receipt store does not match requested session')
        if action=='bind':
            with primary:
                primary.execute('BEGIN IMMEDIATE')
                primary.execute('CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1),sid TEXT,project TEXT,title TEXT)')
                primary.execute('INSERT OR REPLACE INTO binding VALUES(1,?,?,?)',(sid,info['project'],info['title']))
            return dict(info,status='bound',previous=active,original=original)
        title='Codex ToDesk'
        if sid!=original:
            project=Path(route['project'])
            title=primary.execute('SELECT title FROM binding WHERE id=1').fetchone()[0]
        result={'session_id':sid,'name':title,'model':pin['model'],'effort':pin['effort'],'original':original}
        pending=db.execute("SELECT request_id FROM turns WHERE status='pending'").fetchone()
        total=db.execute("SELECT count(*) FROM turns WHERE status='received'").fetchone()[0]
        if action=='history':
            limit=req.get('limit',3)
            if type(limit)!=int or not 1<=limit<=10:
                raise RuntimeError('Invalid history limit')
            rows=db.execute("""SELECT seq,request_id,created,message,reply,status,model,effort FROM turns
              WHERE seq < ? AND (? IS NULL OR request_id=?) ORDER BY seq DESC LIMIT ?""",
              (req.get('before',2**63-1),rid,rid,limit))
            return dict(result,status='history',turns=list(reversed([dict(row) for row in rows])))
        if action=='acknowledge':
            if not pending or pending[0]!=rid:
                raise RuntimeError('No matching unresolved turn')
            db.execute("UPDATE turns SET status='unconfirmed' WHERE request_id=?",(rid,))
            db.commit()
            return dict(result,status='unconfirmed',request_id=rid)
        native=native_file(sid,env)
        if action in ('init','status'):
            state='pending' if pending else 'ready' if native else 'missing' if total or sid!=original else 'reserved'
            return dict(result,status=state,received=total,pending=pending[0] if pending else None,native=bool(native))
        message=req.get('prompt')
        if not isinstance(message,str) or not message.strip() or len(message)>20000:
            raise RuntimeError('Invalid text message')
        key=json.dumps({k:req[k] for k in ('prompt','model','effort') if k in req},sort_keys=True)
        fingerprint=hashlib.sha256(key.encode()).hexdigest()
        old=db.execute('SELECT * FROM turns WHERE request_id=?',(rid,)).fetchone()
        if old:
            if old['fingerprint']!=fingerprint:
                raise RuntimeError('request_id already used for different text or options')
            if old['status']!='received':
                raise RuntimeError('Unconfirmed receipt. Do not resend. Check history.')
            return dict(result,status='received',request_id=rid,seq=old['seq'],reply=old['reply'],replayed=True,
                        model=old['model'],effort=old['effort'],reported_models=json.loads(old['models']))
        if pending:
            raise RuntimeError('Unresolved delivery. Check status/history before proceeding.')
        if (total or sid!=original) and not native:
            raise RuntimeError('Native session missing. Stopped to avoid losing context. History is still available.')
        if native:
            emit('RUN')
            info,native,stat=target_info(sid,env)
            require_idle(info)
            if Path(info['project'])!=project:
                raise RuntimeError('Target project changed. Inspect the target again.')
        if not project.is_dir():
            raise RuntimeError('Fixed project directory missing')
        model=req.get('model',pin['model'])
        effort=req.get('effort',pin['effort'])
        configure(args,model,effort,env)
        args.extend(['--resume',sid] if native else ['--session-id',sid,'--name',result['name']])
        timeout=min(300,max(1,req['timeout_ms']/1000))
        if native:
            now=native.stat()
            if (stat.st_size,stat.st_mtime_ns)!=(now.st_size,now.st_mtime_ns):
                raise RuntimeError('Target changed while preparing delivery. No message sent.')
        seq=db.execute("""INSERT INTO turns(request_id,created,fingerprint,message,model,effort,status)
                        VALUES(?,?,?,?,?,?,'pending')""",
                       (rid,datetime.now(timezone.utc).isoformat(),fingerprint,message,model,effort)).lastrowid
        db.commit()
        emit('RUN')
        data=call(args,message,timeout,project)
        if data.get('session_id')!=sid:
            raise RuntimeError('Claude returned a different session ID. Check status, do not resend.')
        reply=data.get('result')
        if not isinstance(reply,str) or not reply.strip():
            raise RuntimeError('Empty Claude response, check status')
        models=list((data.get('modelUsage') or {}).keys())
        db.execute("UPDATE turns SET status='received',reply=?,models=? WHERE seq=?",(reply,json.dumps(models),seq))
        db.execute('UPDATE pin SET model=?,effort=? WHERE id=1',(model,effort))
        db.commit()
        return dict(result,status='received',request_id=rid,seq=seq,reply=reply,model=model,effort=effort,
                    reported_models=models,native=bool(native_file(sid,env)))

def run():
    cli = Path.home() / '.local' / 'bin' / 'claude.exe'
    if not cli.is_file():
        raise RuntimeError('Claude Code is missing on the workstation')
    env = dict(os.environ, AGENT_PEER_DEPTH='1')
    for key in tuple(env):
        if key.upper() in ('ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','ANTHROPIC_BASE_URL',
                            'OPENAI_API_KEY','OPENAI_BASE_URL','CODEX_API_KEY',
                            'CLAUDE_CODE_USE_BEDROCK','CLAUDE_CODE_USE_VERTEX','CLAUDE_CODE_USE_FOUNDRY'):
            del env[key]
    with tempfile.TemporaryDirectory(prefix='td-claude-') as folder:
        def call(args, prompt, timeout, cwd=folder):
            p = subprocess.run([str(cli), *args], input=prompt.encode(), capture_output=True,
                               cwd=cwd, env=env, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                data = json.loads(p.stdout)
            except ValueError:
                raise RuntimeError('Claude CLI returned no JSON (exit %s). Check login and CLI flags.' % p.returncode)
            if p.returncode or not isinstance(data,dict) or data.get('is_error'):
                raise RuntimeError('Claude CLI failed (exit %s). Check login and CLI flags.' % p.returncode)
            return data
        auth = call(['auth','status'], '', 20)
        if not auth.get('loggedIn') or auth.get('authMethod') not in ('claude.ai','oauth'):
            raise RuntimeError('Claude subscription login required on the workstation')
        emit('READY')
        header = input().split('.')
        count = int(header[0])
        if len(header)!=2 or not 1 <= count <= 512:
            raise RuntimeError('Invalid message size')
        parts = []
        for i in range(count):
            emit('IN',i)
            parts.append(input())
        blob = base64.b64decode(''.join(parts),validate=True)
        if hashlib.sha256(blob).hexdigest()!=header[1]:
            raise RuntimeError('Transfer failed integrity check')
        request = json.loads(zlib.decompress(blob))
        if request.get('check'):
            return {'ok':True, 'login':'subscription'}
        args = ['--print','--output-format','json','--tools','','--disallowedTools','mcp__*',
                '--strict-mcp-config','--mcp-config','{"mcpServers":{}}','--safe-mode','--restricted',
                '--permission-mode','dontAsk','--permission-prompts','none','--disable-slash-commands']
        if 'fixed' in request:
            return fixed_chat(request,args,env,call,Path(os.environ['LOCALAPPDATA'])/'ToDeskClaude'/'fixed')
        args.append('--no-session-persistence')
        configure(args,request.get('model'),request.get('effort'),env)
        emit('RUN')
        data = call(args, request['prompt'], min(300,max(1,request.get('timeout_ms',180000)/1000)))
        if not isinstance(data.get('result'),str) or not data['result'].strip():
            raise RuntimeError('Empty Claude response')
        return {'result':data['result'], 'modelUsage':{k:{} for k in (data.get('modelUsage') or {})}}

def reply():
    try:
        result = run()
    except subprocess.TimeoutExpired:
        result = {'error':'Remote Claude timed out'}
    except RuntimeError as e:
        result = {'error':str(e)}
    except Exception as e:
        result = {'error':'Remote protocol error: ' + type(e).__name__}
    payload = zlib.compress(json.dumps(result,ensure_ascii=False).encode())
    text = base64.b64encode(payload).decode()
    emit('OUT',hashlib.sha256(payload).hexdigest())
    for pos in range(0,len(text),128):
        emit('DATA',str(pos//128)+'.'+text[pos:pos+128])
        if (pos//128)%8==7:
            emit('ACK')
            if input()!='ok':
                sys.exit(2)
    emit('DONE')

if __name__=='__main__':
    # Bound an abandoned input wait if the transport disappears mid-frame.
    watchdog = threading.Timer(440, lambda: os._exit(2))
    watchdog.daemon = True
    watchdog.start()
    try:
        reply()
    finally:
        watchdog.cancel()
