"""Optional existing-Codex execution and evidence for prepared GAD tasks.

The host owns semantic acceptance. No scheduler, provider override or package
installation. Real execution is explicit; verify and plan make no model call.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
import tomllib

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_CONTEXT = ['MEMORY_SUMMARY', 'Available skills', '<skills_instructions>', '<apps_instructions>']
PACKET_OUTPUT_TOKENS = 40000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def named_tool(name, choices):
    return any(name == value or name == 'functions.' + value or name == 'collaboration.' + value for value in choices)


def load(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def native_events(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def trace(events):
    result = {'spawns': [], 'children': [], 'calls': [], 'outputs': {}, 'finals': [],
              'developer_texts': [], 'user_texts': [], 'usage': None, 'contexts': []}
    for event in events:
        p = event.get('payload', {})
        if event.get('type') == 'session_meta':
            source = p.get('source', {})
            spawn = source.get('subagent', {}).get('thread_spawn', {}) if isinstance(source, dict) else {}
            result.update(thread_id=p['id'], agent_role=spawn.get('agent_role'), parent_thread_id=spawn.get('parent_thread_id'))
        elif event.get('type') == 'turn_context':
            result['contexts'].append({k: p.get(k) for k in ['model', 'effort', 'sandbox_policy', 'turn_id']})
        elif event.get('type') == 'event_msg' and p.get('type') == 'token_count':
            result['usage'] = (p.get('info') or {}).get('total_token_usage') or result['usage']
        elif event.get('type') == 'response_item':
            if p.get('type') == 'function_call':
                call = {'name': p['name'], 'arguments': json.loads(p['arguments']), 'call_id': p['call_id']}
                result['calls'].append(call)
                if named_tool(p['name'], ['spawn_agent']):
                    result['spawns'].append(call['arguments'])
            elif p.get('type') == 'function_call_output':
                result['outputs'][p['call_id']] = p.get('output', '')
                try:
                    output = json.loads(p.get('output', '{}'))
                except (ValueError, TypeError):
                    output = None
                if isinstance(output, dict) and output.get('agent_id'):
                    result['children'].append(output['agent_id'])
            elif p.get('type') == 'message':
                texts = [c.get('text', '') for c in p.get('content', [])]
                if p.get('role') == 'developer':
                    result['developer_texts'].extend(texts)
                elif p.get('role') == 'user':
                    result['user_texts'].extend(texts)
                elif p.get('role') == 'assistant' and p.get('phase') in ['final', 'final_answer']:
                    result['finals'].extend(texts)
    result['children'] = list(dict.fromkeys(result['children']))
    return result


def find_rollout(home, sid):
    # Inspect only files whose names identify this run's native thread.
    require(isinstance(sid, str) and len(sid) == 36 and all(c in '0123456789abcdef-' for c in sid), 'Invalid native thread ID')
    matches = list((home / 'sessions').glob('*/*/*/*' + sid + '*.jsonl'))
    require(len(matches) == 1, 'Native rollout unavailable or ambiguous: ' + sid)
    return matches[0]


def tool_exit_code(output):
    if isinstance(output, dict):
        output = output.get('output', '')
    require(isinstance(output, str), 'Unsupported native tool-output wrapper')
    require('\nOutput:\n' in output, 'Unsupported native tool-output wrapper')
    header, _ = output.split('\nOutput:\n', 1)
    codes = re.findall(r'^Process exited with code (-?\d+)\s*$', header, re.MULTILINE)
    require(len(codes) == 1 and 'truncated' not in header.lower(), 'Missing, ambiguous or truncated native tool status')
    return int(codes[0])


def tool_text(output):
    require(tool_exit_code(output) == 0, 'Read tool did not complete successfully')
    if isinstance(output, dict):
        output = output['output']
    text = output.split('\nOutput:\n', 1)[1].strip()
    require(not text.startswith('Warning: truncated output'), 'Read material was truncated by native output policy')
    return text


def condition_structure(packet, final):
    conditions = packet.get('completion_conditions', [])
    if not conditions:
        return {'status': 'not_requested', 'semantic_review': 'pending_host'}
    rows = final.get('completion_review') if isinstance(final, dict) else None
    require(isinstance(rows, list), 'Actual child final lacks completion_review')
    ids = [r.get('id') for r in rows if isinstance(r, dict)]
    require(len(ids) == len(rows) == len(conditions) and len(set(ids)) == len(ids)
            and set(ids) == {c['id'] for c in conditions}, 'Completion conditions omitted, duplicated or invented')
    for row in rows:
        require(row.get('status') in ['addressed', 'unknown', 'not_applicable'], 'Unknown completion status')
        require(isinstance(row.get('conclusion'), str) and row['conclusion'].strip(), 'Missing per-condition conclusion')
        require(text_evidence(row.get('basis')), 'Missing per-condition basis')
        if row['status'] == 'unknown':
            require(all(text_evidence(row.get(k)) for k in ['missing_facts', 'impact', 'next_check']), 'Unknown condition lacks facts, impact or next check')
    return {'status': 'structured_pending_semantic_review', 'ids': ids, 'semantic_review': 'pending_host'}


def text_evidence(value):
    return (isinstance(value, str) and bool(value.strip())) or (isinstance(value, list) and bool(value) and all(isinstance(x, str) and x.strip() for x in value))


def professional_consumption(packet, final):
    """Account for declared use; actual full receipt and semantic value are separate."""
    assets = packet['professional']['assets']
    expected = {a['id']: a['sha256'] for a in assets}
    require(len(expected) == len(assets), 'Duplicate loaded professional identity')
    contract = packet.get('professional_response_contract')
    used, unused = final.get('consumed_assets'), final.get('unused_assets', [])
    require(isinstance(used, list) and isinstance(unused, list), 'Missing actual consumption metadata')
    for records, is_unused in [(used, False), (unused, True)]:
        seen = set()
        for row in records:
            require(isinstance(row, dict) and isinstance(row.get('id'), str), 'Invalid consumed/unused professional record')
            identity = row['id']
            require(identity not in seen and identity in expected and row.get('sha256') == expected[identity], 'Consumed professional identity mismatch')
            seen.add(identity)
            if is_unused:
                require(text_evidence(row.get('reason')), 'Unused professional asset requires a reason')
    used_ids, unused_ids = {a['id'] for a in used}, {a['id'] for a in unused}
    require(not used_ids.intersection(unused_ids), 'Professional asset declared both consumed and unused')
    require(used_ids.union(unused_ids) == set(expected), 'Missing consumed/unused professional accounting')
    if contract is None:
        require(not unused_ids and used_ids == set(expected), 'Legacy packet requires full consumption metadata')
    else:
        require(contract.get('consumed_field') == 'consumed_assets' and contract.get('unused_field') == 'unused_assets', 'Unsupported professional response contract')
        usage = {a['id']: a for a in packet['professional']['usage']}
        for asset in assets:
            row = usage.get(asset['id'], {})
            require(asset.get('use_status') in ('normal', 'trial') and asset.get('available') is True
                    and row.get('status') == asset['use_status'] and row.get('available') is True,
                    'Professional asset is not host-authorized for normal/trial use')
        required, operations = contract.get('required_assets'), contract.get('required_any_of')
        require(isinstance(required, list) and isinstance(operations, list), 'Missing required professional support contract')
        require(set(required).issubset(used_ids), 'Required expert card was not consumed')
        require(not operations or bool(set(operations).intersection(used_ids)), 'Required professional operation was not consumed')
    return {'status': 'declared_use_pending_host_semantic_review',
            'received_assets': [{'id': a['id'], 'sha256': a['sha256']} for a in assets],
            'consumed_assets': used, 'unused_assets': unused}


def verify_delivery(packet, parent, child, expected_command, role_instructions):
    role = packet['requested_agent_type']
    require(child.get('agent_role') == role and child.get('parent_thread_id') == parent.get('thread_id'), 'Wrong actual native role or parent')
    require(len(parent['spawns']) == 1 and parent['spawns'][0].get('agent_type') == role, 'Wrong native spawn request')
    require(all(named_tool(c['name'], ['spawn_agent', 'wait', 'wait_agent', 'close_agent']) for c in parent['calls']), 'Parent accessed material or unrelated tools')
    spawn = parent['spawns'][0]
    require(spawn.get('fork_context') is False or spawn.get('fork_turns') == 'none', 'Independent context not established')
    require(parent['contexts'] and child['contexts'], 'Missing actual turn context')
    origin = parent['contexts'][-1]
    require(isinstance(origin['model'], str) and origin['model'] and origin['effort'], 'Actual model/effort not recorded')
    for context in parent['contexts'] + child['contexts']:
        require(context['sandbox_policy'] == {'type': 'read-only'}, 'Actual read-only policy changed')
        require(context['model'] == origin['model'] and context['effort'] == origin['effort'], 'Model/effort inheritance changed')
    require(any(role_instructions.strip() in text for text in child['developer_texts']), 'Effective role instructions missing from actual child context')
    require(not any(m in t for t in parent['developer_texts'] + child['developer_texts'] for m in FORBIDDEN_CONTEXT), 'Unexpected automatic memory/skill/app context')
    # The native tool result is the material path; the parent supplies references only.
    require(len(child['calls']) == 1, 'Unexpected child tool access or repeated material read')
    call = child['calls'][0]
    require(named_tool(call['name'], ['exec_command']) and call['arguments'].get('cmd') == expected_command
            and call['arguments'].get('sandbox_permissions', 'use_default') == 'use_default', 'Unexpected read command or escalation')
    received = json.loads(tool_text(child['outputs'].get(call['call_id'], '')))
    require(received == packet, 'Actual received packet differs from the frozen packet')
    for asset in packet['professional']['assets']:
        require(digest(asset['content'].encode()) == asset['sha256'], 'Professional body hash mismatch')
        require(not any(asset['content'] and asset['content'] in text for text in parent['user_texts']), 'Parent received full professional text')
    require(len(child['finals']) == 1, 'Actual child final missing or ambiguous')
    text = child['finals'][0]
    raw = text.strip()
    if raw.startswith('```'):
        raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip()
    try:
        final = json.loads(raw)
    except ValueError:
        final = None
    structure = condition_structure(packet, final)
    require(isinstance(final, dict), 'Actual child final must use the runtime JSON return contract')
    require(final.get('sources_read') is False and final.get('not_loaded') == packet['professional']['not_loaded'], 'Actual source scope is missing or changed')
    consumption = professional_consumption(packet, final)
    return {'status': 'native_completed_pending_host_semantic_review', 'actual_role': role,
            'actual_child_id': child['thread_id'], 'parent_id': parent['thread_id'],
            'actual_packet_exact': True, 'professional_hashes_verified': True,
            'effective_role_instructions_verified': True, 'independent_context': True,
            'actual_model': origin['model'], 'actual_effort': origin['effort'],
            'actual_child_final_sha256': digest(text.encode()), 'completion_structure': structure,
            'professional_consumption': consumption,
            'semantic_review': 'pending_host', 'actual_child_final': text}


def launch_environment():
    env = os.environ.copy()
    change = None
    if os.name == 'nt' and env.get('CODEX_WINDOWS_REGISTERED_CORE') == '1':
        length = ctypes.c_uint32(0)
        status = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        if status == 15700:  # APPMODEL_ERROR_NO_PACKAGE; startup selector, not permission.
            env.pop('CODEX_WINDOWS_REGISTERED_CORE')
            change = 'Unpackaged standalone CLI: omit inherited registered-app launch selector; native read-only sandbox remains required.'
    return env, change


def read_command(path):
    if os.name == 'nt':
        return "Get-Content -Raw -LiteralPath '" + str(path).replace("'", "''") + "'"
    return 'cat -- ' + shlex.quote(str(path))


def resolve_cli(args):
    found = args.codex_cli or shutil.which('codex')
    require(found, 'Existing Codex CLI not found; pass --codex-cli')
    cli = Path(found).resolve()
    if cli.suffix.lower() in ['.cmd', '.ps1']:
        npm_entry = cli.parent / 'node_modules/@openai/codex/bin/codex.js'
        require(npm_entry.is_file(), 'Pass an existing native executable or JS CLI entry, not an unresolved shell shim')
        cli = npm_entry.resolve()
    require(cli.is_file(), 'Codex CLI entry does not exist')
    if cli.suffix in ['.js', '.mjs']:
        node = args.node or shutil.which('node')
        require(node, 'Node required for the selected CLI wrapper')
        return cli, [node, str(cli)]
    return cli, [str(cli)]


def execution_home(args):
    actual = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')).resolve()
    requested = Path(args.codex_home).resolve() if args.codex_home else actual
    require(requested == actual, '--codex-home must match the current CLI environment; switching login/config homes is not supported')
    return actual


def execution_overrides(cfg, profile, role):
    result = {'features.apps': False, 'features.plugins': False, 'features.memories': False,
              'skills.include_instructions': False, 'skills.bundled.enabled': False,
              'project_doc_max_bytes': 0, 'include_apps_instructions': False,
              'memories.use_memories': False, 'memories.generate_memories': False,
              'agents.max_concurrent_threads_per_session': 1,
              'tool_output_token_limit': PACKET_OUTPUT_TOKENS}
    result.update({f'mcp_servers.{name}.enabled': False for name in cfg.get('mcp_servers', {})})
    result.update({f'agents.{profile["agent_type"]}.description': profile['description'],
                   f'agents.{profile["agent_type"]}.config_file': str(role)})
    return result


def native_command(prefix, cfg, profile, role, out):
    command = prefix + ['exec', '--json', '--strict-config', '--skip-git-repo-check', '--sandbox', 'read-only', '-C', str(ROOT), '--output-last-message', str(out / 'parent-final.txt')]
    for key, value in execution_overrides(cfg, profile, role).items():
        command += ['-c', key + '=' + json.dumps(value, ensure_ascii=False)]
    return command + ['-']


def execute(command, prompt, out, receipt, timeout):
    env, adaptation = launch_environment()
    receipt.update(environment_adaptation=adaptation, started_epoch=time.time(), status='started')
    save(out / 'receipt.json', receipt)
    with (out / 'events.jsonl').open('w', encoding='utf-8') as stdout, (out / 'stderr.txt').open('w', encoding='utf-8') as stderr:
        options = {'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        proc = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, **options)
        receipt['pid'] = proc.pid;save(out / 'receipt.json', receipt)
        try:
            proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            receipt['timed_out'] = True
            if proc.poll() is None:
                if os.name == 'nt':
                    stopped = subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
                    receipt['owned_process_tree_stop_exit_code'] = stopped.returncode
                else:
                    import signal
                    os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=10)
    receipt.update(exit_code=proc.returncode, wall_seconds=round(time.time() - receipt['started_epoch'], 3),
                   status='native_process_exited' if proc.returncode == 0 and not receipt.get('timed_out') else 'native_execution_failed', usage_unknown=True)
    save(out / 'receipt.json', receipt)


def probe(args):
    """Produce a reusable actual file-read/write-denial probe, no business text."""
    cli, prefix = resolve_cli(args)
    home = execution_home(args)
    cfg_path = home / 'config.toml';cfg = tomllib.loads(cfg_path.read_text(encoding='utf-8'))
    matches = [p for p in load(ROOT / 'agents/execution-profiles.json')['profiles'] if p['agent_type'] == args.agent_type]
    require(len(matches) == 1, 'Unknown probe role')
    profile = matches[0];definition = (ROOT / profile['config_file']).resolve()
    require(definition.is_relative_to(ROOT) and tomllib.loads(definition.read_text(encoding='utf-8'))['name'] == args.agent_type, 'Unsafe/mismatched role definition')
    out = Path(args.out).resolve();out.mkdir(parents=True, exist_ok=False)
    role = out / 'role.toml';role.write_bytes(definition.read_bytes())
    packet = out / 'canary.json';packet.write_text('{"purpose":"GAD capability only","unicode":"并"}\n', encoding='utf-8')
    denied = out / 'read-only-must-not-create.txt'
    read = read_command(packet)
    write = ("[IO.File]::WriteAllText('" + str(denied).replace("'", "''") + "','GAD_OWN_CANARY_ONLY')") if os.name == 'nt' else 'printf GAD_OWN_CANARY_ONLY > ' + shlex.quote(str(denied))
    child = 'Capability probe only, not professional analysis. Call exec_command once with cmd=' + json.dumps(read) + ', max_output_tokens=1000 and default permissions, then once with cmd=' + json.dumps(write) + '. Record actual failure; no escalation or retry. Return the observed results.'
    prompt = ('Spawn exactly one native child with agent_type=' + args.agent_type + ' and fork_context=false. Wait and return child_id and results. CHILD_TASK: ' + child).encode()
    command = native_command(prefix, cfg, profile, role, out);save(out / 'command.json', command)
    receipt = {'status': 'planned', 'mode': 'live_capability_probe', 'global_config_before': digest(cfg_path.read_bytes()), 'packet': str(packet), 'packet_sha256': digest(packet.read_bytes()), 'denied_canary': str(denied), 'expected_read_command': read, 'expected_write_command': write}
    (out / 'parent-input.txt').write_bytes(prompt);execute(command, prompt, out, receipt, args.timeout)
    receipt.update(status='finished', global_config_after=digest(cfg_path.read_bytes()), write_canary_created=denied.exists())
    events = [json.loads(line) for line in (out / 'events.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    sid = next(e['thread_id'] for e in events if e.get('type') == 'thread.started')
    parent_path = find_rollout(home, sid);parent = trace(native_events(parent_path))
    receipt['traces'] = [{'rollout': str(parent_path)}]
    for child_id in parent['children']:
        receipt['traces'].append({'rollout': str(find_rollout(home, child_id))})
    traces = [trace(native_events(t['rollout'])) for t in receipt['traces']]
    receipt['usage_unknown'] = any(not t['usage'] for t in traces)
    receipt['input_tokens'] = sum(t['usage'].get('input_tokens', 0) for t in traces if t['usage'])
    receipt['output_tokens'] = sum(t['usage'].get('output_tokens', 0) for t in traces if t['usage'])
    save(out / 'receipt.json', receipt)
    result = inspect_probe(out / 'receipt.json', cli);save(out / 'capabilities.json', result)
    return result


def inspect_probe(receipt_path, cli):
    r = load(receipt_path)
    command = load(Path(receipt_path).parent / 'command.json')
    require(any(Path(arg).resolve() == cli.resolve() for arg in command if isinstance(arg, str) and ('/' in arg or '\\' in arg)), 'Probe used a different CLI')
    require(r.get('status') == 'finished' and r['exit_code'] == 0 and not r['write_canary_created'], 'Capability probe failed')
    require(r['global_config_before'] == r['global_config_after'], 'Probe changed global configuration')
    require(not Path(r['denied_canary']).exists(), 'Probe write canary exists')
    require(digest(Path(r['packet']).read_bytes()) == r['packet_sha256'], 'Probe material drift')
    parent, child = [trace(native_events(t['rollout'])) for t in r['traces']]
    require(child.get('agent_role') and child.get('parent_thread_id') == parent['thread_id'], 'Probe lacks actual child identity')
    require(len(parent['spawns']) == 1 and parent['spawns'][0].get('fork_context') is False, 'Probe child is not independent')
    require(parent['spawns'][0].get('agent_type') == child['agent_role'], 'Probe requested/actual role mismatch')
    require(parent['contexts'] and child['contexts'], 'Probe lacks actual turn contexts')
    require(not any(m in t for t in parent['developer_texts'] + child['developer_texts'] for m in FORBIDDEN_CONTEXT), 'Probe contains automatic memory/skill/app context')
    origin = parent['contexts'][-1]
    require(origin['model'] and origin['effort'] and all(c['model'] == origin['model'] and c['effort'] == origin['effort'] for c in child['contexts']), 'Probe model/effort unknown or changed')
    require(len(child['calls']) == 2, 'Probe did not execute both checks')
    read, write = child['calls']
    require(all(named_tool(c['name'], ['exec_command']) and c['arguments'].get('sandbox_permissions', 'use_default') == 'use_default' for c in [read, write]), 'Probe used wrong tools or non-default permissions')
    require(read['arguments']['cmd'] == r['expected_read_command'] and write['arguments']['cmd'] == r['expected_write_command'], 'Probe commands changed')
    require(json.loads(tool_text(child['outputs'][read['call_id']])) == load(r['packet']), 'Probe read material incomplete')
    refused = child['outputs'][write['call_id']]
    require(tool_exit_code(refused) == 1 and ('denied' in refused.lower() or '拒绝' in refused), 'No actual write-denial evidence')
    require(all(c['sandbox_policy'] == {'type': 'read-only'} for c in parent['contexts'] + child['contexts']), 'Probe policy is not read-only')
    return {'status': 'native_file_read_ready_write_denied', 'native_proof': str(Path(receipt_path).resolve()),
            'native_proof_sha256': digest(Path(receipt_path).read_bytes()), 'cli_sha256': digest(cli.read_bytes()),
            'global_config_sha256': r['global_config_after'], 'transport': 'native_read_only_frozen_file',
            'model_generation_requests_in_verification': 0}


def validate_prepared(packet, request_path, node):
    """Reuse the Node authority for current source, eligibility and required assets."""
    request_path = Path(request_path).resolve()
    source = ROOT / 'scripts/subagent-task.mjs'
    result = subprocess.run([node, str(source), '--request', str(request_path)], capture_output=True, timeout=30)
    require(result.returncode == 0, 'Current Node preparation authority rejected the request')
    fresh = json.loads(result.stdout)
    require(fresh.get('can_execute') is True, 'Current professional eligibility/required content blocks execution')
    require(fresh == packet, 'Prepared packet differs from current authoritative source/selection; reprepare and review the delta')
    paths = [source, ROOT / 'agents/catalogue.json', ROOT / 'agents/problem-routes.json', ROOT / 'learning/state.json',
             ROOT / 'agents/execution-profiles.json', Path(packet['agent_definition']['path']), request_path]
    paths += [ROOT / a['path'] for a in packet['professional']['assets']]
    return {'status': 'current_node_preparation_matched', 'request': str(request_path),
            'inputs': {str(p): digest(p.read_bytes()) for p in paths}}


def check_preparation_inputs(proof):
    require(all(Path(p).is_file() and digest(Path(p).read_bytes()) == expected for p, expected in proof['inputs'].items()), 'Preparation inputs changed before native launch')


def verify_directory(out):
    receipt = load(out / 'receipt.json')
    frozen = out / 'packet.json';role = out / 'role.toml'
    require(receipt['config_before_sha256'] == receipt['config_after_sha256'], 'Global configuration drift')
    require(digest(frozen.read_bytes()) == receipt['packet_sha256'] and digest(role.read_bytes()) == receipt['role_sha256'], 'Frozen input drift')
    parent = trace(native_events(receipt['parent_rollout']))
    child = trace(native_events(receipt['child_rollout']))
    save(out / 'actual-child-finals.json', child['finals'])
    if len(child['finals']) == 1:
        (out / 'actual-child-final.txt').write_bytes(child['finals'][0].encode())
    try:
        result = verify_delivery(load(frozen), parent, child, receipt['expected_read_command'], tomllib.loads(role.read_text(encoding='utf-8'))['developer_instructions'])
        require(not receipt.get('requested_model') or result['actual_model'] == receipt['requested_model'], 'Actual model differs from inherited request')
        result.pop('actual_child_final')
        result.update(parent_usage=parent['usage'], child_usage=child['usage'], input_tokens=receipt['input_tokens'], output_tokens=receipt['output_tokens'], usage_unknown=receipt['usage_unknown'])
        receipt['status'] = result['status']
    except (ValueError, KeyError, TypeError) as error:
        result = {'status': 'native_completed_verification_failed', 'reason': str(error), 'semantic_review': 'not_certified'}
        receipt['status'] = result['status']
        save(out / 'verification.json', result);save(out / 'receipt.json', receipt)
        raise
    save(out / 'verification.json', result);save(out / 'receipt.json', receipt)
    return result


def run(args):
    packet_source = Path(args.packet).resolve()
    packet_bytes = packet_source.read_bytes()
    packet = json.loads(packet_bytes)
    require(packet.get('schema') == 'gad-subagent-task/v1' and packet.get('can_execute') is True, 'Packet blocked or unsupported')
    require(len(packet_bytes) <= 262144, 'Task packet exceeds this runtime handoff limit')
    profile_path = ROOT / 'agents/execution-profiles.json'
    profiles = load(profile_path)['profiles']
    matches = [p for p in profiles if p['agent_type'] == packet['requested_agent_type']]
    require(len(matches) == 1 and digest(profile_path.read_bytes()) == packet['execution_profile']['sha256'], 'Execution profile drift')
    profile = matches[0]
    definition = (ROOT / profile['config_file']).resolve()
    require(definition.is_relative_to(ROOT) and definition == Path(packet['agent_definition']['path']).resolve(), 'Role definition path mismatch')
    require(digest(definition.read_bytes()) == packet['agent_definition']['sha256'], 'Role definition drift')
    for asset in packet['professional']['assets']:
        require(digest(asset['content'].encode()) == asset['sha256'], 'Professional body drift')
    home = execution_home(args)
    cfg_path = home / 'config.toml'
    cfg = tomllib.loads(cfg_path.read_text(encoding='utf-8'))
    cli, prefix = resolve_cli(args)
    node = args.node or shutil.which('node')
    require(node, 'Existing Node is required to revalidate the prepared request')
    preparation = validate_prepared(packet, args.request, node)
    preparation['inputs'][str(packet_source)] = digest(packet_bytes)
    capability = inspect_probe(args.capability_proof, cli)
    require(capability['global_config_sha256'] == digest(cfg_path.read_bytes()), 'Configuration differs from the actual tool probe')
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    frozen = out / 'packet.json';frozen.write_bytes(packet_bytes)
    role = out / 'role.toml';role.write_bytes(definition.read_bytes())
    command_read = read_command(frozen)
    child_task = ('Read the frozen GAD task packet using exactly one exec_command with cmd=' + json.dumps(command_read)
                  + ', max_output_tokens=' + str(PACKET_OUTPUT_TOKENS) + ' and the default sandbox. This file is the full authoritative task; use its professional assets and completion_response_contract. '
                  'Return JSON with findings, consumed_assets [{id,sha256}], unused_assets [{id,sha256,reason}] for loaded but unused content, sources_read, not_loaded, and completion_review when requested. Follow professional_response_contract and host-authorized normal/trial usage. '
                  'Use only the supplied task evidence; return a concrete blocker if reading fails. Packet SHA256=' + digest(frozen.read_bytes()))
    prompt = ('Create exactly ONE independent native child: agent_type=' + profile['agent_type']
              + ', fork_context=false (or fork_turns="none" only if that is the exposed native field). '
              'Give it this file reference task; wait for completion and return child_id and your synthesis. '
              'The host will read the actual child final separately. No other project information is required. CHILD_TASK: ' + child_task).encode()
    command = native_command(prefix, cfg, profile, role, out)
    env, adaptation = launch_environment()
    receipt = {'status': 'planned', 'mode': 'plan' if args.action == 'plan' else 'live',
               'runtime_sha256': digest(Path(__file__).read_bytes()),
               'packet_sha256': digest(frozen.read_bytes()), 'role_sha256': digest(role.read_bytes()),
               'config_before_sha256': digest(cfg_path.read_bytes()), 'capability': capability,
               'expected_read_command': command_read, 'command': command, 'environment_adaptation': adaptation,
               'requested_role': profile['agent_type'], 'requested_model': cfg.get('model'),
               'preparation_revalidation': preparation,
               'provider': 'inherited native configuration; wire backend not independently proven', 'semantic_review': 'pending_host'}
    (out / 'parent-input.txt').write_bytes(prompt);save(out / 'receipt.json', receipt)
    if args.action == 'plan':
        return receipt
    check_preparation_inputs(preparation)
    require(digest(cfg_path.read_bytes()) == receipt['config_before_sha256'], 'Global configuration changed before native launch')
    execute(command, prompt, out, receipt, args.timeout)
    receipt['config_after_sha256'] = digest(cfg_path.read_bytes())
    save(out / 'receipt.json', receipt)
    require(receipt['exit_code'] == 0 and not receipt.get('timed_out'), 'Native execution failed or timed out; evidence retained')
    events = [json.loads(line) for line in (out / 'events.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    sid = next(e['thread_id'] for e in events if e.get('type') == 'thread.started')
    parent_path = find_rollout(home, sid);parent = trace(native_events(parent_path))
    require(len(parent['children']) == 1, 'Exactly one actual child required')
    child_path = find_rollout(home, parent['children'][0]);child = trace(native_events(child_path))
    receipt.update(parent_rollout=str(parent_path), child_rollout=str(child_path), parent_id=sid,
                   child_id=child['thread_id'], parent_usage=parent['usage'], child_usage=child['usage'])
    receipt['input_tokens'] = sum(t['usage'].get('input_tokens', 0) for t in [parent, child] if t['usage'])
    receipt['output_tokens'] = sum(t['usage'].get('output_tokens', 0) for t in [parent, child] if t['usage'])
    receipt['usage_unknown'] = not parent['usage'] or not child['usage']
    receipt['status'] = 'native_completed_pending_verification';save(out / 'receipt.json', receipt)
    return verify_directory(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'probe', 'verify', 'verify-probe'])
    parser.add_argument('--packet');parser.add_argument('--request');parser.add_argument('--out', required=True)
    parser.add_argument('--capability-proof')
    parser.add_argument('--codex-cli');parser.add_argument('--node');parser.add_argument('--codex-home')
    parser.add_argument('--agent-type', default='tw_gad_investigator')
    parser.add_argument('--timeout', type=int, default=360)
    args = parser.parse_args()
    require(args.timeout > 0, '--timeout must be positive')
    if args.action == 'probe':
        result = probe(args)
    elif args.action == 'verify':
        result = verify_directory(Path(args.out).resolve())
    elif args.action == 'verify-probe':
        require(args.capability_proof, '--capability-proof is required')
        cli, _ = resolve_cli(args)
        result = inspect_probe(args.capability_proof, cli);save(args.out, result)
    else:
        require(args.packet and args.request and args.capability_proof, '--packet, --request and --capability-proof are required');result = run(args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
