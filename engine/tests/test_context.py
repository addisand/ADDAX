"""Native coverage boundary; original packer/search output remains the reference."""
from pathlib import Path
import json,tempfile,unittest,subprocess
from unittest.mock import patch
from addax_optimizer import context_coverage as cov,repo_context as rc,program_llm_mutator as mut,evo_triad as triad,evo_optimizer as archive,git_workbench as gitw
from addax_optimizer.ports import Runtime,bind
from test_engine_state import FixtureSandbox

class Context(unittest.TestCase):
 def fixture(self,files,limit=800000,required=('main.c',),seeds=('main.c',)):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);root=Path(t.name);repo=root/'repo';repo.mkdir()
  for rel,text in files.items():(repo/rel).parent.mkdir(parents=True,exist_ok=True);((repo/rel).write_bytes(text) if isinstance(text,bytes) else (repo/rel).write_text(text))
  def git(*args):return subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True,check=True).stdout.strip()
  git('init','-q','-b','main');git('config','user.name','Synthetic');git('config','user.email','synthetic@example.invalid');git('config','commit.gpgsign','false');git('add','.');git('commit','-qm','fixture');base=git('rev-parse','HEAD')
  rt=Runtime(root/'state',repo,root/'worktrees',base,{'build':[['build']],'tests':[['test']],'benchmarks':[['bench']]},('main.c','extra.h'),FixtureSandbox(),roles={'coder':{'model':'fixture','route':'fixture'}},context_budget_chars=limit,context_required_sources=required,context_seeds=seeds)
  return repo,rt,git
 def proposal(self,rt,text):
  rec=gitw.worktree_create(str(rt.repo),'fixture')
  try:
   (Path(rec['worktree'])/'main.c').write_text(text);raw=gitw.command(['git','-C',rec['worktree'],'diff','HEAD','--binary'],capture_output=True,text=True,check=True).stdout;p=rt.state/'generated'/('candidate-'+str(len(list((rt.state/'generated').iterdir())))+'.patch');p.write_text(raw);return archive.create_candidate(str(rt.repo),str(p))
  finally:gitw.release(rec)
 def test_original_packer_default_boundary_unicode_and_join_are_unchanged(self):
  repo,rt,_=self.fixture({'main.c':'#include "extra.h"\n/* café😀 */\nint main(void){return 0;}\n','extra.h':'/* local */\n'})
  expected=rc.pack_path(repo,['main.c'],800000,'same');got=cov.packed(repo,['main.c'],800000,['main.c'],'same');self.assertEqual(got.pack,expected);minimum=got.report()['required_budget_lower_bound_chars'];exact=cov.packed(repo,['main.c'],minimum,['main.c']);self.assertEqual(exact.pack['selected_bytes'],minimum);self.assertEqual(len(exact.pack['context']),minimum+1);self.assertGreater(len(exact.pack['context'].encode()),len(exact.pack['context']));self.assertRaises(cov.ContextCoverageError,cov.packed,repo,['main.c'],minimum-1,['main.c'])
 def test_oversize_implementation_header_test_mentions_cannot_satisfy_missing_source(self):
  repo,rt,_=self.fixture({'main.c':'int actual_implementation;\n'+'x'*2000,'extra.h':'/* main.c actual_implementation */\n','test.c':'/* main.c actual_implementation */\n'})
  original=rc.pack_path(repo,['extra.h'],200);self.assertNotIn('main.c',original['selected_files']);self.assertIn('extra.h',original['selected_files'])
  with self.assertRaises(cov.ContextCoverageError) as caught:cov.packed(repo,['extra.h'],200,['main.c','extra.h'])
  self.assertFalse(caught.exception.diagnostic['ready']);self.assertIn('main.c',caught.exception.diagnostic['missing_files'])
 def test_missing_seed_and_dependency_source_race_reject(self):
  repo,rt,_=self.fixture({'main.c':'#include "extra.h"\nint x;\n','extra.h':'int local;\n'})
  self.assertRaises(cov.ContextCoverageError,cov.packed,repo,['absent.c'],800000,['main.c','absent.c']);c=cov.packed(repo,['main.c'],800000,['main.c']);(repo/'extra.h').unlink();self.assertRaises(cov.ContextCoverageError,c.check)
 def test_forged_context_selected_files_or_text_rejects_without_provider(self):
  repo,rt,_=self.fixture({'main.c':'int x;\n'})
  original=rc.pack_path(repo,['main.c']);forged={**original,'context':original['context']+'SPOOF'}
  with patch.object(rc,'pack_path',return_value=forged):self.assertRaises(cov.ContextCoverageError,cov.packed,repo,['main.c'],800000,['main.c'])
  c=cov.packed(repo,['main.c'],800000,['main.c']);self.assertRaises(cov.ContextCoverageError,cov.verify_prompt,c,'fake mentions main.c');(repo/'main.c').write_text('int changed;\n');self.assertRaises(cov.ContextCoverageError,cov.verify_prompt,c,'prefix'+c.pack['context'])
 def test_materialized_parent_new_dependency_is_rechecked_before_ask(self):
  repo,rt,_=self.fixture({'main.c':'int main(void){return 0;}\n','extra.h':'/* dependency */\n'+'x'*1500},limit=200)
  self.assertTrue(cov.diagnose(repo,['main.c'],200,['main.c'])['ready'])
  with bind(rt):
   parent=self.proposal(rt,'#include "extra.h"\nint main(void){return 1;}\n')
   with patch.object(mut,'ask',side_effect=AssertionError('no provider permitted')) as ask:
    self.assertRaises(cov.ContextCoverageError,mut.generate,str(repo),'faster',['main.c'],200,[parent['candidate_id']]);self.assertEqual(ask.call_count,0)
 def test_single_file_crossover_prompt_preserved_and_aggregate_budget(self):
  source='int main(void){return 0;}\n';a='int main(void){return 1;}\n';b='int main(void){return 2;}\n';aggregate=len(source+a+b+'\n\n--- PARENT ---\n')
  repo,rt,_=self.fixture({'main.c':source},limit=aggregate)
  with bind(rt):
   pa=self.proposal(rt,a);pb=self.proposal(rt,b)
   with patch.object(triad.mut,'ask',return_value='int main(void){return 3;}\n') as ask:child=triad.crossover(str(repo),'main.c',[pa['candidate_id'],pb['candidate_id']],'faster')
   prompt=ask.call_args.args[0];self.assertIn(a+'\n\n--- PARENT ---\n'+b,prompt);self.assertTrue(prompt.endswith('ORIGINAL BASE:\n'+source));self.assertEqual(rt.context_reports[-1]['aggregate_source_context_chars'],aggregate);self.assertEqual(rt.context_reports[-1]['parent_ids'],[pa['candidate_id'],pb['candidate_id']]);self.assertTrue(child['candidate_id'])
   rt.context_budget_chars=aggregate-1 # explicit trusted test-only boundary injection; no state reuse claim
   with patch.object(triad.mut,'ask',side_effect=AssertionError('budget rejection before provider')) as ask:self.assertRaises(cov.ContextCoverageError,triad.crossover,str(repo),'main.c',[pa['candidate_id'],pb['candidate_id']],'faster');self.assertEqual(ask.call_count,0)
 def test_dependency_bearing_crossover_rejects_specific_reason_no_augmentation(self):
  repo,rt,_=self.fixture({'main.c':'#include "extra.h"\nint main(void){return 0;}\n','extra.h':'int local;\n'})
  with bind(rt):
   a=self.proposal(rt,'#include "extra.h"\nint main(void){return 1;}\n');b=self.proposal(rt,'#include "extra.h"\nint main(void){return 2;}\n')
   with patch.object(triad.mut,'ask',side_effect=AssertionError('no provider')) as ask:
    with self.assertRaises(cov.ContextCoverageError) as caught:triad.crossover(str(repo),'main.c',[a['candidate_id'],b['candidate_id']],'faster')
    self.assertEqual(str(caught.exception),'crossover_context_incomplete');self.assertIn('extra.h',caught.exception.diagnostic['missing_files']);self.assertEqual(ask.call_count,0)
 def test_required_invalid_UTF8_rejected_before_ask_without_lossy_coverage(self):
  repo,rt,_=self.fixture({'main.c':b'/* invalid \xff */\nint x;\n'})
  with bind(rt),patch.object(mut,'ask',side_effect=AssertionError('no provider')) as ask:
   with self.assertRaises(cov.ContextCoverageError) as caught:mut.generate(str(repo),'faster',['main.c'])
   self.assertEqual(str(caught.exception),'context_required_source_not_UTF8');self.assertEqual(ask.call_count,0)
 def test_symlinks_rejected_before_original_graph_or_sentinel_content_read(self):
  repo,rt,_=self.fixture({'main.c':'int x;\n'})
  sentinel=repo.parent/'outside.c';sentinel.write_text('HARMLESS_SENTINEL_NEVER_READ')
  for rel in ['main.c','optional.c']:
   target=repo/rel
   if target.exists():target.unlink()
   target.symlink_to(sentinel)
   with patch.object(rc,'graph_path',side_effect=AssertionError('must reject before graph')):
    with self.assertRaises(cov.ContextCoverageError):cov.packed(repo,['main.c'],800000,['main.c'])
   target.unlink()
   if rel=='main.c':target.write_text('int x;\n')
  alias=repo.parent/'alias';alias.symlink_to(repo,target_is_directory=True)
  with patch.object(rc,'graph_path',side_effect=AssertionError('must reject root alias before graph')):self.assertRaises(cov.ContextCoverageError,cov.packed,alias,['main.c'],800000,['main.c'])
 def test_state_policy_and_invalid_budgets_are_bound_and_diagnostics_do_not_leak(self):
  repo,rt,_=self.fixture({'main.c':'/* TOP_SECRET_PAYLOAD */\nint x;\n'})
  record=json.loads((rt.state/'STATE_BINDING.json').read_text());self.assertEqual(record['context_budget_chars'],800000);self.assertEqual(record['context_required_sources'],['main.c']);self.assertEqual(record['context_seeds'],['main.c'])
  for bad in [None,True,0,-1,800001,1.5,'1000']:self.assertRaises(ValueError,cov.budget,bad)
  result=cov.diagnose(repo,['main.c'],1,['main.c']);self.assertFalse(result['ready']);self.assertNotIn('TOP_SECRET_PAYLOAD',json.dumps(result));self.assertNotIn('context',result)
  with self.assertRaisesRegex(ValueError,'different source'):Runtime(rt.state,repo,rt.worktrees,rt.base_commit,rt.evaluator,rt.allowed_paths,rt.sandbox,context_budget_chars=10,context_required_sources=('main.c',),context_seeds=('main.c',))

if __name__=='__main__':unittest.main()
