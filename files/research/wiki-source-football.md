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
