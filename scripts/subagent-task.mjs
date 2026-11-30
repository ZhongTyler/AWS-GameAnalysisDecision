import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {selectProfessional} from './provider-v2.mjs';
import {containedPath, repositoryRoot, loadCatalogue} from './learning-cli.mjs';

export const subagentType = 'tw_gad_investigator';
const roles = Object.freeze({tw_gad_investigator: null, tw_gad_gameplay: 'GP', tw_gad_numbers: 'NUM', tw_gad_interaction: 'UX'});
const allowedFields = new Set(['subquestion', 'stop_when', 'selection', 'reading_budget', 'host_facts', 'agent_type', 'role', 'completion_conditions']);

function completionConditions(value) {
  if (!Array.isArray(value) || value.length > 8) throw new Error('completion_conditions must contain at most 8 task conditions');
  const ids = new Set();
  let characters = 0;
  return value.map(condition => {
    if (!condition || typeof condition !== 'object' || Array.isArray(condition)
        || Object.keys(condition).some(k => !['id', 'question'].includes(k))
        || typeof condition.id !== 'string' || !/^[a-z][a-z0-9_-]{0,63}$/.test(condition.id)
        || ids.has(condition.id) || typeof condition.question !== 'string'
        || !condition.question.trim() || condition.question.length > 800) throw new Error('Invalid or duplicate completion condition');
    ids.add(condition.id);
    characters += condition.question.length;
    if (characters > 3200) throw new Error('Completion conditions exceed the task-scope budget');
    return {id: condition.id, question: condition.question};
  });
}

function executionProfile(task, root) {
  if (task.agent_type !== undefined && typeof task.agent_type !== 'string') throw new Error('agent_type must be a string');
  if (task.role !== undefined && !['GP', 'NUM', 'UX'].includes(task.role)) throw new Error('Unknown expert role');
  const type = task.agent_type ?? (task.role === undefined ? subagentType : Object.keys(roles).find(name => roles[name] === task.role));
  if (!Object.hasOwn(roles, type)) throw new Error('Unknown or unsafe agent_type');
  if (task.role !== undefined && roles[type] !== task.role) throw new Error('agent_type and role mismatch');
  const profileFile = containedPath(root, 'agents/execution-profiles.json');
  const bytes = fs.readFileSync(profileFile, 'utf8'), data = JSON.parse(bytes);
  if (data.schema !== 'gad-execution-profiles/v1' || !Array.isArray(data.profiles)) throw new Error('Unsupported execution profiles');
  const catalogue = new Map(loadCatalogue(root).assets.map(asset => [asset.id, asset]));
  const seen = new Set();
  for (const profile of data.profiles) {
    const name = profile.agent_type;
    if (typeof name !== 'string' || !Object.hasOwn(roles, name) || seen.has(name) || profile.role !== roles[name]
        || profile.config_file !== `.codex/agents/${name}.toml`) throw new Error('Invalid execution profile identity/path');
    seen.add(name);
    const expected = roles[name] === null ? [] : [`expert-${roles[name]}`];
    if (JSON.stringify(profile.required_assets) !== JSON.stringify(expected)
        || !Array.isArray(profile.required_any_of)
        || new Set(profile.required_any_of).size !== profile.required_any_of.length
        || (roles[name] !== null && (!profile.required_any_of.length || profile.required_any_of.some(id => {
          const asset = catalogue.get(id);
          return typeof id !== 'string' || !asset || !['method', 'procedure'].includes(asset.kind) || !asset.roles.includes(profile.role);
        })))
        || (roles[name] === null && profile.required_any_of.length)) throw new Error('Invalid expert content requirements');
    if (profile.required_assets.some(id => catalogue.get(id)?.kind !== 'expert' || !catalogue.get(id).roles.includes(profile.role))) throw new Error('Invalid required expert card');
    if (typeof profile.description !== 'string' || !profile.description.trim()) throw new Error('Missing execution profile description');
  }
  if (seen.size !== Object.keys(roles).length) throw new Error('Incomplete execution profile allowlist');
  return {profile: data.profiles.find(p => p.agent_type === type), file: profileFile,
    sha256: crypto.createHash('sha256').update(bytes).digest('hex')};
}

export function prepareSubagentTask(task, root = repositoryRoot) {
  if (!task || typeof task !== 'object' || Array.isArray(task)) {
    throw new Error('Delegated task must be an object');
  }
  for (const key of Object.keys(task)) {
    if (!allowedFields.has(key)) throw new Error(`Unknown delegated-task field: ${key}`);
  }
  for (const key of ['subquestion', 'stop_when']) {
    if (typeof task[key] !== 'string' || !task[key].trim()) {
      throw new Error(`${key} must describe a concrete bounded task`);
    }
  }
  if (task.host_facts !== undefined && !Array.isArray(task.host_facts)) {
    throw new Error('host_facts must be an array');
  }
  const conditions = task.completion_conditions === undefined ? undefined : completionConditions(task.completion_conditions);
  const {profile, file, sha256} = executionProfile(task, root);
  const professional = selectProfessional(task.selection ?? {}, root, task.reading_budget ?? {});
  for (const asset of professional.assets) {
    const actualHash = crypto.createHash('sha256').update(asset.content).digest('hex');
    if (actualHash !== asset.sha256) throw new Error(`Professional content changed during selection: ${asset.id}`);
  }
  const loaded = new Set(professional.assets.filter(a => profile.role === null || a.roles?.includes(profile.role)).map(a => a.id));
  const operations = new Set(professional.assets.filter(a => ['method', 'procedure'].includes(a.kind) && a.roles.includes(profile.role)).map(a => a.id));
  const blockers = profile.required_assets.filter(id => !loaded.has(id)).map(id => ({code: 'required_professional_not_loaded', id}));
  if (profile.required_any_of.length && !profile.required_any_of.some(id => operations.has(id))) {
    blockers.push({code: 'required_operation_not_loaded', any_of: profile.required_any_of});
  }
  const configFile = containedPath(root, profile.config_file);
  const definition = fs.readFileSync(configFile, 'utf8');
  // Thin maintained presets put a simple top-level name first; do not infer it from the filename.
  const lines = definition.split(/\r?\n/).filter(line => line.trim() && !line.trimStart().startsWith('#'));
  const declarations = lines.filter(line => /^\s*name\s*=/.test(line));
  const declared = lines[0]?.match(/^name\s*=\s*(["'])([a-z0-9_]+)\1\s*(?:#.*)?$/);
  if (declarations.length !== 1 || declared?.[2] !== profile.agent_type) throw new Error('TOML name does not match execution profile');
  return {
    schema: 'gad-subagent-task/v1',
    execution_status: blockers.length ? 'blocked' : 'prepared',
    can_execute: blockers.length === 0,
    blockers,
    requested_agent_type: profile.agent_type,
    requested_role: profile.role,
    runtime_identity: null,
    execution_profile: {path: file, sha256},
    agent_definition: {
      path: configFile,
      sha256: crypto.createHash('sha256').update(definition).digest('hex'),
    },
    codex_config_overrides: {
      [`agents.${profile.agent_type}.description`]: profile.description,
      [`agents.${profile.agent_type}.config_file`]: configFile,
    },
    subquestion: task.subquestion,
    host_facts: task.host_facts ?? [],
    stop_when: task.stop_when,
    ...(conditions === undefined ? {} : {
      completion_conditions: conditions,
      completion_response_contract: {
        field: 'completion_review',
        statuses: ['addressed', 'unknown', 'not_applicable'],
        each_item: ['id', 'status', 'conclusion', 'basis'],
        unknown_requires: ['missing_facts', 'impact', 'next_check'],
        meaning: 'Task-scope accounting, not semantic approval. Address every supplied condition; justify not_applicable. Unknowns identify missing facts, the affected recommendation and a concrete next check.',
      },
    }),
    professional,
    professional_response_contract: {
      consumed_field: 'consumed_assets',
      unused_field: 'unused_assets',
      required_assets: profile.required_assets,
      required_any_of: profile.required_any_of,
      meaning: 'Full packet receipt is verified independently. Record actually used IDs/hashes as consumed_assets; account for each loaded but unused asset with id/hash/reason. Follow professional.usage and asset use_status/available for host-authorized normal/trial use. Required expert card and at least one approved operation must support a named expert result. Declarations await host semantic review.',
    },
    host_delivery: 'Return evidence and conditional findings to the original host; it owns decisions and acceptance.',
    support_effect: 'unmeasured',
  };
}

export function runSubagentTaskCli(args) {
  const options = {};
  for (let i = 0; i < args.length; i += 2) {
    if (!['--request', '--agent-type', '--role'].includes(args[i]) || !args[i + 1] || Object.hasOwn(options, args[i])) throw new Error('Usage: subagent-task.mjs --request <task.json> [--agent-type <name>] [--role GP|NUM|UX]');
    options[args[i]] = args[i + 1];
  }
  if (!options['--request']) throw new Error('Missing --request');
  const task = JSON.parse(fs.readFileSync(path.resolve(options['--request']), 'utf8'));
  for (const [flag, field] of [['--agent-type', 'agent_type'], ['--role', 'role']]) {
    if (options[flag] !== undefined) {
      if (task[field] !== undefined && task[field] !== options[flag]) throw new Error('Conflicting request/CLI ' + field);
      task[field] = options[flag];
    }
  }
  process.stdout.write(JSON.stringify(prepareSubagentTask(task), null, 2) + '\n');
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  runSubagentTaskCli(process.argv.slice(2));
}
