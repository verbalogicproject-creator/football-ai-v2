# Serie A qualification with Gemini workers

The staged Serie A build now qualifies eight clubs: Milan, Fiorentina, Parma, Napoli, Venezia, Torino, Como and Monza. Monza scored 10/12 in each language and passed every critical case. The independent exam passed 394/480 and the shared replay passed 480/480. Atalanta scored 8/12 English and 9/12 Italian, and Sassuolo scored 8/12 English and 11/12 Italian. Both passed every critical case. Twelve clubs and two Italian-language supporter sessions remain outstanding before league release. [Current club scores](staging/SA/gemini-qualification/SA/club-summary.json) · [Current verification](staging/SA/gemini-qualification/SA/verification.json)

The starting edition qualified Milan and Monza. Each of the other 18 clubs received an isolated Gemini 4 Hydrogen Medium assignment via Antigravity. Six assignments ran concurrently. Workers received club-scoped evidence and topic summaries. The frozen independent questions and answer keys stayed outside their work directories. [Worker assignments and usage](staging/SA/gemini-qualification/workers/dispatch-receipt.json)

The first wave returned 107 bilingual development examples. Independent review accepted 63 facts for the staged edition. A second wave examined 2,774 archive rows in 72 packets across the same clubs, submitted 250 proposals and contributed another 193 stories. Reviewers checked both language versions against the pinned passage and rejected unsupported claims and duplicate questions. The Atalanta final account also gained pinned evidence for the venue, scorer and score. [First review](staging/SA/gemini-qualification/reviews/development.json) · [Historical review](staging/SA/gemini-qualification/reviews/history.json) · [Atalanta source patch](staging/SA/gemini-qualification/reviews/atalanta/edition-patch.json)

A third wave of 16 club assignments returned 192 proposals. Reviewers approved 127, and 108 were applied across 14 clubs after duplicate checks and protection of clubs that had qualified in either preceding round. All 216 new English and Italian answers dispatched successfully and reopened their citations. The three waves contributed 364 reviewed bilingual stories. [Supporter story review](staging/SA/gemini-qualification/reviews/supporter.json) · [Bilingual dispatch checks](staging/SA/gemini-qualification/reviews/third-story-replay.json)

The worker examples are development material. Their 107 proposed questions are separate from the reviewed dispatch phrases, but some cover the same facts. The 480-turn independent exam determines qualification. Earlier candidates scored 339/480 and 349/480, both with 2/20 clubs qualified. [First candidate](staging/SA/gemini-qualification/previous/round-1-summary.json) · [Second candidate](staging/SA/gemini-qualification/previous/round-2-summary.json)

## Verified qualification rounds

| Staged build | Independent answers | Shared regression | Qualified clubs |
|---|---:|---:|---:|
| Starting edition | 330/480 | 480/480 | 2/20 |
| Expanded historical edition and open questions | 384/480 | 480/480 | 4/20 |
| Optional local-reader trial | 382/480 | 456/480 | 5/20 |
| Expanded supporter edition and revised identity routing | 392/480 | 480/480 | 7/20 |

Round six qualified Milan, Fiorentina, Parma, Napoli, Venezia, Torino and Como together. Each reached 10/12 in each language and passed every critical turn. All 480 turns passed the citation-reopening check. Against the starting edition, 80 independent answers gained a pass and 18 lost one. Monza passed every critical turn but scored 9/12 in each language. The league remains staged pending qualification of all clubs and two genuine Italian-language supporter sessions, including one with a smaller-club supporter. [Independent receipt](staging/SA/gemini-qualification/previous/round-6/holdout.json) · [Shared regression](staging/SA/gemini-qualification/previous/round-6/replay.json) · [Supporter session protocol](supporter-sessions.md)

Round six gained 12 passes and lost four against round four. Two of those gains and one loss had identical response text, source references and reopened evidence. This limits how confidently individual changes in grade can be attributed to implementation. [Case comparisons](staging/SA/gemini-qualification/previous/round-6/case-comparisons.json)

All 22 original development checks and 92 of the 107 worker examples passed on the round-six runtime. The full pipeline test suite passed with two environment skips. [Worker replay](staging/SA/gemini-qualification/development/gemini-dev-round6.json)

Among 440 turns with known supporting evidence, the top ten contained adequate passages for 413. Of the 88 failed answers, 27 lacked adequate evidence in the top ten, 47 had adequate evidence in the top ten that was not selected, and 14 mishandled selected evidence. Setbacks passed 9/20 in each language, and legends passed 11/20 in each. [Retrieval diagnostics](staging/SA/gemini-qualification/previous/round-6/retrieval-diagnostics.json) · [Causes by topic](staging/SA/gemini-qualification/previous/round-6/topic-causes.json)

### Club results on round six

| Club | English /12 | Italian /12 | Qualification or outstanding critical topics |
|---|---:|---:|---|
| AC Milan | 10 | 11 | Qualified |
| ACF Fiorentina | 11 | 10 | Qualified |
| AS Roma | 10 | 9 | en-identity |
| Atalanta BC | 8 | 9 | Below language threshold |
| Bologna FC 1909 | 10 | 9 | it-identity |
| Cagliari Calcio | 10 | 8 | it-identity, en-identity |
| Genoa CFC | 10 | 9 | it-identity, en-victory, it-victory |
| FC Internazionale Milano | 9 | 8 | it-result, en-victory, it-victory |
| Juventus FC | 10 | 9 | it-victory |
| SS Lazio | 8 | 11 | en-victory, it-victory |
| Parma Calcio 1913 | 12 | 11 | Qualified |
| SSC Napoli | 12 | 11 | Qualified |
| Udinese Calcio | 9 | 11 | en-identity |
| Venezia FC | 10 | 11 | Qualified |
| Frosinone Calcio | 11 | 9 | en-identity, it-citation |
| US Sassuolo Calcio | 8 | 11 | Below language threshold |
| Torino FC | 10 | 10 | Qualified |
| US Lecce | 10 | 8 | it-identity, en-rivalry, it-rivalry |
| AC Monza | 9 | 9 | Below language threshold |
| Como 1907 | 11 | 10 | Qualified |

The optional Qwen reader used a revision-pinned local model. It answered 36/36 sampled worker cases but displaced reviewed answers on 24 public turns and took the full independent total down by two. The extractive route restored all 480 public turns. [Reader trial summary](staging/SA/gemini-qualification/previous/round-5-club-summary.json)

## Passage selection for Monza, Atalanta and Sassuolo

Three new Gemini workers received only their club’s pinned archive. They proposed 36 questions on setbacks, legends and turning points. Independent review retained 31. The first passage-selection revision improved the paired development replay from 26/31 to 28/31. Two Monza replies recovered the requested event when a question also mentioned another match. A separate set of 16 bilingual questions about ownership, insolvency, sponsorship and other explicit restrictions improved from 1/16 to 16/16. [Paired worker cases](staging/SA/gemini-qualification/development/round-7/paired.json) · [Open example checks](staging/SA/gemini-qualification/development/round-7/open-examples-after.json)

Round seven passed 392/480 independent and 480/480 shared turns. It retained all seven qualified clubs. The independent answers and source references were identical to round six. At Monza, four of six historical misses asked for a particular event, era or person and two allowed an open example. Four answers selected the wrong subject and two lacked sufficient support. [Verified round seven](staging/SA/gemini-qualification/round-7/verification.json) · [Monza diagnostic](staging/SA/gemini-qualification/round-7/monza-historical-attribution.json)

A second revision handled questions that imply a setback, generation gap or change of control. The separate Monza checks improved from 2/8 to 8/8 and four examples from other clubs improved from 0/4 to 4/4. Round eight again passed 392/480 independent and 480/480 shared. One independent answer changed and retained its verdict. Monza remained at 9/12 in both languages. [Round-eight qualification](staging/SA/gemini-qualification/round-8/verification.json) · [Monza example replay](staging/SA/gemini-qualification/development/round-8/monza-candidate.json)

Round nine added 21 reviewed bilingual stories for Monza. Nineteen came from two Gemini assignments and two from a wiki-source job that recovered the original career-record table and its competition scope. All 42 story-language pairs reopened their citations. All eight checks on player records distinguished league totals from an unverified total across all competitions. The 19 other clubs retained their edition records and scores. Against round eight the independent exam gained two passes, with zero losses. The separate 31-question development set fell from 28 to 27 exact-source passes. The new Italian reply correctly reported 52 points under Palladino and reopened a supporting English passage. The fixture specified a different Italian passage. [Worker and wiki-source receipts](staging/SA/gemini-qualification/development/round-9/combined/dispatch-receipt.json) · [Round-nine verification](staging/SA/gemini-qualification/round-9/verification.json)

Round ten improved recognition of career-record questions in Italian and English. All ten tested paraphrases returned the correct record and its scope, up from seven. The eight clubs retained qualification, with 394/480 independent passes, all 480 source checks and all 480 shared turns. The original development set passed 22/22, the larger worker set passed 92/107, and the three-club set retained 27/31. The pipeline passed 203 tests with two skips. [Round-ten verification](staging/SA/gemini-qualification/round-10/verification.json) · [Three-club comparison](staging/SA/gemini-qualification/development/round-10/paired.json)

For an Italian-language supporter session, run the verified local preview and copy the blank session sheet. [Moderation guide and session sheet](scheda-sessione-serie-a.md)

## Replay the staged edition

From the Football-AI directory, use the project SQLite QA interpreter and the two pinned loopback model servers. The dense retrieval model is BGE-M3 on port 18051. The localized evidence selector uses BGE reranker v2-m3 on port 18049. It ranks reviewed bilingual stories and sentences from the club archive, then returns the selected text with the original citation. The dispatch and review outputs are retained separately from the edition. [Candidate edition](staging/SA/gemini-qualification/SA/edition.json)

```powershell
$candidate = Resolve-Path release/europe/staging/SA/gemini-qualification
$env:FOOTBALL_QUALIFICATION_STAGING = $candidate.Path
$env:FOOTBALL_SA_INDEX = (Get-ChildItem "$candidate/index/SA-*.zip").FullName
$env:FOOTBALL_SA_RETRIEVAL = 'dense'
$env:FOOTBALL_SA_EVIDENCE_PORT = '18049'
$env:FOOTBALL_PROJECT_JOURNAL_WAL = '1'
$env:PYTHONPATH = 'files/pipeline'
.runtime/sqlite-qa/Scripts/python scripts/replay-gemini-development.py "$candidate/workers/development" .runtime/gemini-development-replay.json
```

The standalone independent replay writes to its staging directory. To run a new examination, put a copy of the candidate edition in a fresh staging root under `SA/edition.json`, point `FOOTBALL_QUALIFICATION_STAGING` there and run `scripts/qualify-europe-holdout.py replay SA` with the same interpreter and model settings. [Club thresholds and supporter sessions](club-qualification.md)
