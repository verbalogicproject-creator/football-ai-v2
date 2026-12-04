export interface Fact {
  data: { home?: string; away?: string; kickoff?: string };
  label: string;
  value: string;
  refs: string[];
}
export interface Briefing {
  operations: string[];
  facts: Fact[];
  missing: string[];
  as_of: string[];
}
export interface BriefingContext {
  project: string;
  focus: number;
  opponent: number | null;
  fixture: number | null;
  season: number;
  versions: Record<string, number>;
}
interface Props {
  briefing: Briefing;
  facts: Fact[];
  labels: Record<string, string>;
  inspect: (ref: string) => void;
  follow: (question: string) => void;
  hasPair: boolean;
}
export function MatchBriefing({
  briefing,
  facts,
  labels,
  inspect,
  follow,
  hasPair,
}: Props) {
  const fixture = facts.find((f) => f.label === "Fixture");
  return (
    <div className="brief-card">
      {fixture && (
        <div className="brief-fixture">
          <span>Premier League · next fixture</span>
          <h3>
            <button onClick={() => inspect(fixture.refs[0])}>
              {fixture.data.home} v {fixture.data.away}
            </button>
          </h3>
          <time dateTime={fixture.data.kickoff}>
            {fixture.data.kickoff &&
              new Intl.DateTimeFormat("en-GB", {
                dateStyle: "medium",
                timeStyle: "short",
                timeZone: "UTC",
              }).format(new Date(fixture.data.kickoff))}{" "}
            UTC
          </time>
        </div>
      )}
      <div className="brief-grid">
        {facts
          .filter((f) => f !== fixture)
          .map((f) => (
            <div className="brief-fact" key={f.label + f.refs.join("-")}>
              <strong>{f.label}</strong>
              {f.refs.length === 1 ? (
                <button onClick={() => inspect(f.refs[0])}>{f.value}</button>
              ) : (
                <details>
                  <summary>{f.value}</summary>
                  {f.refs.map((ref) => (
                    <button key={ref} onClick={() => inspect(ref)}>
                      {labels[ref] ?? ref}
                    </button>
                  ))}
                </details>
              )}
            </div>
          ))}
      </div>
      {briefing.missing.map((message) => (
        <p key={message}>{message}</p>
      ))}
      <small>{briefing.as_of.join(" · ")}</small>
      <div className="brief-actions">
        {hasPair && (
          <button onClick={() => follow("Compare standings")}>
            Compare standings
          </button>
        )}
        <button onClick={() => follow("Last five")}>Last five</button>
        {hasPair && (
          <button onClick={() => follow("Last meeting")}>Last meeting</button>
        )}
      </div>
    </div>
  );
}
