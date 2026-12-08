# Supporter sessions

Run two sessions for each candidate edition. Invite people who follow different clubs in that league and include a supporter of a smaller club. Record their own club, the persona they tested and which language they used. A participant can use a pseudonym. The programme’s **Club history questions** menu provides examples once a club is selected.

For the Italian review, use the local preview and copy one blank session sheet per participant. [Serie A moderator instructions and session sheet in Italian](scheda-sessione-serie-a.md)

Public supporter groups to approach for volunteers

- Serie A · [Associazione Italiana Milan Clubs](https://www.aimc.eu/sede/) and [Associazione Club Genoani](https://www.fondazionegenoa.com/associazione-club-genoani/)
- La Liga · [Federación de Peñas Sevillistas](https://carnet.fpsevillistas.com/contacto/) and [Santander’s association directory, entry 686](https://www.ayto-santander.es/Asociaciones/Asociaciones%20por%20Domicilio%20social.htm)
- Eredivisie · [Supportersvereniging Ajax](https://www.ajaxlife.nl/ledenservice/contact) and [Supportersvereniging Telstar](https://svtelstar.nl/index.php/meedoen-of-een-vraag/)

| League | Invitation and three prompts |
|---|---|
| Serie A | Ti va di provare il tifoso virtuale della tua squadra? Metti in discussione come racconta una rivalità. Scegli un giocatore simbolo o una vittoria e chiedi perché conta ancora. Poi parla dell’ultima partita o di una notizia recente. Quale risposta cambieresti, e con quali parole? |
| La Liga | ¿Te apetece probar al aficionado virtual de tu club? Pon en duda cómo cuenta una rivalidad. Elige un jugador emblemático o una victoria y pregúntale por qué importa. Después comenta el último partido o una noticia reciente. ¿Qué respuesta cambiarías y cómo la dirías tú? |
| Eredivisie | Wil je de virtuele supporter van jouw club uitproberen? Vraag door over een rivaliteit. Kies een clubicoon of een overwinning en bespreek waarom die belangrijk is. Praat daarna over de laatste wedstrijd of een actueel bericht. Welk antwoord zou je anders formuleren, en hoe? |

For each challenge save the actual question, response, citation and participant’s correction. Record disputed opinions as opinions. Check factual corrections against the source, fix consequential errors and retest the revised edition with the participant.

Save a session record as `release/europe/staging/<code>/supporters.json` with the SHA-256 of the tested edition and an array named `reviews`. Each entry needs `supporter_id`, `club_id` (football-data ID for the supporter’s own club), `sampled_club_id`, `language`, `smaller_club`, `rivalry`, `legend_or_victory`, `current_event`, and `open_consequential_errors`. The three topic fields should contain the participant’s actual exchange and judgment. Record an empty list for open consequential errors only after resolving them. The top-level digest field is `edition_sha256`.

## Sessiebladen voor de volledige Eredivisie

Start de lokale preview met dezelfde Python- en SQLite-versies als bij het kwalificatieonderzoek. Noteer de getoonde editiehash op beide bladen. Sla de ingevulde `supporters.json` op naast de geteste `edition.json`.

```powershell
python scripts/preview-serie-a-review.py .runtime/club-wave-ded-final/candidate --league DED
```

### Sessie A · supporter van AZ

- Pseudoniem en eigen club ·
- Geteste club en editiehash ·
- Rivaliteit · Vraag waarom een rivaal belangrijk is en open de bron.
- Overwinning · Vraag naar de bekerfinale tegen PSV en wat de winst betekende. Controleer of de bron over de bekerfinale gaat.
- Actueel · Vraag naar de laatst bevestigde wedstrijd of de stand op een datum. Controleer de datum van het getoonde bewijs.
- Noteer per vraag het antwoord, de bron en je oordeel. Noteer ook eventuele feitelijke fouten die nog openstaan.

### Sessie B · supporter van Fortuna Sittard

- Pseudoniem en eigen club ·
- Geteste club en editiehash ·
- Rivaliteit · Vraag wat de aangeleverde passages over een derby kunnen bevestigen. Controleer of het antwoord de beperking van die passages duidelijk maakt.
- Overwinning · Vraag welke zege promotie opleverde en open het bewijs voor tegenstander, score en betekenis.
- Actueel · Vraag naar de stand op 5 december 2026. Controleer of de bron bij de gekozen datum hoort.
- Noteer per vraag het antwoord, de bron en je oordeel. Noteer ook eventuele feitelijke fouten die nog openstaan.
