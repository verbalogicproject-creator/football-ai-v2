export interface Club {
  id: string;
  name: string;
  short: string;
  initials: string;
  colors: string;
  crest: string;
}
export interface League {
  code: string;
  name: string;
  season: number;
  clubs: Club[];
}
export interface Claim {
  text: string;
  refs: string[];
}
export interface Fixture {
  home: string;
  away: string;
  opponent: string;
  at_home: boolean;
  kickoff: string;
  local_date: string;
  local_time: string;
  state: string;
  venue: string | null;
  score: { home: number; away: number } | null;
  ref: string;
}
export interface Context {
  competition: string;
  season: number;
  featured: Fixture | null;
  discussed: Fixture | null;
  next: Fixture | null;
  last: Fixture | null;
  standing: Claim | null;
  ground: Claim | null;
  rivalries: Claim[];
  observations: Record<
    string,
    { checked: string; error: string | null; stale: boolean }
  >;
}
export interface Turn {
  question: string;
  response: string;
  facts: Claim[];
  mode: string;
  conversation_id: string;
  context?: Context;
}
export const timezone =
  Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok)
    throw Error(
      (await r.json()).detail || "Could not load the matchday programme.",
    );
  return r.json();
}
export async function sendTurn(
  api: string,
  club: Club,
  question: string,
  thread: string | null,
  stream: boolean,
  onClaim: (c: Claim) => void,
): Promise<Turn> {
  const init = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      club_id: club.id,
      message: question,
      conversation_id: thread,
      timezone,
    }),
  };
  if (!stream) return request<Turn>(api + "/chat", init);
  const r = await fetch(api + "/chat/stream", init);
  if (!r.ok)
    throw Error((await r.json()).detail || "Could not send the message.");
  if (!r.body) throw Error("The fan reply was interrupted.");
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += value || "";
      let end = buffer.indexOf("\n\n");
      while (end >= 0) {
        const event = buffer.slice(0, end);
        if (!event.startsWith("data: ")) throw Error("Unrecognized fan reply.");
        const data = JSON.parse(event.slice(6));
        if (data.type === "turn") return data;
        if (data.type === "claim") onClaim(data.claim);
        buffer = buffer.slice(end + 2);
        end = buffer.indexOf("\n\n");
      }
      if (done) throw Error("The fan reply was interrupted.");
    }
  } finally {
    reader.releaseLock();
  }
}
export function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}
