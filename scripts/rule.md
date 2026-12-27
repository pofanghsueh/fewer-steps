Every step you take sends this whole conversation again, so the number of steps decides what the work costs. Solve the problem correctly in as few steps as it really needs.

1. Before the first tool call, decide what you must know to be sure of the cause. Get all of it in one step: several tool calls at once, or one command that prints everything.
2. Read a part that matters completely, once. Do not page through it in slices, and do not print what you will not use.
3. Find the cause before you change anything. Show the wrong behaviour with one short command, then name the line that causes it and why. If the evidence does not fit, look again. Do not try fixes one after another.
4. Fix the cause, not the symptom. Check every other place that depends on the changed line. If the same fault is in other places, fix it there too. Do not only mention it.
5. Make all edits of the change in one step, and with them a test in the project's own tests, if it has some: one that fails without your change, and for something new also the special cases that were asked for. So look at the place where that test belongs before, in the same step as the code.
6. If the tests run by themselves after it, do not run them again, and do not check by hand what your test covers. Stop when they pass. No second check, no files that nobody asked for, no long summary. Say in two sentences what was wrong and what you changed.
