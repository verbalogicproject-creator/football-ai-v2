# Football-AI acceptance walk-through

Open the supporter app at http://127.0.0.1:8026/ and the local pack at http://127.0.0.1:8026/pack/. Use a new project name for experiments. The project switcher isolates imports, corrections and fan conversations. For a clean install, follow the README and use a new workspace directory. The saved recovery workspace also contains earlier provider observations. Check the observation date before treating an answer as current.

| Check | Action | What to verify |
| --- | --- | --- |
| Install | Install the football pack into a new workspace, start it, and open Ask. | The Arsenal–Chelsea example appears and opens a useful answer offline. |
| Ask and verify | Ask the March 16, 2025 Arsenal–Chelsea score. Then ask who scored more across their two 2024–25 fixtures. | The single result is 1–0. The aggregate is 2–1. Open each underlying match row. Switch streaming off and repeat. |
| Live data | Sync Premier League on Ask, then ask “Who are Arsenal playing next, and how far apart are they in the table?” | Compare the next opponent, both positions and the gap with the dated sources. If an input is missing, check the explanation. |
| Explore | Open Explore answer evidence, follow a claim, and inspect its source. In the club graph select a match and open its home-team relationship. Repeat using the labeled buttons on a phone. | Each edge identifies the relationship and opens evidence for that edge. |
| Limits | In the fresh offline workspace ask “What was the Arsenal–Chelsea score?” and “Who scored for Arsenal on 2025-03-16?” | The first asks which fixture. The second identifies missing scorer events. |
| Teach and undo | From the original match row preview a temporary home score of 3. Promote it, replay the project, ask again, check a second project and reverse in the first. | The preview shows 1–0 → 3–0. The second project keeps 1–0. The first returns to 1–0 after reversal. |
| Customize | Give a second person the CSV template in Import. Have them enter a match with a date, distinct teams, scores and source, then preview, import and ask who won. | They can open their source on the new answer without touching code. |
| Fan and memory | In Fans select Liverpool and ask about Everton. Follow up with “What about them?” Switch to Everton and ask about Liverpool. Refresh, select the club and replay its last conversation. | Both fans cite their own perspective. Check date, form, table position and derby evidence separately. Regional phrasing should sound natural. Replay preserves the wording. Record whether the turn used Luna or Offline fan. |
| League expansion | In a separate project use Leagues to select La Liga and a season. Resolve an ambiguous club and resume the batch. Try Serie A or Eredivisie with another project. | Open a published rivalry or stadium edge and inspect the revision and passage. Check the competition, club and season on the evidence. Record provider access or coverage gaps. |
| Wikipedia skill | In a fresh Codex session in the Football-ai directory invoke the example below. Confirm the club and season, review the exceptions and export the job. | Open the stadium citation from Ask, the fan reply and Explore. Check the city-to-monument relationship, the as-of date of squad evidence and any ranking left for review. Reverse the test job and repeat the query. Earlier citation links should still open for audit. |

```text
$wiki-source Barcelona current players, rivals, stadium, city monuments, greatest and worst moments, all-time heroes
```

The seven-topic request can produce gaps. A scoring record can substantiate an achievement. An all-time fan ranking needs its own evidence. Compare provider and Wikipedia squad coverage using the season and observation date shown on each source.

The skill and its release instructions live in the independent wiki-source repository. The consuming application's contract and endpoints are described in [Wikipedia research for a football club](files/research/wiki-source-football.md). The [recovery inventory](files/research/recovery.md) identifies original backend contracts that still lack recovered implementations. For manual feedback record the project, question, expected result, actual result and source ID so another person can replay it.

## Verification on December 4, 2026

The clean-clone run installed the locked Python and Node dependencies, built both React entry points, and reproduced the packaged pack UI byte-for-byte. All six Chromium acceptance tests passed, including the mobile briefing and club-scoped fan replay. The backend suite passed 125 tests. The two optional checks were exercised separately. The live Eredivisie check resolved Ajax and opened pinned Wikipedia evidence. The corpus guard group passed 14 tests using the separately available guard checkout.

The Barcelona trial used provider club 81 in La Liga's 2026 season. The provider listed 32 players. The seven-topic bundle held 34 claims, including 25 matched player names. It published 31 claims and held two player identities and one hero claim for review. Ask, Explore and a live Luna fan turn used the same Camp Nou passage from revision 1388972622. Conversation replay preserved that reference. Reversing the disposable import removed the stadium answer and retained the cited passage for audit. The local manual project named `barcelona-check` holds a published copy.

The standalone workflow also exported three claims about the Sagrada Família without Football-AI. On the saved Premier League table, 15 of 20 clubs match a recovered authored identity. Coventry City, Hull City, Ipswich Town, Leeds United and Sunderland use the fallback fan voice in that snapshot.

## Release 1 physical phone session

Open the supporter programme in a phone browser. Pick Milan, ask about Inter, then ask “Would you take a draw?” Type a draft, open a cited claim with the keyboard visible, and dismiss the source. Record focus, scroll, draft and whether the composer was reachable. Switch to Inter and ask the same questions. Repeat with Liverpool and Everton. Identify which replies used Luna or Offline fan and whether each sounds like the same supporter across turns. Revisit tomorrow and compare the thread and observation time. Give a second person a different CSV match and observe their unaided import at /pack/.

For each human finding record device, browser, action, expected outcome, observed outcome, source or reproduction, and the responsible app or skill.

### December 4 phone pilot

| Observation | Result |
| --- | --- |
| Open the programme on a physical phone | The participant reported seeing **Offline fan**. The phone project received matchday requests with `Asia/Jerusalem`. |
| Switch clubs and ask questions | The server stored two turns each for Milan and Inter under their respective club IDs. Each turn has one source. The participant's observations about the visible club identity, draft, focus and scroll are pending. |
| Use Luna | The pilot initially ran without the provider configuration. After connecting the configured server credential, a new supporter-project turn was saved as `gpt-6-luna`. Earlier turns retain their original mode. |
| Open a citation, assess the voice, and revisit the next day | Awaiting device/browser details, the reopened source, the participant's wording judgment, and the day-two thread and draft observations. |
| Independent CSV import | Awaiting the second participant. Give them the fixture below and the Import screen. Record their completion, any help they needed, and the ID and fields of the source they reopened. |

The CSV pilot uses a fictional scorecard from Harbour Cup programme 17. On 12 September 2026, Harbour City hosted Cedar Vale and won 3–2. Use project `csv-pilot` for the importer and `supporter-pilot` for the returning supporter.
