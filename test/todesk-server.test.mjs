import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {InMemoryTransport} from '@modelcontextprotocol/sdk/inMemory.js';
import {root} from '../src/bridge.mjs';
import {configuredPython, createServer, createTools} from '../skills/todesk-claude/scripts/server.mjs';

const read = result => JSON.parse(result.content[0].text);
const sid = randomUUID();
const turn = {action: 'send', session_id: sid, request_id: randomUUID(), message: '多轮测试 🌱'};

test('ToDesk MCP lists three tools offline and blocks unknown input before transport', async t => {
  const requests = [];
  const tools = createTools(async request => {
    requests.push(request);
    return {ok: true, login: 'subscription'};
  }, null);
  const server = createServer(tools);
  const client = new Client({name: 'test', version: '1'});
  const [a, b] = InMemoryTransport.createLinkedPair();
  t.after(async () => { await client.close(); await server.close(); });
  await server.connect(a);
  await client.connect(b);
  const {version} = JSON.parse(await fs.readFile(path.join(root, 'package.json'), 'utf8'));
  assert.deepEqual(client.getServerVersion(), {name: 'todesk-claude', version});
  assert.deepEqual((await client.listTools()).tools.map(x => x.name).sort(),
    ['todesk_claude_chat', 'todesk_claude_check', 'todesk_claude_discuss']);
  assert.deepEqual(requests, []);
  const result = await client.callTool({name: 'todesk_claude_check', arguments: {}});
  assert.equal(read(result).ok, true);
  for (const [tool, args] of [['chat', {...turn, files: ['x']}], ['discuss', {access: 'edit'}], ['check', {command: 'x'}]]) {
    const blocked = await client.callTool({name: 'todesk_claude_' + tool, arguments: args});
    assert.equal(blocked.isError, true);
  }
  assert.deepEqual(requests, [{check: true}]);
});

test('ToDesk config rejects missing, malformed and non-Python paths without echoing settings', async t => {
  const folder = await fs.mkdtemp(path.join(os.tmpdir(), 'todesk-config-'));
  t.after(() => fs.rm(folder, {recursive: true, force: true}));
  const file = path.join(folder, 'settings.json');
  const bad = () => assert.rejects(configuredPython(file), err =>
    /Install-ToDesk/.test(err.message) && !err.message.includes('private'));
  await bad();
  await fs.writeFile(file, '{"secret":"private"');
  await bad();
  const cfg = {deviceId: '123456', expectedHost: 'private', cliPath: 'cli', powerShellPath: 'pwsh'};
  for (const pythonPath of ['python.exe', 'C:/temp/other.exe', '//share/private/python.exe']) {
    await fs.writeFile(file, JSON.stringify({...cfg, pythonPath}));
    await bad();
  }
  const pythonPath = 'C:/Program Files/Python/python.exe';
  await fs.writeFile(file, JSON.stringify({...cfg, pythonPath}));
  assert.equal(await configuredPython(file), pythonPath);
});

test('ToDesk chat preserves the selected session, distinguishes unset from reset and validates receipts', async () => {
  const requests = [];
  const {chat} = createTools(async request => {
    requests.push(request);
    return {session_id: sid, request_id: request.request_id, status: 'received', reply: 'ok'};
  }, null);
  await chat({...turn, session_id: sid.toUpperCase()});
  assert.deepEqual(requests[0], {fixed: 'send', request_id: turn.request_id, session_id: sid,
    prompt: turn.message, timeout_ms: 180000});
  await chat({...turn, request_id: randomUUID(), model: 'auto', effort: 'high'});
  assert.equal(requests[1].model, null);
  assert.equal(requests[1].effort, 'high');
  for (const invalid of [{files: ['x']}, {session_id: undefined}, {session_id: 'partial'}, {message: '  '},
    {request_id: '../test1'}, {action: 'history'}, {model: '--bad'}, {confirmed: true}]) {
    await assert.rejects(chat({...turn, ...invalid}));
  }
  assert.equal(requests.length, 2);
  for (const invalid of [{session_id: randomUUID()}, {status: 'pending'}, {reply: ' '}, {request_id: randomUUID()}]) {
    const bad = createTools(async () => ({status: 'received', session_id: sid, request_id: turn.request_id, reply: 'yes', ...invalid}), null);
    await assert.rejects(bad.chat(turn), /Do not resend/);
  }
});

test('ToDesk inspection does not send, and binding or acknowledging a pending turn requires a human choice', async () => {
  const requests = [];
  const {chat} = createTools(async request => {
    requests.push(request);
    const status = {list: 'listed', inspect: 'inspected', bind: 'bound', init: 'reserved',
      status: 'pending', history: 'history', acknowledge: 'unconfirmed'}[request.fixed];
    return {session_id: sid, request_id: request.request_id, status, chats: [], turns: []};
  }, null);
  assert.equal(read(await chat({action: 'list', offset: 60})).status, 'listed');
  assert.equal(read(await chat({action: 'inspect', session_id: sid})).status, 'inspected');
  assert.equal(read(await chat({action: 'init'})).status, 'reserved');
  assert.equal(read(await chat({})).status, 'pending');
  assert.equal(read(await chat({action: 'history', request_id: turn.request_id})).status, 'history');
  for (const action of ['bind', 'acknowledge']) {
    const args = {action, session_id: sid, ...(action === 'acknowledge' ? {request_id: turn.request_id} : {})};
    await assert.rejects(chat(args), /confirmation/);
    await assert.rejects(chat({...args, confirmed: true, session_id: undefined}), /session ID/);
    await chat({...args, confirmed: true});
    assert.equal(requests.at(-1).confirmed, true);
  }
  assert.equal(requests.length, 7);
  assert(requests.every(r => !('prompt' in r)));
});

test('ToDesk discussion preserves round limits and model choices, with no diff or edit access', async t => {
  const sent = [], saved = [];
  const folder = await fs.mkdtemp(path.join(os.tmpdir(), 'td-files-'));
  t.after(() => fs.rm(folder, {recursive: true, force: true}));
  await fs.mkdir(path.join(folder, '.local'));
  await fs.writeFile(path.join(folder, '.local', 'todesk.json'), 'private configuration');
  const {exchange} = createTools(async request => {
    sent.push(request);
    return {result: '双检 👍', modelUsage: {test: {}}, warnings: ['terminal exit unconfirmed']};
  }, state => saved.push(state));
  const invoke = async args => read(await exchange({...args, format: 'json'}));
  const first = await invoke({objective: '研究', host_message: "' $x; 中文", max_rounds: 2,
    model: 'opus', effort: 'high', cwd: root, files: ['package.json']});
  assert.match(sent[0].prompt, /FILE package\.json/);
  assert.doesNotMatch(sent[0].prompt, /STAGED DIFF/);
  const next = {session_id: first.session_id, host_message: '复述代号', action: 'continue', files: []};
  await assert.rejects(invoke({...next, max_rounds: 3}), /immutable/);
  const last = await invoke(next);
  assert.equal(last.stop_reason, 'round-limit');
  assert.equal(last.read_only, true);
  assert.equal(sent[1].model, 'opus');
  assert.equal(sent[1].effort, 'high');
  assert(sent[1].prompt.includes('双检 👍') && sent[1].prompt.includes("' $x; 中文"));
  assert.doesNotMatch(sent[1].prompt, /FILE package\.json/);
  assert.deepEqual(last.transcript.at(-1).warnings, ['terminal exit unconfirmed']);
  assert.equal(saved.at(-1).transport, 'todesk');
  const status = await invoke({session_id: first.session_id, action: 'status'});
  assert.deepEqual(status.transcript, last.transcript);
  await assert.rejects(invoke(next), /closed/);
  await assert.rejects(invoke({...next, access: 'edit'}));
  await assert.rejects(invoke({...next, include_diff: true}));
  for (const input of [{files: ['test.txt']}, {cwd: folder, files: ['.local/todesk.json']}]) {
    const result = await invoke({objective: 'test', host_message: 'test', ...input});
    assert.equal(result.stop_reason, 'peer-error');
    assert.match(result.transcript.at(-1).text, /require cwd|Credential\/config/);
  }
  assert.equal(sent.length, 2);
});

test('ToDesk failures never retry or fall back, and nested requests are rejected', async t => {
  let calls = 0;
  const tools = createTools(async () => { calls++; throw Error('offline'); }, null);
  const discussion = {objective: 'test', host_message: 'test', format: 'json'};
  const result = await tools.exchange(discussion);
  assert.equal(result.isError, true);
  assert.equal(read(result).stop_reason, 'peer-error');
  await assert.rejects(tools.chat(turn), /offline/);
  assert.equal(calls, 2);
  const old = process.env.AGENT_PEER_DEPTH;
  t.after(() => {
    if (old === undefined) delete process.env.AGENT_PEER_DEPTH;
    else process.env.AGENT_PEER_DEPTH = old;
  });
  process.env.AGENT_PEER_DEPTH = '1';
  await assert.rejects(tools.check(), /Recursive/);
  await assert.rejects(tools.chat(turn), /Recursive/);
  await assert.rejects(tools.exchange(discussion), /Recursive/);
  assert.equal(calls, 2);
});
