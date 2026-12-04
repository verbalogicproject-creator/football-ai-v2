import { useEffect, useRef, useState } from "react";
import "./league-import.css";

interface Competition {
  code: string;
  name: string;
}

interface Article {
  title: string;
  qid: string;
  revision: number;
  url: string;
  description?: string;
}

interface Claim {
  ref: string;
  text: string;
  source: Article & {
    section: string;
    attribution: string;
    passage: string;
    official_refs: string[];
  };
}

interface Issue {
  id: string;
  reason: string;
  candidates: Article[];
  proposal?: Claim;
  options?: Claim[];
}

interface Member {
  club: { id: number; name: string };
  article: Article | null;
  status: "pending" | "complete" | "error" | "review";
  error: string | null;
  issues: Issue[];
  claims: Claim[];
}

interface Batch {
  id: number;
  competition: Competition;
  season: { year: number; start: string; end?: string };
  created: string;
  reversed: string | null;
  provider_url: string;
  current: boolean;
  total: number;
  pending: number;
  failed: number;
  fetched: number;
  unmapped: number;
}

type BatchDetail = Batch & { clubs: Member[] };
type ImportIndex = { competitions: Competition[]; batches: Batch[] };

const now = new Date();
const currentSeason = now.getUTCFullYear() - (now.getUTCMonth() < 6 ? 1 : 0);

async function request<T>(endpoint: string, signal?: AbortSignal, body?: object): Promise<T> {
  const response = await fetch(endpoint, {
    signal,
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(typeof problem?.detail === "string" ? problem.detail : "The league import request could not be completed.");
  }
  return response.json();
}

function Source({ claim, showPassage = true }: { claim: Claim; showPassage?: boolean }) {
  const { source } = claim;
  return (
    <div className="league-source">
      {showPassage && <blockquote>{source.passage}</blockquote>}
      <small>
        {source.section} · {source.attribution} ·{" "}
        <a href={source.url} target="_blank" rel="noreferrer">
          Revision {source.revision}
        </a>
      </small>
      {source.official_refs.map((url, index) => (
        <small key={url}>
          <a href={url} target="_blank" rel="noreferrer">Official reference {index + 1}</a>
        </small>
      ))}
    </div>
  );
}

function Exception({ issue, decide }: { issue: Issue; decide?: (selection: string) => void }) {
  return (
    <div className="league-exception">
      <strong>{issue.reason}</strong>
      {issue.proposal && !issue.options && <Source claim={issue.proposal} />}
      {issue.candidates.map((page) => (
        <div key={page.qid} className="league-candidate">
          <a href={page.url} target="_blank" rel="noreferrer">{page.title}</a>
          {page.description && <small>{page.description}</small>}
          {decide && <button onClick={() => decide(page.qid)}>Use {page.title}</button>}
        </div>
      ))}
      {issue.options?.map((option) => (
        <div key={option.ref} className="league-candidate">
          <b>{option.text}</b>
          <Source claim={option} />
          {decide && <button onClick={() => decide(option.ref)}>Use this value</button>}
        </div>
      ))}
      {decide && <button onClick={() => decide("dismiss")}>Dismiss exception</button>}
    </div>
  );
}

export default function LeagueImport({ project }: { project: string }) {
  const endpoint = `/api/projects/${encodeURIComponent(project)}/league-imports`;
  const [catalogue, setCatalogue] = useState<ImportIndex>();
  const [batch, setBatch] = useState<BatchDetail>();
  const [competition, setCompetition] = useState("PL");
  const [custom, setCustom] = useState("");
  const [season, setSeason] = useState(String(currentSeason));
  const [busy, setBusy] = useState(false);
  const [advancing, setAdvancing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const operation = useRef<AbortController | null>(null);
  const paused = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setCatalogue(undefined);
    setBatch(undefined);
    setError("");
    setNotice("");
    setBusy(false);
    setAdvancing(false);
    async function load() {
      try {
        const saved = await request<ImportIndex>(endpoint, controller.signal);
        setCatalogue(saved);
        const current = saved.batches.find((item) => item.current);
        if (current) setBatch(await request<BatchDetail>(`${endpoint}/${current.id}`, controller.signal));
      } catch (problem) {
        if (!controller.signal.aborted) setError(String((problem as Error).message));
      }
    }
    void load();
    return () => {
      controller.abort();
      operation.current?.abort();
    };
  }, [endpoint]);

  async function run(work: (signal: AbortSignal) => Promise<void>) {
    if (operation.current && !operation.current.signal.aborted) return;
    const controller = new AbortController();
    operation.current = controller;
    paused.current = false;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await work(controller.signal);
    } catch (problem) {
      if (!controller.signal.aborted) setError(String((problem as Error).message));
    } finally {
      if (operation.current === controller) {
        operation.current = null;
        if (!controller.signal.aborted) {
          setBusy(false);
          setAdvancing(false);
        }
      }
    }
  }

  async function advance(initial: BatchDetail, signal: AbortSignal) {
    let next = initial;
    setBatch(next);
    setAdvancing(next.pending > 0);
    while (next.pending > 0 && !paused.current && !signal.aborted) {
      next = await request<BatchDetail>(`${endpoint}/${next.id}/advance`, signal, {});
      setBatch(next);
    }
    if (!signal.aborted) {
      setAdvancing(false);
      setNotice(next.pending ? "Import paused. Progress is saved." : "Import progress saved.");
      setCatalogue(await request<ImportIndex>(endpoint, signal));
    }
  }

  function start(code: string, year: number, refresh = false) {
    void run(async (signal) => {
      const initial = await request<BatchDetail>(endpoint, signal, { competition: code, season: year, refresh });
      await advance(initial, signal);
    });
  }

  function open(id: number) {
    void run(async (signal) => {
      setBatch(await request<BatchDetail>(`${endpoint}/${id}`, signal));
    });
  }

  function review(member: Member, issue: Issue, selection: string) {
    if (!batch) return;
    void run(async (signal) => {
      const next = await request<BatchDetail>(
        `${endpoint}/${batch.id}/reviews/${member.club.id}/${issue.id}`,
        signal,
        { selection },
      );
      if (issue.candidates.some((page) => page.qid === selection)) {
        await advance(next, signal);
      } else {
        setBatch(next);
        setNotice("Review saved.");
      }
    });
  }

  const clubsWithIssues = batch?.clubs.filter((member) => member.issues.length > 0 || member.error) ?? [];
  const issueCount = clubsWithIssues.reduce((count, member) => count + member.issues.length + Number(!!member.error), 0);

  return (
    <section className="league-panel" aria-labelledby="league-import-heading">
      <h2 id="league-import-heading">Add league</h2>
      <p>Import the clubs in a season and save knowledge from their Wikipedia articles.</p>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!catalogue && !error && <p role="status">Loading saved league imports…</p>}
      {catalogue && (
        <form
          className="league-form"
          onSubmit={(event) => {
            event.preventDefault();
            start(competition === "other" ? custom.trim().toUpperCase() : competition, Number(season));
          }}
        >
          <label>
            Competition
            <select value={competition} onChange={(event) => setCompetition(event.target.value)} disabled={busy}>
              {catalogue.competitions.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}
              <option value="other">Other competition</option>
            </select>
          </label>
          {competition === "other" && (
            <label>
              Football-data.org competition code
              <input
                value={custom}
                onChange={(event) => setCustom(event.target.value)}
                required
                disabled={busy}
                pattern="[A-Za-z][A-Za-z0-9]{1,3}"
                maxLength={4}
              />
            </label>
          )}
          <label>
            Season start year
            <input type="number" value={season} onChange={(event) => setSeason(event.target.value)} min={1900} max={9999} required disabled={busy} />
          </label>
          <button disabled={busy}>Import league</button>
        </form>
      )}
      {catalogue && catalogue.batches.length > 0 && (
        <label>
          Saved batches
          <select value={batch?.id ?? ""} onChange={(event) => open(Number(event.target.value))} disabled={busy}>
            <option value="" disabled>Choose a batch</option>
            {catalogue.batches.map((item) => (
              <option key={item.id} value={item.id}>
                {item.competition.name} · {item.season.year} · Batch {item.id}{item.reversed ? " · Reversed" : ""}
              </option>
            ))}
          </select>
        </label>
      )}
      {batch && (
        <article className="league-batch">
          <div className="league-batch-title">
            <div>
              <h3>{batch.competition.name} · {batch.season.year}</h3>
              <p>Batch {batch.id} · <time dateTime={batch.created}>{batch.created.slice(0, 10)}</time></p>
            </div>
            <a href={batch.provider_url} target="_blank" rel="noreferrer">Provider roster</a>
          </div>
          {batch.reversed ? <p>This batch was reversed.</p> : (
            <>
              <div className="league-progress">
                <progress max={batch.total} value={batch.total - batch.pending} aria-label="Clubs checked" />
                <span>{batch.total - batch.pending} of {batch.total} clubs checked</span>
                <span>{batch.fetched} Wikipedia articles fetched</span>
                {batch.failed > 0 && <span>{batch.failed} fetch failures</span>}
              </div>
              <div className="league-actions">
                {advancing && <button onClick={() => { paused.current = true; setAdvancing(false); }}>Pause import</button>}
                {batch.current && batch.pending > 0 && !advancing && <button disabled={busy} onClick={() => void run((signal) => advance(batch, signal))}>Resume import</button>}
                {batch.current && batch.failed > 0 && (
                  <button disabled={busy} onClick={() => void run(async (signal) => {
                    const next = await request<BatchDetail>(`${endpoint}/${batch.id}/retry`, signal, {});
                    await advance(next, signal);
                  })}>Retry failed clubs</button>
                )}
                {batch.current && batch.pending === 0 && (
                  <button disabled={busy} onClick={() => start(batch.competition.code, batch.season.year, true)}>Refresh roster and Wikipedia</button>
                )}
                <button disabled={busy} onClick={() => void run(async (signal) => {
                  setBatch(await request<BatchDetail>(`${endpoint}/${batch.id}/reverse`, signal, {}));
                  setCatalogue(await request<ImportIndex>(endpoint, signal));
                  setNotice("Batch reversed.");
                })}>Reverse batch {batch.id}</button>
              </div>
              <h4>Review exceptions{issueCount > 0 && ` (${issueCount})`}</h4>
              {issueCount === 0 && <p>{batch.pending ? "Exceptions will appear as clubs are checked." : "No open exceptions."}</p>}
              {clubsWithIssues.map((member) => (
                <details key={member.club.id} className="league-member">
                  <summary>{member.club.name} · {member.issues.length + Number(!!member.error)} to review</summary>
                  {member.error && <p>{member.error}</p>}
                  <fieldset disabled={busy}>
                    {member.issues.map((issue) => <Exception key={issue.id} issue={issue} decide={batch.current ? (selection) => review(member, issue, selection) : undefined} />)}
                  </fieldset>
                </details>
              ))}
              <details className="league-member">
                <summary>Season roster and published knowledge</summary>
                {batch.clubs.map((member) => (
                  <details key={member.club.id} className="league-member">
                    <summary>{member.club.name} · {member.claims.length} accepted claims</summary>
                    {member.article && <p><a href={member.article.url} target="_blank" rel="noreferrer">{member.article.title}</a> · {member.article.qid}</p>}
                    {member.claims.map((claim) => (
                      <div key={claim.ref} className="league-candidate">
                        <strong>{claim.text}</strong>
                        <Source claim={claim} showPassage={claim.text !== claim.source.passage} />
                      </div>
                    ))}
                  </details>
                ))}
              </details>
            </>
          )}
        </article>
      )}
    </section>
  );
}
