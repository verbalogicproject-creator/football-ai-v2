import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import KnowledgeGraph, {type Trace} from "./KnowledgeGraph";
import FanChat from "./FanChat";
import LeagueImport from "./LeagueImport";
import { Verification, useProjectVerification } from "./Verification";
import { BulletinDetails, EvidenceDates, type Bulletin } from "../components/Chat/EvidenceMetadata";
import "@xyflow/react/dist/style.css";
import "./pack.css";
import {
  MatchBriefing,
  type Briefing,
  type BriefingContext,
  type Fact,
} from "./MatchBriefing";

interface Edge {
  source: string;
  target: string;
  relation: string;
  ref: string;
  field: string;
}
interface Draft {
  seq: number;
  previous: string;
  preview: string;
  status: string;
  reason: string;
  evidence: string;
}
interface State {
  feedStatus: Record<
    string,
    {
      checked: string | null;
      error: string | null;
      season?: string;
      records: number;
    }
  >;
  conflicts: { local: string; provider: string; matchId: number }[];

  coverage: { count: number; first: string; last: string };
  pack: { starter: string };
  graph: { nodes: Record<string, string>; edges: Edge[] };
  drafts: Draft[];
}
interface Answer {
  context?: BriefingContext | null;
  briefing?: Briefing;
  choices?: { label: string; question: string }[];

  followup?: string;
  status: string;
  text: string;
  refs: string[];
  labels: Record<string, string>;
}
interface Evidence {
  provider?: boolean;
  fetched?: string;
  matchId?: number;
  citation?: {
    title: string;
    section: string;
    passage: string;
    url: string;
    attribution: string;
    checked?: string;
    revision?: number;
    publisher?: string;
    published?: string;
    official_refs?: string[];
  };

  ref: string;
  table: string;
  original: Record<string, unknown>;
  effective: Record<string, unknown>;
  corrections: Draft[];
  bulletins?: Bulletin[];
}

function fixtureScore(row: Record<string, unknown>) {
  return `${row.home_team} ${row.ft_home}–${row.ft_away} ${row.away_team}`;
}

function Archive({ project }: { project: string }) {
  const api = "/api/projects/" + encodeURIComponent(project);
  const verification = useProjectVerification(api);
  const [state, setState] = useState<State>();
  const [tab, setTab] = useState("Ask");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [selection, setSelection] = useState<string>();
  const [submitted, setSubmitted] = useState("");
  const [response, setResponse] = useState<Answer>();
  const [turns, setTurns] = useState<{ question: string; answer: Answer }[]>(
    [],
  );
  const [context, setContext] = useState<BriefingContext | null>(null);
  const [stream, setStream] = useState(true);
  const [source, setSource] = useState<Evidence>();
  const [highlight, setHighlight] = useState("");
  const [trace, setTrace] = useState<Trace>();
  const [csv, setCsv] = useState("");
  const [preview, setPreview] = useState<string[]>();
  const [notice, setNotice] = useState("");
  async function request(path = "", body?: unknown) {
    const r = await fetch(
      api + path,
      body === undefined
        ? {}
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
    );
    if (!r.ok) {
      const data = await r.json();
      throw Error(
        typeof data.detail === "string" ? data.detail : "Invalid input",
      );
    }
    return r;
  }
  async function load() {
    setState(await (await request()).json());
  }
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void run(load);
  }, [api]);
  async function ask(question: string, selected?: string) {
    setSource(undefined);
    if (response && response.status)
      setTurns((items) => [
        ...items,
        { question: submitted, answer: response },
      ]);
    setResponse(undefined);
    setQ(question);
    setSubmitted(question);
    setSelection(selected);
    const r = await request("/ask", { question, selected, stream, context });
    function finish(item: Answer) {
      setContext(item.context ?? null);
      setResponse(item);
    }
    if (!stream) {
      finish(await r.json());
      return;
    }
    if (!r.body) throw Error("Missing answer stream");
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop()!;
      for (const line of lines) {
        const item = JSON.parse(line);
        if (item.refs) finish(item);
        else setResponse({ ...item, refs: [], labels: {} });
      }
    }
  }
  async function inspect(ref: string, field = "") {
    setSource(await (await request("/source/" + encodeURIComponent(ref))).json());
    setHighlight(field);
  }
  async function sync(path: string) {
    const report: Record<string, string> = await (
      await request(path, {})
    ).json();
    await load();
    setNotice(
      Object.entries(report)
        .map(([resource, status]) => resource + ": " + status)
        .join(" · "),
    );
    if (response?.status)
      setTurns((items) => [
        ...items,
        { question: submitted, answer: response },
      ]);
    setContext(null);
    setResponse(undefined);
  }
  function resetConversation() {
    setTurns([]);
    setContext(null);
    setResponse(undefined);
    setSubmitted("");
    setQ("");
    setSource(undefined);
  }
  async function updated() {
    await load();
    setResponse(undefined);
    setSource(undefined);
  }
  const visibleFacts = new Map<string, Fact>();
  const factLabels: Record<string, string> = {};
  if (response?.briefing && context) {
    const matching: Answer[] = [];
    for (const { answer } of [...turns].reverse()) {
      const c = answer.context;
      if (
        !c ||
        c.fixture !== context.fixture ||
        c.focus !== context.focus ||
        c.opponent !== context.opponent ||
        JSON.stringify(c.versions) !== JSON.stringify(context.versions)
      )
        break;
      matching.unshift(answer);
    }
    for (const answer of [...matching, response]) {
      Object.assign(factLabels, answer.labels);
      for (const f of answer.briefing?.facts ?? [])
        visibleFacts.set(f.label + f.refs.join("-"), f);
    }
  }
  function explore(t: Trace) {
    setTrace(t);
    setTab("Explore");
    setSource(undefined);
  }
  return (
    <main>
      <header>
        <span>FOOTBALL / MATCH ARCHIVE</span>
        <h1>Match evidence</h1>
        <p>
          Project <b>{project}</b>
        </p>
      </header>
      <nav aria-label="Match evidence views">
        {["Ask", "Fans", "Explore", "Leagues", "Import", "Corrections", ...(verification ? ["Verification"] : [])].map((t) => (
          <button
            key={t}
            aria-pressed={tab === t}
            onClick={() => {
              setTab(t);
              if (t === "Explore") {setTrace(undefined); void run(load);}
              setSource(undefined);
              setError("");
              setNotice("");
            }}
          >
            {t}
          </button>
        ))}
      </nav>
      {tab === "Verification" && verification && <Verification verification={verification} />}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {state && (
        <fieldset disabled={busy}>
          {tab === "Fans" && <FanChat project={project} inspect={ref=>void run(()=>inspect(ref))} explore={explore}/>}
          {tab === "Leagues" && <LeagueImport project={project}/>}
          {tab === "Ask" && (
            <section>
              <h2>Ask about clubs and matches</h2>
              <button onClick={() => run(() => sync("/sync"))}>
                Sync Premier League
              </button>
              {state.feedStatus.matches?.checked && (
                <p>Football data provided by football-data.org.</p>
              )}
              {Object.entries(state.feedStatus)
                .filter(([k]) => !k.startsWith("detail-"))
                .map(([k, v]) => (
                  <p key={k}>
                    {k} ·{" "}
                    {v.checked ? "checked " + v.checked : "awaiting first sync"}{" "}
                    {v.season &&
                      ` · season from ${v.season} · ${v.records} records `}{" "}
                    {v.error}
                  </p>
                ))}
              {state.conflicts.map((c) => (
                <p key={c.provider}>
                  Possible fixture overlap ·{" "}
                  <button onClick={() => run(() => inspect(c.local))}>
                    Local source
                  </button>
                  <button onClick={() => run(() => inspect(c.provider))}>
                    Provider source
                  </button>
                  {(["same", "distinct"] as const).map((decision) => (
                    <button
                      key={decision}
                      onClick={() =>
                        run(async () => {
                          await request("/overlaps", {
                            local: c.local,
                            provider: c.provider,
                            decision,
                          });
                          await updated();
                        })
                      }
                    >
                      {decision === "same"
                        ? "Same fixture · use project score"
                        : "Separate fixtures"}
                    </button>
                  ))}
                </p>
              ))}
              {state.feedStatus.matches?.checked && (
                <details>
                  <summary>Premier League example questions</summary>{" "}
                  {[
                    "Who do Arsenal play next, and where are both clubs in the table?",
                    "How many points did Chelsea take from their last five Premier League matches?",
                    "What happened in the last two Arsenal–Chelsea meetings we have?",
                    "Who leads the Premier League scoring table, and by how many goals?",
                    "Did the league’s leading scorer score in their club’s last match?",
                  ].map((example) => (
                    <button
                      key={example}
                      onClick={() => run(() => ask(example))}
                    >
                      {example}
                    </button>
                  ))}
                </details>
              )}
              <p>
                This project contains {state.coverage.count} fixtures,{" "}
                {state.coverage.first} to {state.coverage.last}.
              </p>
              <button
                className="starter"
                onClick={() =>
                  run(() =>
                    ask(
                      state.feedStatus.matches?.checked
                        ? "Who’s next for Arsenal?"
                        : state.pack.starter,
                    ),
                  )
                }
              >
                {state.feedStatus.matches?.checked
                  ? "Who’s next for Arsenal?"
                  : state.pack.starter}
              </button>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(() => ask(q));
                }}
              >
                <label>
                  Your question
                  <input
                    value={q}
                    required
                    onChange={(e) => setQ(e.target.value)}
                  />
                </label>
                <button>Ask question</button>
              </form>
              <label>
                <input
                  type="checkbox"
                  checked={stream}
                  onChange={(e) => setStream(e.target.checked)}
                />{" "}
                Stream answer
              </label>
              {response && (
                <article aria-live="polite">
                  {response.briefing ? (
                    <MatchBriefing
                      briefing={response.briefing}
                      facts={[...visibleFacts.values()]}
                      labels={factLabels}
                      hasPair={!!response.context?.opponent}
                      inspect={(ref) => void run(() => inspect(ref))}
                      follow={(question) => void run(() => ask(question))}
                    />
                  ) : (
                    <h3>{response.text}</h3>
                  )}
                  {response.refs.length > 0 && response.status !== "clarification_needed" &&
                    <button onClick={()=>explore({question:submitted, claims:response.briefing?.facts.map(f=>({text:f.label+" · "+f.value,refs:f.refs})) ??
                      [{text:response.text,refs:response.refs}]})}>Explore answer evidence</button>}
                  {response.choices?.map((choice) => (
                    <button
                      key={choice.label}
                      onClick={() => run(() => ask(choice.question))}
                    >
                      {choice.label}
                    </button>
                  ))}
                  {response.followup && (
                    <button onClick={() => run(() => ask(response.followup!))}>
                      Use stored fixtures
                    </button>
                  )}
                  {!response.briefing &&
                    response.refs.map((ref) => (
                      <button
                        key={ref}
                        onClick={() =>
                          run(() =>
                            response.status === "clarification_needed"
                              ? ask(submitted, ref)
                              : inspect(ref),
                          )
                        }
                      >
                        {response.labels[ref]} · {ref}
                      </button>
                    ))}
                </article>
              )}
              {turns.length > 0 && (
                <details className="brief-history">
                  <summary>Earlier answers ({turns.length})</summary>
                  {turns.map((turn, i) => (
                    <div key={i}>
                      <b>{turn.question}</b>
                      <p>{turn.answer.text}</p>
                      {turn.answer.refs.map((ref) => (
                        <button
                          key={ref}
                          onClick={() => run(() => inspect(ref))}
                        >
                          {turn.answer.labels[ref] ?? ref}
                        </button>
                      ))}
                    </div>
                  ))}
                </details>
              )}
              {(response || turns.length > 0) && (
                <button onClick={resetConversation}>New conversation</button>
              )}
            </section>
          )}
          {tab === "Explore" && <KnowledgeGraph knowledge={state.graph} trace={trace} inspect={(ref,field)=>void run(()=>inspect(ref,field))}/>}
          {source && (
            <article>
              <h2>
                Source · {source.table} / {source.ref}
              </h2>
              <EvidenceDates published={source.citation?.published} checked={source.citation?.checked} fetched={source.fetched} />
              {source.bulletins && source.bulletins.length > 0 && (
                <BulletinDetails bulletins={source.bulletins} inspect={(ref) => void run(() => inspect(ref))} />
              )}
              {source.citation ? (
                <>
                  <h3><a href={source.citation.url} target="_blank" rel="noreferrer">{source.citation.title}</a></h3>
                  <p>{source.citation.publisher || source.citation.section}{source.citation.revision && ` · Revision ${source.citation.revision}`}</p>
                  <blockquote>{source.citation.passage}</blockquote>
                  {source.citation.attribution && <p>{source.citation.attribution}</p>}
                  {source.citation.official_refs?.map((url, index) => (
                    <p key={url}><a href={url} target="_blank" rel="noreferrer">Official reference {index + 1}</a></p>
                  ))}
                  <details>
                    <summary>Evidence record</summary>
                    <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(source.original, null, 2)}</pre>
                  </details>
                </>
              ) : source.provider ? (
                <>
                  {source.matchId && (
                    <button
                      onClick={() =>
                        run(async () => {
                          const mid = source.matchId!;
                          await sync("/matches/" + mid + "/details");
                          const detail = await (
                            await request("/matches/" + mid + "/saved-details")
                          ).json();
                          if (detail.ref) await inspect(detail.ref);
                        })
                      }
                    >
                      Fetch match details
                    </button>
                  )}
                  <pre
                    style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
                  >
                    {JSON.stringify(source.original, null, 2)}
                  </pre>
                </>
              ) : (
                <>
                  {source.corrections.length > 0 && <p>Corrected in this project</p>}
                  <dl>
                    <div>
                      <dt>Original score</dt>
                      <dd>{fixtureScore(source.original)}</dd>
                    </div>
                    <div>
                      <dt>Current project score</dt>
                      <dd>{fixtureScore(source.effective)}</dd>
                    </div>
                    {source.corrections.map((d) => (
                      <div key={d.seq}>
                        <dt>Supporting evidence</dt>
                        <dd>
                          {d.evidence} · {d.reason}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  <dl>
                    {Object.entries(source.original).map(([k, v]) => (
                      <div key={k} className={k === highlight ? "marked" : ""}>
                        <dt>{k}</dt>
                        <dd>{String(v ?? "—")}</dd>
                      </div>
                    ))}
                  </dl>
                  <details key={source.ref}>
                    <summary>Correct this score</summary>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const data = Object.fromEntries(
                          new FormData(e.currentTarget),
                        );
                        void run(async () => {
                          await request("/drafts", {
                            ...data,
                            value: Number(data.value),
                            ref: source.ref,
                            question:
                              tab === "Ask" && response?.status === "answered"
                                ? submitted
                                : undefined,
                            selected: selection,
                          });
                          await load();
                          setTab("Corrections");
                          setSource(undefined);
                        });
                      }}
                    >
                      <label>
                        Score field
                        <select name="field">
                          <option>ft_home</option>
                          <option>ft_away</option>
                        </select>
                      </label>
                      <label>
                        New score
                        <input required type="number" min="0" name="value" />
                      </label>
                      <label>
                        Reason
                        <input required name="reason" />
                      </label>
                      <label>
                        Supporting evidence
                        <input required name="evidence" />
                      </label>
                      <button>Save and preview</button>
                    </form>
                  </details>
                </>
              )}
            </article>
          )}
          {tab === "Import" && (
            <section>
              <h2>Import matches</h2>
              <a href="/api/template.csv" download>
                Download CSV template
              </a>
              <label>
                Match CSV
                <input
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    setPreview(undefined);
                    setCsv("");
                    if (file) void run(async () => setCsv(await file.text()));
                  }}
                />
              </label>
              <button
                disabled={!csv}
                onClick={() =>
                  run(async () => {
                    const data = await (
                      await request("/imports", { csv })
                    ).json();
                    setPreview(
                      data.map((x: { row: object }) =>
                        Object.values(x.row).join(" · "),
                      ),
                    );
                  })
                }
              >
                Preview import
              </button>
              {preview && (
                <article>
                  {preview.map((s) => (
                    <p key={s}>{s}</p>
                  ))}
                  <button
                    onClick={() =>
                      run(async () => {
                        await request("/imports", { csv, commit: true });
                        await updated();
                        setPreview(undefined);
                        setCsv("");
                        setNotice("Matches imported into " + project);
                      })
                    }
                  >
                    Import matches
                  </button>
                </article>
              )}
            </section>
          )}
          {tab === "Corrections" && (
            <section>
              <h2>Project corrections</h2>
              <button
                onClick={() =>
                  run(async () => {
                    await updated();
                    setNotice("Replayed project from its saved changes.");
                  })
                }
              >
                Replay project
              </button>
              {!state.drafts.length && (
                <p>Open a fixture source to save a correction.</p>
              )}
              {state.drafts.map((d) => (
                <article key={d.seq}>
                  <b>{d.status}</b>
                  <h3>
                    {d.previous} → {d.preview}
                  </h3>
                  <p>
                    {d.reason} · {d.evidence}
                  </p>
                  {d.status !== "reversed" && (
                    <button
                      onClick={() =>
                        run(async () => {
                          await request(
                            "/drafts/" +
                              d.seq +
                              "/" +
                              (d.status === "draft" ? "promote" : "reverse"),
                            {},
                          );
                          await updated();
                        })
                      }
                    >
                      {d.status === "draft" ? "Promote" : "Reverse"}
                    </button>
                  )}
                </article>
              ))}
            </section>
          )}
        </fieldset>
      )}
    </main>
  );
}
function App() {
  const [project, setProject] = useState(new URLSearchParams(location.search).get("project") || "default");
  return (
    <>
      <a href={"/chat?project="+encodeURIComponent(project)}>Supporter chat</a>
      <Archive key={project} project={project} />
      <footer>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setProject(String(new FormData(e.currentTarget).get("project")));
          }}
        >
          <label>
            Workspace project
            <input
              name="project"
              required
              pattern="[A-Za-z0-9_\-]{1,64}"
              defaultValue={project}
            />
          </label>
          <button>Open project</button>
        </form>
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
