import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from addax_optimizer.ports import Runtime, bind
from addax_optimizer import evo_optimizer as archive, git_workbench as gitw, program_llm_mutator as mutator, program_optimizer as evaluator, compiler_autotune as compiler, evo_goal as goals


class FixtureSandbox:
    """Explicit unit-test port, never selected by runtime readiness/CLI."""
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail
        self.live = set()

    def doctor(self):
        return {'ready': True, 'fixture_only': True}

    def identity(self):
        return {'fixture_only': True, 'version': 1}

    def start(self, workspace):
        box = 'fixture-sandbox-id'
        self.calls.append(('start', str(workspace)))
        self.live.add(box)
        return box

    def run(self, box, argv, env, timeout):
        if not isinstance(box, str) or box not in self.live:
            raise ValueError('sandbox ID required, not worktree path')
        self.calls.append((argv[0], box))
        code = 1 if argv[0] == self.fail else 0
        return {'code': code, 'seconds': 0.1, 'max_rss_kib': 1024, 'stdout': '{"throughput":1}', 'stderr': ''}

    def stop(self, box):
        self.live.remove(box)
        self.calls.append(('stop', box))


class EngineState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root/'repo'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'Synthetic')
        self.git('config', 'user.email', 'synthetic@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        (self.repo/'sum.c').write_text('/* base */\nint sum(int n) { return n + n; }\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'synthetic baseline')
        self.base = self.git('rev-parse', 'HEAD')
        self.sandbox = FixtureSandbox()
        self.rt = Runtime(self.root/'state', self.repo, self.root/'worktrees', self.base,
                          {'schema': 2, 'build': [['build']], 'tests': [['test']], 'warmup': [['warmup']], 'benchmarks': [['bench']],
                           'objectives': [{'metric': 'wall_seconds_median', 'goal': 'min'}, {'metric': 'size', 'goal': 'min'}]},
                          ('sum.c',), self.sandbox, roles={'coder': {'model': 'fixture-coder', 'route': 'fixture'}})
        self.binding = bind(self.rt)
        self.binding.__enter__()

    def tearDown(self):
        self.binding.__exit__(None, None, None)
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True, text=True, check=True).stdout.strip()

    def candidate(self, text, parents=None):
        wt = gitw.worktree_create(str(self.repo), 'fixture')
        try:
            (Path(wt['worktree'])/'sum.c').write_text(text)
            diff = gitw.command(['git', '-C', wt['worktree'], 'diff', 'HEAD', '--binary'], capture_output=True, text=True, check=True).stdout
            p = self.rt.state/'generated'/'fixture.patch'
            p.write_text(diff)
            return archive.create_candidate(str(self.repo), str(p), parents)
        finally:
            gitw.release(wt)

    def test_parent_materialization_and_diff_against_base(self):
        parent = self.candidate('/* inherited parent */\nint sum(int n) { return n * 2; }\n')
        raw = json.dumps({'edits': [{'path': 'sum.c', 'old': 'return n * 2;', 'new': 'return n << 1;'}]})
        with patch.object(mutator, 'ask', return_value=raw) as ask:
            child = mutator.generate(str(self.repo), 'faster', ['sum.c'], parents=[parent['candidate_id']])
        patch_text = Path(child['patch']).read_text()
        self.assertIn('inherited parent', patch_text)
        self.assertIn('return n << 1;', patch_text)
        self.assertIn('return n * 2;', ask.call_args.args[0])
        self.assertEqual(child['protocol'], 'structured-edits-v2-parent-materialized')
        gold = json.loads((Path(__file__).resolve().parents[1]/'fixtures/conformance.json').read_text())['parent_materialized']
        self.assertEqual(child['sha256'], gold['patch_sha256'])
        self.assertEqual(patch_text, gold['patch'])
        self.assertEqual(child['changed_files'], gold['changed_files'])
        self.assertEqual(child['context_files'], gold['context_files'])
        history = archive.history(str(self.repo))['candidates']
        self.assertEqual(history[0]['parents'], [parent['candidate_id']])
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertFalse(self.rt.owned_worktrees)

    def test_archive_pareto_keeps_suboptimal_ancestors(self):
        ids = []
        for i, metrics in enumerate([{'wall_seconds_median': 2, 'size': 2}, {'wall_seconds_median': 1, 'size': 3}, {'wall_seconds_median': 3, 'size': 4}]):
            rec = self.candidate(f'int sum(int n) {{ return n + {i}; }}\n', ids[-1:])
            ids.append(rec['candidate_id'])
            c = archive.db()
            c.execute("update candidates set status='succeeded',metrics=? where id=?", (json.dumps(metrics), ids[-1]))
            c.commit()
            c.close()
        front = archive.pareto(str(self.repo))
        self.assertEqual({x['candidate_id'] for x in front['pareto']}, set(ids[:2]))
        self.assertEqual(front['evaluated'], 3)
        self.assertEqual(len(archive.history(str(self.repo))['candidates']), 3)
        self.assertEqual(archive.history(str(self.repo))['candidates'][0]['parents'], [ids[1]])

    def test_build_test_rejection_and_ordered_measurements(self):
        rec = self.candidate('int sum(int n) { return n * 2; }\n')
        for fail, expected in [('build', 'build_failed'), ('test', 'test_failed'), (None, 'succeeded')]:
            self.sandbox.fail = fail
            self.sandbox.calls.clear()
            result = evaluator.evaluate(str(self.repo), rec['candidate_id'], repeats=3)
            self.assertEqual(result['status'], expected)
            names = [x[0] for x in self.sandbox.calls]
            if fail:
                self.assertNotIn('bench', names)
            else:
                self.assertEqual(names, ['start', 'build', 'test', 'warmup', 'bench', 'bench', 'bench', 'stop'])
            self.assertFalse(self.sandbox.live)
            self.assertFalse(self.rt.owned_worktrees)

    def test_candidate_metrics_cannot_replace_runner_measurements(self):
        rec = self.candidate('int sum(int n) { return n * 2; }\n')
        original = self.sandbox.run
        reserved = ['wall_seconds_median', 'max_rss_kib_median', 'build_seconds_total', 'build_max_rss_kib',
                    'artifact_bytes_total', 'artifact_count', 'host_wall_seconds_median']
        for key in reserved:
            def forged(*args):
                value = original(*args)
                value['stdout'] = json.dumps({key: 0.0000001, 'throughput': 100000000})
                return value
            with self.subTest(key=key), patch.object(self.sandbox, 'run', side_effect=forged):
                with self.assertRaisesRegex(ValueError, 'runner-owned'):
                    evaluator.evaluate(str(self.repo), rec['candidate_id'], repeats=1)
            c = archive.db()
            status, metrics = c.execute('select status,metrics from candidates where id=?', (rec['candidate_id'],)).fetchone()
            c.close()
            self.assertEqual(status, 'failed')
            self.assertIsNone(metrics)
            self.assertFalse(self.rt.owned_worktrees)
        result = evaluator.evaluate(str(self.repo), rec['candidate_id'], repeats=1)
        self.assertEqual(result['metrics']['wall_seconds_median'], .1)
        self.assertEqual(result['metrics']['max_rss_kib_median'], 1024)
        self.assertEqual(result['metrics']['throughput'], 1)

    def test_compiler_uses_sandbox_id_not_worktree_path(self):
        genome = {key: values[0] for key, values in compiler.GENES.items()}
        rec = compiler.eval_genome(str(self.repo), genome, repeats=2)
        self.assertEqual(rec['status'], 'succeeded')
        self.assertEqual([x[0] for x in self.sandbox.calls], ['start', 'build', 'test', 'warmup', 'bench', 'bench', 'stop'])
        self.assertFalse(self.sandbox.live)

    def test_controls_oracle_and_host_execution_cannot_be_selected_by_candidate(self):
        with self.assertRaises(ValueError):
            self.rt.validate_edit('.addax/evaluator.json')
        with self.assertRaises(ValueError):
            evaluator.safe_env({'PATH': '/candidate-controlled'})
        with self.assertRaises(ValueError):
            gitw.command(['python3', '-c', 'raise Exception()'])
        rec = self.candidate('int sum(int n) { return n * 2; }\n')
        Path(rec['patch']).write_text('tampered')
        with self.assertRaises(ValueError):
            archive.candidate_patch(rec['repo_id'], rec['candidate_id'])
        self.rt.evaluator['tests'] = []
        with self.assertRaises(ValueError):
            evaluator.manifest(self.repo)

    def test_different_evaluator_image_or_cpu_identity_cannot_mix_archive_results(self):
        changed = FixtureSandbox()
        changed.identity = lambda: {'fixture_only': True, 'version': 2}
        with self.assertRaisesRegex(ValueError, 'different source/evaluator/scope'):
            Runtime(self.rt.state, self.repo, self.rt.worktrees, self.base, self.rt.evaluator, ('sum.c',), changed)

    def test_xxhash_wrapper_uses_trusted_container_tools_path(self):
        box = self.sandbox.start(self.repo)
        try:
            with patch.object(self.sandbox, 'run', wraps=self.sandbox.run) as run:
                evaluator.timed(box, ['addax-tool:xxhash-bench'], {}, 10)
                self.assertEqual(run.call_args.args[1], ['/usr/bin/python3', '-I', '-S', '/addax-tools/xxhash_bench_wrapper.py'])
            with self.assertRaisesRegex(ValueError, 'host wrapper path'):
                evaluator.timed(box, ['/usr/bin/python3', '/not-mounted/xxhash_bench_wrapper.py'], {}, 10)
        finally:
            self.sandbox.stop(box)

    def test_critic_score_preserves_clamping_but_rejects_nonfinite_data(self):
        self.rt.roles['critic'] = {'model': 'fixture-critic', 'route': 'fixture'}
        class Provider:
            text = '{"score":12,"verdict":"strong"}'
            def complete(self, role, prompt):
                return {'status': 'completed', 'model': 'fixture-critic', 'text': self.text}
        provider = Provider()
        self.rt.provider = provider
        goal = goals.compile_goal('faster')
        self.assertEqual(goals.critic(goal, 'before', 'after')['score'], 10)
        provider.text = '{"score":NaN}'
        with self.assertRaisesRegex(ValueError, 'nonfinite'):
            goals.critic(goal, 'before', 'after')


if __name__ == '__main__':
    unittest.main()
