import { useEffect, useRef, useState } from "react";
import { X, ArrowUpRight } from "lucide-react";
import { BulletinDetails, EvidenceDates, type Bulletin } from "./EvidenceMetadata";
import { request } from "./matchday";

type Citation = {
  passage: string;
  section: string;
  title: string;
  revision?: string | number;
  language?: string;
  publisher?: string;
  sha256?: string;
  published?: string;
  checked?: string;
  url?: string;
  attribution?: string;
  location?: { answer_field?: string; path?: string[]; table?: { caption?: string; row_label?: string } };
};
type Source = {
  ref: string;
  table: string;
  fetched?: string;
  citation?: Citation;
  original: Record<string, unknown>;
  corrections?: {
    seq: number;
    field: string;
    before: number;
    value: number;
    reason: string;
    evidence: string;
  }[];
  bulletins?: Bulletin[];
};
export function SourceSheet({
  api,
  source,
  onClose,
}: {
  api: string;
  source: string;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const [trail, setTrail] = useState<string[]>([]);
  const current = trail.at(-1) ?? source;
  useEffect(() => {
    const original = document.activeElement as HTMLElement | null;
    const el = dialog.current!;
    el.showModal();
    return () => {
      el.close();
      original?.focus({ preventScroll: true });
    };
  }, []);
  function navigate(next: string[]) {
    setTrail(next);
    dialog.current?.scrollTo(0, 0);
    title.current?.focus();
  }
  return (
    <dialog
      className="source-sheet"
      ref={dialog}
      aria-labelledby="source-title"
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
    >
      <section>
        <header>
          <div className="kicker">Matchday programme</div>
          <button type="button" aria-label="Close source" onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </header>
        <h2 id="source-title" ref={title} tabIndex={-1}>The source</h2>
        {trail.length > 0 && (
          <button type="button" className="bulletin-link" onClick={() => navigate(trail.slice(0, -1))}>
            Back to previous source
          </button>
        )}
        <SourceRecord key={current} api={api} source={current} inspect={(ref) => navigate([...trail, ref])} />
      </section>
    </dialog>
  );
}

function SourceRecord({ api, source, inspect }: {
  api: string;
  source: string;
  inspect: (ref: string) => void;
}) {
  const [data, setData] = useState<Source | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    request<Source>(api + "/source/" + encodeURIComponent(source), {
      signal: controller.signal,
    })
      .then(setData)
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      });
    return () => controller.abort();
  }, [api, source]);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Opening source…</p>;
  const c = data.citation;
  return (
    <>
      <p className="small">{data.table}</p>
      <code>{data.ref}</code>
      <EvidenceDates published={c?.published} checked={c?.checked} fetched={data.fetched} />
      {data.bulletins && data.bulletins.length > 0 && <BulletinDetails bulletins={data.bulletins} inspect={inspect} />}
      {data.corrections && data.corrections.length > 0 && (
        <details className="source-corrections">
          <summary>Corrected in this project</summary>
          <ul>
            {data.corrections.map((change) => (
              <li key={change.seq}>
                <p><code>{change.field}</code> · {change.before} → {change.value}</p>
                <p>{change.reason}</p>
                <p>Supporting evidence · {change.evidence}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
      {c ? (
        <>
          <h3>{c.title}</h3>
          <p>{c.publisher || c.section}{c.revision && ` · Revision ${c.revision}`}</p>
          <blockquote dir="auto" lang={c.language}>{c.passage}</blockquote>
          {typeof c.location?.answer_field === "string" && (
            <p>Source field · {[c.location.table?.caption, c.location.table?.row_label, c.location.answer_field]
              .filter((value): value is string => typeof value === "string" && value.length > 0)
              .filter((value, i, all) => all.indexOf(value) === i).join(" · ")}</p>
          )}
          {c.url && (/^https?:\/\//i.test(c.url) ? <a href={c.url} target="_blank" rel="noreferrer">
            {c.publisher ? "Open publisher’s page" : c.revision ? "Open pinned passage" : "Open source"} <ArrowUpRight size={15} aria-hidden="true" />
          </a> : <p>Dataset record · <code>{c.url}</code></p>)}
          {c.publisher && c.section && <p className="small">{c.section}</p>}
          {c.attribution && <p className="small">{c.attribution}</p>}
          {c.sha256 && <details><summary>Excerpt fingerprint (SHA-256)</summary><code>{c.sha256}</code></details>}
        </>
      ) : (
        <>
          <h3>Original record</h3>
          <dl>
            {Object.entries(data.original).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>
                  {typeof value === "object" ? JSON.stringify(value, null, 2) : String(value)}
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </>
  );
}
