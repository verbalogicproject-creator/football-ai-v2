# Football-AI v2 release verification

Observed on 4 December 2026 UTC. The supporter app and archive were exercised on separate loopback ports in a disposable checkout with locked dependencies. Browser tests created fresh workspaces. Live voice checks used a separate project.

| Component | Tested release |
| --- | --- |
| Football-AI v2 | Git tag `matchday-r1` in this repository |
| wiki-source | `c2526c1d7c8a6692d4c65bc3acae49262d19b26c`, release 0.2.0, bundle schema 1 |
| pack-verify | `a9bde2a2810a7916050a969ef40bd33afd5e9c3c`, including its stdio MCP server |
| Historical pack | Version 1, `v1.sqlite`, SHA-256 `3019c75ddd31ebe45de11ef422695c83b627a1ee7e9eac4a15efdcb605287b03` |
| Matchday programme | 2026–27, 20 Premier League clubs and 20 Serie A clubs, 380 fixture rows per league. SHA-256 of the compressed programme is `751fd3b3ffb2580455f5bd2937fe8be6dad79144f64205692f51325994dbcb64` |

## Supporter acceptance

| Action | Result and evidence |
| --- | --- |
| Open all clubs | Passed. Chromium selected every club from the two rosters, compared its masthead with the selected name and checked the API club and season. Both groups returned 20 distinct memberships. |
| Talk to both sides of a derby | Passed for identity, opponent continuity, source resolution and mode. Liverpool and Everton used fixture `560769`. Milan and Inter used `558408`. Each received the same follow-up, “Would you take a draw?” Six of the eight live-run turns returned `gpt-6-luna` and two returned `offline`. Every returned source opened. See [the timestamped turns and citations](observations.json). |
| Local day, result and refresh | Passed. An isolated 00:30 UTC kickoff falls on the previous date in New York. The same fixture advanced through scheduled, pending, postponed and confirmed full-time checks. Before confirmation the score stayed hidden. Home and away read the same 3–1 row from opposite sides. Two projects opening 40 clubs after a simulated outage shared four refresh attempts and retained the last successful timestamps. |
| Switch clubs and reopen evidence | Passed. Milan and Inter retained separate drafts and turns. The sheet opened from a cited claim with Enter. Escape restored the same focused claim, transcript scroll position and unsent draft. Refresh restored Inter’s thread. The old La Liga link opened the shared picker. |
| Replay after match information changes | Passed. The test restricts each project to a real saved derby fixture for each view. The pre-match turn cited `558408`. After the fixture feed changed to the finished Milan 3–1 Inter row `558548`, replay preserved the old text and reopened `558408`. The two reference rows are different fixtures. |
| Responsive presentation | Passed in Chromium at 360 × 780, 390 × 780 and 1280 × 820. Captured all four views below. The opener and composer fit, keyboard source controls worked, and there was no horizontal overflow. A separate run checked reduced motion, 200% page zoom, the full Internazionale masthead and forced missing-crest initials `INT`. The four primary surface/text color pairs exceeded 4.5:1. |
| Physical phone, keyboard and day-two return | Awaiting human test. The device keyboard, touch interactions, and returning on the following day need observation on a physical phone. |
| Supporter voice and onboarding | Awaiting human test. Regional profiles, differing club vocabulary and actual provider modes were checked. A person still needs to judge both derby pairings and another person needs to try a different CSV import unaided. |

| View | 360px | 390px | Desktop |
| --- | --- | --- | --- |
| Club picker | [360](screenshots/360-picker.png) | [390](screenshots/390-picker.png) | [1280](screenshots/1280-picker.png) |
| Pre-match chat | [360](screenshots/360-pre-match.png) | [390](screenshots/390-pre-match.png) | [1280](screenshots/1280-pre-match.png) |
| Full-time chat | [360](screenshots/360-full-time.png) | [390](screenshots/390-full-time.png) | [1280](screenshots/1280-full-time.png) |
| Pinned passage | [360](screenshots/360-evidence.png) | [390](screenshots/390-evidence.png) | [1280](screenshots/1280-evidence.png) |

## Pack acceptance at /pack/

| Check | Result and inspected evidence |
| --- | --- |
| Install | Passed. Both installs in the fresh archive workspace left two fixtures. Opened the March starter in Ask. |
| Ask and verify | Passed. “What was the score when Arsenal hosted Chelsea on March 16, 2025?” returned Arsenal 1–0 Chelsea. Both answer modes used `228920`. The aggregate returned Arsenal 2, Chelsea 1 using that row and `225652`. Opened dates, teams and scores for both answers in both modes. |
| Explore visually | Passed. From the answer, followed its score claim to `228920`. In Club graph, Tab reached the Arsenal home-team edge and Enter opened the highlighted `home_team=Arsenal` field. |
| Find the limits | Passed. The ambiguous score offered November and March. Choosing March returned 1–0. Asking who scored explained the missing scorer events and cited the original score row. |
| Teach and undo | Passed. Temporarily changed the home score from 1 to 3, promoted it, restarted, replayed and inspected the original 1–0. The second project kept 1–0. Reversal restored the first project. |
| Customize | Automated part passed. CSV import produced Northside 3–2 City, 2026-07-01, “Club scorecard”, ref `csv-1-0`. Opened the imported fields. Unaided human repeat is pending. |

## Findings incorporated during the release

| Owner and action | Expected | Observed and reproduced | Verification |
| --- | --- | --- | --- |
| wiki-source. Record “Inter” from Milan’s article. | A supported relation with an unlinked, unique alias publishes to the correct identity. | The named target and destination label differ. Shared and unseen names require separate outcomes even in the same passage. | The installed skill resolved one unique alias and produced individual reviews and named gaps for ambiguous and unknown labels. A fresh workflow read revision 1389112488, published a v1 bundle and exported it. Undo removed the edge and the source remained readable. |
| Football-AI. Open that bundle in Explore. | The rival edge reaches the season’s provider club. | The first integration run pointed at a separate Wikipedia entity despite a verified roster identity. | Replayed the exported bundle and verified `provider-club:98 → rival of → provider-club:108`, ref `wiki-bundle-a04c4f111a614ad0babc5336bc0f56db-0`. Added a same-season provider endpoint regression test. |
| pack-verify. Check a completed Milan import with an ambiguous “Inter” alias. | The exact Milan–Inter passage must support the expected edge. | Other passages could still produce a Milan–Inter edge while the specific plain-text passage was missing. | The verification MCP returned success on the recovered import and failed the ambiguous negative control. Reversing the positive import removed the edge and kept `wiki-98-1389112488-31a1a6ca1a0ed8ad2cd2` readable. See [the two receipts](observations.json). |
| Football-AI. Ask either derby fan about a draw. | The opinion appears once with a verifiable fixture. | Early live replies repeated the deterministic outlook after Luna’s reaction. | The outlook now guides Luna separately from selectable evidence. All four follow-ups in the recorded run retained their opponent and fixture. |
| Football-AI. Capture a first phone-size visit. | The floodlit photograph is visible on the first picker capture. | On a cold 360px capture the artwork could still be loading. | Preloaded the photo and waited for photo, crests and fonts to decode before capturing the reference views. |

## Reproduction

Run `npm run build:release`, then follow the backend and Playwright commands in the [README](../README.md). Final automated coverage comprises 130 backend tests and seven Chromium tests. Two optional backend checks were skipped in the locked offline run, the external corpus guard and the opt-in live Eredivisie importer. The live provider checks in this receipt use the selected release leagues.

The built Python wheel was installed in another fresh environment. Both entry points, referenced assets, font licenses and the two rosters were present. Both installed skill directories passed skill validation. wiki-source passed seven workflow tests. Its standalone Sagrada Família example exported three claims and zero gaps at revision 1389246710. Its bundled MediaWiki MCP listed read tools and returned AC Milan’s revision history anonymously. pack-verify’s bundled MCP compared the actual latest supporter response, mode and sources with the original receipt. A separate streamed Milan turn returned `gpt-6-luna`. Its validated claim chunks reconstructed the saved wording and the verification MCP reopened fixture 558408. Source, replay and negative-control checks used the installed skill paths.

The [manual walk-through](../MANUAL-TESTING.md) records the remaining human checks.

## Windows pilot and frozen archive exam

The new four-question test installs the archive, checks its published SHA-256, calls the Ask endpoint, selects each ambiguous result and opens the original match_history rows. The same [version-one reference bundle](football-fixtures-v1.json) installs directly in NLKE. The Football-AI checkout used for this pilot had no Git metadata. The bundle records the documented release tag `matchday-r1` and pins the evidence by archive digest.

A fresh Windows Python 3.13 runtime installed the server extra from locally available packages, including `tzdata==2026.6`. The 00:30 UTC case read 02:30 on December 5 in Jerusalem and 19:30 on December 4 in New York with an empty system zone search path. Startup also exposed a Windows default-encoding failure in the bundled squad snapshot. The server now reads the bundled JSON as UTF-8.

The backend suite passed 135 tests. Two optional checks skipped, the external corpus guard and the live Eredivisie trial. The offline cache lacked some existing Python and Node lockfile versions, so an exact locked reinstall and the Football-AI Chromium suite remain open for this run. The [phone pilot log](../MANUAL-TESTING.md#december-4-phone-pilot) records participant and server observations separately.

## Club research and supporter state

The 2026–27 Premier League edition contains 344 accepted claims across 20 provider club IDs. Twelve declared infobox questions had no verified answer in the selected sources. Each club used its main article. Manchester United and Fulham also followed linked pages. Derived questions and follow-ups retain the exact source passage, revision and structured field where applicable.

The browser test asks three connected questions about the Busby Babes, reopens each passage and exercises the **Research this** control. An independent live server trial also researched the Munich air disaster, returned “claimed 23 lives”, reopened the permanent revision and answered the same question again from saved evidence. A separate server request for Manchester United's ground used the live Luna voice. [Munich evidence](https://en.wikipedia.org/wiki/Special:PermanentLink/1389249419)

The same wiki-source engine ran for Bobby Charlton, the FA Cup and both the 1996 and 2004 films named *Crash*. The two films resolved to distinct entities and directors. Offline cases independently check the answer field, swapped source rows with identical numbers, follow-up focus, same-title film roles and an added screening. Google discovery requires separate credentials and was not exercised live.

The supporter guard derives matchday mood from a confirmed fixture and records its source in the saved turn. The browser checks that an older full-time result has no current mood citation and opens the correct fixture when a result falls on the visitor's matchday. Backend tests cover attempts to change instructions during research, cold-start redirects, poisoned excerpts, role leakage in generated text, club-scoped replay and preserved topic focus. Existing conversations can be reopened. Human observations from a physical phone and an unaided CSV import still belong in the pilot log.

On Windows the locked server environment and both release frontends built successfully. The Football-AI backend passed 141 tests, Chromium passed nine and wiki-source passed thirteen. The proprietary corpus check and opt-in live Eredivisie import were skipped.
