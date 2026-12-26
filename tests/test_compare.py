"""Tests with a stand-in for Claude Code. No account is needed and nothing is spent."""
import os, stat, subprocess, sys, unittest

from tests.test_fewer_steps import SCRIPT, Case

FAKE = '''#!%s
import json, os, sys
if '--version' in sys.argv: print('2.1.999 (Claude Code)'); sys.exit()
plugin = '--plugin-dir' in sys.argv; task = sys.argv[2]
if 'break' in task: sys.exit(1)
open('shop/cart.py', 'a').write('# changed\\n' if plugin or 'both' in task else 'x = 1 / 0\\n')
for i in range(3 if plugin else 9): print(json.dumps(dict(type='assistant', message=dict(id=str(i), model='claude-test-1'))))
print('not json'); print(json.dumps(dict(type='result', total_cost_usd=.1 if plugin else .2, allowed=os.path.exists(os.environ.get('FEWER_STEPS_HOME', '-')))))
'''


class Compare(Case):
    def go(self, *a, answer=''):
        bin = self.tmp / 'bin'; bin.mkdir(exist_ok=True); fake = bin / 'claude'; fake.write_text(FAKE % sys.executable); fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        return subprocess.run([sys.executable, str(SCRIPT.parent / 'compare.py'), *a], cwd=self.p, input=answer, capture_output=True, text=True, env=dict(os.environ, PATH=f'{bin}{os.pathsep}{os.environ["PATH"]}'))

    def test_table_and_untouched_project(self):
        before = (self.p / 'shop/cart.py').read_text(); r = self.go('fix it', '--yes'); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual((self.p / 'shop/cart.py').read_text(), before); self.assertFalse((self.tmp / 'claude').exists())
        self.assertIn('| without | $0.200 | 9 |', r.stdout); self.assertIn('| with fewer-steps | $0.100 | 3 |', r.stdout); self.assertIn('| 0 of 2 |', r.stdout); self.assertIn('| 2 of 2 |', r.stdout); self.assertIn('Cost with the plugin: 50%', r.stdout)
        share = r.stdout.split('To share')[1]; self.assertNotIn(str(self.tmp), share); self.assertNotIn('fix it', share); self.assertNotIn('cart', share); self.assertIn('claude-test-1, Claude Code 2.1.999', share)

    def test_asks_first(self): r = self.go('fix it', answer='n\n'); self.assertEqual(r.returncode, 1); self.assertIn('uses your limit', r.stdout); self.assertNotIn('steps,', r.stdout)
    def test_no_results(self): r = self.go('break', '--yes', '--times', '1'); self.assertEqual(r.returncode, 2); self.assertIn('Not enough results', r.stdout)


if __name__ == '__main__': unittest.main()
