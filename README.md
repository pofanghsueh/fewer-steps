# Fewer steps

**Claude Code solves the same task in fewer steps, for less money.** [中文](README.zh-TW.md)

**Early version.** So far only tested on small and middle-sized projects, with Haiku, Sonnet and Opus, on one Pro account. If you use Max or have a large project, [please test it](#help-us-test-it). Bad results help just as much.

Every step of an AI agent sends the whole conversation again. So the most expensive waste is not a long answer. It is a step that was not needed. In our tests Claude used most of its steps to look for the right place in the code and to run the tests. This plugin saves those:

- **It shows Claude where to look.** With your first message, Claude gets the lines of your project that hold the words of the message, and the names in those files.
- **It runs your tests after each change**, if you allow it. The result comes with the answer of the edit, so Claude does not need a step to ask for it, and sees a mistake at once.
- **A short rule:** find the cause before you change anything, and stop when it works. In this version that also means [fewer new tests](#what-was-tested).

```
you       "After --undo my own status line is gone."
Claude    already sees   settings.py:345: def setup(on):
Claude    changes the line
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

You need Python 3.9 or newer, on macOS or Linux. It works for Claude Code only.

## Your tests run only if you say so

Tests are code, and Claude may just have changed them. So they run by themselves only if you typed the command above, or if your permission settings already let Claude run that command without a question. A deny or ask rule always wins. Claude cannot switch it on by itself. If the test script in `package.json` changes, you are asked again. `/fewer-steps:tests off` stops it. Without it, the plugin still shows Claude where to look.

Tests that failed before the change are not blamed on it. If all tests take longer than 25 seconds, only those that belong to the changed files run.

## What was tested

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

- **With the plugin Claude wrote fewer tests of its own, so part of the saving is work that was left out.** We saw this only after we published. Opus added new tests in 12 of 18 runs without the plugin and in 5 of 18 with it, Haiku in 16 of 27 and in none, Sonnet in 2 of 9 and in none. The hidden tests do not notice this. The cause is our rule to do nothing extra. We are working on a version that asks for a test with every change. Until then, ask for tests if you want them.
- **Expect the typical task, not the total.** In the total for Haiku, two very expensive runs without the plugin make the saving look larger than it is.
- With Opus every one of the 9 tasks was cheaper, by 13 to 48%. Fixing mistakes mostly saved more than adding features. Claude read half as much code. ponytail was not tested with Opus.
- Over all rounds 115 of 126 runs without the plugin were solved, and 116 of 126 with it. The first two rounds used a prototype.
- Sonnet ran each task only once, so its 92% is the least certain number here.
- Part of each price is the same with and without the plugin: the system prompt of Claude Code, about a quarter of the price with Opus. In a longer conversation that part is smaller, but the plugin only shows the way for the first task.
- [ponytail](https://github.com/DietrichGebert/ponytail) mainly makes Claude write less code. Our tasks need little code, so they do not show its strength.

**What we do not know.** These were small and middle-sized projects with fast tests, one task per conversation, and Claude solved nearly all of them anyway. So we cannot say how the plugin does on really hard tasks, in long conversations, or in very large projects. Go, Rust and other languages are supported but were not tested with Claude.

## Help us test it

Try it on your own project with a task you really have. This gives Claude the same task with and without the plugin, on copies of your project, and compares cost, steps and tests:

```
git clone https://github.com/pofanghsueh/fewer-steps
cd your-project
python3 ../fewer-steps/scripts/compare.py "Fix the wrong total on the invoice page" --model opus
```

It asks before it starts, because it uses your limit: 4 runs of the task, or 2 with `--times 1`. Your project is not changed. At the end it prints a table without private data. Please look at the changes too, and [send the result](https://github.com/pofanghsueh/fewer-steps/issues/new?template=result.md).

## Limits

- The map finds words. If your message and the code use different words, it helps less.
- It is sent once, with the first task of a session, and has at most about 6,000 characters.
- With no tests, or with tests that need a server, only the map helps.
- Tests are not started after changes that Claude makes with a shell command.

## Tests

`python3 -m unittest discover -s tests` uses made-up projects and a stand-in for Claude Code. No account is needed.

MIT license.
