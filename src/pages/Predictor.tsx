import { useEffect, useRef, useState, type FormEvent } from "react";
import { Brand } from "@/components/Chat/ClubSelection";
import { ForecastRecord } from "@/components/Chat/ForecastRecord";
import { SourceSheet } from "@/components/Chat/SourceSheet";
import { request, timezone, type Claim, type Forecast, type League } from "@/components/Chat/matchday";
import "./matchday.css";
import "./predictor.css";

interface PredictorTurn {
  question: string;
  facts: Claim[];
  explanation: string;
  conversation_id: string;
  club_id: string | null;
  choices: { id: string; label: string }[];
  forecast: Forecast | null;
  receipt_url: string | null;
}

interface SelectionFixture {
  id: string;
  home: string;
  away: string;
  local_date: string;
  state: string;
}

export function Predictor() {
  const project = new URLSearchParams(window.location.search).get("project") || "default";
  const query = project === "default" ? "" : "?" + new URLSearchParams({ project });
  const api = "/api/projects/" + encodeURIComponent(project);
  const base = api + "/predictor";
  const storage = "football-predictor:" + project;
  const [thread, setThread] = useState(() => sessionStorage.getItem(storage) || "");
  const [turns, setTurns] = useState<PredictorTurn[]>([]);
  const [teams, setTeams] = useState<League[]>([]);
  const [fixtures, setFixtures] = useState<SelectionFixture[]>([]);
  const [club, setClub] = useState("");
  const [fixture, setFixture] = useState("");
  const [message, setMessage] = useState("");
  const [source, setSource] = useState("");
  const [pending, setPending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const init = { signal: controller.signal };
    const saved = sessionStorage.getItem(storage);
    Promise.all([
      request<League[]>(api + "/fans/rosters", init),
      saved ? request<{ turns: PredictorTurn[] }>(base + "/history/" + saved, init) : null,
    ]).then(([rosters, history]) => {
      setTeams(rosters);
      setTurns(history?.turns || []);
    }).catch((err: Error) => {
      if (!controller.signal.aborted) setError(err.message);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [api, base, storage]);

  useEffect(() => {
    if (!club) return;
    const controller = new AbortController();
    const params = new URLSearchParams({ club_id: club, timezone });
    request<SelectionFixture[]>(base + "/fixtures?" + params, { signal: controller.signal })
      .then(setFixtures)
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [base, club]);

  useEffect(() => {
    if (turns.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length]);

  async function send(question: string, fixtureId = fixture, clubId = club) {
    if (!question.trim() || pending || loading) return;
    setPending(true);
    setError("");
    try {
      const turn = await request<PredictorTurn>(base + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: question,
          conversation_id: thread || null,
          club_id: clubId || null,
          fixture_id: fixtureId || null,
          timezone,
        }),
      });
      setThread(turn.conversation_id);
      sessionStorage.setItem(storage, turn.conversation_id);
      setTurns((prior) => [...prior, turn]);
      setMessage("");
      setFixture("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send your question.");
    } finally {
      setPending(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(message || (fixture ? "Show this fixture and its forecast." : ""));
  }

  return (
    <main className="programme predictor">
      <Brand pack={"/pack/" + query} />
      <section className="predictor-heading">
        <h1>Predictor</h1>
        <p>Past results, club form and calculated match forecasts.</p>
      </section>
      <section className="predictor-controls" aria-label="Fixture selection">
        <label>
          Club
          <select value={club} disabled={pending || loading} onChange={(e) => {
            setClub(e.target.value);
            setFixture("");
            setFixtures([]);
          }}>
            <option value="">Name a club in chat</option>
            {teams.map((league) => <optgroup key={league.code} label={league.name}>
              {league.clubs.map((team) => <option value={team.id} key={team.id}>{team.name}</option>)}
            </optgroup>)}
          </select>
        </label>
        <label>
          Fixture
          <select value={fixture} disabled={!fixtures.length || pending} onChange={(e) => setFixture(e.target.value)}>
            <option value="">Choose a fixture</option>
            {fixtures.map((game) => <option key={game.id} value={game.id}>
              {game.local_date} · {game.home} v {game.away}
            </option>)}
          </select>
        </label>
      </section>
      <section className="predictor-log" aria-label="Predictor conversation" aria-busy={pending}>
        {!turns.length && !loading && <div className="predictor-examples">
          {["How has Milan been playing?", "Forecast the next Arsenal match"].map((question) =>
            <button key={question} type="button" disabled={pending} onClick={() => send(question, "", "")}>
              {question}
            </button>)}
        </div>}
        {turns.map((turn, i) => <article className="predictor-turn" key={i}>
          <h2>{turn.question}</h2>
          <div className="predictor-reply">
            {turn.explanation && <p>{turn.explanation}</p>}
            {turn.facts.map((fact, j) => <div key={j}>
              <span>{fact.text}</span>
              {fact.refs.map((ref, n) => <button type="button" className="cited predictor-source" key={ref}
                aria-label={"Open source " + (n + 1) + " for " + fact.text}
                onClick={() => setSource(ref)}>{fact.refs.length > 1 ? n + 1 : "Source"}</button>)}
            </div>)}
            {i === turns.length - 1 && turn.choices.map((choice) => <button key={choice.id} type="button"
              disabled={pending} onClick={() => send(turn.question, choice.id, turn.club_id || "")}>{choice.label}</button>)}
            {turn.forecast && turn.receipt_url && <section className="predictor-forecast" aria-label="Calculated forecast">
              <h3>{turn.forecast.fixture.home} v {turn.forecast.fixture.away}</h3>
              <p>Kickoff {turn.forecast.fixture.local_date} · {turn.forecast.fixture.local_time}</p>
              <ForecastRecord forecast={turn.forecast} clubApi={turn.receipt_url.split("/forecasts/")[0]} inspect={setSource} />
            </section>}
          </div>
        </article>)}
        {pending && <p role="status">Looking up the saved records…</p>}
        <div ref={end} />
      </section>
      {error && <p role="alert">{error}</p>}
      <form className="predictor-form" onSubmit={submit}>
        <label htmlFor="predictor-question">Ask about a match or club</label>
        <div>
          <input id="predictor-question" value={message} maxLength={1500} onChange={e => setMessage(e.target.value)} />
          <button type="submit" disabled={loading || pending || (!message.trim() && !fixture)}>Send</button>
        </div>
      </form>
      {source && <SourceSheet api={api} source={source} onClose={() => setSource("")} />}
    </main>
  );
}
