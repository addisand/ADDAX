import ast
import hashlib
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
from addax_optimizer import compiler_autotune as compiler, evo_goal as goals, repo_context as context, program_compare as compare

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / 'fixtures/conformance.json').read_text())
PROVENANCE = json.loads((ROOT / 'SOURCE_PROVENANCE.json').read_text())


class OriginalAlgorithms(unittest.TestCase):
    def test_seeded_compiler_genomes_and_crossover(self):
        gold = GOLD['compiler']
        rng = random.Random(gold['seed'])
        genomes = [compiler.random_genome(rng) for _ in range(12)]
        children = [compiler.mutate(compiler.crossover(genomes[i], genomes[i+1], rng), rng) for i in range(8)]
        self.assertEqual(genomes, gold['genomes'])
        self.assertEqual(children, gold['children'])
        self.assertEqual([compiler.flags(g) for g in genomes], gold['flags'])

    def test_goal_compiler_metrics_and_scoring(self):
        gold = GOLD['goal']
        goal = goals.compile_goal(gold['text'])
        metrics = goals.source_metrics(gold['code'])
        self.assertEqual(goal, gold['compiled'])
        self.assertEqual(metrics, gold['metrics'])
        self.assertEqual(goals.deterministic_score(goal, metrics), gold['score'])

    def test_original_seed42_4000_bootstrap(self):
        gold = GOLD['bootstrap']
        self.assertEqual(list(compare.bootstrap_ratio(gold['a'], gold['b'], gold['n'])), gold['result'])

    def test_full_compiler_generations_match_original_elitism_and_rejection(self):
        gold = GOLD['compiler_evolution']
        def evaluate(ref, g, generation, repeats):
            score = 1+compiler.GENES['opt'].index(g['opt'])/10+compiler.GENES['cpu'].index(g['cpu'])/100+compiler.GENES['lto'].index(g['lto'])/1000
            return {'id': str(generation)+':'+','.join(compiler.key(g)), 'generation': generation, 'genome': g,
                    'status': 'test_failed' if g['opt'] == '-Ofast' else 'succeeded',
                    'metrics': {'wall_seconds_median': score, 'max_rss_kib_median': 1024, 'artifact_bytes_total': 2048}}
        with patch.object(compiler, 'eval_genome', side_effect=evaluate), patch.object(compiler, 'save'), \
             patch.object(compiler.gitw, '_repo', return_value=None), patch.object(compiler.gitw, '_id', return_value='fixture'):
            result = compiler.evolve('fixture', gold['population'], gold['generations'], gold['repeats'], gold['seed'])
        self.assertEqual(result, gold['result'])

    def test_pure_algorithm_ast_still_matches_pinned_original(self):
        selected = {
            'compiler_autotune.py': ['flags', 'key', 'score', 'random_genome', 'crossover', 'mutate'],
            'evo_goal.py': ['compile_goal', 'source_metrics', 'call_name', 'deterministic_score'],
            'program_compare.py': ['bootstrap_ratio', 'compare'],
            'evo_triad.py': ['generate'],
            'repo_context.py': ['closure', 'local_deps', 'graph_path', 'pack_path'],
            'evo_optimizer.py': ['_objectives', 'pareto', 'history'],
            'program_llm_mutator.py': ['safe_path', 'parse_edits'],
        }
        for file, names in selected.items():
            nodes = {n.name: n for n in ast.parse((ROOT/'addax_optimizer'/file).read_text()).body if isinstance(n, ast.FunctionDef)}
            for name in names:
                actual = hashlib.sha256(ast.dump(nodes[name], include_attributes=False).encode()).hexdigest()
                self.assertEqual(actual, PROVENANCE['sources']['tools/'+file]['ported_definitions'][name], (file, name))

    def test_dependency_closure_and_context_packing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/'main.c').write_text('#include "sum.h"\nint main(void){return 0;}\n')
            (root/'sum.h').write_text('#include "types.h"\n')
            (root/'types.h').write_text('typedef unsigned long number;\n')
            (root/'extra.c').write_text('int extra;\n')
            (root/'Makefile').write_text('all:\n\ttrue\n')
            graph = context.graph_path(root, 'synthetic')
            self.assertEqual(context.closure(graph['nodes'], ['main.c']), ['main.c', 'sum.h', 'types.h'])
            pack = context.pack_path(root, ['main.c'], 10000, 'synthetic')
            self.assertEqual(pack['selected_files'][:3], ['main.c', 'sum.h', 'types.h'])
            self.assertEqual(pack['dependency_graph']['sum.h'], ['types.h'])
            self.assertEqual(pack['estimated_tokens'], round(pack['selected_bytes']/3.6))
            tiny = context.pack_path(root, ['main.c'], 1, 'synthetic')
            self.assertEqual(tiny['selected_files'], [])
            (root/'.officelinux').mkdir()
            (root/'.officelinux/credentials.json').write_text('{"synthetic":"never pack"}')
            self.assertNotIn('.officelinux/credentials.json', context.graph_path(root, 'synthetic')['nodes'])
            (root/'escape.c').symlink_to(root.parent/'not-owned')
            with self.assertRaisesRegex(ValueError, 'symlink'):
                context.graph_path(root, 'synthetic')


if __name__ == '__main__':
    unittest.main()
