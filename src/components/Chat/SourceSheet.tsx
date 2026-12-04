import { useEffect, useRef, useState } from "react";
import { X, ArrowUpRight } from "lucide-react";
import { request } from "./matchday";

type Citation = {
  passage: string;
  section: string;
  title: string;
  revision?: number;
  publisher?: string;
  sha256?: string;
  published?: string;
  checked?: string;
  url: string;
  attribution?: string;
};
type Source = {
  ref: string;
  table: string;
  fetched?: string;
  citation?: Citation;
  original: Record<string, unknown>;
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
  const [data, setData] = useState<Source | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const original = document.activeElement as HTMLElement | null;
    const el = dialog.current!;
    el.showModal();
    const controller = new AbortController();
    request<Source>(api + "/source/" + encodeURIComponent(source), {
      signal: controller.signal,
    })
      .then(setData)
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      });
    return () => {
      controller.abort();
      el.close();
      original?.focus({ preventScroll: true });
    };
  }, [api, source]);
  const c = data?.citation;
  return (
    <dialog
      className="source-sheet"
      ref={dialog}
      aria-labelledby="source-title"
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
    >
      <section>
        <header>
          <div className="kicker">Matchday programme</div>
          <button aria-label="Close source" onClick={onClose} autoFocus>
            <X />
          </button>
        </header>
        <h2 id="source-title">The source</h2>
        {error && <p role="alert">{error}</p>}
        {!data && !error && <p>Opening source…</p>}
        {data && (
          <>
            <p className="small">{data.table}</p>
            <code>{source}</code>
            {c ? (
              <>
                <h3>{c.title}</h3>
                <p>
                  {c.publisher || c.section}{c.revision && ` · Revision ${c.revision}`}
                  {c.published && ` · Published ${c.published}`}
                </p>
                <blockquote>{c.passage}</blockquote>
                <a href={c.url} target="_blank" rel="noreferrer">
                  {c.publisher ? "Open publisher’s page" : c.revision ? "Open pinned passage" : "Open source"} <ArrowUpRight size={15} />
                </a>
                <p className="small">{c.attribution}</p>
                {c.checked && <p>Retrieved {c.checked}</p>}
                {c.sha256 && <details><summary>Excerpt fingerprint (SHA-256)</summary><code style={{overflowWrap:"anywhere"}}>{c.sha256}</code></details>}
              </>
            ) : (
              <>
                <h3>Original record</h3>
                <dl>
                  {Object.entries(data.original).map(([key, value]) => (
                    <div key={key}>
                      <dt>{key}</dt>
                      <dd>
                        {typeof value === "object"
                          ? JSON.stringify(value, null, 2)
                          : String(value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </>
            )}
            {data.fetched && <p>Observed {data.fetched}</p>}
          </>
        )}
      </section>
    </dialog>
  );
}
