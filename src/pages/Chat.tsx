import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  Send,
} from "lucide-react";
import {
  Brand,
  ClubSelection,
  clubStyle,
  Crest,
} from "@/components/Chat/ClubSelection";
import {
  request,
  timezone,
  sendTurn,
  formatDate,
  type Claim,
  type Club,
  type Context,
  type Fixture,
  type League,
  type Turn,
} from "@/components/Chat/matchday";
import { SourceSheet } from "@/components/Chat/SourceSheet";
import "./matchday.css";

function Claims({
  claims,
  inspect,
}: {
  claims: Claim[];
  inspect: (ref: string) => void;
}) {
  return (
    <>
      {claims.map((c, i) => (
        <div key={i} className="claim">
          {c.refs.length ? (
            <>
              <button className="cited" onClick={() => inspect(c.refs[0])}>
                {c.text} <BookOpen size={13} />
              </button>
              {c.refs.slice(1).map((ref, j) => (
                <button key={ref} onClick={() => inspect(ref)}>
                  Source {j + 2}
                </button>
              ))}
            </>
          ) : (
            c.text
          )}
        </div>
      ))}
    </>
  );
}
function Score({ m, inspect }: { m: Fixture; inspect: (ref: string) => void }) {
  return (
    <button className="scoreline" onClick={() => inspect(m.ref)}>
      <span>{m.home}</span>
      <b>{m.score ? m.score.home + " – " + m.score.away : "v"}</b>
      <span>{m.away}</span>
      <ArrowUpRight size={14} />
    </button>
  );
}
function Thread({
  club,
  api,
  project,
  pack,
  back,
}: {
  club: Club;
  api: string;
  project: string;
  pack: string;
  back: () => void;
}) {
  const [context, setContext] = useState<Context | null>(null);
  const [opening, setOpening] = useState<Claim[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [thread, setThread] = useState<string | null>(null);
  const draftKey = "matchday:draft:" + project + ":" + club.id;
  const [draft, setDraft] = useState(
    () => localStorage.getItem(draftKey) || "",
  );
  const [stream, setStream] = useState(
    () => localStorage.getItem("matchday:stream") !== "false",
  );
  const [busy, setBusy] = useState(false);
  const [partial, setPartial] = useState<Claim[]>([]);
  const [ready, setReady] = useState(false);
  const [source, setSource] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [compact, setCompact] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const clubApi = api + "/fans/" + club.id;
  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    async function refresh() {
      const data = await request<{ context: Context; opening: Claim[] }>(
        clubApi + "/matchday?timezone=" + encodeURIComponent(timezone),
        options,
      );
      setContext(data.context);
      setOpening(data.opening);
    }
    const report = (e: unknown) => {
      if (!controller.signal.aborted) setError(String(e));
    };
    Promise.all([
      refresh(),
      request<{ conversation_id: string | null; turns: Turn[] }>(
        clubApi + "/latest-conversation",
        options,
      ),
    ])
      .then(([, saved]) => {
        setThread(saved.conversation_id);
        setTurns(saved.turns);
        setReady(true);
      })
      .catch(report);
    const update = () => {
      if (document.visibilityState === "visible") refresh().catch(report);
    };
    document.addEventListener("visibilitychange", update);
    const timer = window.setInterval(update, 5 * 60000);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [clubApi]);
  useEffect(() => {
    if (log.current && turns.length)
      log.current.scrollTop = log.current.scrollHeight;
  }, [turns]);
  function edit(value: string) {
    setDraft(value);
    localStorage.setItem(draftKey, value);
  }
  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const question = draft.trim();
    if (!question || busy || !ready) return;
    setError("");
    setBusy(true);
    try {
      const reply = await sendTurn(
        api + "/fans",
        club,
        question,
        thread,
        stream,
        (c) => setPartial((current) => [...current, c]),
      );
      setThread(reply.conversation_id);
      setTurns((t) => [...t, { ...reply, question }]);
      if (reply.context) setContext(reply.context);
      edit("");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
      setPartial([]);
    }
  }
  const m = context?.discussed || context?.featured;
  return (
    <main className="programme thread" style={clubStyle(club)}>
      <Brand pack={pack} />
      <div className="club-head">
        <button onClick={back} disabled={busy} aria-label="Change club">
          <ArrowLeft />
        </button>
        <Crest club={club} />
        <div>
          <p className="kicker">{context?.competition || "Supporter chat"}</p>
          <h1>{club.name}</h1>
        </div>
      </div>
      <div className="chat-layout">
        <section className="conversation" aria-label="Supporter conversation">
          {m && (
            <div className={"fixture-strip" + (compact ? " compact" : "")}>
              <button
                className="strip-label"
                onClick={() => setCompact(!compact)}
                aria-expanded={!compact}
              >
                {m.state} · {formatDate(m.kickoff)} <ChevronDown size={15} />
              </button>
              {!compact && <Score m={m} inspect={setSource} />}
            </div>
          )}
          <div
            className="chat-log"
            ref={log}
            onScroll={(e) => {
              if (e.currentTarget.scrollTop > 55) setCompact(true);
              else if (e.currentTarget.scrollTop === 0) setCompact(false);
            }}
          >
            <article className="fan-message">
              <span className="speaker">{club.short} supporter</span>
              <Claims claims={opening} inspect={setSource} />
            </article>
            {turns.map((turn, i) => (
              <div key={i}>
                <p className="question-bubble">{turn.question}</p>
                <article className="fan-message">
                  <span className="speaker">{club.short} supporter</span>
                  <span className="mode">
                    {turn.mode === "gpt-6-luna"
                      ? "Luna · medium"
                      : turn.mode === "offline"
                        ? "Offline fan"
                        : "Saved reply"}
                  </span>
                  <Claims
                    claims={
                      turn.facts.length
                        ? turn.facts
                        : [{ text: turn.response, refs: [] }]
                    }
                    inspect={setSource}
                  />
                </article>
              </div>
            ))}
            {partial.length > 0 && (
              <article className="fan-message">
                <Claims claims={partial} inspect={setSource} />
              </article>
            )}
            {busy && !partial.length && (
              <p role="status">Your supporter is replying…</p>
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          <form className="composer" onSubmit={ask}>
            <label className="compose-field">
              <textarea
                rows={1}
                aria-label="Message your supporter"
                value={draft}
                maxLength={1500}
                disabled={busy}
                placeholder={"Message the " + club.short + " supporter…"}
                onChange={(e) => edit(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
              />
              <button
                disabled={busy || !ready || !draft.trim()}
                aria-label="Send message"
              >
                <Send size={18} />
              </button>
            </label>
            <div className="compose-meta">
              <label>
                <input
                  type="checkbox"
                  checked={stream}
                  onChange={(e) => {
                    setStream(e.target.checked);
                    localStorage.setItem(
                      "matchday:stream",
                      String(e.target.checked),
                    );
                  }}
                />{" "}
                Stream replies
              </label>
              <span>
                {context &&
                Object.values(context.observations).some(
                  (o) => o.error || o.stale,
                )
                  ? "Saved snapshot · "
                  : ""}
                {context &&
                  "Checked " + formatDate(context.observations.matches.checked)}
              </span>
            </div>
          </form>
        </section>
        {context && (
          <aside className="match-notes">
            <p className="kicker">Matchday programme</p>
            <h2>Club notes</h2>
            {context.last && (
              <section>
                <h3>Last result</h3>
                <Score m={context.last} inspect={setSource} />
              </section>
            )}
            {context.next && (
              <section>
                <h3>Next fixture</h3>
                <Score m={context.next} inspect={setSource} />
                <small>
                  {formatDate(context.next.kickoff)} ·{" "}
                  {context.next.venue || "Venue unconfirmed"}
                </small>
              </section>
            )}
            {[
              ["League position", context.standing],
              ["Home ground", context.ground],
              ["Rivalry", context.rivalries[0]],
            ].map(
              ([title, claim]) =>
                claim && (
                  <section key={String(title)}>
                    <h3>{String(title)}</h3>
                    <Claims claims={[claim as Claim]} inspect={setSource} />
                  </section>
                ),
            )}
            {Object.entries(context.observations).map(([kind, o]) => (
              <small key={kind}>
                {kind} · {o.error ? o.error + " · " : ""}
                {formatDate(o.checked)}
              </small>
            ))}
          </aside>
        )}
      </div>
      {source && (
        <SourceSheet
          key={source}
          api={api}
          source={source}
          onClose={() => setSource(null)}
        />
      )}
    </main>
  );
}
export function Chat() {
  const project =
    new URLSearchParams(location.search).get("project") || "default";
  const api = "/api/projects/" + encodeURIComponent(project);
  const pack = "/pack/?project=" + encodeURIComponent(project);
  const storage = "matchday:last:" + project;
  const [selected, setSelected] = useState<string | null>(() =>
    location.pathname === "/la-liga-chat"
      ? null
      : localStorage.getItem(storage),
  );
  const [code, setCode] = useState(
    () => localStorage.getItem("matchday:league") || "SA",
  );
  const [leagues, setLeagues] = useState<League[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    const ctl = new AbortController();
    request<League[]>(api + "/fans/rosters", { signal: ctl.signal })
      .then(setLeagues)
      .catch((e) => {
        if (!ctl.signal.aborted) setError(String(e));
      });
    return () => ctl.abort();
  }, [api]);
  const club = leagues.flatMap((l) => l.clubs).find((c) => c.id === selected);
  function choose(c: Club) {
    localStorage.setItem(storage, c.id);
    setSelected(c.id);
  }
  if (club)
    return (
      <Thread
        key={project + club.id}
        club={club}
        api={api}
        project={project}
        pack={pack}
        back={() => {
          localStorage.removeItem(storage);
          setSelected(null);
        }}
      />
    );
  if (!leagues.length)
    return (
      <main className="programme">
        <Brand pack={pack} />
        <p role="status">{error || "Opening the programme…"}</p>
      </main>
    );
  return (
    <ClubSelection
      leagues={leagues}
      league={leagues.find((l) => l.code === code) || leagues[0]}
      setLeague={(c) => {
        localStorage.setItem("matchday:league", c);
        setCode(c);
      }}
      onSelectClub={choose}
      pack={pack}
    />
  );
}
