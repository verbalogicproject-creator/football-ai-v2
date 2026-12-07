# Club qualification scorecard

## Worker performance

| Matched assignment | Accepted | Builder + Terra review | Reported tokens, Builder + reviewer |
|---|---:|---:|---:|
| Interval-union implementation, Luna | 13/13 checks and review | 7.15 + 5.16 s | 14,327 + 14,939 |
| Same implementation, Hydrogen | 13/13 checks and review | 12.28 + 5.73 s | 14,024 + 14,935 |
| Four Sassuolo questions, Neon | 4/4 | 22.10 + 7.89 s | 32,692 + 16,927 |
| Same question brief, Hydrogen | 4/4 | 22.77 + 7.47 s | 35,341 + 16,594 |

All four comparisons passed on the first attempt. Neon used 7.50 seconds per accepted question including review, and Hydrogen used 7.56 seconds. Keep Luna as the first choice for bounded code changes, Neon for blind questions, Hydrogen for bilingual evidence and Terra for reopening sources. If a developer question passes but an independent club sample stays flat, investigate the routing decision and whether the served passage answers the whole question before buying more drafts. [Implementation receipts](staging/worker-wave/comparison/implementation-results.json) · [Question receipts](staging/worker-wave/development/SA-471)

All three clubs had their initial four blind questions and four fact drafts independently reviewed within 76–78 seconds of dispatch. The median model call took 29.28 seconds for drafting and 8.10 seconds for review. Refetching the original citation at review caught real scope errors, including league versus all-competition records and supplementary table columns unrelated to the question. [Club timings and dependencies](staging/worker-wave/handoff-scorecard.json) · [Competition control](staging/worker-wave/bootstrap/acceptance.json)

## Budget for the next six

For **initial drafting and review**, allow 3–8 minutes with three Builders, one Auditor, one blind question packet and one evidence packet per club. Two observed three-club batches would take about 2½ minutes under the initial timing. The range allows for serialized review and occasional retries. First-wave model usage per club was 71,491–86,088 Builder tokens and 34,285–36,372 review tokens across the two packets. At similar size, six clubs would use approximately 0.43–0.52 million Builder tokens and 0.21–0.22 million reviewer tokens. These are separate providers' reported units.

The eight initial Gemini calls coincided with a 3-point decrease on its integer-resolution five-hour meter. If twelve calls have the same average cost and no other work consumes or refreshes that account, a rough planning range is 3–6 five-hour percentage points. Concurrent work and a weekly reading that rose again prevent a defensible weekly estimate. Codex weekly allowance was unavailable. These estimates cover initial assignments only. [Account meter observations](staging/worker-wave/comparison/allowance.json)

Sharing decoded archive rows saved around 46 ms for three clubs while each auditor still reopened the source. Identical audited work resumed in under a millisecond in the bootstrap. Filtering Sassuolo's writer packet cut its input tokens by 35.5% and produced four accepted questions on both runs, but elapsed time stayed at about 30 seconds. The smaller packet remains a trial. [Persistent optimization log](../../optimization-log.md)

## Supporter review

The user confirmed the Dutch wording “FC Twente ontstond in 1965 door een fusie van Sportclub Enschede en de Enschedese Boys.” Both Italian sessions remain open. Draft invitations address Sassuolo and Bologna supporter groups, including a smaller-club participant. No invitation was sent. Both leagues remain staged for human review. [Italian invitations](staging/worker-wave/italian-supporter-invitations.md) · [Session protocol](supporter-sessions.md)
