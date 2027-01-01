import {spawnSync} from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {root} from '../src/bridge.mjs';
import {locatePeer} from '../src/locate.mjs';

const name = 'todesk-claude';
const skill = 'skills/' + name;
const read = async file => {
  try { return await fs.readFile(file, 'utf8'); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
};
async function save(file, text) {
  await fs.mkdir(path.dirname(file), {recursive:true});
  const temp = file + '.tmp-' + process.pid;
  await fs.writeFile(temp, text, {flag:'wx'});
  await fs.rename(temp, file);
}

export function toDeskTimeout(toml) {
  const section = /^(\[mcp_servers\.todesk-claude\][ \t]*\r?\n)([\s\S]*?)(?=^\[|(?![\s\S]))/m;
  if (!section.test(toml)) throw Error('Codex did not write the expected ToDesk section.');
  return toml.replace(section, (_, header, body) =>
    header + 'tool_timeout_sec = 480\n' + body.replace(/^[ \t]*tool_timeout_sec\s*=.*(?:\r?\n|$)/gm, ''));
}

export async function installToDesk(settings, {
  source = root, home = process.env.CODEX_HOME || path.join(os.homedir(), '.codex'),
  codex, replace = false, skip = false,
  run = (exe, args) => spawnSync(exe, args, {encoding:'utf8', windowsHide:true, timeout:30000})
} = {}) {
  const {deviceId, expectedHost, cliPath, pythonPath, powerShellPath} = settings;
  if (typeof deviceId !== 'string' || !/^[0-9]{6,16}$/.test(deviceId) ||
      !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(expectedHost || '') ||
      ![cliPath, pythonPath, powerShellPath].every(p => typeof p === 'string' && path.isAbsolute(p))) {
    throw Error('Invalid ToDesk host, device or executable path.');
  }
  const local = path.join(source, '.local/todesk.json');
  const files = new Map([[local, JSON.stringify({deviceId, expectedHost, cliPath, pythonPath, powerShellPath}, null, 2)]]);
  const config = path.join(home, 'config.toml');
  const server = path.join(source, skill, 'scripts/server.mjs');
  const execute = args => {
    const r = run(codex, ['mcp', ...args]);
    if (r.status !== 0 || r.error) throw Error('Codex MCP ' + args[0] + ' failed. Check your Codex CLI and config.toml.');
    return JSON.parse(r.stdout || 'null');
  };
  if (!skip) {
    if (!path.isAbsolute(home)) throw Error('CODEX_HOME must be absolute.');
    if (!codex) throw Error('Codex CLI missing. Specify -CodexPath.');
    await fs.access(server);
    const current = execute(['list', '--json']).find(item => item.name === name);
    const target = path.join(home, skill);
    const previous = await read(path.join(target, 'SKILL.md'));
    const managed = previous?.includes('agent-peer-bridge') &&
      current?.transport?.type === 'stdio' && current.transport.args?.length === 1 &&
      /[\\/]skills[\\/]todesk-claude[\\/]scripts[\\/]server\.mjs$/i.test(current?.transport?.args?.[0] || '');
    if (!replace && ((current && !managed) || (previous !== null && !previous.includes('agent-peer-bridge')) ||
        (previous === null && await read(path.join(target, 'agents/openai.yaml')) !== null))) {
      throw Error('An existing todesk-claude registration or skill was found. Review it before using -ReplaceExisting.');
    }
    for (const file of ['SKILL.md', 'agents/openai.yaml']) {
      files.set(path.join(target, file), await fs.readFile(path.join(source, skill, file), 'utf8'));
    }
  }

  // Only the local settings contain the device and hostname. Never put them in shared MCP arguments.
  const originals = new Map();
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  for (const file of [...files.keys(), ...(skip ? [] : [config])]) {
    const before = await read(file);
    originals.set(file, before);
    if (before !== null) await fs.copyFile(file, file + '.peer-backup-' + stamp, fs.constants.COPYFILE_EXCL);
  }
  const changed = [];
  try {
    for (const [file, text] of files) {
      await save(file, text);
      changed.push(file);
    }
    if (skip) return;
    const env = {CODEX_HOME:home, USERPROFILE:os.homedir(), HOME:os.homedir(),
      SystemRoot:process.env.SystemRoot, LOCALAPPDATA:process.env.LOCALAPPDATA};
    const args = Object.entries(env).filter(([,v]) => v).flatMap(([k,v]) => ['--env', k + '=' + v]);
    changed.push(config);
    const result = run(codex, ['mcp', 'add', name, ...args, '--', process.execPath, server]);
    if (result.error || result.status !== 0) throw Error('Codex MCP registration failed.');
    await save(config, toDeskTimeout(await fs.readFile(config, 'utf8')));
    const installed = execute(['get', name, '--json']);
    if (installed.transport?.args?.[0] !== server || installed.tool_timeout_sec !== 480) {
      throw Error('Codex did not retain the expected ToDesk configuration.');
    }
  } catch (error) {
    for (const file of changed.reverse()) {
      const before = originals.get(file);
      if (before === null) await fs.rm(file, {force:true});
      else await save(file, before);
    }
    throw error;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const [deviceId, expectedHost, cliPath, pythonPath, powerShellPath, ...flags] = process.argv.slice(2);
    const skip = flags.includes('--skip-register');
    const explicit = flags.find(f => f.startsWith('--codex='))?.slice('--codex='.length);
    const codex = skip ? null : (await locatePeer('codex', {explicit})).path;
    await installToDesk({deviceId, expectedHost, cliPath, pythonPath, powerShellPath},
      {skip, codex, replace:flags.includes('--replace-existing')});
    console.log(skip ? 'Saved private ToDesk settings. Registration skipped.' :
      'Installed todesk-claude. Restart Codex. Ask for a ToDesk connection check before your first chat.');
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
