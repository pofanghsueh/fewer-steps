# Fewer steps

**Claude Code solves the same task in fewer steps. On real bugs of six well-known projects Opus 5.6 cost 25% less, and solved as many.** [中文](README.zh-TW.md)

**Early version.** So far tested with Opus, Haiku and Sonnet on one Pro account. We recommend it for Opus. If you use Max or have a large project, [please test it](#help-us-test-it). Bad results help just as much.

Every step of an AI agent sends the whole conversation again. So the most expensive waste is not a long answer. It is a step that was not needed. In our tests Claude used most of its steps to look for the right place in the code and to run the tests. This plugin saves those:

- **It shows Claude where to look.** With each new task, Claude gets the lines of your project that hold the words of the message, the names in those files, and where their tests are. It stays silent when a message is only talk, such as "thanks" or "keep going".
- **It runs your tests after each change**, if you allow it, also when Claude changes a file with a shell command. The result comes with the answer of the edit, so Claude does not need a step to ask for it, and sees a mistake at once.
- **A short rule:** find the cause before you change anything, and stop when it works. Every change comes with a test that fails without it, if your project has tests.

```
you       "After --undo my own status line is gone."
Claude    already sees   settings.py:345: def setup(on):
Claude    changes the line and adds a test
Claude    already sees   Tests ran by themselves after this change: all pass.
Claude    done
```

## Install

```
/plugin marketplace add pofanghsueh/fewer-steps
/plugin install fewer-steps@fewer-steps
```

Then, in each project whose tests may run by themselves:

```
/fewer-steps:tests on
```

It finds the usual ways to run tests, also pytest in the `.venv` of your project. If it finds the wrong one, name your own: `/fewer-steps:tests on ./verify.sh`

You need Python 3.9 or newer, on macOS or Linux. It works for Claude Code only.

## Your tests run only if you say so

Tests are code, and Claude may just have changed them. So they run by themselves only if you typed the command above, or if your permission settings already let Claude run that command without a question. A deny or ask rule always wins. Claude cannot switch it on by itself. If the test script in `package.json` changes, or the script that you named, you are asked again. `/fewer-steps:tests off` stops it. Without it, the plugin still shows Claude where to look.

Tests that failed before the change are not blamed on it. If all tests take longer than 25 seconds, only those that belong to the changed files run.

## What was tested

### Real bugs of real projects

**Version 0.2.1**, 27 December 2026, Claude Code 2.1.353, Opus 5.6. We took one bug from each of six open-source projects, fixed after 1 November 2026, so that Claude could not know the answer. Claude got the text of the issue and the project as it was before the fix. Each bug ran twice with and twice without the plugin, both at the same time. The bugs were chosen by rules that were written before.

| | Cost with fewer-steps | Solved without | Solved with |
|---|---|---|---|
| [NetworkX 8979](https://github.com/networkx/networkx/pull/8979) | 68% | 2 of 2 | 2 of 2 |
| [SQLGlot 9687](https://github.com/tobymao/sqlglot/pull/9687) | 68% | 2 of 2 | 2 of 2 |
| [isort 2856](https://github.com/PyCQA/isort/pull/2856) | 71% | 2 of 2 | 2 of 2 |
| [Marked 4409](https://github.com/markedjs/marked/pull/4409) (JavaScript) | 78% | 2 of 2 | 2 of 2 |
| [Pylint 11979](https://github.com/pylint-dev/pylint/pull/11979) | 84% | 2 of 2 | 2 of 2 |
| [Black 5922](https://github.com/psf/black/pull/5922) | 99% | 2 of 2 | 2 of 2 |
| **Typical (median)** | **75%** | **12 of 12** | **12 of 12** |

- **Solved** means that the tests of the real fix pass, and all tests that passed before. We left out tests for things that the issue does not mention.
- Claude needed 8.6 steps instead of 13.2, and 3.7 minutes instead of 5.5. All 24 runs left a test that fails without the fix, with and without the plugin.
- **It did not save money on the hardest bug**, the one of Black. There Claude read as much code with the plugin as without it. In the other five it read less.
- One Pylint run with the plugin was first counted as wrong. A test of Pylint fails at random when many copies run at the same time, also without any change. We ran it again, and it passed.
- Prices are counted as if every run started with an empty cache. As billed, the typical cost was 73%. In total it was 80% (range 71 to 90%).

### Small tasks, also with Haiku and Sonnet

**Version 0.2.0**, 27 December 2026, Claude Code 2.1.353, Opus 5.6, Haiku 5.5 and Sonnet 5.5. 9 tasks in Python and JavaScript that Claude could not know, such as "It seems to happen only with some sizes, but I could not find out which". A task counts as solved when hidden tests pass. The rules were written before the runs. Cost is that of a typical task, priced as if every run started with an empty cache.

| | Cost | Solved | Runs with a new or changed test |
|---|---|---|---|
| **Opus**, nothing added | 100% | 18 of 18 | at least 15 of 18 |
| with fewer-steps | **84%** | 18 of 18 | **18 of 18** |
| **Haiku**, nothing added | 100% | 27 of 27 | at least 22 of 27 |
| with fewer-steps | **76%** | **25 of 27** | 25 of 27 |
| **Sonnet**, nothing added | 100% | 8 of 9 | at least 2 of 9 |
| with fewer-steps | **101%** | 9 of 9 | 9 of 9 |

- **It pays with Opus.** Every one of the 9 tasks was cheaper, and every run left a test that fails without the fix. As billed, with the cache that runs share, a typical task cost 78%.
- **It does not save money with Sonnet.** Sonnet rarely writes tests by itself, and with the plugin it always does. That costs what the plugin saves. Each task ran only once.
- **With Haiku two runs went wrong** that were right without the plugin. That can be chance, but it missed the rule that we had set. In one more run Haiku read a very large file to add a test, and that run cost over ten times as much.
- "At least", because the files of those runs were gone and we had to count from the logs. The runs without the plugin are from the same or the day before, not from the same minutes.
- In one long conversation with four messages (Opus, 2 runs each) we saved 11% in total and nothing on the later, small tasks.

**What we do not know.** Six bugs are few, and Claude solved all of them without the plugin too. So we cannot say whether it helps or hurts on tasks that Claude often fails. All tests of these projects ran in less than a minute, with one task per conversation. Go, Rust and other languages are supported but were not tested with Claude.

<details>
<summary>Results of version 0.1.0, also against ponytail</summary>

26 and 27 December 2026, Claude Code 2.1.353. 32 tasks that Claude could not know, such as "It seems to happen only with some sizes, but I could not find out which". A task counts as solved when hidden tests pass. The rules were written before each round. This is the last round, with 9 new tasks in Python and JavaScript, each run 3 times with Haiku, once with Sonnet and twice with Opus:

| | Solved | Cost of a typical task | Total cost | Steps |
|---|---|---|---|---|
| **Haiku 5.5**, nothing added | 27 of 27 | 100% | 100% | 13.6 |
| with fewer-steps | **27 of 27** | **64%** | 36% | 5.2 |
| with ponytail 5.4.0 | 25 of 27 | 108% | 58% | 13.3 |
| **Sonnet 5.5**, nothing added | 8 of 9 | 100% | 100% | 7.6 |
| with fewer-steps | **9 of 9** | **92%** | 73% | 4.6 |
| with ponytail 5.4.0 | 9 of 9 | 94% | 91% | 8.7 |
| **Opus 5.6**, nothing added | 18 of 18 | 100% | 100% | 6.5 |
| with fewer-steps | **18 of 18** | **72%** | 72% | 4.4 |

- **With the plugin Claude wrote fewer tests of its own, so part of the saving is work that was left out.** We saw this only after we published. Opus added new tests in 12 of 18 runs without the plugin and in 5 of 18 with it, Haiku in 16 of 27 and in none, Sonnet in 2 of 9 and in none. The hidden tests do not notice this. The cause is our rule to do nothing extra. Version 0.2.0 asks for a test with every change.
- **Expect the typical task, not the total.** In the total for Haiku, two very expensive runs without the plugin make the saving look larger than it is.
- With Opus every one of the 9 tasks was cheaper, by 13 to 48%. Fixing mistakes mostly saved more than adding features. Claude read half as much code. ponytail was not tested with Opus.
- Over all rounds 115 of 126 runs without the plugin were solved, and 116 of 126 with it. The first two rounds used a prototype.
- Sonnet ran each task only once, so its 92% is the least certain number here.
- Part of each price is the same with and without the plugin: the system prompt of Claude Code, about a quarter of the price with Opus. In a longer conversation that part is smaller, but the plugin only shows the way for the first task.
- [ponytail](https://github.com/DietrichGebert/ponytail) mainly makes Claude write less code. Our tasks need little code, so they do not show its strength.

</details>

## Help us test it

Try it on your own project with a task you really have. This gives Claude the same task with and without the plugin, on copies of your project, and compares cost, steps and tests:

```
git clone https://github.com/pofanghsueh/fewer-steps
cd your-project
python3 ../fewer-steps/scripts/compare.py "Fix the wrong total on the invoice page" --model claude-opus-5-6
```

Please write the full name of the model. With `opus` alone, Claude Code may pick another version: here it ran Opus 5.5, not 5.6.

It asks before it starts, because it uses your limit: 4 runs of the task, or 2 with `--times 1`. Your project is not changed. At the end it prints a table without private data. Please look at the changes too, and [send the result](https://github.com/pofanghsueh/fewer-steps/issues/new?template=result.md).

## Limits

- The map finds words. If your message and the code use different words, it helps less.
- It has at most about 6,000 characters with the first task and 1,500 with each later one. For small tasks late in a conversation we saw no saving, because Opus needed only about 3 steps anyway.
- With no tests, or with tests that need a server, only the map helps.

## Tests

`python3 -m unittest discover -s tests` uses made-up projects and a stand-in for Claude Code. No account is needed.

This plugin was built together with Claude Code, which also helped to run the tests above.

MIT license.
