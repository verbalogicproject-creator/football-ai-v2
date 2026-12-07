# Wikipedia research for a football club

Resolve a club with its football-data.org competition code and season start year. Use the full provider name or its numeric club ID. Inspect the Wikipedia identity and the provider match together before confirming a mapping, especially for names shared by teams, cities, or clubs with several squads. Keep the project, competition, start year, and numeric club ID in the bundle destination.

| Topic | Evidence to collect |
| --- | --- |
| `players` | Named player relationships with a club and their documented dates. Use the verified season-scoped provider squad for membership queries. A provider squad records players listed during the season, which can include people who later departed. |
| `rivals` | Named opponents where the cited passage directly identifies a rivalry. Keep the rival club's identity distinct from a derby's name or a notable match. |
| `stadium` | Named home grounds, dated relocations, and explicitly stated stadium details. Preserve the time scope when a club has used multiple grounds. |
| `landmarks` | A named place with an explicitly documented relationship to the club, its ground, or supporter culture. Record the relationship and its direction. |
| `great_moments` | Dated results, titles, promotions, or other events with directly supported details. |
| `worst_moments` | Dated losses, relegations, or other setbacks. Send value judgments and disputed accounts to review. |
| `heroes` | Named people with documented contributions. Record activities and achievements. Send unsupported rankings or labels to review. |

Use a Wikidata QID or the language-specific Wikipedia page ID for each entity. Cite the article title, numbered revision, section, supporting passage, permanent link, attribution, and UTC check time. Give claim relationships explicit subject and object IDs whenever both ends identify entities. Save a gap when the source or identity is ambiguous, and use review for claims that need a human decision.

## Football-AI adapter

The local project endpoint uses `/api/projects/{project}/wiki-bundles`.

- `POST /resolve-club` verifies a single club and returns `destination`, the season-scoped provider URL, and a saved `squad` when available. The request accepts `competition`, `season`, and either `club_name` or `club_id`. Set `include_squad` to request a squad when the roster is already saved, and set `refresh` to check the provider again. After explicitly confirming the Wikipedia subject, provide `subject: {id, label}` with `confirm_subject: true` to record that mapping.
- `POST` to the collection saves the version 1 bundle. Posting the same job again returns the saved state. Import uses saved project membership and performs no network requests.
- `GET` on the collection returns bundle summaries. `GET /{job_id}` returns the evidence, claim indices, and effective review statuses.
- `POST /{job_id}/review` records a decision for an original review claim. Send `index` and `decision`, where the decision is `accept` or `reject`.
- `POST /{job_id}/undo` removes that bundle from published results. Earlier evidence links remain available for audit.
- `GET /knowledge` returns offline knowledge, optionally filtered by `club_id`, `competition`, and `season`. Published claims carry project source references used by Explore and fan chat.

The Ask tab answers named-club questions about saved squads, people, stadiums, rivalries, moments, and landmarks. Include the season start year for a historical squad. Open a source from Ask, Explore, or fan chat to inspect its saved passage and permanent link.

Scope verification makes a football-data.org request when needed. League and season membership, an available squad, and the observation time come from that scoped response. [football-data.org API policies](https://docs.football-data.org/general/v4/policies.html)

For plain-text rivals, first verify that the passage attributes a rivalry to the subject club. Resolve each opponent against the season roster using stable provider identity, verified aliases and article titles. Milan’s revision 1389112488 uses “Inter” for provider club 108. A shared alias stays in review. In a mixed list, publish each unambiguous target and name each outstanding target. Inspect the resulting graph endpoints and open the revision before reversing the disposable import.

## Supporter history

Schema 2 can carry primary sources and named historical fixtures or traditions. Bind the bundle destination to the verified provider club. Chat selects historical claims by numeric club ID across seasons. Keep the time of the story in `valid_at`. Include it on each historical claim. Project publications take precedence over the bundled edition for the same entity and predicate. Review and undo still operate on project job IDs.

| Topic | Predicates and entities |
| --- | --- |
| legends | Use a named player as subject for `contribution` and `memory`. Each value is a conversational detail with its own exact source. |
| wins, defeats | Use a stable fixture subject, a dated `match_result` with opponent, score and consequence, and a `match_date` claim when the date needs another passage. Both teams share the fixture ID. |
| appearances | `played_in` links the player to the fixture. Cite explicit on-field action in the dated match report. A manager, spectator or preview mention cannot establish participation. |
| traditions | A named subject carries `chant` or `tradition` plus `occasion`. Describe what supporters do. Attribute a witness’s memory and preserve its era. |
| records | A `record_margin` claim needs an explicit ranking in the source and coverage of the requested period. The pilot's shortlist supports personal favourites. |

Packaged editions are portable wiki-source exports in `packs/football/history-CLUB_ID.json`. Their immutable job ID and claim index identify the passage. Project refreshes use a new job ID. An old conversation keeps its stored wording, voice mode and source references.

## Serie A, La Liga and Eredivisie research editions

The 2026–27 inputs under `files/research/europe` use competition codes `SA`, `PD` and `DED`. The football-data.org teams observation fixes edition membership. Each provider ID maps to one reviewed Wikidata entity, a Wikidata revision and numbered English and local-language Wikipedia revisions. Names and aliases can overlap across clubs. The compiler checks the page IDs, revisions and the entity's language-specific sitelinks before combining evidence.

Install the adjacent wiki-source checkout in the serving environment after updating it. From the Football-AI directory, this example rebuilds the full Italian research archive.

```sh
python scripts/research-league.py SA --season 2026 --languages en,it --roster files/research/europe/observations/SA-teams.json --crosswalk files/research/europe/SA-identities.json --sources files/research/europe/SA-sources.json --edition pilot-2026-27 --state .runtime/europe-wiki --max-pages 1 --output files/research/europe/research-SA.json.gz --archive-output files/research/europe/archive-SA.json.gz
```

Use `en,es` for PD and `en,nl` for DED. Repeat `--pilot-club` to produce a separate subset from the same roster. The research edition contains extracted questions, passages and explicit gaps. The archive contains the original paragraphs with stable passage IDs, source language, section, revision, URL, observation time and attribution. Workers read the saved archives offline. Release qualification is a separate step.

Each archive selector in `CODE-sources.json` identifies a reviewed exact excerpt, approved publisher host and full document digest. OpenFootball selectors bind a game by date, home team and away team inside a file at a full Git commit. The source preserves the exact result record, including provider spelling and score fields. The compiler checks saved captures before issuing network requests. Workers using the same state directory share a SQLite cache, request spacing and provider cooldowns. A changed document digest or mismatched club identity stops publication and preserves the previous output.
