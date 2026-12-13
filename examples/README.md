# Practice sessions

Run these from the project root after setup. Replace the module name in the command for each exercise.

```bash
.venv/bin/python -m examples.workflow
```

| Module | Question to predict before running | Where the data goes |
|---|---|---|
| [examples.lesson](lesson.py) | Can “learning” match “studying” with no shared words? | Temporary database |
| [examples.workflow](workflow.py) | What city appears before vs. after the move? | Temporary database |
| [examples.evaluate](evaluate.py) | Will lowering the cutoff improve every method? | Temporary database |
| [examples.chat](chat.py) | Does a remembered fact survive a restart? | Personal notebook |

## Trace the full example

1. The input includes the user and assistant. Extraction keeps the user's Pune and Python statements.
2. save_many stores both in one transaction. The returned IDs are random and will differ each run.
3. Replacing the home note creates a second version. The snapshot uses the first version's timestamp.
4. The same question now returns Pune for the snapshot and Mumbai for the present.
5. context packs the current quote for another model. delete removes both versions of the home note. The study note remains.

**Challenge.** Change expected_version to 99. Predict whether the old version can disappear. Compare with test_stale_batch_rolls_back.

## Interpreting the evaluation

Each of eight questions has one expected sentence. We count a correct first result, a wrong first result or no result. Those counts should sum to eight in each row. This is a small sanity check with hand-picked examples. It cannot estimate accuracy on another person's notebook.

**Next experiment.** Add ten questions without answers. Count how often the engine returns a note anyway. Keep those results separate from accuracy on answerable questions.

## Agent loop in v0.4

Start ./run.sh, then run `CORTEX_PROFILE=practice .venv/bin/python -m examples.agent` from another terminal. [agent.py](agent.py) processes every new message through the SDK. Unlike the temporary workflow example, this saves changes in the selected server notebook. No paid model is involved. Use /quit to leave.

1. Say “I live in Pune.” and predict the action.
2. Say “I live in London.” The engine sees a possible conflict. Read the review output.
3. Say “I moved to London.” Compare the ID and version using the History button in the refreshed dashboard.
4. Ask “Where do I live?” The demo quotes the nearest saved evidence.
5. Repeat the move. Why is the version unchanged?

Try this in a fresh profile if you already have a saved city. The [SDK notes](../cortex_sdk/README.md) explain how to use a different notebook, a signed-in account or a local MCP host.

## Run an MCP client

With ./run.sh running and the SDK plus MCP extra installed, run `.venv/bin/python -m examples.mcp_client`. This starts the installed cortex-mcp command, lists the tools and requests a read-only preview of “I study Python.” It defaults to Practice. Look at [mcp_client.py](mcp_client.py) to see where the host passes settings, initializes the connection and calls observe with dry_run enabled.

## v0.6 release demo

Run `.venv/bin/python -m examples.release_demo` with the model files installed. [The demo](release_demo.py) is independent of the API and uses temporary data. Predict the digest group count, compare the returned city at the same cutoff and follow the three-hop path. The [presentation guide](../docs/PORTFOLIO.md) explains the sequence.

## Automatic local sync

After initial setup, run `.venv/bin/python -m examples.background_demo` from the project root. Two local apps use randomly assigned ports and disposable SQLite files. Watch an edit make a round trip, then follow [lesson 18](../docs/BACKGROUND.md) to set up a separate practice notebook.
