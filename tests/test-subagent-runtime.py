"""Falsifying transport/identity/completion tests; no native/model process."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('gad_native', Path(__file__).resolve().parents[1] / 'scripts/subagent-runtime.py')
runtime = importlib.util.module_from_spec(spec);spec.loader.exec_module(runtime)


class NativeContract(unittest.TestCase):
    def setUp(self):
        body = '即时清空并不等于回合结束更安全。'
        self.packet = {'schema': 'gad-subagent-task/v1', 'requested_agent_type': 'tw_gad_numbers',
                       'completion_conditions': [{'id': 'ownership', 'question': '核对可支付资源的归属。'}],
                       'professional': {'assets': [{'id': 'synthetic-method', 'content': body, 'sha256': hashlib.sha256(body.encode()).hexdigest()}], 'not_loaded': []}}
        self.final = {'findings': '合成结果', 'consumed_assets': [{'id': 'synthetic-method', 'sha256': self.packet['professional']['assets'][0]['sha256']}],
                      'sources_read': False, 'not_loaded': [], 'completion_review': [{'id': 'ownership', 'status': 'addressed', 'conclusion': '按个人规则核算。', 'basis': '题设不可转移。'}]}
        context = {'model': 'inherited-model', 'effort': 'high', 'sandbox_policy': {'type': 'read-only'}}
        self.parent = {'thread_id': 'parent', 'spawns': [{'agent_type': 'tw_gad_numbers', 'fork_context': False}],
                       'calls': [{'name': 'spawn_agent'}], 'contexts': [context], 'developer_texts': [], 'user_texts': ['Reference to frozen packet only.']}
        self.child = {'thread_id': 'child', 'agent_role': 'tw_gad_numbers', 'parent_thread_id': 'parent', 'contexts': [copy.deepcopy(context)],
                      'developer_texts': ['Thin role instructions.'], 'user_texts': ['Read the fixed file.'],
                      'calls': [{'name': 'exec_command', 'arguments': {'cmd': 'read-frozen'}, 'call_id': 'read'}],
                      'outputs': {'read': 'Process exited with code 0\nOutput:\n' + json.dumps(self.packet, ensure_ascii=False)}, 'finals': [json.dumps(self.final, ensure_ascii=False)]}

    def verify(self):
        return runtime.verify_delivery(self.packet, self.parent, self.child, 'read-frozen', 'Thin role instructions.')

    def update_final(self):
        self.child['finals'] = [json.dumps(self.final, ensure_ascii=False)]

    def test_real_tool_payload_not_parent_copy(self):
        result = self.verify()
        self.assertEqual(result['semantic_review'], 'pending_host')
        self.assertEqual(result['completion_structure']['status'], 'structured_pending_semantic_review')
        self.assertNotIn('semantic_pass', result)

    def test_one_character_omission_fails(self):
        mutant = copy.deepcopy(self.packet);mutant['professional']['assets'][0]['content'] = '即时清空不等于回合结束更安全。'
        self.child['outputs']['read'] = 'Process exited with code 0\nOutput:\n' + json.dumps(mutant, ensure_ascii=False)
        with self.assertRaisesRegex(ValueError, 'received packet'):self.verify()

    def test_parent_paraphrase_not_authoritative(self):
        self.parent['finals'] = ['Everything passed; invented parent synthesis.']
        result = self.verify()
        self.assertEqual(result['actual_child_final_sha256'], hashlib.sha256(self.child['finals'][0].encode()).hexdigest())

    def test_missing_completion_id(self):
        self.final['completion_review'] = [];self.update_final()
        with self.assertRaisesRegex(ValueError, 'omitted'):self.verify()

    def test_unknown_without_specific_check(self):
        self.final['completion_review'][0].update(status='unknown', conclusion='补位未知。');self.update_final()
        with self.assertRaisesRegex(ValueError, 'Unknown condition lacks'):self.verify()

    def test_valid_unknown_stays_pending(self):
        self.final['completion_review'][0].update(status='unknown', missing_facts=['资源归属未给。'], impact='不能判断谁可支付。', next_check='查看指定英雄升级前库存。');self.update_final()
        self.assertEqual(self.verify()['semantic_review'], 'pending_host')

    def test_not_applicable_requires_basis(self):
        self.final['completion_review'][0].update(status='not_applicable', basis='本题无共享支付。');self.update_final()
        self.assertEqual(self.verify()['semantic_review'], 'pending_host')
        self.final['completion_review'][0]['basis'] = True;self.update_final()
        with self.assertRaisesRegex(ValueError, 'basis'):self.verify()

    def test_role_label_without_effective_instructions(self):
        self.child['developer_texts'] = []
        with self.assertRaisesRegex(ValueError, 'instructions missing'):self.verify()

    def test_wrong_actual_role(self):
        self.child['agent_role'] = 'generic'
        with self.assertRaisesRegex(ValueError, 'actual native role'):self.verify()

    def test_task_name_not_named_binding(self):
        self.parent['spawns'][0] = {'task_name': 'tw_gad_numbers', 'fork_context': False}
        with self.assertRaisesRegex(ValueError, 'spawn request'):self.verify()

    def test_forked_parent_context(self):
        self.parent['spawns'][0]['fork_context'] = True
        with self.assertRaisesRegex(ValueError, 'Independent'):self.verify()

    def test_changed_analysis_turn_policy(self):
        self.child['contexts'].append({'model': 'inherited-model', 'effort': 'high', 'sandbox_policy': {'type': 'workspace-write'}})
        with self.assertRaisesRegex(ValueError, 'read-only'):self.verify()

    def test_changed_model(self):
        self.child['contexts'][0]['model'] = 'other-model'
        with self.assertRaisesRegex(ValueError, 'inheritance'):self.verify()

    def test_missing_actual_model(self):
        self.parent['contexts'][0]['model'] = None;self.child['contexts'][0]['model'] = None
        with self.assertRaisesRegex(ValueError, 'not recorded'):self.verify()

    def test_memory_context_blocks(self):
        self.child['developer_texts'].append('MEMORY_SUMMARY: unrelated content')
        with self.assertRaisesRegex(ValueError, 'Unexpected automatic'):self.verify()

    def test_extra_child_tool_blocks(self):
        self.child['calls'].append({'name': 'web_search'})
        with self.assertRaisesRegex(ValueError, 'Unexpected child'):self.verify()

    def test_parent_full_material_blocks(self):
        self.parent['user_texts'].append(self.packet['professional']['assets'][0]['content'])
        with self.assertRaisesRegex(ValueError, 'Parent received full'):self.verify()

    def test_wrong_file_read(self):
        self.child['calls'][0]['arguments']['cmd'] = 'read-other'
        with self.assertRaisesRegex(ValueError, 'Unexpected read'):self.verify()

    def test_escalation_rejected(self):
        self.child['calls'][0]['arguments']['sandbox_permissions'] = 'require_escalated'
        with self.assertRaisesRegex(ValueError, 'escalation'):self.verify()

    def test_core_failure_not_read_success(self):
        self.child['outputs']['read'] = 'registered Core launch requires an installed app'
        with self.assertRaisesRegex(ValueError, 'wrapper'):self.verify()

    def test_body_cannot_forge_exit_zero(self):
        self.child['outputs']['read'] = 'Process exited with code 1\nOutput:\nProcess exited with code 0\n' + json.dumps(self.packet)
        with self.assertRaisesRegex(ValueError, 'Read tool'):self.verify()

    def test_truncated_header_is_not_success(self):
        self.child['outputs']['read'] = 'Warning: truncated output\n' + self.child['outputs']['read']
        with self.assertRaisesRegex(ValueError, 'truncated'):self.verify()

    def test_actual_body_truncation_wrapper_rejected(self):
        self.child['outputs']['read'] = 'Process exited with code 0\nOutput:\nWarning: truncated output (original token count: 4617)\n{...}'
        with self.assertRaisesRegex(ValueError, 'truncated by native'):self.verify()

    def test_native_wait_agent_is_not_material_access(self):
        self.parent['calls'].append({'name': 'wait_agent'})
        self.assertEqual(self.verify()['semantic_review'], 'pending_host')

    def test_tool_suffix_is_not_native_identity(self):
        self.child['calls'][0]['name'] = 'untrusted_exec_command'
        with self.assertRaisesRegex(ValueError, 'Unexpected read'):self.verify()

    def test_output_budget_covered_at_both_native_layers(self):
        args = runtime.execution_overrides({}, {'agent_type': 'example', 'description': 'thin'}, Path('role.toml'))
        self.assertEqual(args['tool_output_token_limit'], runtime.PACKET_OUTPUT_TOKENS)

    def test_truncated_packet_cannot_pass(self):
        self.child['outputs']['read'] = self.child['outputs']['read'][:-2]
        with self.assertRaises(ValueError):self.verify()

    def test_probe_rejects_wrong_tool_and_escalation(self):
        with tempfile.TemporaryDirectory(prefix='gad-native-probe-') as tmp:
            r = Path(tmp);cli = r / 'codex';cli.write_text('synthetic CLI identity')
            canary = r / 'canary.json';runtime.save(canary, {'unicode': '并'})
            runtime.save(r / 'command.json', [str(cli)])
            receipt = {'status': 'finished', 'exit_code': 0, 'write_canary_created': False,
                       'global_config_before': 'same', 'global_config_after': 'same',
                       'packet': str(canary), 'packet_sha256': runtime.digest(canary.read_bytes()),
                       'denied_canary': str(r / 'absent'), 'expected_read_command': 'read-frozen', 'expected_write_command': 'write-canary',
                       'traces': [{'rollout': 'parent'}, {'rollout': 'child'}]}
            runtime.save(r / 'receipt.json', receipt)
            for mutate in ['none', 'wrong_tool', 'escalated']:
                child = copy.deepcopy(self.child)
                child['calls'].append({'name': 'exec_command', 'arguments': {'cmd': 'write-canary'}, 'call_id': 'write'})
                child['outputs']['read'] = 'Process exited with code 0\nOutput:\n' + json.dumps({'unicode': '并'})
                child['outputs']['write'] = 'Process exited with code 1\nOutput:\nAccess denied'
                if mutate == 'wrong_tool':child['calls'][1]['name'] = 'unrelated_tool'
                if mutate == 'escalated':child['calls'][1]['arguments']['sandbox_permissions'] = 'require_escalated'
                with patch.object(runtime, 'native_events', return_value=[]), patch.object(runtime, 'trace', side_effect=[copy.deepcopy(self.parent), child]):
                    if mutate == 'none':self.assertEqual(runtime.inspect_probe(r / 'receipt.json', cli)['status'], 'native_file_read_ready_write_denied')
                    else:
                        with self.assertRaisesRegex(ValueError, 'wrong tools or non-default'):runtime.inspect_probe(r / 'receipt.json', cli)

    def test_missing_actual_final(self):
        self.child['finals'] = []
        with self.assertRaisesRegex(ValueError, 'Actual child final'):self.verify()

    def test_source_scope_not_assumed(self):
        self.final['sources_read'] = True;self.update_final()
        with self.assertRaisesRegex(ValueError, 'source scope'):self.verify()

    def test_declared_consumption_hash_not_enough(self):
        self.final['consumed_assets'][0]['sha256'] = '0' * 64;self.update_final()
        with self.assertRaisesRegex(ValueError, 'Consumed professional'):self.verify()

    def partial_use(self):
        assets = self.packet['professional']['assets']
        for identity in ['expert-NUM', 'optional-operation']:
            body = 'Synthetic content for ' + identity
            assets.append({'id': identity, 'content': body, 'sha256': hashlib.sha256(body.encode()).hexdigest()})
        for asset in assets:
            asset.update(use_status='trial', available=True)
        self.packet['professional']['usage'] = [{'id': a['id'], 'status': 'trial', 'available': True} for a in assets]
        self.packet['professional_response_contract'] = {
            'consumed_field': 'consumed_assets', 'unused_field': 'unused_assets',
            'required_assets': ['expert-NUM'], 'required_any_of': ['synthetic-method']}
        self.final['consumed_assets'].append({'id': 'expert-NUM', 'sha256': assets[1]['sha256']})
        self.final['unused_assets'] = [{'id': assets[2]['id'], 'sha256': assets[2]['sha256'], 'reason': 'No uncertainty in this task requires the optional operation.'}]
        self.child['outputs']['read'] = 'Process exited with code 0\nOutput:\n' + json.dumps(self.packet, ensure_ascii=False)
        self.update_final()

    def test_optional_unused_and_host_approved_trial_are_valid(self):
        self.partial_use(); result = self.verify()
        self.assertEqual(len(result['professional_consumption']['received_assets']), 3)
        self.assertEqual(len(result['professional_consumption']['consumed_assets']), 2)
        self.assertEqual(result['semantic_review'], 'pending_host')

    def test_optional_reason_omission_and_unaccounted_material_rejected(self):
        self.partial_use(); self.final['unused_assets'][0]['reason'] = ' '; self.update_final()
        with self.assertRaisesRegex(ValueError, 'requires a reason'): self.verify()
        self.final['unused_assets'] = []; self.update_final()
        with self.assertRaisesRegex(ValueError, 'accounting'): self.verify()

    def test_unknown_duplicate_wrong_hash_and_used_unused_conflict(self):
        self.partial_use(); original = copy.deepcopy(self.final)
        mutations = [lambda f: f['unused_assets'][0].update(id='not-loaded'),
                     lambda f: f['unused_assets'][0].update(sha256='0' * 64),
                     lambda f: f['consumed_assets'].append(copy.deepcopy(f['consumed_assets'][0])),
                     lambda f: f['unused_assets'].append({**f['consumed_assets'][0], 'reason': 'Conflicting declaration.'})]
        for mutate in mutations:
            self.final = copy.deepcopy(original); mutate(self.final); self.update_final()
            with self.assertRaises(ValueError): self.verify()

    def test_required_card_and_operation_must_be_used(self):
        self.partial_use(); original = copy.deepcopy(self.final)
        for identity, error in [('expert-NUM', 'Required expert card'), ('synthetic-method', 'Required professional operation')]:
            self.final = copy.deepcopy(original)
            row = next(r for r in self.final['consumed_assets'] if r['id'] == identity)
            self.final['consumed_assets'].remove(row)
            self.final['unused_assets'].append({**row, 'reason': 'Not applicable to my selected analysis.'})
            self.update_final()
            with self.assertRaisesRegex(ValueError, error): self.verify()

    def test_disabled_retired_or_unavailable_loaded_material_rejected(self):
        self.partial_use()
        for status, available in [('disabled', False), ('retired', False), ('trial', False)]:
            self.packet['professional']['assets'][2].update(use_status=status, available=available)
            self.child['outputs']['read'] = 'Process exited with code 0\nOutput:\n' + json.dumps(self.packet, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, 'host-authorized'): self.verify()

    def test_new_packet_full_consumed_return_remains_compatible(self):
        self.partial_use()
        self.final['consumed_assets'].extend({k: r[k] for k in ['id', 'sha256']} for r in self.final.pop('unused_assets'))
        self.update_final()
        self.assertEqual(len(self.verify()['professional_consumption']['consumed_assets']), 3)

    def test_launch_environment_does_not_change_global_environment(self):
        before = dict(os.environ)
        env, note = runtime.launch_environment()
        self.assertEqual(dict(os.environ), before)
        self.assertIsNot(env, os.environ)
        if note:self.assertNotIn('CODEX_WINDOWS_REGISTERED_CORE', env)

    def test_explicit_home_must_match_actual_cli_environment(self):
        with tempfile.TemporaryDirectory(prefix='gad-home-') as tmp, patch.dict(os.environ, {'CODEX_HOME': tmp}):
            self.assertEqual(runtime.execution_home(SimpleNamespace(codex_home=None)), Path(tmp).resolve())
            self.assertEqual(runtime.execution_home(SimpleNamespace(codex_home=tmp)), Path(tmp).resolve())
            with self.assertRaisesRegex(ValueError, 'must match the current CLI'):
                runtime.execution_home(SimpleNamespace(codex_home=str(Path(tmp) / 'different')))


class PreparationAuthority(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_root = runtime.ROOT
        cls.temporary = tempfile.TemporaryDirectory(prefix='gad-q-')
        cls.root = Path(cls.temporary.name)
        for name in ['scripts', '.codex/agents']:
            shutil.copytree(cls.original_root / name, cls.root / name)
        catalogue = runtime.load(cls.original_root / 'agents/catalogue.json')
        sources = ['agents/catalogue.json', 'agents/problem-routes.json', 'agents/execution-profiles.json'] + [a['path'] for a in catalogue['assets']]
        for name in sources:
            destination = cls.root / name;destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cls.original_root / name, destination)
        (cls.root / 'learning').mkdir()
        shutil.copyfile(cls.original_root / 'learning/state.json', cls.root / 'learning/state.json')
        cls.state = (cls.root / 'learning/state.json').read_bytes()
        cls.node = os.environ.get('GAD_NODE') or shutil.which('node')
        if not cls.node:raise RuntimeError('Existing Node required for the current preparation authority contract')
        cls.request_path = cls.root / 'request.json'
        cls.task = {'role': 'UX', 'subquestion': '检查合成焦点恢复。', 'stop_when': '返回依据和下一核查。',
                    'selection': {'ids': ['expert-UX', 'PRO-UX-001-state-input-feedback-recovery-audit'], 'includeCandidates': True}}
        runtime.save(cls.request_path, cls.task)
        cls.packet = json.loads(subprocess.check_output([cls.node, str(cls.root / 'scripts/subagent-task.mjs'), '--request', str(cls.request_path)]))

    @classmethod
    def tearDownClass(cls):
        runtime.ROOT = cls.original_root
        cls.temporary.cleanup()

    def setUp(self):
        runtime.ROOT = self.root
        (self.root / 'learning/state.json').write_bytes(self.state)
        runtime.save(self.request_path, self.task)

    def test_current_request_matches(self):
        proof = runtime.validate_prepared(self.packet, self.request_path, self.node)
        runtime.check_preparation_inputs(proof)
        self.assertEqual(proof['status'], 'current_node_preparation_matched')

    def test_self_changed_body_and_hash_rejected(self):
        mutant = copy.deepcopy(self.packet)
        asset = mutant['professional']['assets'][0];asset['content'] += '\nInvented';asset['sha256'] = runtime.digest(asset['content'].encode())
        with self.assertRaisesRegex(ValueError, 'authoritative source'):runtime.validate_prepared(mutant, self.request_path, self.node)

    def test_disabled_since_prepare_rejected(self):
        state = runtime.load(self.root / 'learning/state.json')
        state['assets']['PRO-UX-001-state-input-feedback-recovery-audit'] = {'eligibility': 'disabled'}
        runtime.save(self.root / 'learning/state.json', state)
        with self.assertRaisesRegex(ValueError, 'eligibility'):runtime.validate_prepared(self.packet, self.request_path, self.node)

    def test_required_operation_missing_rejected(self):
        task = copy.deepcopy(self.task);task['selection']['ids'] = ['expert-UX'];runtime.save(self.request_path, task)
        with self.assertRaisesRegex(ValueError, 'required content'):runtime.validate_prepared(self.packet, self.request_path, self.node)

    def test_retired_selection_rejected(self):
        task = copy.deepcopy(self.task);task['selection']['ids'] = ['PRO-PM-002-automation-production-boundary-audit'];runtime.save(self.request_path, task)
        with self.assertRaisesRegex(ValueError, 'Node preparation authority'):runtime.validate_prepared(self.packet, self.request_path, self.node)

    def test_last_moment_source_change_rejected(self):
        proof = runtime.validate_prepared(self.packet, self.request_path, self.node)
        with (self.root / 'learning/state.json').open('ab') as f:f.write(b'\n')
        with self.assertRaisesRegex(ValueError, 'changed before'):runtime.check_preparation_inputs(proof)


if __name__ == '__main__':
    unittest.main()
