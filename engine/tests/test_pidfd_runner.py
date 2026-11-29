"""Static/fake-syscall runner tests only: never launch or signal host processes."""
from pathlib import Path
import ast,importlib.util,sys,unittest,signal,subprocess
from unittest.mock import patch
sys.dont_write_bytecode=True;sys.pycache_prefix='/dev/null'
ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('isolated_runner',ROOT.parent/'addax_optimizer/sandbox_runner.py');runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
class World:
 def __init__(self,mode='success',sig=signal.SIGTERM):
  self.mode=mode;self.sig=sig;self.now=0.;self.process=None;self.popen_count=0;self.opens=[];self.closed=[];self.kills=[];self.selects=0;self.known_exit=False;self.pending=None;self.injected=False;self.in_child=False;self.child_masks=[];self.mask={signal.SIGUSR1};self.handlers={signal.SIGTERM:signal.SIG_DFL,signal.SIGINT:signal.SIG_DFL};self.foreign_alive=True;self.kernel_reaped=False;self.pending_deferred_in_gap=False;self.owned_descendants_alive={1234,1235}
 def sigmask(self,how,values):
  old=self.mask.copy();self.mask=(self.mask|set(values)) if how==signal.SIG_BLOCK else set(values)
  if self.in_child:self.child_masks.append(self.mask.copy())
  if how==signal.SIG_SETMASK and not self.in_child and self.pending and self.pending not in self.mask and self.handlers[self.pending]!=signal.SIG_IGN and not self.injected:
   self.injected=True;raise runner.Cancelled(self.pending)
  return old
 def handler(self,sig,value):
  old=self.handlers[sig];self.handlers[sig]=value
  if value==signal.SIG_IGN and self.pending==sig:self.pending=None
  return old
 def pidfd(self,pid,flags):
  self.opens.append(pid)
  if self.mode=='unsupported' and pid==4321:raise OSError(38,'no syscall')
  if self.mode=='blocked' and pid==4321:raise PermissionError('blocked syscall')
  if pid==4321:return 10
  if self.mode in ['binding-error','binding-unsettled'] and self.opens.count(1234)==1:raise OSError(24,'fd exhaustion after creation')
  if self.mode=='binding-unsettled':raise OSError(24,'still unavailable')
  if self.mode=='pending-binding':self.pending=self.sig
  return 11
 def start(self,argv,**kwargs):
  self.popen_count+=1
  assert kwargs['start_new_session'] is True
  assert set(kwargs['env'])<= {'PATH','HOME','LANG','CFLAGS','CXXFLAGS'}
  assert 'UNTRUSTED_SECRET' not in kwargs['env']
  parent_mask=self.mask.copy();self.in_child=True;kwargs['preexec_fn']();self.in_child=False;self.mask=parent_mask
  kwargs['stdout'].write(b'X'*5000+b'OUTTAIL');kwargs['stderr'].write(b'Y'*5000+b'ERRTAIL')
  world=self
  class Child:
   pid=1234
   returncode=None
   def wait(self,*args,**kw):
    assert not args and not kw,'blocking reap must have no timeout'
    assert world.known_exit,'never block/reap before known exit'
    if world.mode=='cancel-at-reap' and not world.injected:world.pending=world.sig
    world.kernel_reaped=True
    if world.mode=='kernel-reaped-gap' and not world.injected:
     assert self.returncode is None
     world.pending=world.sig
     if world.sig not in world.mask:world.injected=True;raise runner.Cancelled(world.sig)
     world.pending_deferred_in_gap=True
    self.returncode=7 if world.mode=='nonzero' else 0
    if world.mode=='cancel-after-reap' and not world.injected:world.pending=world.sig
    return self.returncode
  self.process=Child()
  if self.mode=='pending-creation':self.pending=self.sig
  return self.process
 def select(self,read,write,error,timeout):
  assert read==[11] and not write and not error and 0<timeout<=600
  self.selects+=1
  if self.mode=='timeout' and self.selects==1:self.now=1.00001;return [],[],[]
  if self.mode=='cleanup-timeout' and self.selects==1:self.now=1.00001;return [],[],[]
  if self.mode=='cleanup-timeout':self.now+=6;return [],[],[]
  if self.mode in ['cancel-select','deadline-cancel'] and not self.injected:self.injected=True;self.now=1.00001 if self.mode=='deadline-cancel' else .05;raise runner.Cancelled(self.sig)
  if self.mode=='select-error' and self.selects==1:raise OSError('exit observer failed')
  self.now=1.01 if self.mode=='late-ready' and self.selects==1 else .074 if self.now==0 else self.now+.001;self.known_exit=True;return [11],[],[]
 def kill(self,pid,sig):
  assert not self.kernel_reaped,'kernel reap consumed before ownership status; numeric PGID unsafe'
  assert self.process is not None and pid==self.process.pid and self.process.returncode is None,'only still-owned unreaped session'
  assert sig==signal.SIGKILL
  self.kills.append((pid,sig));self.owned_descendants_alive.clear()
 def context(self):
  from contextlib import ExitStack
  stack=ExitStack()
  for target,value in [('os.getpid',lambda:4321),('os.listdir',lambda _:['one'] if self.mode!='multithread' else ['one','two']),('os.pidfd_open',self.pidfd),('os.close',lambda fd:self.closed.append(fd)),('os.killpg',self.kill),('signal.pthread_sigmask',self.sigmask),('signal.signal',self.handler),('select.select',self.select),('subprocess.Popen',self.start),('time.perf_counter',lambda:self.now)]:stack.enter_context(patch.object(getattr(runner,target.split('.')[0]),target.split('.')[1],value))
  stack.enter_context(patch.dict(runner.os.environ,{'UNTRUSTED_SECRET':'synthetic-never-forward','CFLAGS':'-O2'},clear=False));return stack
class RunnerContract(unittest.TestCase):
 def exercise(self,world):
  with world.context():return runner.run(['/not-executed-fixed-fixture'],1)
 def restored(self,w):
  self.assertEqual(w.mask,{signal.SIGUSR1});self.assertEqual(w.handlers,{signal.SIGTERM:signal.SIG_DFL,signal.SIGINT:signal.SIG_DFL});self.assertTrue(w.foreign_alive)
 def test_success_exit_event_five_field_ABI_tail_FDs_and_masks(self):
  w=World();r=self.exercise(w);self.assertEqual(set(r),{'code','seconds','max_rss_kib','stdout','stderr'});self.assertEqual(r['code'],0);self.assertEqual(r['seconds'],.074);self.assertEqual(len(r['stdout']),4000);self.assertTrue(r['stdout'].endswith('OUTTAIL'));self.assertTrue(r['stderr'].endswith('ERRTAIL'));self.assertEqual(len(r['stderr']),4000);self.assertEqual(w.closed,[10,11]);self.assertEqual(w.kills,[]);self.assertEqual(w.child_masks,[{signal.SIGUSR1}]);self.restored(w)
 def test_nonzero_is_not_success(self):
  w=World('nonzero');self.assertEqual(self.exercise(w)['code'],7);self.restored(w)
 def test_missing_or_blocked_PIDFD_fails_before_child_launch(self):
  for mode in ['unsupported','blocked']:
   w=World(mode)
   with self.subTest(mode=mode),self.assertRaises(OSError):self.exercise(w)
   self.assertEqual(w.popen_count,0);self.assertEqual(w.kills,[]);self.restored(w)
 def test_postlaunch_binding_error_settles_only_owned_child_then_fails(self):
  w=World('binding-error')
  with self.assertRaises(OSError):self.exercise(w)
  self.assertEqual(w.kills,[(1234,signal.SIGKILL)]);self.assertEqual(w.closed,[10,11]);self.assertIsNotNone(w.process.returncode);self.restored(w)
 def test_binding_and_reap_uncertainty_never_emit_success(self):
  for mode in ['binding-unsettled','cleanup-timeout']:
   w=World(mode)
   with self.subTest(mode=mode),self.assertRaises(runner.CleanupUncertain):self.exercise(w)
   self.assertEqual(w.kills,[(1234,signal.SIGKILL)]);self.assertIsNone(w.process.returncode);self.restored(w)
 def test_timeout_preserves_owned_group_and_foreign_witness(self):
  w=World('timeout');r=self.exercise(w);self.assertEqual(r['code'],124);self.assertEqual(w.kills,[(1234,signal.SIGKILL)]);self.assertTrue(w.foreign_alive);self.assertFalse(w.owned_descendants_alive);self.assertEqual(w.closed,[10,11]);self.restored(w)
 def test_pending_TERM_INT_creation_binding_select_and_reap_races(self):
  for mode in ['pending-creation','pending-binding','cancel-select','deadline-cancel','cancel-at-reap','cancel-after-reap','kernel-reaped-gap']:
   for sig in [signal.SIGTERM,signal.SIGINT]:
    w=World(mode,sig)
    with self.subTest(mode=mode,signal=sig):r=self.exercise(w);self.assertEqual(r['code'],128+sig)
    self.assertEqual(w.kills,[] if mode in ['cancel-at-reap','cancel-after-reap','kernel-reaped-gap'] else [(1234,signal.SIGKILL)]);self.assertEqual(w.closed,[10,11]);self.restored(w)
 def test_kernel_consumed_status_unrecorded_pending_stop_is_deferred(self):
  for sig in [signal.SIGTERM,signal.SIGINT]:
   w=World('kernel-reaped-gap',sig);r=self.exercise(w);self.assertEqual(r['code'],128+sig);self.assertTrue(w.pending_deferred_in_gap);self.assertEqual(w.kills,[]);self.assertIsNotNone(w.process.returncode);self.restored(w)
 def test_late_ready_event_is_timeout_not_success(self):
  w=World('late-ready');r=self.exercise(w);self.assertEqual(r['code'],124);self.assertEqual(w.kills,[(1234,signal.SIGKILL)]);self.restored(w)
 def test_fault_injected_unmasked_reap_and_late_ready_are_detected(self):
  # Controlled mutant proves the fake kernel-status gap is meaningful without
  # shipping an old implementation or reading any private revision directory.
  def unsafe_wait(owned,deadline):
   while runner.time.perf_counter()<deadline:
    ready,_,_=runner.select.select([owned.pidfd],[],[],deadline-runner.time.perf_counter())
    if ready:return owned.process.wait(),runner.time.perf_counter()
   raise runner.subprocess.TimeoutExpired('owned mutant fixture',0)
  with patch.object(runner.OwnedChild,'wait_exit',unsafe_wait):
   with self.assertRaisesRegex(AssertionError,'kernel reap consumed'):self.exercise(World('kernel-reaped-gap'))
   self.assertEqual(self.exercise(World('late-ready'))['code'],0)
 def test_multithread_precondition_before_any_creation(self):
  w=World('multithread')
  with self.assertRaisesRegex(RuntimeError,'single-threaded'):self.exercise(w)
  self.assertEqual(w.opens,[]);self.assertEqual(w.popen_count,0);self.restored(w)
 def test_exit_observation_error_closes_FDs_and_refuses_measurement(self):
  w=World('select-error')
  with self.assertRaises(OSError):self.exercise(w)
  self.assertEqual(w.kills,[(1234,signal.SIGKILL)]);self.assertEqual(w.closed,[10,11]);self.restored(w)
 def test_no_timed_wait_poll_or_PIPE_measurement_fallback_in_source(self):
  tree=ast.parse((ROOT.parent/'addax_optimizer/sandbox_runner.py').read_text())
  for node in ast.walk(tree):
   if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='wait':self.assertEqual(node.args,[]);self.assertEqual(node.keywords,[])
   if isinstance(node,ast.Attribute):self.assertNotEqual(node.attr,'PIPE')
   if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):self.assertNotEqual(node.func.attr,'poll')
if __name__=='__main__':unittest.main(verbosity=2)
