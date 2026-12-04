#!/usr/bin/env node
// agent-modeling: per-project setup for the agent-modeling package.
// Installed with `pnpm add -D github:Made-of-Clay/agent-modeling#<ref>`.
import { spawnSync } from 'node:child_process';
import {
  copyFileSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readFileSync,
  realpathSync,
  symlinkSync,
  unlinkSync,
  writeFileSync,
} from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const TOOL_ROOT = dirname(dirname(realpathSync(fileURLToPath(import.meta.url))));
const PKG = JSON.parse(readFileSync(join(TOOL_ROOT, 'package.json'), 'utf8'));
const VERSION = readVersion();
const REF = readRef();

function readVersion() {
  try {
    return readFileSync(join(TOOL_ROOT, 'VERSION'), 'utf8').trim();
  } catch {
    return PKG.version || '0.0.0';
  }
}

function readRef() {
  const result = spawnSync('git', ['-C', TOOL_ROOT, 'describe', '--tags', '--always', '--dirty'], {
    encoding: 'utf8',
  });
  if (result.status === 0) return result.stdout.trim();
  return PKG.gitHead || VERSION;
}

function info(message) {
  console.log(`  ${message}`);
}

function warn(message) {
  console.error(`warning: ${message}`);
}

function die(message) {
  console.error(`error: ${message}`);
  process.exit(1);
}

function findPython() {
  for (const candidate of ['python3', 'python']) {
    const result = spawnSync(
      candidate,
      ['-c', 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'],
      { encoding: 'utf8' },
    );
    if (result.status === 0) return candidate;
  }
  die('Python 3.9+ is required (neither python3 nor python found)');
}

function checkNode() {
  const [major, minor] = process.versions.node.split('.').map(Number);
  if (major < 20 || (major === 20 && minor < 9)) {
    die(`Node.js 20.9+ is required (found ${process.versions.node})`);
  }
}

function linkDir(target, link) {
  const realTarget = realpathSync(target);
  let stat = null;
  try {
    stat = lstatSync(link);
  } catch {
    stat = null;
  }
  if (stat) {
    if (stat.isSymbolicLink()) {
      let current = null;
      try {
        current = realpathSync(link);
      } catch {
        current = null;
      }
      if (current === realTarget) {
        info(`already linked ${link}`);
        return;
      }
      unlinkSync(link);
    } else {
      die(`${link} already exists and is not a symlink; move it aside and re-run init`);
    }
  }
  mkdirSync(dirname(link), { recursive: true });
  symlinkSync(target, link, process.platform === 'win32' ? 'junction' : 'dir');
  info(`linked ${link} -> ${target}`);
}

function writeBlock(path, block) {
  const start = '<!-- agent-modeling:start -->';
  const end = '<!-- agent-modeling:end -->';
  let text = existsSync(path) ? readFileSync(path, 'utf8') : '';
  if (text.includes(start) && text.includes(end)) {
    text = text.split(start)[0] + block + text.split(end, 1)[1];
  } else {
    text = (text.trim() ? `${text.replace(/\s+$/, '')}\n\n` : '') + block + '\n';
  }
  writeFileSync(path, text, 'utf8');
}

function excludeFromGit(project) {
  const infoDir = join(project, '.git', 'info');
  try {
    if (!lstatSync(join(project, '.git')).isDirectory()) return;
  } catch {
    return;
  }
  mkdirSync(infoDir, { recursive: true });
  const path = join(infoDir, 'exclude');
  const current = existsSync(path) ? readFileSync(path, 'utf8') : '';
  const lines = current.split('\n');
  const wanted = ['.agent-modeling.local.json', '/node_modules', '/pipeline', '/.agents/skills', '/.claude/skills'];
  const missing = wanted.filter((line) => !lines.includes(line));
  if (missing.length === 0) return;
  const next = `${current.replace(/\s+$/, '')}\n${missing.join('\n')}\n`;
  writeFileSync(path, next, 'utf8');
}

function writeProjectFiles(project, block) {
  const pin = {
    schema_version: 1,
    name: PKG.name,
    version: VERSION,
    ref: REF,
  };
  writeFileSync(join(project, '.agent-modeling.json'), `${JSON.stringify(pin, null, 2)}\n`, 'utf8');
  writeFileSync(
    join(project, '.agent-modeling.local.json'),
    `${JSON.stringify({ tool_root: TOOL_ROOT }, null, 2)}\n`,
    'utf8',
  );
  excludeFromGit(project);
  writeBlock(join(project, 'AGENTS.md'), block);
  writeBlock(join(project, 'CLAUDE.md'), block);
}

function blenderPath(python) {
  const script = join(TOOL_ROOT, '.agents', 'skills', 'blender-core', 'scripts', 'run_in_blender.py');
  const result = spawnSync(python, [script, '--which'], { encoding: 'utf8' });
  const out = (result.stdout || '').trim().split('\n').filter(Boolean);
  return result.status === 0 && out.length > 0 ? out[out.length - 1] : null;
}

function nodeTool(...parts) {
  const candidates = [
    join(TOOL_ROOT, 'node_modules', ...parts),
    join(TOOL_ROOT, 'pipeline', 'node_modules', ...parts),
  ];
  if (basename(dirname(TOOL_ROOT)) === 'node_modules') {
    candidates.push(join(dirname(TOOL_ROOT), ...parts));
  }
  return candidates.find((path) => existsSync(path)) || null;
}

function usage() {
  console.log(`agent-modeling ${VERSION} (${REF})

Usage:
  agent-modeling init [--project DIR] [--claude|--no-claude]
  agent-modeling doctor [--project DIR]
  agent-modeling env [--project DIR]
  agent-modeling version
  agent-modeling help

init:
  Links this package's pipeline/ and .agents/skills/ into a project, records the
  version in .agent-modeling.json, writes an AGENTS.md/CLAUDE.md block, and
  verifies the skills. Idempotent. Run it after installing or reinstalling the
  package in a project.

  --project DIR   project to set up (default: current directory)
  --claude        always create .claude/skills
  --no-claude     never create .claude/skills (default: only if .claude/ exists)

env:
  Prints AGENT_MODELING_ROOT and AGENT_MODELING_WORKSPACE for this project.`);
}

function parseProject(rest) {
  let project = process.cwd();
  let claude = 'auto';
  for (let i = 0; i < rest.length; i += 1) {
    const arg = rest[i];
    if (arg === '--project') {
      if (i + 1 >= rest.length) die('--project needs a value');
      project = rest[i + 1];
      i += 1;
    } else if (arg === '--claude') {
      claude = 'yes';
    } else if (arg === '--no-claude') {
      claude = 'no';
    } else if (arg === '-h' || arg === '--help') {
      usage();
      process.exit(0);
    } else {
      die(`unknown option: ${arg}`);
    }
  }
  project = resolve(project);
  if (!existsSync(project)) die(`project directory not found: ${project}`);
  return { project, claude };
}

function init(rest) {
  const { project, claude } = parseProject(rest);
  const python = findPython();
  checkNode();

  if (!existsSync(join(TOOL_ROOT, '.agents', 'skills'))) {
    die(`skills missing from ${TOOL_ROOT}; reinstall the package`);
  }

  info(`tool:    ${TOOL_ROOT}`);
  info(`project: ${project}`);

  mkdirSync(join(project, 'assets'), { recursive: true });
  const assetsReadme = join(TOOL_ROOT, 'assets', 'README.md');
  if (existsSync(assetsReadme) && !existsSync(join(project, 'assets', 'README.md'))) {
    copyFileSync(assetsReadme, join(project, 'assets', 'README.md'));
    info('created assets/README.md');
  }

  let claudeNote = '';
  const sameProject = realpathSync(project) === realpathSync(TOOL_ROOT);
  if (sameProject) {
    warn('project is the package root; skipping pipeline/.agents links');
  } else {
    linkDir(join(TOOL_ROOT, 'pipeline'), join(project, 'pipeline'));
    linkDir(join(TOOL_ROOT, '.agents', 'skills'), join(project, '.agents', 'skills'));
    const wantClaude = claude === 'yes' || (claude === 'auto' && existsSync(join(project, '.claude')));
    if (wantClaude) {
      const claudeSkills = join(project, '.claude', 'skills');
      let existing = null;
      try {
        existing = lstatSync(claudeSkills);
      } catch {
        existing = null;
      }
      if (existing && !existing.isSymbolicLink()) {
        warn(`${claudeSkills} exists and is not a symlink; leaving it alone`);
      } else {
        linkDir(join(TOOL_ROOT, '.agents', 'skills'), claudeSkills);
        claudeNote = ' (and .claude/skills/)';
      }
    }
  }

  const block = `<!-- agent-modeling:start -->
## agent-modeling

- Package: ${PKG.name} ${VERSION} (ref ${REF})
- Installed at: ${TOOL_ROOT}
- Skills: .agents/skills/${claudeNote}
- Pipeline: pipeline/
- Generated work: assets/<name>/
- Start with .agents/skills/asset-from-reference/SKILL.md.

Work from this project root. The pipeline/ and .agents/skills/ links point into
node_modules/agent-modeling: do not edit through them. Re-run
\`pnpm exec agent-modeling init\` after reinstalling the package.
<!-- agent-modeling:end -->`;

  writeProjectFiles(project, block);

  info('verifying skills');
  const check = spawnSync(
    python,
    ['-I', join(TOOL_ROOT, 'pipeline', 'scripts', 'check_skills.py')],
    { cwd: project, stdio: 'inherit' },
  );
  if (check.status !== 0) die('skill check failed');

  const blender = blenderPath(python);
  if (blender) {
    info(`Blender: ${blender}`);
  } else {
    warn('Blender not found; install Blender >= 5.0 or set BLENDER_EXE (see README)');
  }

  console.log(`
Done. Next:
  cd "${project}"
  pnpm exec agent-modeling doctor
  # then ask your agent for a model from a reference image`);
}

function doctor(rest) {
  const { project } = parseProject(rest);
  const python = findPython();

  console.log(`agent-modeling ${VERSION} (${REF})`);
  console.log(`tool root: ${TOOL_ROOT}`);
  console.log(`project:   ${project}`);

  const py = spawnSync(python, ['--version'], { encoding: 'utf8' });
  console.log(`python:    ${(py.stdout || py.stderr).trim()}`);
  console.log(`node:      ${process.versions.node}`);

  const pnpm = spawnSync('pnpm', ['--version'], { encoding: 'utf8' });
  console.log(`pnpm:      ${pnpm.status === 0 ? pnpm.stdout.trim() : 'MISSING (need >= 9)'}`);

  const blender = blenderPath(python);
  console.log(`blender:   ${blender || 'MISSING (need >= 5.0; set BLENDER_EXE)'}`);

  const cli = nodeTool('@gltf-transform', 'cli', 'bin', 'cli.js');
  const validator = nodeTool('gltf-validator', 'package.json');
  if (cli && validator) {
    console.log('node tools: installed');
  } else {
    console.log('node tools: MISSING (run: pnpm install)');
  }

  const pipeline = join(project, 'pipeline');
  try {
    console.log(`pipeline:  ${realpathSync(pipeline)}`);
  } catch {
    console.log(`pipeline:  not linked in ${project}`);
  }
  const skills = join(project, '.agents', 'skills');
  try {
    console.log(`skills:    ${realpathSync(skills)}`);
  } catch {
    console.log(`skills:    not linked in ${project}`);
  }
  const pin = join(project, '.agent-modeling.json');
  if (existsSync(pin)) console.log(`pin:       ${readFileSync(pin, 'utf8').trim()}`);
}

function shellQuote(value) {
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

function env(rest) {
  const { project } = parseProject(rest);
  if (process.platform === 'win32') {
    console.log(`$env:AGENT_MODELING_ROOT = "${TOOL_ROOT}"`);
    console.log(`$env:AGENT_MODELING_WORKSPACE = "${project}"`);
    console.log(`$env:PATH = "${join(TOOL_ROOT, 'bin')};$env:PATH"`);
  } else {
    console.log(`export AGENT_MODELING_ROOT=${shellQuote(TOOL_ROOT)}`);
    console.log(`export AGENT_MODELING_WORKSPACE=${shellQuote(project)}`);
    console.log(`export PATH=${shellQuote(join(TOOL_ROOT, 'bin'))}:"$PATH"`);
  }
}

const [command = 'help', ...rest] = process.argv.slice(2);
switch (command) {
  case 'init':
    init(rest);
    break;
  case 'doctor':
    doctor(rest);
    break;
  case 'env':
    env(rest);
    break;
  case 'version':
    console.log(`agent-modeling ${VERSION} (${REF})`);
    break;
  case 'help':
  case '-h':
  case '--help':
    usage();
    break;
  default:
    die(`unknown command: ${command} (try: agent-modeling help)`);
}
