---
name: tests
description: Lets fewer-steps run the tests of this project by themselves after each change, or stops that.
argument-hint: "[on [your test command]|off]"
disable-model-invocation: true
allowed-tools: Bash(python3 *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/fewer_steps.py" tests "$ARGUMENTS"`

Tell the user the line above in their language. Do nothing else.
