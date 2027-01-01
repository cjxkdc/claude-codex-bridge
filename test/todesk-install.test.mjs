import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {appendFileSync, readFileSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {root, collect} from '../src/bridge.mjs';
import {installToDesk, toDeskTimeout} from '../scripts/register-todesk.mjs';

const original = 'model = "keep"\n[mcp_servers.claude-peer]\ntool_timeout_sec = 360\n';
async function fixture(t) {
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'bridge install '));
  t.after(() => fs.rm(tmp, {recursive:true, force:true}));
  const home = path.join(tmp, 'custom home'), source = path.join(tmp, 'agent-peer-bridge');
  const config = path.join(home, 'config.toml'), local = path.join(source, '.local/todesk.json');
  const skill = path.join(home, 'skills/todesk-claude/SKILL.md');
  await fs.mkdir(home);
  await fs.writeFile(config, original);
  await fs.cp(path.join(root, 'skills'), path.join(source, 'skills'), {recursive:true});
  const calls = [];
  let entry;
  const run = (exe, args) => {
    calls.push([exe, ...args]);
    assert.equal(exe, 'codex.exe');
    assert.equal(args[0], 'mcp');
    if (args[1] === 'list') return {status:0, stdout:JSON.stringify(entry ? [entry] : [])};
    if (args[1] === 'add') {
      entry = {name:'todesk-claude', transport:{type:'stdio', args:[args.at(-1)]}};
      if (!readFileSync(config, 'utf8').includes('[mcp_servers.todesk-claude]')) {
        appendFileSync(config, '[mcp_servers.todesk-claude]\ncommand = "node"\n[mcp_servers.todesk-claude.env]\nHOME = "test"\n');
      }
      return {status:0};
    }
    assert.equal(args[1], 'get');
    return {status:0, stdout:JSON.stringify({...entry, tool_timeout_sec:480})};
  };
  const settings = {deviceId:'000000', expectedHost:'test-pc', cliPath:path.join(tmp,'todesk-cli.exe'),
    pythonPath:path.join(tmp,'python.exe'), powerShellPath:path.join(tmp,'pwsh.exe')};
  const install = options => installToDesk(settings, {home, source, codex:'codex.exe', run, ...options});
  return {config, local, skill, install, settings, calls, run};
}

test('optional installer is repeatable and keeps device details out of Codex registration', async t => {
  const {install, config, local, skill, settings, calls} = await fixture(t);
  await install();
  await install();
  const toml = await fs.readFile(config, 'utf8');
  assert(toml.startsWith(original));
  assert.equal(toml.match(/tool_timeout_sec = 480/g).length, 1);
  assert(toml.includes('[mcp_servers.todesk-claude.env]'));
  assert.equal(toDeskTimeout(toml), toml);
  assert.deepEqual(JSON.parse(await fs.readFile(local, 'utf8')), settings);
  assert.match(await fs.readFile(skill, 'utf8'), /todesk_claude_check/);
  assert.doesNotMatch(JSON.stringify(calls) + toml, /000000|test-pc/);
  assert((await fs.readdir(path.dirname(skill))).some(n => n.startsWith('SKILL.md.peer-backup-')));
});

test('optional installer refuses unrelated skills and restores files after a failed migration', async t => {
  const {install, config, skill, local, run} = await fixture(t);
  await fs.mkdir(path.dirname(skill), {recursive:true});
  await fs.writeFile(skill, 'private');
  await assert.rejects(install(), /ReplaceExisting/);
  await assert.rejects(install({replace:true, run(exe, args) {
    const result = run(exe, args);
    return args[1] === 'get' ? {status:1} : result;
  }}), /failed/);
  assert.equal(await fs.readFile(config, 'utf8'), original);
  assert.equal(await fs.readFile(skill, 'utf8'), 'private');
  await assert.rejects(fs.access(local), {code:'ENOENT'});
  await install({replace:true});
  assert.match(await fs.readFile(skill, 'utf8'), /agent-peer-bridge/);
});

test('skip-register only writes private settings and rejects invalid device targets', async t => {
  const {install, calls, config, local, settings} = await fixture(t);
  const skip = {skip:true};
  await install(skip);
  settings.deviceId = '12;345';
  await assert.rejects(install(skip), /Invalid ToDesk/);
  assert.deepEqual(calls, []);
  assert.equal(await fs.readFile(config, 'utf8'), original);
  assert.equal(JSON.parse(await fs.readFile(local, 'utf8')).deviceId, '000000');
  const cwd = path.dirname(local);
  await fs.writeFile(path.join(cwd, 'other.json'), 'private');
  await assert.rejects(collect({cwd, files:['other.json'], include_diff:false}), /Credential/);
});
