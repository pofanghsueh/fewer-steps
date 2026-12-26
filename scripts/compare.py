#!/usr/bin/env python3
"""Does fewer-steps help with your own work? Gives Claude Code the same task with and without the plugin, on copies of your project.

  cd your-project
  python3 path/to/fewer-steps/scripts/compare.py "Fix the wrong total on the invoice page"

  --model NAME   for example haiku, sonnet or opus (default: sonnet)
  --times N      runs with and without the plugin (default 2; one run says little)
  --yes          do not ask before the start

Your project is not changed. The runs use your limit, like any other work. Prints a table without private data that you can share.
"""
import argparse, json, os, platform, random, shutil, statistics, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import fewer_steps as f

SANDBOX = json.dumps({'sandbox': {'enabled': True, 'autoAllowBashIfSandboxed': True, 'allowUnsandboxedCommands': False}})


def copy(folder, to):
    """A copy that costs no extra space where the file system can do that."""
    command = ['cp', '-Rc', folder, to] if sys.platform == 'darwin' else ['cp', '-a', '--reflink=auto', folder, to]
    if subprocess.run(command, capture_output=True).returncode: shutil.rmtree(to, ignore_errors=True); shutil.copytree(folder, to, symlinks=True)


def one_run(folder, task, model, plugin, limit):
    """Runs the task once in this folder and gives the numbers that Claude Code reports."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE_CODE_') and k != 'CLAUDECODE'}; command = ['claude', '-p', task, '--model', model, '--setting-sources', 'project', '--permission-mode', 'acceptEdits', '--settings', SANDBOX, '--output-format', 'stream-json', '--verbose']
    if plugin:   # by running this script the user allowed the tests, in the copies only
        env['FEWER_STEPS_HOME'] = folder + '.fewer-steps'; subprocess.run([sys.executable, os.path.join(HERE, 'fewer_steps.py'), 'tests', 'on'], cwd=folder, env=env, capture_output=True); command += ['--plugin-dir', os.path.dirname(HERE)]
    start, steps, result, model_used = time.time(), set(), {}, ''
    try: out = subprocess.run(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=limit).stdout
    except subprocess.TimeoutExpired: return None
    for line in out.splitlines():
        try: x = json.loads(line)
        except ValueError: continue
        if x.get('type') == 'assistant': steps.add(x['message'].get('id')); model_used = x['message'].get('model') or model_used
        if x.get('type') == 'result': result = x
    if not result or result.get('is_error'): return None
    return dict(cost=result.get('total_cost_usd') or 0, steps=len(steps), seconds=time.time() - start, model=model_used)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('task'); a.add_argument('--model', default='sonnet'); a.add_argument('--times', type=int, default=2); a.add_argument('--yes', action='store_true'); a.add_argument('--limit', type=int, default=1200, help=argparse.SUPPRESS); o = a.parse_args(argv)
    if not shutil.which('claude'): print('Claude Code was not found. Install it and sign in first.'); return 2
    folder = os.path.realpath('.'); command = f.test_command(folder); names = f.files_in(folder); code = [n for n in names if os.path.splitext(n)[1] in f.CODE]
    if not code: print('No code found in this folder.'); return 2
    print(f'This gives Claude Code ({o.model}) the task {2 * o.times} times, on copies of {folder}.\nIt uses your limit. ' + (f'Your tests ({" ".join(command)}) run in the copies.' if command else 'No tests were found, so you have to look at the results yourself.'))
    if not o.yes and input('Start? [y/N] ').strip().lower() not in ('y', 'yes'): return 1
    base = tempfile.mkdtemp(prefix='fewer-steps-compare-'); jobs = [(plugin, i) for i in range(o.times) for plugin in (False, True)]; random.shuffle(jobs); runs = {False: [], True: []}
    for plugin, i in jobs:
        name = ('with' if plugin else 'without') + f'-{i + 1}'; to = os.path.join(base, name); copy(folder, to); r = one_run(to, o.task, o.model, plugin, o.limit)
        if r is None: print(f'  {name}: no result'); continue
        r['passed'] = f.run(command, to, 300)[0] if command else None; runs[plugin].append(r)
        print(f'  {name}: ${r["cost"]:.3f}, {r["steps"]} steps, {r["seconds"]:.0f} s' + ('' if not command else ', tests pass' if r['passed'] else ', TESTS FAIL'))
    print(f'\nThe results are in {base}. Look at the changes before you judge: fewer steps are worth nothing if the work is wrong. Delete the folder when you are done.')
    if not runs[False] or not runs[True]: print('Not enough results to compare.'); return 2
    middle = lambda plugin, key: statistics.median(r[key] for r in runs[plugin]); kinds = sorted({os.path.splitext(n)[1] for n in code}, key=lambda e: -sum(n.endswith(e) for n in code))[:3]
    version = subprocess.run(['claude', '--version'], capture_output=True, text=True).stdout.split(' ')[0].strip()
    print('\nTo share (add whether each result was right):\n\n| | cost | steps | seconds | tests pass |\n|---|---|---|---|---|')
    for plugin, label in ((False, 'without'), (True, 'with fewer-steps')): print(f'| {label} | ${middle(plugin, "cost"):.3f} | {middle(plugin, "steps"):g} | {middle(plugin, "seconds"):.0f} | ' + (f'{sum(bool(r["passed"]) for r in runs[plugin])} of {len(runs[plugin])}' if command else '-') + ' |')
    print(f'\n{runs[True][0]["model"]}, Claude Code {version}, {platform.system()}, {len(code)} code files ({" ".join(kinds)}), {o.times} runs each, median. Cost with the plugin: {middle(True, "cost") / max(middle(False, "cost"), 1e-9):.0%}.')
    return 0


if __name__ == '__main__': sys.exit(main())
