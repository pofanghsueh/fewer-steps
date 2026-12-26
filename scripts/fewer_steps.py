#!/usr/bin/env python3
"""Saves Claude Code whole steps. Every step sends the conversation again, so a step that is not needed is the most expensive waste.

  map    with the first message of a session: which lines of the project hold the words of the message, and what the files define
  check  after an edit: runs the project's own tests and adds the result to the answer of the edit, if the user allowed that
  again  after the conversation was compacted: the rules once more
  tests on|off    the user allows or stops the tests for the project in the current folder

Reads the project and sends nothing. Errors never get in the way of the work.
"""
import collections, fnmatch, json, os, re, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = {'.py', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.go', '.rs', '.java', '.kt', '.rb', '.php', '.c', '.h', '.cc', '.cpp', '.hpp', '.cs', '.swift', '.sh', '.vue', '.svelte', '.sql', '.scala', '.lua', '.ex', '.exs', '.dart'}
SKIP = {'node_modules', '.git', 'dist', 'build', 'target', 'vendor', '__pycache__', '.venv', 'venv', '.next', 'coverage', '.tox', '.mypy_cache'}
NAME = re.compile(r'^\s{0,8}(?:export\s+)?(?:default\s+)?(?:pub(?:\([^)]*\))?\s+)?(?:public\s+|private\s+|protected\s+|static\s+|final\s+|abstract\s+)*(?:async\s+)?(?:def|class|function\*?|func|fn|struct|enum|trait|impl|interface|type|module|const|let|var)\s+(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)')
MAP_SIZE = 5000      # characters
READ_TIME = 2.0      # seconds for reading a large project
SLOW = 25            # seconds; slower tests do not run after each change
EVERYWHERE = 40      # a word on more lines than this says nothing about the place


# ---------- small things to remember ----------

def claude_folder(): return os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
def memory(): return os.path.join(os.environ.get('FEWER_STEPS_HOME') or os.path.join(claude_folder(), 'fewer-steps'), 'projects.json')
def note(session, name): return os.path.join(tempfile.gettempdir(), f'fewer-steps-{os.getuid()}-' + re.sub(r'\W', '_', f'{session}-{name}'))


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f: out = json.load(f)
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError): return {}


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(f'{path}.{os.getpid()}', 'w', encoding='utf-8') as f: json.dump(value, f, indent=1, ensure_ascii=False)
    os.replace(f'{path}.{os.getpid()}', path)


def text_of(folder, name):
    try:
        with open(os.path.join(folder, name), encoding='utf-8', errors='replace') as f: return f.read()
    except OSError: return ''


# ---------- the map ----------

def files_in(folder):
    try: names = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard'], cwd=folder, capture_output=True, text=True, timeout=4, check=True).stdout.splitlines()
    except (OSError, subprocess.SubprocessError): names = []
    if not names:
        for top, dirs, found in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith('.')]; names += [os.path.relpath(os.path.join(top, f), folder) for f in found]
            if len(names) > 20000: break
    return [n for n in names if not SKIP & set(n.split('/')) and '.min.' not in n][:20000]


def words_in(message):
    """The words of the message that can be a name, a label or a comment in the code."""
    out = collections.OrderedDict()
    for w in re.findall(r'[A-Za-z_][\w.-]*\w', message):
        for part in [w.lower()] + re.split(r'[_\-.]', re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', w).lower()):
            if len(part) >= 4: out[part] = 1
    for run in re.findall(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]{2,}', message): out.update({run[i:i + 2]: 1 for i in range(len(run) - 1)})
    return list(out)


def make_map(folder, message, tests_run):
    names = files_in(folder); code = [n for n in names if os.path.splitext(n)[1] in CODE]; text, end = {}, time.time() + READ_TIME
    for n in code:
        if time.time() > end: break
        path = os.path.join(folder, n)
        if os.path.isfile(path) and os.path.getsize(path) < 400_000: text[n] = text_of(folder, n).splitlines()
    text = {n: lines for n, lines in text.items() if lines}; words = words_in(message)
    if not text or not words: return ''
    low = {n: '\n'.join(lines).lower() for n, lines in text.items()}; weight = collections.defaultdict(float)
    for w in words:
        found = [(n, i) for n, t in low.items() if w in t for i, line in enumerate(t.split('\n'), 1) if w in line] if sum(t.count(w) for t in low.values()) <= EVERYWHERE * 3 else []
        if 0 < len(found) <= EVERYWHERE:
            for place in found: weight[place] += 1 / len(found)
    out = []; command = test_command(folder)
    if command and tests_run: out.append(f'After every Edit or Write the tests run by themselves ({" ".join(command)}), and you see the result with the answer of the edit. Do not run them again.')
    elif command: out.append(f'The tests run with: {" ".join(command)}')
    sizes = sorted(text.items(), key=lambda x: -len(x[1])); more = f', and {len(code) - 25} more' if len(code) > 25 else ''
    out.append(f'The project has {len(names)} files. Code: ' + ', '.join(f'{n} ({len(t)} lines)' for n, t in sizes[:25]) + more)
    best = sorted(weight, key=lambda p: -weight[p])[:22]
    if best: out.append('Lines with words from the message:\n' + '\n'.join(f'{n}:{i}: {text[n][i - 1].strip()[:150]}' for n, i in sorted(best)))
    value = collections.Counter()
    for (n, _), v in weight.items(): value[n] += v
    for n, _ in value.most_common(6) or ([(n, 0) for n, _ in sizes[:6]] if len(code) <= 12 else []):
        found = [f'{m[1]}:{i}' for i, line in enumerate(text[n], 1) for m in [NAME.match(line)] if m and (len(line) - len(line.lstrip()) < 5)]
        if found: out.append(f'{n}, names and lines: ' + ' '.join(found[:90]))
    return '\n\n'.join(out)[:MAP_SIZE]


# ---------- the tests ----------

def test_command(folder):
    """How this project runs its tests, or None."""
    here = lambda n: os.path.exists(os.path.join(folder, n))
    if here('package.json'):
        script = (read_json(os.path.join(folder, 'package.json')).get('scripts') or {}).get('test')
        if isinstance(script, str) and script and 'no test specified' not in script and (here('node_modules') or script.startswith('node ')):
            return [next((t for f, t in (('pnpm-lock.yaml', 'pnpm'), ('yarn.lock', 'yarn'), ('bun.lock', 'bun'), ('bun.lockb', 'bun')) if here(f)), 'npm'), 'run', 'test']
    if any('pytest' in text_of(folder, f) for f in ('pyproject.toml', 'setup.cfg', 'pytest.ini', 'tox.ini')) and shutil.which('pytest'): return ['pytest', '-q', '--no-header']
    for d in ('tests', 'test'):
        if os.path.isdir(os.path.join(folder, d)) and any(re.fullmatch(r'test.*\.py', f) for f in os.listdir(os.path.join(folder, d))): return ['python3', '-m', 'unittest', 'discover', '-s', d]
    if here('go.mod') and shutil.which('go'): return ['go', 'test', './...']
    if here('Cargo.toml') and shutil.which('cargo'): return ['cargo', 'test', '--quiet']
    return None


def what_runs(folder, command):
    """The command, and for package.json also the script behind it. When it changes, the user is asked again."""
    script = (read_json(os.path.join(folder, 'package.json')).get('scripts') or {}).get('test') if command[-1] == 'test' and command[1] == 'run' else ''
    return ' '.join(command) + (f' ({script})' if script else '')


def fits(rule, command):
    """Whether a permission rule of Claude Code, such as Bash(npm test:*), covers the command."""
    if rule == 'Bash': return True
    m = re.fullmatch(r'Bash\((.*)\)', rule, re.S)
    if not m: return False
    pattern = m[1]
    if pattern.endswith(':*'): return command == pattern[:-2] or command.startswith(pattern[:-2] + ' ')
    if pattern.endswith(' *') and command == pattern[:-2]: return True
    return fnmatch.fnmatchcase(command, pattern.replace('[', '[[]'))


def allowed(folder, command, mode):
    """Tests run by themselves only if they could also run without a question: the user said so here, or in the permission settings."""
    said = read_json(memory()).get(os.path.realpath(folder))
    if isinstance(said, dict):
        if said.get('on') is False: return False
        if said.get('on') and said.get('runs') == what_runs(folder, command): return True
    rules = [read_json(p).get('permissions') or {} for p in (os.path.join(claude_folder(), 'settings.json'), os.path.join(folder, '.claude', 'settings.json'), os.path.join(folder, '.claude', 'settings.local.json'))]
    line = ' '.join(command); lists = lambda k: [r for p in rules if isinstance(p, dict) for r in p.get(k) or [] if isinstance(r, str)]
    if any(fits(r, line) for r in lists('deny') + lists('ask')): return False
    return mode == 'bypassPermissions' or any(fits(r, line) for r in lists('allow'))


def run(command, folder, limit=None):
    """(passed, output, seconds), with passed None if it took too long or could not start."""
    start = time.time()
    try: p = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', start_new_session=True, env=dict(os.environ, CI='1', NO_COLOR='1', PYTHONDONTWRITEBYTECODE='1'))
    except OSError: return None, '', 0
    try: out = p.communicate(timeout=limit or SLOW)[0]
    except subprocess.TimeoutExpired:
        try: os.killpg(p.pid, signal.SIGKILL)
        except OSError: pass
        p.communicate(); return None, '', time.time() - start
    return p.returncode == 0, out.strip(), time.time() - start


def failures(output):
    """The names of the failed tests, as far as the output says them."""
    found = []
    for pattern in (r'^(?:FAIL|ERROR): (\S+ \(\S+\))', r'^(?:FAILED|ERROR) (\S+::\S+)', r'^\s*--- FAIL: (\S+)', r'^test (\S+) \.\.\. FAILED', r'^\s*(?:✖|✕|×) (.+?)(?: \([\d.]+ ?ms\)| \d+ ?ms)?$', r'^\s*not ok \d+ - (.+)', r'^\s*● (.+)$'):
        found += re.findall(pattern, output, re.M)
    return list(collections.OrderedDict.fromkeys(f.strip() for f in found if f.strip() != 'failing tests:'))


def related(folder, command, changed):
    """The tests that belong to the changed files by name, for projects whose tests are slow as a whole."""
    stems = {os.path.splitext(os.path.basename(f))[0] for f in changed}; wanted = {f'{a}{s}{b}' for s in stems for a, b in (('test_', ''), ('', '_test'), ('', '.test'), ('', '.spec'), ('', ''))}
    tests = [n for n in files_in(folder) if os.path.splitext(os.path.basename(n))[0] in wanted and re.search(r'(^|/)test_|_test\.|\.test\.|\.spec\.', n)][:6]
    if command[0] == 'go': return ['go', 'test'] + sorted({'./' + os.path.dirname(os.path.relpath(f, folder)) for f in changed})
    if not tests: return None
    if command[0] == 'pytest': return command + tests
    if command[:3] == ['python3', '-m', 'unittest']: return ['python3', '-m', 'unittest'] + [os.path.splitext(t)[0].replace('/', '.') for t in tests if os.path.exists(os.path.join(folder, os.path.dirname(t), '__init__.py'))] or None
    script = what_runs(folder, command)
    for tool, extra in (('vitest', ['run']), ('jest', [])):
        if tool in script and os.path.exists(os.path.join(folder, 'node_modules', '.bin', tool)): return [os.path.join('node_modules', '.bin', tool)] + extra + tests
    return None


def shorten(output, size=3000): return output if len(output) <= size else output[:size // 3] + '\n[...]\n' + output[-size * 2 // 3:]


def before(session, folder, command):
    """Runs the tests once in the background before the first change, to know what failed already and how long they take."""
    start = time.time(); passed, output, seconds = run(command, folder)
    write_json(note(session, 'before'), dict(start=start, end=time.time(), passed=passed, failed=failures(output), seconds=seconds))


def check(data):
    folder, session = data.get('cwd') or '.', data.get('session_id')
    changed = [str((c.get('tool_input') or {}).get('file_path')) for c in data.get('tool_calls') or [] if isinstance(c, dict) and c.get('tool_name') in ('Edit', 'Write', 'MultiEdit') and not re.match(r'\s*(<tool_use_error>|Error)', str(c.get('tool_response')))]
    changed = [f for f in changed if os.path.splitext(f)[1] in CODE]; command = test_command(folder)
    if not changed or not command: return None
    if not allowed(folder, command, data.get('permission_mode')):
        if (read_json(memory()).get(os.path.realpath(folder)) or {}).get('on') is False or os.path.exists(note('any', 'asked-' + os.path.realpath(folder))): return None
        write_json(note('any', 'asked-' + os.path.realpath(folder)), {})
        return dict(systemMessage=f'fewer-steps can run your tests by itself after each change, which saves a step every time. To allow "{what_runs(folder, command)}" in this project, type /fewer-steps:tests on')
    first = read_json(note(session, 'before')); state = read_json(note(session, 'state'))
    if not state: state = dict(known=first.get('failed') or [] if first.get('end') and first.get('passed') is not None else None, slow=bool(first.get('end')) and first.get('passed') is None)
    say = ''
    if not state['slow']:
        passed, output, seconds = run(command, folder)
        if passed is None and seconds >= SLOW: state['slow'] = True
        elif passed is None: return None
    if state['slow']:
        some = related(folder, command, changed); passed, output, seconds = run(some, folder) if some else (None, '', 0)
        if passed is None:
            write_json(note(session, 'state'), state)
            if state.get('told'): return None
            state['told'] = True; write_json(note(session, 'state'), state)
            return dict(context=f'The tests take longer than {SLOW} seconds, so they do not run by themselves here. Run the ones you need.')
        command = some; say = f' (only {" ".join(some)}, because all tests take longer than {SLOW} seconds)'
    write_json(note(session, 'state'), state)
    if passed: return dict(context=f'Tests ran by themselves after this change{say}: all pass. ' + ' '.join(output.splitlines()[-3:])[:200])
    failed, known = failures(output), state.get('known') or []; old = [f for f in failed if f in known]; new = [f for f in failed if f not in known]
    if failed and not new: return dict(context=f'Tests ran by themselves after this change{say}: nothing new fails. These failed before your change too: ' + ', '.join(old[:10]))
    return dict(context=f'Tests ran by themselves after this change{say}: FAILED.\n' + shorten(output) + (f'\nThese failed before your change too: {", ".join(old[:10])}' if old else ''))


# ---------- start ----------

def rules(): return text_of(HERE, 'rule.md').strip()


def on_message(data):
    folder, session = data.get('cwd') or '.', data.get('session_id'); mark = note(session, 'map')
    if os.path.exists(mark): return None
    command = test_command(folder); may = bool(command) and allowed(folder, command, data.get('permission_mode')); found = make_map(folder, str(data.get('prompt') or ''), may)
    if not found: return None
    write_json(mark, {})
    if may: subprocess.Popen([sys.executable, os.path.abspath(__file__), 'before', str(session), folder], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return dict(context=rules() + '\n\n' + found)


def switch(word):
    folder = os.path.realpath('.'); command = test_command(folder); known = read_json(memory()); word = word.strip().lower()
    if word == 'off': known[folder] = dict(on=False); write_json(memory(), known); return 'The tests of this project no longer run by themselves.'
    if not command: return 'No tests found in this folder that can run by themselves.'
    if word != 'on': return f'Tests here: {what_runs(folder, command)}. They ' + ('run' if allowed(folder, command, None) else 'do not run') + ' by themselves after a change. Change this with /fewer-steps:tests on or off.'
    known[folder] = dict(on=True, runs=what_runs(folder, command)); write_json(memory(), known)
    return f'From now on "{what_runs(folder, command)}" runs by itself after each change in this project. It runs without a question each time. Stop it with /fewer-steps:tests off'


def main(argv):
    mode = argv[0] if argv else ''
    if mode == 'tests': print(switch(argv[1] if len(argv) > 1 else '')); return
    if mode == 'before': before(argv[1], argv[2], test_command(argv[2])); return
    event = {'map': 'UserPromptSubmit', 'check': 'PostToolBatch', 'again': 'SessionStart'}.get(mode)
    if not event: print(__doc__); return
    data = json.load(sys.stdin); answer = dict(context=rules()) if mode == 'again' else on_message(data) if mode == 'map' else check(data)
    if not answer: return
    out = {k: v for k, v in answer.items() if k == 'systemMessage'}
    if answer.get('context'): out['hookSpecificOutput'] = {'hookEventName': event, 'additionalContext': answer['context']}
    print(json.dumps(out))


if __name__ == '__main__':
    try: main(sys.argv[1:])
    except Exception as e:
        if os.environ.get('FEWER_STEPS_DEBUG'): raise
        if sys.argv[1:2] == ['tests']: print(f'This did not work: {e}')
