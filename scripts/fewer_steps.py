#!/usr/bin/env python3
"""Saves Claude Code whole steps. Every step sends the conversation again, so a step that is not needed is the most expensive waste.

  map    with a message that brings a task: which lines of the project hold the words of the message, and what the files define
  check  after a change, by an edit or by a shell command: runs the project's own tests and adds the result, if the user allowed that
  again  after the conversation was compacted: the rules once more
  tests on [command]|off    the user allows or stops the tests for the project in the current folder

Reads the project and sends nothing. Errors never get in the way of the work.
"""
import collections, fnmatch, glob, hashlib, json, os, re, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = {'.py', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.go', '.rs', '.java', '.kt', '.rb', '.php', '.c', '.h', '.cc', '.cpp', '.hpp', '.cs', '.swift', '.sh', '.vue', '.svelte', '.sql', '.scala', '.lua', '.ex', '.exs', '.dart'}
SKIP = {'node_modules', '.git', 'dist', 'build', 'target', 'vendor', '__pycache__', '.venv', 'venv', '.next', 'coverage', '.tox', '.mypy_cache'}
NAME = re.compile(r'^\s{0,8}(?:export\s+)?(?:default\s+)?(?:pub(?:\([^)]*\))?\s+)?(?:public\s+|private\s+|protected\s+|static\s+|final\s+|abstract\s+)*(?:async\s+)?(?:def|class|function\*?|func|fn|struct|enum|trait|impl|interface|type|module|const|let|var)\s+(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)')
MAP_SIZE = 5000      # characters
LATER_SIZE = 1500    # characters, for the tasks after the first one
READ_TIME = 2.0      # seconds for reading a large project
SLOW = 25            # seconds; slower tests do not run after each change
EVERYWHERE = 40      # a word on more lines than this says nothing about the place
WORDS_NEEDED = 3     # a later message that names no file must have so many words in common with the code,
RARE = 4             # a line with a word that is on so few lines, or with several words, and a word that is part of a name in the code.
#                      Otherwise it is mostly talk, and in real conversations the map was nearly always wrong
TALK = set("""about again also answer anything because been before being best better bigger change changed changes changing check checked code comment commit complete completely continue correct could description different does doing done down each else ever every everything
explain find fine first from give going good great have help here idea instead into just keep know last later less like limit little long longer look make making many maybe message more most much need never next nice nothing okay only open other over part please problem
project pull push question ready really reason request right same sentence sentences short shorter should show simple simpler some something sorry stop stopped such summary sure take tell test tests than thank thanks that their them then there these they thing things think this those
time today undo until used using very wait want wanted were what when where which while will with without words work worked working works would write wrong yesterday your""".split())
RUNS_TESTS = re.compile(r'\b(?:pytest|unittest|jest|vitest|mocha|tox|nox)\b|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test|\bnode\s+(?:\S+\s+)*--test\b|\b(?:go|cargo|make|swift|mix|gradlew?|mvn)\s+(?:\S+\s+)?(?:test|check)\b|(?:^|[\s/])(?:run[_-]?)?(?:tests?|verify|check)\.(?:sh|py)\b')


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


def named(message, code):
    """The code files that the message names."""
    out = collections.OrderedDict()
    for t in re.findall(r'[\w./@+-]*\w\.\w+', message):
        found = [n for n in code if n == t or n.endswith('/' + t.lstrip('./')) or t.endswith('/' + n)]
        if len(found) <= 3: out.update({n: 1 for n in found})
    return list(out)


def spoken_names(message):
    """The names of functions and classes in the message: `name`, name(), package.name, some_name, SomeName."""
    out = collections.OrderedDict()
    for w in re.findall(r'[A-Za-z_$][\w$]*(?=\()|(?<=[\w)]\.)[A-Za-z_]\w+|(?<=`)[A-Za-z_]\w+(?=`)|\b[A-Za-z]\w*_\w+|\b[A-Z]?[a-z0-9]+[A-Z]\w+', message):
        if len(w) >= 4: out[w] = 1
    return list(out)


def uses(name, text, code):
    """The project's own files that a Python or JavaScript file imports."""
    here, ends = os.path.dirname(name), ['.py', '/__init__.py'] if name.endswith('.py') else ['', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte', '/index.ts', '/index.tsx', '/index.js']; paths = []
    if name.endswith('.py'):
        for dots, module, names in re.findall(r'^\s*from\s+(\.*)([\w.]*)\s+import\s+(\([^)]*\)|[^\n]*)', text, re.M):
            tops = [os.path.normpath(os.path.join(here, *['..'] * (len(dots) - 1)))] if dots else ['', 'src', here]; module = module.replace('.', '/')
            paths += [os.path.join(top, module, *x) for top in tops for x in [()] + [(w,) for w in re.findall(r'(\w+)(?:\s+as\s+\w+)?', names)]]
        for names in re.findall(r'^\s*import\s+([^\n#]+)', text, re.M): paths += [os.path.join(top, w.split(' as ')[0].strip().replace('.', '/')) for w in names.split(',') for top in ('', 'src', here)]
    else: paths = [os.path.normpath(os.path.join(here, p)) for p in re.findall(r"""(?:from|require\(|import\(?)\s*['"](\.[^'"]+)['"]""", text)]
    return {q for p in paths for q in (os.path.normpath(p) + e for e in ends) if q in code and q != name}


def about_code(weight, words, text):
    """Whether the message speaks of the code: a word of it is part of a name that is defined there, or a line holds a longer Chinese, Japanese or Korean phrase of it."""
    single = lambda w: w[:-1] if len(w) > 4 and w.endswith('s') and not w.endswith('ss') else w
    words = {single(w) for w in words}; places = collections.defaultdict(set)
    for n, i in weight:
        line = text[n][i - 1]; m = NAME.match(line)
        if sum(w in line for w in words if not w.isascii()) > 2: return True
        if m and not re.search(r'(^|/)tests?/|(^|/)test_|[._]test\.|\.spec\.', n):
            for part in re.split(r'[_$]+', re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', m[1]).lower()): places[single(part)].add((n, i))
    return any(0 < len(places[w]) <= 8 for w in words if w in places)


def make_map(folder, message, tests_run, later=False, read=()):
    """What the message is about in this project. For a later task only what is new, and nothing at all if it is only a guess."""
    names = files_in(folder); code = [n for n in names if os.path.splitext(n)[1] in CODE]; text, end = {}, time.time() + READ_TIME
    papers = [n for n in named(message, [n for n in names if n.endswith(('.md', '.txt', '.rst'))]) if n not in ('README.md', 'CLAUDE.md', 'AGENTS.md')][:3]   # a plan or a description of the task
    said = [n for n in collections.OrderedDict.fromkeys(named(message, code) + named('\n'.join(text_of(folder, n)[:100_000] for n in papers), code)) if not n.endswith('.sh')]
    for n in said + [n for n in code if n not in said]:
        if time.time() > end: break
        path = os.path.join(folder, n)
        if os.path.isfile(path) and os.path.getsize(path) < 400_000: text[n] = text_of(folder, n).splitlines()
    text = {n: lines for n, lines in text.items() if lines}; words = [w for w in words_in(message) if not later or w not in TALK]; said = [n for n in said if n in text]
    if not text or not words: return ''
    whole = {n: '\n'.join(lines) for n, lines in text.items()}; defined = collections.defaultdict(list); parts = set(); is_test = re.compile(r'(^|/)tests?/|(^|/)test_|[._]test\.|\.spec\.|(^|/)(docs?|examples?|benchmarks?)/')
    for n, lines in text.items():
        if is_test.search(n): continue
        for i, line in enumerate(lines, 1):
            m = NAME.match(line)
            if m: defined[m[1]].append((n, i)); parts.add(m[1].lower()); parts.update(re.split(r'[_$]+', re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', m[1]).lower()))
    used = lambda w: sum(w in t for t in whole.values()); known = [w for w in spoken_names(message) if 0 < len(defined.get(w, ())) <= 3 and not later]
    known = [place for w in sorted(known, key=lambda w: used(w) > len(text) / 10) for place in defined[w]][:12]   # what the whole project uses says less about the place
    if known: words = [w for w in words if w in parts or not w.isascii()]   # in a long report most words are only English
    low = {n: t.lower() for n, t in whole.items()}; weight = collections.defaultdict(float); hits = 0
    for w in words:
        found = [(n, i) for n, t in low.items() if w in t for i, line in enumerate(t.split('\n'), 1) if w in line] if sum(t.count(w) for t in low.values()) <= EVERYWHERE * 3 else []
        if 0 < len(found) <= EVERYWHERE:
            hits += 1
            for place in found: weight[place] += 1 / len(found)
    if later:
        said = [n for n in said if n not in read]; weight = {p: v for p, v in weight.items() if p[0] not in read}
        if not said and (hits < WORDS_NEEDED or max(weight.values(), default=0) < 1 / RARE or not about_code(weight, words, text)): return ''
    out = []; command = test_command(folder)
    if later: out.append('Places in the project for this message, as the files are now:')
    elif command and tests_run: out.append(f'After every change of the code the tests run by themselves ({shown(command)}), and you see the result with the answer of the edit or the command. Do not run them again.')
    elif command: out.append(f'The tests run with: {shown(command)}')
    sizes = sorted(text.items(), key=lambda x: -len(x[1])); show = 8 if known else 25; more = f', and {len(code) - show} more' if len(code) > show else ''; count = lambda n: f'{n} ({len(text[n])} lines)'
    if not later: out.append(f'The project has {len(names)} files. Code: ' + ', '.join(count(n) for n, _ in sizes[:show]) + more)
    define = lambda n: [(m[1], i) for i, line in enumerate(text[n], 1) for m in [NAME.match(line)] if m and (len(line) - len(line.lstrip()) < 5)]
    if said:   # what the named files import is worth a look if two of them do, or if it defines something that the message mentions
        times = collections.Counter(q for n in said for q in uses(n, '\n'.join(text[n]), text) if q not in said and q not in read); spoken = set(words)
        near = sorted((q for q in times if times[q] > 1 or any(d.lower() in spoken for d, _ in define(q))), key=lambda q: -times[q])[:8]
        out.append(('Named in the message: ' if not papers else 'Named in the message or in the files it names: ') + ', '.join(count(n) for n in said[:12]) + ('. They use: ' + ', '.join(count(n) for n in near) if near else ''))
    if known: out.append('Defined here, and named in the message:\n' + '\n'.join(f'{n}:{i}: {text[n][i - 1].strip()[:150]}' for n, i in known))
    value = collections.Counter()
    for (n, _), v in weight.items(): value[n] += v
    for k, (n, _) in enumerate(known): value[n] += 3 / (k + 1)
    own = tests_of(said[:6] or [n for n, _ in value.most_common(3)], text)
    if own: out.append(('Tests of these files: ' if said else 'Tests of the most likely files: ') + ', '.join(count(n) for n in own if n in text))
    best = sorted(weight, key=lambda p: -weight[p])
    if said: best = [p for p in best if p[0] in said or p[0] in near][:10] + [p for p in best if p[0] not in said and p[0] not in near][:4]
    elif known: near = {n for n, _ in known}; best = [p for p in best if p[0] in near and p not in known][:10] + [p for p in best if p[0] not in near][:4]
    best = best[:10 if later else 22]
    if best: out.append('Lines with words from the message:\n' + '\n'.join(f'{n}:{i}: {text[n][i - 1].strip()[:100 if later else 150]}' for n, i in sorted(best)))
    for n in said[:6] or [n for n, _ in value.most_common(2 if later else 6)] or ([n for n, _ in sizes[:6]] if len(code) <= 12 else []):
        found = [f'{d}:{i}' for d, i in define(n)]
        if found: out.append(f'{n}, names and lines: ' + ' '.join(found[:90 // max(1, len(said) // 2)]))
    return '\n\n'.join(out)[:LATER_SIZE if later else MAP_SIZE]


# ---------- the tests ----------

def python_tests(folder):
    """pytest or unittest, with the Python of the project's own environment. None if the tests need a pytest that is not there."""
    own = next((f'{v}/bin/python' for v in ('.venv', 'venv', 'env') if os.path.exists(os.path.join(folder, v, 'bin', 'python'))), None); python = own or 'python3'
    tests = [n for n in files_in(folder) if re.search(r'(^|/)(test_[^/]*|[^/]*_test)\.py$', n)]
    wanted = any('pytest' in text_of(folder, f) for f in ('pyproject.toml', 'setup.cfg', 'pytest.ini', 'tox.ini')) or any(os.path.exists(os.path.join(folder, d, 'conftest.py')) for d in ('', 'tests', 'test')) or any(re.search(r'^(?:import pytest|from pytest|(?:async )?def test_)', text_of(folder, n), re.M) for n in tests[:40])
    if wanted and tests:
        if own: return [python, '-m', 'pytest', '-q', '--no-header'] if glob.glob(os.path.join(glob.escape(folder), os.path.dirname(os.path.dirname(own)), 'lib*', 'python*', 'site-packages', 'pytest')) else None
        return ['pytest', '-q', '--no-header'] if shutil.which('pytest') else None
    for d in ('tests', 'test'):
        if os.path.isdir(os.path.join(folder, d)) and any(re.fullmatch(r'test.*\.py', f) for f in os.listdir(os.path.join(folder, d))): return [python, '-m', 'unittest', 'discover', '-s', d]
    return None


def found_command(folder):
    """How this project runs its tests, or None."""
    here = lambda n: os.path.exists(os.path.join(folder, n))
    if here('package.json'):
        script = (read_json(os.path.join(folder, 'package.json')).get('scripts') or {}).get('test')
        if isinstance(script, str) and script and 'no test specified' not in script and (here('node_modules') or script.startswith('node ')):
            return [next((t for f, t in (('pnpm-lock.yaml', 'pnpm'), ('yarn.lock', 'yarn'), ('bun.lock', 'bun'), ('bun.lockb', 'bun')) if here(f)), 'npm'), 'run', 'test']
    command = python_tests(folder)
    if command: return command
    if here('go.mod') and shutil.which('go'): return ['go', 'test', './...']
    if here('Cargo.toml') and shutil.which('cargo'): return ['cargo', 'test', '--quiet']
    return None


def choice(folder):
    """What the user said about this project with /fewer-steps:tests."""
    said = read_json(memory()).get(os.path.realpath(folder)); return said if isinstance(said, dict) else {}


def test_command(folder):
    own = choice(folder).get('command'); return ['sh', '-c', own] if isinstance(own, str) and own else found_command(folder)


def shown(command): return command[2] if command[:2] == ['sh', '-c'] else ' '.join(command)


def what_runs(folder, command):
    """The command and the script behind it. When it changes, the user is asked again."""
    if command[:2] == ['sh', '-c']:
        scripts = [w for w in command[2].split() if os.path.isfile(os.path.join(folder, w))]; return shown(command) + ''.join(f' #{hashlib.sha256(text_of(folder, w).encode()).hexdigest()[:12]}' for w in scripts)
    script = (read_json(os.path.join(folder, 'package.json')).get('scripts') or {}).get('test') if command[-1] == 'test' and command[1] == 'run' else ''
    return shown(command) + (f' ({script})' if script else '')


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
    said = choice(folder)
    if said.get('on') is False: return False
    if said.get('on') and said.get('runs') == what_runs(folder, command): return True
    rules = [read_json(p).get('permissions') or {} for p in (os.path.join(claude_folder(), 'settings.json'), os.path.join(folder, '.claude', 'settings.json'), os.path.join(folder, '.claude', 'settings.local.json'))]
    line = shown(command); lists = lambda k: [r for p in rules if isinstance(p, dict) for r in p.get(k) or [] if isinstance(r, str)]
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


def tests_of(files, names):
    """The tests that belong to these files by name."""
    stems = {os.path.splitext(os.path.basename(f))[0] for f in files}; wanted = {f'{a}{s}{b}' for s in stems for a, b in (('test_', ''), ('', '_test'), ('', '.test'), ('', '.spec'), ('', ''))}
    return [n for n in names if os.path.splitext(os.path.basename(n))[0] in wanted and re.search(r'(^|/)test_|_test\.|\.test\.|\.spec\.', n)][:6]


def related(folder, command, changed):
    """The command for the tests of the changed files only, for projects whose tests are slow as a whole."""
    tests = tests_of(changed, files_in(folder))
    if command[:2] == ['sh', '-c']: command = found_command(folder) or command
    if command[0] == 'go': return ['go', 'test'] + sorted({'./' + os.path.dirname(os.path.relpath(f, folder)) for f in changed})
    if not tests: return None
    if 'pytest' in command: return command + tests
    if command[1:3] == ['-m', 'unittest']: modules = [os.path.splitext(t)[0].replace('/', '.') for t in tests if os.path.exists(os.path.join(folder, os.path.dirname(t), '__init__.py'))]; return command[:3] + modules if modules else None
    script = what_runs(folder, command)
    for tool, extra in (('vitest', ['run']), ('jest', [])):
        if tool in script and os.path.exists(os.path.join(folder, 'node_modules', '.bin', tool)): return [os.path.join('node_modules', '.bin', tool)] + extra + tests
    return None


def shorten(output, size=3000): return output if len(output) <= size else output[:size // 3] + '\n[...]\n' + output[-size * 2 // 3:]


def before(session, folder, command):
    """Runs the tests once in the background before the first change, to know what failed already and how long they take."""
    start = time.time(); passed, output, seconds = run(command, folder)
    write_json(note(session, 'before'), dict(start=start, end=time.time(), passed=passed, failed=failures(output), seconds=seconds))


def touch(path, value=None): write_json(path, value or {})


def changed_since(folder, start):
    """The code files that were written after this time, by whatever command."""
    out = []
    for n in files_in(folder):
        if os.path.splitext(n)[1] in CODE:
            try: at = os.stat(os.path.join(folder, n)).st_ctime
            except OSError: continue
            if at > start: out.append(n)
    return out


def remember_read(session, folder, calls):
    """Files that Claude has read completely are still in the conversation. A later map leaves them out."""
    found = set()
    for c in calls:
        i = c.get('tool_input') or {}
        if c.get('tool_name') == 'Read' and not i.get('offset') and not i.get('limit'): found.add(str(i.get('file_path')))
        elif c.get('tool_name') == 'Bash' and '|' not in str(i.get('command')): found |= {w for part in re.findall(r'\bcat\s+([^&;|<>\n]+)', str(i.get('command'))) for w in part.split() if os.path.splitext(w)[1] in CODE}
    if not found: return
    path = note(session, 'read'); known = set(read_json(path).get('files') or []); more = {os.path.relpath(os.path.realpath(os.path.join(folder, f)), os.path.realpath(folder)) for f in found}
    if more - known: write_json(path, dict(files=sorted(known | more)))


def check(data):
    folder, session = data.get('cwd') or '.', data.get('session_id'); calls = [c for c in data.get('tool_calls') or [] if isinstance(c, dict)]; remember_read(session, folder, calls)
    changed = [str((c.get('tool_input') or {}).get('file_path')) for c in calls if c.get('tool_name') in ('Edit', 'Write', 'MultiEdit') and not re.match(r'\s*(<tool_use_error>|Error)', str(c.get('tool_response')))]
    changed = [f for f in changed if os.path.splitext(f)[1] in CODE]; shell = [str((c.get('tool_input') or {}).get('command')) for c in calls if c.get('tool_name') == 'Bash']
    command = test_command(folder) if changed or shell else None
    if not command: return None
    last = note(session, 'last')   # its time says since when a change is new
    if shell:
        if any(RUNS_TESTS.search(c) or shown(command) in c for c in shell): touch(last); return None   # Claude ran the tests in the same step
        if os.path.exists(last): changed += [f for f in changed_since(folder, os.stat(last).st_mtime) if os.path.join(folder, f) not in changed]
        else: touch(last)
    if not changed: return None
    if not allowed(folder, command, data.get('permission_mode')):
        touch(last)
        if choice(folder).get('on') is False or os.path.exists(note('any', 'asked-' + os.path.realpath(folder))): return None
        touch(note('any', 'asked-' + os.path.realpath(folder)))
        return dict(systemMessage=f'fewer-steps can run your tests by itself after each change, which saves a step every time. To allow "{shown(command)}" in this project, type /fewer-steps:tests on{" " + shown(command) if command[:2] == ["sh", "-c"] else ""}')
    try: return result(folder, session, command, changed)
    finally: touch(last)


def result(folder, session, command, changed):
    """Runs the tests and says what is new about them."""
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
            told, state['told'] = state.get('told'), True; write_json(note(session, 'state'), state)
            return None if told else dict(context=f'The tests take longer than {SLOW} seconds, so they do not run by themselves here. Run the ones you need.')
        say = f' (only {" ".join(some)}, because all tests take longer than {SLOW} seconds)'
    failed, known = failures(output), state.get('known') or []; old = [f for f in failed if f in known]; new = [f for f in failed if f not in known]
    same, state['output'] = state.get('output'), hashlib.sha256(re.sub(r'\d+(\.\d+)?', '', output).encode()).hexdigest() if not passed else ''
    write_json(note(session, 'state'), state)
    if passed: return dict(context=f'Tests ran by themselves after this change{say}: all pass. ' + ' '.join(output.splitlines()[-3:])[:200])
    if failed and not new: return dict(context=f'Tests ran by themselves after this change{say}: nothing new fails. These failed before your change too: ' + ', '.join(old[:10]))
    if failed and same == state['output']: return dict(context=f'Tests ran by themselves after this change{say}: FAILED, with the same output as after the last change: ' + ', '.join(new[:10]))
    return dict(context=f'Tests ran by themselves after this change{say}: FAILED.\n' + shorten(output) + (f'\nThese failed before your change too: {", ".join(old[:10])}' if old else ''))


# ---------- start ----------

def rules(): return text_of(HERE, 'rule.md').strip()


def on_message(data):
    folder, session = data.get('cwd') or '.', data.get('session_id'); mark = note(session, 'map'); message = str(data.get('prompt') or '')
    if re.match(r'\s*<(?!pasted)[a-z]+-[a-z-]+[ >]', message): return None   # a notice of Claude Code, not a message of the user
    later = os.path.exists(mark); again = read_json(mark).get('again')   # after the conversation was compacted Claude needs the whole map again, but has the rules already
    command = test_command(folder); may = bool(command) and allowed(folder, command, data.get('permission_mode')); touch(note(session, 'last'))
    found = make_map(folder, message, may, later and not again, set(read_json(note(session, 'read')).get('files') or []))
    if not found: return None
    if later and not again: return dict(context=found)
    touch(mark)
    if may and not again: subprocess.Popen([sys.executable, os.path.abspath(__file__), 'before', str(session), folder], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return dict(context=found if again else rules() + '\n\n' + found)


def after_compact(data):
    session = data.get('session_id'); touch(note(session, 'read'))
    if os.path.exists(note(session, 'map')): touch(note(session, 'map'), dict(again=True))
    return dict(context=rules())


def switch(words):
    folder = os.path.realpath('.'); known = read_json(memory()); word, _, own = words.strip().partition(' '); word, own = word.lower(), own.strip()
    if word == 'off': known[folder] = dict(on=False); write_json(memory(), known); return 'The tests of this project no longer run by themselves.'
    command = ['sh', '-c', own] if word == 'on' and own else found_command(folder) if word == 'on' else test_command(folder)
    if not command: return 'No tests found in this folder that can run by themselves. You can name the command yourself: /fewer-steps:tests on ./run-my-tests.sh'
    if word != 'on': return f'Tests here: {shown(command)}. They ' + ('run' if allowed(folder, command, None) else 'do not run') + ' by themselves after a change. Change this with /fewer-steps:tests on or off, or name another command after on.'
    known[folder] = dict(on=True, runs=what_runs(folder, command), **(dict(command=own) if own else {})); write_json(memory(), known)
    return f'From now on "{shown(command)}" runs by itself after each change in this project. It runs without a question each time. Stop it with /fewer-steps:tests off'


def main(argv):
    mode = argv[0] if argv else ''
    if mode == 'tests': print(switch(' '.join(argv[1:]))); return
    if mode == 'before': before(argv[1], argv[2], test_command(argv[2])); return
    event = {'map': 'UserPromptSubmit', 'check': 'PostToolBatch', 'again': 'SessionStart'}.get(mode)
    if not event: print(__doc__); return
    data = json.load(sys.stdin); answer = after_compact(data) if mode == 'again' else on_message(data) if mode == 'map' else check(data)
    if not answer: return
    out = {k: v for k, v in answer.items() if k == 'systemMessage'}
    if answer.get('context'): out['hookSpecificOutput'] = {'hookEventName': event, 'additionalContext': answer['context']}
    print(json.dumps(out))


if __name__ == '__main__':
    try: main(sys.argv[1:])
    except Exception as e:
        if os.environ.get('FEWER_STEPS_DEBUG'): raise
        if sys.argv[1:2] == ['tests']: print(f'This did not work: {e}')
