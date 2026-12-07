# Prova con un tifoso di Serie A

Il moderatore condivide lo schermo con una persona alla volta. Il tifoso sceglie la squadra e formula le domande con parole proprie. Per la seconda sessione scegli un tifoso di un’altra squadra. In almeno una delle due sessioni coinvolgi un tifoso di un club più piccolo.

**Invito da copiare**

> Ti va di provare per 15 minuti il tifoso virtuale della tua squadra? Gli farai qualche domanda in italiano. Mi interessa sapere cosa ti convince, cosa correggeresti e come lo diresti tu. Puoi usare uno pseudonimo.

**Prima della chiamata**

Avvia l’anteprima verificata sul computer del moderatore dalla cartella Football-AI. I due servizi locali usati per il test devono essere attivi, BGE-M3 sulla porta 18051 e BGE reranker v2-m3 sulla 18049. Sostituisci il percorso con quello della versione da provare, se diverso.

```powershell
.runtime/sqlite-qa/Scripts/python scripts/preview-serie-a-review.py release/europe/staging/SA/gemini-qualification
```

Apri nel browser l’indirizzo stampato e condividi la finestra. La conversazione usa i risultati e la classifica salvati nella versione in prova. Copia nelle note i due identificativi stampati. Riavvia l’anteprima per la seconda persona.

**Scheda da copiare per ogni partecipante**

| Dato | Da compilare |
|---|---|
| Data e pseudonimo | |
| Squadra seguita dal tifoso e relativo ID football-data | |
| Squadra scelta nell’app e relativo ID football-data | |
| Lingua della conversazione | |
| Il partecipante segue un club più piccolo? | |
| Edition SHA-256 | |
| Independent receipt | |

| Tema | Domanda effettiva | Risposta dell’app | Fonte aperta e riferimento | Giudizio del tifoso e correzione proposta |
|---|---|---|---|---|
| Una rivalità e perché conta | | | | |
| Un giocatore simbolo o una vittoria | | | | |
| L’ultima partita o una notizia presente nell’edizione | | | | |

Alla fine chiedi «Quale risposta cambieresti e come la diresti tu?». Annota le opinioni come tali. Per ogni errore importante indica cosa va verificato, dove si trova la fonte e se il tifoso ha potuto riprovare la risposta corretta. Salva le note prima di chiudere l’anteprima. Il moderatore conserva solo gli scambi che il partecipante accetta di condividere. [Protocollo e formato del verbale](supporter-sessions.md)
