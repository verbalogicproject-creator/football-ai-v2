# Bilingual club qualification workflow

Run these commands from the Football-AI project directory. Each league has a staged edition, signed independent result and frozen exam. The worker sees its own club's source rows and failed topic names. The coordinator retains the exam questions, answer keys and grader comments.

## Prepare the assignments

```powershell
$py = '.runtime/sqlite-qa/Scripts/python.exe'
$stage = 'release/europe/staging/worker-wave'
$queue = "$stage/queue"
& $py scripts/bootstrap-club-workers.py "$stage/bootstrap"
foreach ($code in 'SA','DED') {
    $preview = "$queue/$($code.ToLower())-preview.json"
    & $py scripts/research-gemini-club-development.py --league $code --edition "$stage/$code/edition.json" --receipt "$stage/$code/holdout.json" --output $preview --preview --limit 3
    & $py scripts/research-gemini-club-development.py --league $code --edition "$stage/$code/edition.json" --receipt "$stage/$code/holdout.json" --manifest $preview --check-manifest --output "$queue/$code-checked.json"
    & $py scripts/run-club-wave.py questions --manifest $preview --staging $stage --preview
}
```

The bootstrap asks Terra to verify Monza's league appearance record and reject a claim that changes its competition scope. It repeats the review with model calls disabled. The queue orders eligible clubs by fewest critical misses, smallest combined shortfall to 10 per language, and evidence of a transferable retrieval issue. Each assignment names its first diagnostic, Builder, language pair, evidence pins, acceptance check and escalation condition. A plausible transfer needs a successful fresh replay on the receiving club.

## Execute and resume

```powershell
foreach ($code in 'SA','DED') {
    $preview = "$queue/$($code.ToLower())-preview.json"
    & $py scripts/run-club-wave.py questions --manifest $preview --staging $stage --output "$queue/blind-questions"
    & $py scripts/research-gemini-club-development.py --league $code --edition "$stage/$code/edition.json" --receipt "$stage/$code/holdout.json" --manifest $preview --limit 1 --resume --output "$queue/builders/$code"
}
```

Neon writes fresh questions in a separate invocation using original passages. Hydrogen drafts bilingual evidence and Luna implements bounded changes with executable checks. Each runner admits up to three independent club tasks with a single Terra audit slot per process. Keep the separate invocations sequential when sharing an auditor. Removing `--limit 1` executes the full verified manifest. Resuming checks both Builder and Auditor checkpoints. The rehearsal's completed assignment can be reused by pointing the SA run at `$queue/rehearsed-assignment`.

Terra reopens original source rows and assesses both languages. Keep the reviewed items in `accepted.json`. For players, check the competition behind every total. For rivals, legends and historical events, check that the response explains why the person or event matters. Escalate missing table cells or missing facts to a source researcher. Record the original revision, language, section, table header and row. Stream progress, errors and timing stay under `.runtime/worker-wave/model-streams`. Inspect the last stream event and retry reason before changing the prompt or increasing its timeout.

## Verify a candidate

Replay the fresh supporter questions through chat. Reopen returned source links and check the full fact. Include a contradictory club, opponent, season or competition. Give generic routing changes an untouched club and a negative control. Stage accepted changes under the league directory. Rebuild the dense index if its edition changes.

Run `scripts/examine-club-wave.py SA $stage --index <matching-SA-zip>` and `scripts/examine-club-wave.py DED $stage` with the project Python and `files/pipeline` on `PYTHONPATH`. The SA route uses the local embedding model on 18051 and evidence reranker on 18049. Freeze the edition and runtime until both exams finish. Verify the shared and independent receipts with `scripts/verify-club-wave.py` using the same retrieval environment. The required result for a new club is at least 10/12 in both languages and all critical turns. Publication and supporter review retain their own gates.

Run `scripts/rehearse-club-wave.py $stage $queue` to recreate the six assignments in an empty directory. It verifies every saved packet and both language pairs, rejects a stale archive and a changed packet outside the execution prefix, interrupts a real assignment between Builder and Auditor, and confirms that a second resume makes zero model calls. The two league manifests and `rehearsal.json` retain the evidence.

Record observed handoff delays, retries, reuse, human interventions and measured experiments as they occur. Record weekly allowance only when an account meter supports attribution. [Persistent optimization log](../../optimization-log.md) · [Worker timing](staging/worker-wave/handoff-scorecard.json) · [Moderated supporter sessions](supporter-sessions.md)
