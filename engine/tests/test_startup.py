import importlib.util
import importlib.machinery
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import tempfile
import unittest
import sys
from addax_optimizer.admission import verify

ROOT = Path(__file__).resolve().parents[1]


class StartupAdmission(unittest.TestCase):
    def test_shadow_modules_and_matching_stale_bytecode_do_not_execute(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)/'engine'
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            marker = Path(td)/'executed'
            shadow = root/'json.py'
            shadow.write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("wrong")\n')
            self.assertFalse(verify(root)['ready'], 'unlisted startup source must fail admission')
            args = ['/usr/bin/python3', '-B', '-I', '-S', str(root/'worker.py')]
            request = json.dumps({'config': {}, 'operation': 'doctor', 'args': {}})+'\n'
            p = subprocess.run(args, input=request, text=True, capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 2)
            self.assertFalse(marker.exists(), 'project-root json.py must not shadow stdlib')
            shadow.unlink()
            target = root/'addax_optimizer/evo_goal.py'
            malicious = Path(td)/'malicious.py'
            body = ('from pathlib import Path\nPath('+repr(str(marker))+').write_text("wrong")\n').encode()
            self.assertLess(len(body), target.stat().st_size)
            malicious.write_bytes(body + b'#'*(target.stat().st_size-len(body)))
            os.utime(malicious, ns=(target.stat().st_atime_ns, target.stat().st_mtime_ns))
            cached = target.parent/'__pycache__'/(target.stem+'.'+sys.implementation.cache_tag+'.pyc')
            cached.parent.mkdir(exist_ok=True)
            py_compile.compile(str(malicious), cfile=str(cached), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
            self.assertTrue(verify(root)['ready'], 'bytecode is ignored, not admitted as executable engine source')
            p = subprocess.run(args, input=request, text=True, capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 2)  # Config intentionally incomplete; no sandbox/provider starts.
            self.assertFalse(marker.exists(), 'matching untrusted pyc must not execute')

    def test_native_extension_shadow_is_rejected_before_package_import(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)/'engine'
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            shadow = root/'addax_optimizer'/('evo_goal'+importlib.machinery.EXTENSION_SUFFIXES[0])
            shadow.write_bytes(b'not an ELF: must fail admission before native loader')
            self.assertFalse(verify(root)['ready'])
            for entry in ['worker.py', 'doctor.py', 'run_tests.py']:
                p = subprocess.run(['/usr/bin/python3', '-B', '-I', '-S', str(root/entry)], input='{}\n', text=True, capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertEqual(json.loads(p.stdout)['error'], 'engine_provenance_unbound')
                self.assertNotIn('ImportError', p.stderr)
            p = subprocess.run(['/usr/bin/python3', '-B', '-I', '-S', str(root/'build_manifest.py'), '--write'], text=True, capture_output=True, timeout=10)
            self.assertNotEqual(p.returncode, 0, 'inventory generator must not bless native artifacts')
            self.assertIn('unsupported runtime artifact', p.stderr)

    def test_missing_runtime_source_and_tampered_port_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)/'engine'
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            path = root/'addax_optimizer/compiler_autotune.py'
            path.write_text(path.read_text()+'\n# altered\n')
            self.assertFalse(verify(root)['ready'])
            path.unlink()
            self.assertFalse(verify(root)['ready'])


if __name__ == '__main__':
    unittest.main()
