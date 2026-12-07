import { useState, type CSSProperties } from "react";
import { ArrowUpRight, BookOpen, Search } from "lucide-react";
import type { Club, League } from "./matchday";

const crests = import.meta.glob<string>("../../assets/crests/*.png", {
  eager: true,
  query: "?url",
  import: "default",
});
const languageName: Record<string, string> = {it: "Italiano", es: "Español", nl: "Nederlands"};
const colors: Record<string, string> = {
  red: "#d64343",
  blue: "#4275c9",
  white: "#eeeee8",
  black: "#323737",
  claret: "#8c3b51",
  "sky blue": "#88c2e1",
  "royal blue": "#3973d2",
  "navy blue": "#263869",
  maroon: "#983f46",
  purple: "#9771cc",
  orange: "#e88630",
  yellow: "#f4cf50",
  green: "#499465",
  brown: "#994f41",
};
export function clubStyle(club: Club) {
  const [first, second] = club.colors.toLowerCase().split(" / ");
  return {
    "--kit": colors[first] || "#89ad9e",
    "--trim": colors[second] || "#e3dfbf",
  } as CSSProperties;
}
export function Crest({ club }: { club: Club }) {
  const [failed, setFailed] = useState(false);
  const id = club.id.split("-").at(-1);
  const src = club.id.startsWith("ifa-") ? club.crest : crests["../../assets/crests/" + id + ".png"] || club.crest;
  return (
    <span className="crest" aria-hidden="true">
      {src && !failed ? (
        <img src={src} alt="" onError={() => setFailed(true)} />
      ) : (
        club.initials
      )}
    </span>
  );
}
export function Brand({ pack }: { pack: string }) {
  const project = new URL(pack, window.location.origin).search;
  const predictor = window.location.pathname === "/predictor";
  return (
    <header className="brandbar">
      <span className="brand">
        <span className="pitch" aria-hidden="true" /> Football
        <span className="brand-ai">AI</span>
      </span>
      <nav aria-label="Football-AI">
        <a href={"/chat" + project} aria-current={predictor ? undefined : "page"}>Supporter</a>
        <a href={"/predictor" + project} aria-current={predictor ? "page" : undefined}>Predictor</a>
        <a href={pack}><BookOpen size={16} /> Knowledge pack <ArrowUpRight size={14} /></a>
      </nav>
    </header>
  );
}
export function ClubSelection({
  leagues,
  onSelectClub,
  league,
  setLeague,
  pack,
}: {
  leagues: League[];
  onSelectClub: (club: Club) => void;
  league: League;
  setLeague: (code: string) => void;
  pack: string;
}) {
  const [query, setQuery] = useState("");
  const clubs = league.clubs
    .filter((c) =>
      ([c.name, c.short, c.initials, c.he, ...(c.aliases || [])].join(" "))
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
    )
    .sort((a, b) => a.name.localeCompare(b.name));
  return (
    <main className="programme">
      <Brand pack={pack} />
      <div className="ground-hero">
        <div>
          <p className="kicker">The supporters’ programme</p>
          <h1>
            Pick your side<span>.</span>
          </h1>
          <p>Choose your club to talk matchday with a supporter.</p>
        </div>
      </div>
      <section className="selection">
        <div className="picker-toolbar">
          <div className="league-tabs" aria-label="League">
            {leagues.map((l) => (
              <button
                key={l.code}
                aria-pressed={l.code === league.code}
                onClick={() => {
                  setLeague(l.code);
                  setQuery("");
                }}
              >
                {l.name}
              </button>
            ))}
          </div>
          <label className="search">
            <Search size={17} />
            <input
              aria-label="Search clubs"
              type="search"
              placeholder="Search clubs"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
        </div>
        <div className="roster-heading">
          <h2>{league.name}</h2>
          <span>
            {league.season} / {String(league.season + 1).slice(-2)} season
          </span>
        </div>
        <div className="club-grid">
          {clubs.map((c) => (
            <button
              key={c.id}
              aria-label={c.name}
              style={clubStyle(c)}
              onClick={() => onSelectClub(c)}
            >
              <Crest club={c} />
              <strong>{c.name}{c.language && <small className="club-languages">
                English · {languageName[c.language]}
              </small>}</strong>
              <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          ))}
        </div>
        {!clubs.length && <p>No clubs match “{query}”.</p>}
      </section>
    </main>
  );
}
