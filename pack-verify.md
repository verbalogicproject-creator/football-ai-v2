# pack-verify

Design brief for a reusable acceptance workflow. Its job is to answer one release question: can someone install a knowledge pack, get a supported answer, inspect its evidence, and change project knowledge reversibly? Football-AI supplies the first working examples. A festival or decision-document pack should be able to supply its own questions and sources while using the same checks.

## What a pack supplies

Provide its install and start commands, a small reproducible dataset, a useful starting question, and the expected answer and source IDs for each case. Include two facts that must be combined, an ambiguous question, a question with missing evidence, a navigable relationship, a reversible correction, and one new record in the pack's supported import format. Pin the data version so a new football season or revised article cannot silently change the expected answers.

## Six acceptance checks

| Check | Exercise | Evidence required for a pass |
| --- | --- | --- |
| Install | Start in a fresh disposable workspace. Install the pack twice and open the application. | The example is visible and works. Reinstalling preserves the record count. |
| Ask and verify | Ask a direct question and a multi-step question through the normal interface. Compare streaming and instant modes when both exist. | Each answer has the expected result. Open every citation and check that its actual fields or passage support the corresponding step. |
| Explore visually | Start from a meaningful node, follow a labeled edge, and open its evidence using the keyboard-accessible controls. | The endpoints, relationship and source agree. Inspect one answer-to-source path as well. |
| Find the limits | Ask the ambiguous question, choose a clarification, then ask the unsupported question. | Clarification distinguishes the candidates and leads to the intended record. The unsupported answer identifies the missing evidence. |
| Teach and undo | Preview a correction in project A, promote it, restart, replay, inspect project B, and reverse in A. | The preview predicts the change. Only A changes. Reversal restores its answer and the original source remains inspectable. |
| Customize | Import a fresh record through the supported UI or command and ask a new question. Give a second person the same task with different input. | Automation verifies the answer and its imported source. Record separately whether the person succeeded unaided without editing application code. |

## Run the Football-AI reference today

Follow the [repository setup](README.md) for dependencies. From the repo root, with Playwright Chromium installed or CHROMIUM_EXECUTABLE pointing at an available binary, run:

```sh
.venv/bin/python -m pytest files/pipeline/tests
KG_RAG_CLI="$PWD/.venv/bin/kg-rag" ./node_modules/.bin/playwright test --workers=1
```

The [browser suite](tests/football-pack.spec.ts) creates disposable workspaces and starts its own server. PACK_TEST_PORT selects the starting port if needed. Keep the manual tester's workspace intact. The March 16 Arsenal–Chelsea fixture uses source row 228920. The two-fixture aggregate also requires row 225652. These make good first cases because a numerically correct answer can still cite the wrong match.

## What the future skill should return

Record the pack and code revision, dataset version, project, question or action, expected and observed result, and source IDs inspected. Give each check a result of **passed**, **failed**, **skipped** with a reason, or **awaiting human test**. On failure include the shortest reproducible action and the first differing answer, edge, or source. Use the [manual walk-through](MANUAL-TESTING.md) for phone usability, natural fan voice and second-person onboarding.

Run reproducible cases offline first. For an explicit live-provider check, capture the observation time, actual provider mode and evidence opened. A fan reply served by the offline fallback verifies fallback behavior. A live Luna check requires a turn whose returned mode is gpt-6-luna. Keep credentials out of the report.

A future `$pack-verify` skill can orchestrate these existing commands and collect their results. Extract shared runner code when a second pack supplies concrete cases for the same six checks.
