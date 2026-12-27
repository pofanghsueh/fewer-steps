"""Tests with small made-up projects. No account is needed."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / 'scripts' / 'fewer_steps.py'
sys.path.insert(0, str(SCRIPT.parent))
import fewer_steps as f
HOME = os.getcwd()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp())); self.p = self.tmp / 'project'; self.old, self.slow, self.temp = dict(os.environ), f.SLOW, tempfile.tempdir
        (self.tmp / 't').mkdir(); os.environ.update(CLAUDE_CONFIG_DIR=str(self.tmp / 'claude'), FEWER_STEPS_DEBUG='1', TMPDIR=str(self.tmp / 't')); os.environ.pop('FEWER_STEPS_HOME', None); tempfile.tempdir = str(self.tmp / 't')
        self.write('shop/cart.py', 'class Cart:\n    def total_price(self, items):\n        # Rabatt 折扣計算\n        return sum(i.price for i in items)\n\n\ndef emptyBasket():\n    return []\n'); self.write('shop/user.py', 'def login(name):\n    return name\n')
        self.write('tests/__init__.py', ''); self.write('tests/test_cart.py', 'import unittest\nfrom shop import cart\nclass T(unittest.TestCase):\n    def test_empty(self): self.assertEqual(cart.emptyBasket(), [])\n')

    def tearDown(self): os.environ.clear(); os.environ.update(self.old); f.SLOW = self.slow; tempfile.tempdir = self.temp; shutil.rmtree(self.tmp)
    def write(self, name, text): p = self.p / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding='utf-8'); return str(p)
    def settings(self, where='claude/settings.json', **permissions): p = self.tmp / where; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(dict(permissions=permissions)))
    def allow(self): old = os.getcwd(); os.chdir(self.p); self.addCleanup(os.chdir, old); return f.switch('on')
    def shell(self, command, session='s', does=None):
        if does: does()
        return f.check(dict(cwd=str(self.p), session_id=session, permission_mode='default', tool_calls=[dict(tool_name='Bash', tool_input=dict(command=command), tool_response='')]))

    def map(self, message, session='s', mode='default'): out = f.on_message(dict(cwd=str(self.p), session_id=session, prompt=message, permission_mode=mode)); return out and out['context']

    def check(self, *files, session='s', mode='default', tool='Edit', answer='The file has been updated'):
        return f.check(dict(cwd=str(self.p), session_id=session, permission_mode=mode, tool_calls=[dict(tool_name=tool, tool_input=dict(file_path=str(self.p / n)), tool_response=answer) for n in files or ('shop/cart.py',)]))


class Map(Case):
    def test_points_to_the_lines(self):
        t = self.map('The total price of the basket is wrong'); self.assertIn('shop/cart.py:2: def total_price', t); self.assertIn('Cart:1', t); self.assertIn('emptyBasket:7', t); self.assertIn('Find the cause', t)

    def test_words_inside_names_and_other_scripts(self): self.assertIn('emptyBasket', self.map('basket is not empty')); self.assertIn('shop/cart.py:3', self.map('折扣算錯了', 'b'))
    def test_says_how_the_tests_run(self): self.assertIn('The tests run with: python3 -m unittest', self.map('fix the total price')); self.allow(); self.assertIn('Do not run them again', self.map('fix the total price', 'b'))

    def test_common_words_and_foreign_folders_are_left_out(self):
        self.write('node_modules/x/total.js', 'function total_price() {}\n'); self.write('many.py', 'total_other = 1\n' * 200); self.write('some.py', 'price_other = 1\n' * 60); t = self.map('total price'); self.assertNotIn('node_modules', t); self.assertNotIn('many.py:', t.split('names and lines')[0].split('Lines with words')[-1]); self.assertNotIn('some.py:', t)

    def test_ignored_files_are_left_out(self):
        subprocess.run(['git', 'init', '-q', '.'], cwd=self.p, check=True); self.write('.gitignore', 'secret.py\n'); self.write('secret.py', 'total_price_key = 1\n'); self.assertNotIn('secret', self.map('total price'))

    def test_large_project_stays_small_and_fast(self):
        for i in range(1500): self.write(f'big/m{i}.py', f'def function_{i}(price):\n    return price\n' * 40)
        start = time.time(); t = self.map('fix the total price of function_77'); self.assertLess(time.time() - start, 6); self.assertLess(len(t), f.MAP_SIZE + 2500); self.assertIn('more', t)

    def test_a_long_report_that_names_a_function(self):
        for i in range(30): self.write(f'other/m{i}.py', f'# nothing here changes whenever somebody reports something\ndef helper_{i}(value):\n    return emptyBasket(value)\n')
        t = self.map('Hello, somebody reports that nothing here changes whenever they call `shop.total_price(basket)`.\n```\nemptyBasket()\ntotal_price([1])\n```\nWe would like something better here.')
        self.assertIn('Defined here, and named in the message:\nshop/cart.py:2: def total_price', t); self.assertNotIn('# nothing here', t); self.assertLess(t.index('def total_price'), t.index('def emptyBasket'))

    def test_a_name_that_is_nowhere(self): self.assertNotIn('Defined here', self.map('the total price from `some_function()` is wrong'))
    def test_no_code(self): shutil.rmtree(self.p); self.p.mkdir(); self.write('notes.md', 'total price'); self.assertIsNone(self.map('fix the total price'))


class Later(Case):
    """The tasks after the first one in the same conversation."""
    def setUp(self):
        super().setUp(); self.write('shop/invoice.py', 'from shop import cart\nfrom .money import round_amount\n\ndef invoice_number(year):\n    return year\n'); self.write('shop/money.py', 'def round_amount(value):\n    return value\n'); self.assertIn('Find the cause', self.map('The total price of the basket is wrong'))

    def test_every_task_gets_places_but_not_the_rules_again(self): t = self.map('The invoice number has the wrong year'); self.assertIn('shop/invoice.py:4: def invoice_number', t); self.assertNotIn('Find the cause', t); self.assertNotIn('The project has', t); self.assertLessEqual(len(t), f.LATER_SIZE)

    def test_silent_when_it_would_only_guess(self):
        for text in ('keep going', 'yes', '好，繼續', 'Something went wrong while you were working. Please continue.', 'Thanks! Say in two sentences what you changed.', 'Is this really the best solution? Think again and check your work.', 'Looks good, please commit this with a short message', '你確定這樣是對的嗎？再檢查一次', '<task-notification>\n<summary>invoice number year done</summary>', '<local-command-stdout>invoice_number year</local-command-stdout>', ''): self.assertIsNone(self.map(text), text)

    def test_talk_is_not_a_task_even_if_the_code_has_the_words(self):
        self.write('talk.py', 'def fix_sentence_endings(text):\n    # thanks to everyone, what a cause\n    return text\n'); self.assertIsNone(self.map('Thanks. Say in one sentence what the cause was.')); self.write('odd.py', '# rarely seen gadget wobbles strangely\n'); self.assertIsNone(self.map('That gadget wobbles strangely, rarely seen before'))

    def test_chinese_task(self): self.assertIn('shop/cart.py:3', self.map('購物車的折扣計算不對')); self.assertIsNone(self.map('這個算法是什麼？'))
    def test_names_the_tests(self): self.assertIn('Tests of these files: tests/test_cart.py (4 lines)', self.map('Look at shop/cart.py again')); self.assertIn('Tests of the most likely files: tests/test_cart.py', self.map('emptyBasket returns the wrong thing', 'n'))
    def test_common_words_alone_are_not_enough(self): self.write('many.py', ''.join(f'a{i} = "check"\nb{i} = "deeper"\nc{i} = "problem"\n' for i in range(9))); self.assertIsNone(self.map('check for a deeper problem please'))
    def test_named_files_and_what_they_use(self): t = self.map('Please look at shop/invoice.py, the amount from round_amount is off'); self.assertIn('Named in the message: shop/invoice.py (5 lines). They use: shop/money.py (2 lines)', t); self.assertIn('invoice_number:4', t); self.assertNotIn('cart.py (', t)
    def test_files_named_in_a_plan(self): self.write('plans/step2.md', 'Change `shop/user.py` so that names are trimmed.\n'); self.assertIn('shop/user.py (2 lines)', self.map('Do plans/step2.md now'))

    def test_files_that_claude_has_read_are_left_out(self):
        read = lambda **i: f.check(dict(cwd=str(self.p), session_id='s', tool_calls=[dict(tool_name='Read', tool_input=i)])); ask = lambda: self.map('The invoice number has the wrong year')
        read(file_path=str(self.p / 'shop/invoice.py'), limit=2); self.assertIn('invoice.py', ask()); read(file_path=str(self.p / 'shop/invoice.py')); self.assertNotIn('invoice.py', ask() or '')

    def test_shell_cat_counts_as_read(self): self.shell('cat shop/invoice.py | head -2'); self.assertIn('invoice.py', self.map('The invoice number has the wrong year')); self.shell('cd . && cat shop/user.py shop/invoice.py; ls'); self.assertNotIn('invoice.py', self.map('The invoice number has the wrong year') or '')
    def test_whole_map_after_compacting(self): self.shell('cat shop/invoice.py'); self.assertIn('few steps', f.after_compact(dict(session_id='s'))['context']); t = self.map('The invoice number has the wrong year'); self.assertIn('The project has', t); self.assertIn('invoice_number', t); self.assertNotIn('Find the cause', t); self.assertNotIn('The project has', self.map('The invoice number has the wrong year'))

    def test_imports(self):
        code = {'a/b.py', 'a/c.py', 'a/d/__init__.py', 'src/e.py', 'web/x.ts', 'web/y/index.ts', 'web/z.vue'}
        self.assertEqual(f.uses('a/b.py', 'from . import c, d\nimport os, e\nfrom a.b import q', code), {'a/c.py', 'a/d/__init__.py', 'src/e.py'}); self.assertEqual(f.uses('a/d/__init__.py', 'from ..c import (\n  x,\n  y)\n', code), {'a/c.py'}); self.assertEqual(f.uses('web/m.ts', "import a from './x'\nconst b = require('./y')\nconst c = import('./z.vue')\nimport 'react'", code), {'web/x.ts', 'web/y/index.ts', 'web/z.vue'})


class Consent(Case):
    def ran(self, **k): out = self.check(**k); return bool(out and 'Tests ran' in str(out.get('context')))

    def test_never_without_consent_and_asks_once(self):
        for mode in ('default', 'acceptEdits', 'auto', 'plan', 'dontAsk', None):
            shutil.rmtree(self.tmp / 't'); (self.tmp / 't').mkdir(); marker = self.p / 'ran'; self.write('tests/test_cart.py', f'open({str(marker)!r}, "w")\n'); out = self.check(mode=mode); self.assertIn('/fewer-steps:tests on', out['systemMessage']); self.assertNotIn('context', out); self.assertIsNone(self.check(mode=mode)); self.map('fix the total price', mode or 'x', mode); time.sleep(.05); self.assertFalse(marker.exists(), mode)

    def test_with_the_users_word(self): self.allow(); self.assertTrue(self.ran()); f.switch('off'); self.assertIsNone(self.check())
    def test_off_wins_over_everything(self): self.settings(allow=['Bash']); self.allow(); f.switch('off'); self.assertFalse(self.ran(mode='bypassPermissions'))

    def test_with_permission_rules(self):
        for rules, yes in ((dict(allow=['Bash(python3 -m unittest:*)']), True), (dict(allow=['Bash(python3 *)']), True), (dict(allow=['Bash']), True), (dict(allow=['Bash(python3 -m unittest discover -s tests)']), True), (dict(allow=['Bash(python3 -m unit:*)']), False), (dict(allow=['Bash(ls:*)', 'Read']), False), (dict(allow=['Bash'], deny=['Bash(python3:*)']), False), (dict(allow=['Bash'], ask=['Bash(python3 *)']), False), ({}, False)):
            self.settings(**rules); self.assertEqual(self.ran(), yes, rules)
        self.settings(); self.settings('project/.claude/settings.local.json', allow=['Bash(python3:*)']); self.assertTrue(self.ran())

    def test_no_questions_mode(self): self.assertTrue(self.ran(mode='bypassPermissions')); self.settings(deny=['Bash(python3:*)']); self.assertFalse(self.ran(mode='bypassPermissions'))

    def test_own_command(self):
        os.chdir(self.p); self.addCleanup(os.chdir, HOME); self.write('verify.sh', 'echo checked && python3 -m unittest discover -s tests\n'); self.assertIn('"sh verify.sh"', f.switch('on sh verify.sh')); self.assertTrue(self.ran()); self.assertEqual(f.shown(f.test_command(str(self.p))), 'sh verify.sh'); self.assertIn('sh verify.sh', f.switch(''))
        self.write('verify.sh', 'echo other\n'); self.assertTrue(self.check()['systemMessage'].endswith('/fewer-steps:tests on sh verify.sh')); self.assertFalse(self.ran()); self.assertIn('unittest', f.switch('on')); self.assertTrue(self.ran())

    def test_a_changed_script_needs_a_new_yes(self):
        shutil.rmtree(self.p / 'tests'); self.write('package.json', json.dumps(dict(scripts=dict(test='node -e "1"')))); self.write('a.js', '1'); self.allow(); self.assertTrue(f.allowed(str(self.p), f.test_command(str(self.p)), 'default'))
        self.write('package.json', json.dumps(dict(scripts=dict(test='node -e "2"')))); self.assertFalse(f.allowed(str(self.p), f.test_command(str(self.p)), 'default'))


class Check(Case):
    def setUp(self): super().setUp(); self.allow()

    def test_pass_and_fail(self):
        self.assertIn('all pass', self.check()['context']); self.write('shop/cart.py', 'def emptyBasket():\n    return [1]\n'); t = self.check()['context']; self.assertIn('FAILED', t); self.assertIn('[1] != []', t)

    def test_only_after_changes_to_code(self): self.assertIsNone(self.check('README.md')); self.assertIsNone(self.check(tool='Read')); self.assertIsNone(self.check(answer='<tool_use_error>String not found')); self.assertTrue(self.check('shop/new.py', tool='Write', answer='File created'))

    def test_changes_by_a_shell_command(self):
        self.map('fix the total price'); bad = lambda: self.write('shop/cart.py', 'def emptyBasket():\n    return [1]\n'); self.assertIsNone(self.shell('ls')); t = self.shell('python3 - <<E', does=bad)['context']; self.assertIn('FAILED', t); self.assertIn('[1] != []', t); self.assertIsNone(self.shell('git status')); self.assertIsNone(self.shell('sed -i s/a/b/ notes.md', does=lambda: self.write('notes.md', 'x')))
        t = self.shell('sed -i', does=bad)['context']; self.assertIn('same output as after the last change: test_empty', t); self.assertNotIn('[1] != []', t); self.assertIn('all pass', self.shell('sed -i', does=lambda: self.write('shop/cart.py', 'def emptyBasket(): return []\n'))['context'])

    def test_not_again_if_the_command_ran_the_tests(self):
        self.map('fix the total price')
        for c in ('sed -i x && python3 -m unittest tests.test_cart', 'x; .venv/bin/python -m pytest -q', 'x && npm test', 'x && npm run test:unit', 'x && node --test', 'x && ./verify.sh', 'x && go test ./...', 'x && bash run_tests.sh'): self.assertIsNone(self.shell(c, does=lambda: self.write('shop/cart.py', 'def emptyBasket(): return []\n')), c)
        self.assertIsNone(self.shell('ls')); self.assertTrue(self.shell('sed -i x contest.py', does=lambda: self.write('shop/cart.py', 'def emptyBasket(): return []\n')))

    def test_plugin_switched_on_in_the_middle(self): self.assertIsNone(self.shell('ls')); self.assertTrue(self.shell('sed -i', does=lambda: self.write('shop/cart.py', 'def emptyBasket(): return []\n')))

    def test_failures_from_before_are_not_blamed_on_the_change(self):
        self.write('tests/test_old.py', 'import unittest\nclass Old(unittest.TestCase):\n    def test_broken(self): self.fail("old")\n'); f.before('s', str(self.p), f.test_command(str(self.p))); t = self.check()['context']; self.assertIn('nothing new fails', t); self.assertIn('test_broken', t)
        self.write('shop/cart.py', 'def emptyBasket():\n    return [1]\n'); t = self.check()['context']; self.assertIn('FAILED', t); self.assertIn('failed before your change too: test_broken', t)

    def test_first_run_that_is_not_ready_is_not_used(self):
        self.write('tests/test_old.py', 'import unittest\nclass Old(unittest.TestCase):\n    def test_broken(self): self.fail("old")\n'); self.assertIn('FAILED', self.check()['context']); f.before('s', str(self.p), f.test_command(str(self.p))); self.assertIn('FAILED', self.check()['context'])

    def test_slow_tests_run_only_in_part(self):
        f.SLOW = 1; self.write('tests/test_slow.py', 'import time\ntime.sleep(5)\n'); start = time.time(); t = self.check()['context']; self.assertIn('all pass', t); self.assertIn('only python3 -m unittest tests.test_cart', t); self.assertLess(time.time() - start, 4); start = time.time(); self.check(); self.assertLess(time.time() - start, 1)
        self.assertIn('do not run by themselves', self.check('shop/user.py', session='b')['context']); self.assertIsNone(self.check('shop/user.py', session='b'))

    def test_nothing_is_left_running(self):
        f.SLOW = 1; start = time.time(); mark = f'fewer-steps-{os.getpid()}-child'; self.assertIsNone(f.run(['sh', '-c', f'sh -c "sleep 30; echo {mark}" & wait'], str(self.p), 1)[0]); time.sleep(.2); self.assertNotIn(mark, subprocess.run(['ps', '-axo', 'command'], capture_output=True, text=True).stdout); self.assertLess(time.time() - start, 5)

    def test_long_output_is_cut(self): self.assertLess(len(f.shorten('a' * 50000)), 3100); self.assertEqual(f.shorten('short'), 'short')

    def test_names_of_failed_tests(self):
        for text, name in (('FAIL: test_a (tests.x.T.test_a)', 'test_a (tests.x.T.test_a)'), ('FAILED tests/a.py::test_b - assert 1', 'tests/a.py::test_b'), ('    --- FAIL: TestC (0.00s)', 'TestC'), ('test d::e ... FAILED', 'd::e'), ('✖ adds numbers (0.5ms)', 'adds numbers'), ('not ok 3 - subtracts', 'subtracts'), ('  ● Cart › empty', 'Cart › empty')): self.assertEqual(f.failures(text), [name])


class Commands(Case):
    def test_finds_the_command(self):
        run = lambda: f.test_command(str(self.p)); self.assertEqual(run(), ['python3', '-m', 'unittest', 'discover', '-s', 'tests']); shutil.rmtree(self.p / 'tests'); self.assertIsNone(run())
        self.write('package.json', '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}'); self.assertIsNone(run()); self.write('package.json', '{"scripts": {"test": "vitest run"}}'); self.assertIsNone(run()); (self.p / 'node_modules').mkdir(); self.assertEqual(run(), ['npm', 'run', 'test']); self.write('pnpm-lock.yaml', ''); self.assertEqual(run()[0], 'pnpm'); self.write('package.json', '[1'); self.assertIsNone(run())

    def test_python_of_the_project(self):
        run = lambda: f.test_command(str(self.p)); self.write('.venv/bin/python', ''); self.assertEqual(run(), ['.venv/bin/python', '-m', 'unittest', 'discover', '-s', 'tests']); self.write('tests/test_more.py', 'def test_one(): pass\n'); self.assertIsNone(run()); self.write('.venv/lib/python3.12/site-packages/pytest/__init__.py', ''); self.assertEqual(run()[:3], ['.venv/bin/python', '-m', 'pytest'])
        self.assertEqual(f.related(str(self.p), run(), ['shop/cart.py']), run() + ['tests/test_cart.py']); shutil.rmtree(self.p / '.venv'); self.assertEqual(run(), ['pytest', '-q', '--no-header'] if shutil.which('pytest') else None)

    def test_slow_part_needs_a_package(self): (self.p / 'tests/__init__.py').unlink(); self.assertIsNone(f.related(str(self.p), f.test_command(str(self.p)), ['shop/cart.py']))

    @unittest.skipUnless(shutil.which('node'), 'needs Node.js')
    def test_javascript_project(self):
        shutil.rmtree(self.p / 'tests'); self.write('package.json', json.dumps(dict(scripts=dict(test='node --test')))); self.write('add.js', 'exports.add = (a, b) => a - b\n'); self.write('add.test.js', "const t = require('node:test'), a = require('node:assert')\nt('adds numbers', () => a.equal(require('./add').add(1, 2), 3))\n"); self.allow(); t = self.check('add.js')['context']; self.assertIn('FAILED', t); self.assertIn('adds numbers', t)

    def test_as_claude_code_calls_it(self):
        env = dict(os.environ); env.pop('FEWER_STEPS_DEBUG'); call = lambda *a, text='': subprocess.run([sys.executable, str(SCRIPT), *a], input=text, capture_output=True, text=True, env=env, cwd=self.p)
        out = json.loads(call('map', text=json.dumps(dict(cwd=str(self.p), session_id='z', prompt='total price'))).stdout)['hookSpecificOutput']; self.assertEqual(out['hookEventName'], 'UserPromptSubmit'); self.assertIn('total_price', out['additionalContext'])
        out = json.loads(call('again', text='{}').stdout)['hookSpecificOutput']; self.assertEqual(out['hookEventName'], 'SessionStart'); self.assertIn('few steps', out['additionalContext'])
        for text in ('', '{', '[]', '{"cwd": "/no/such", "prompt": "total price", "session_id": 1}', '{"tool_calls": [1, null]}'):
            for mode in ('map', 'check'): r = call(mode, text=text); self.assertEqual((r.returncode, r.stdout, r.stderr), (0, '', ''), (mode, text))
        self.assertIn('From now on', call('tests', 'on').stdout); self.assertIn('They run', call('tests', '').stdout); self.assertIn('no longer', call('tests', 'off').stdout)


if __name__ == '__main__': unittest.main()
