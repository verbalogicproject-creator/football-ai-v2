# Serie A club qualification

The subsequent worker campaign qualified eight clubs on one staged build. [Latest Serie A results](serie-a-gemini-qualification.md)

AC Milan and AC Monza passed the independent club exam on the same staged dense-retrieval build. Each club needed at least 10 of 12 answers in each language and every critical case. Both retained all previously passing answers.

| Club | English | Italian | Critical cases |
|---|---:|---:|---|
| AC Milan | 10/12 | 11/12 | All passed |
| AC Monza | 10/12 | 10/12 | All passed |

The full independent run passed 330 of 480 answers, up from 321. All 480 citation checks reopened successfully. The shared regression passed 480 of 480 turns. The 22 development cases cover bilingual identity and rivalry, Monza's first Serie A win and historical clues. For Monza's founding, the candidate pairs the pinned Italian account with the English passage that names both predecessor clubs. [Independent results](staging/SA/club-qualification/holdout.json) · [Shared replay](staging/SA/club-qualification/replay.json) · [Prior dense baseline](staging/SA/retrieval-trial/holdout.json)

The top ten retrieved records contained sufficient evidence in 405 of 440 supported cases. Of the 150 failed answers, 35 lacked the evidence in the top ten, 93 ranked it too low for selection, and 22 mishandled selected evidence. [Retrieval diagnostics](staging/SA/club-qualification/retrieval-diagnostics.json)

Thirteen independent answers gained a pass and four lost one. Parma and Juventus gave Italian identity answers whose citations omitted historical clues. Udinese's English ground answer and Fiorentina's Italian citation answer received different grades with identical response text and citation references. Italian victory answers remain the weakest topic at 2/20.

At this earlier checkpoint, 18 clubs still needed to qualify. League release also requires two genuine Italian-language supporter sessions, including one with a smaller-club supporter. [Supporter review protocol](supporter-sessions.md)
