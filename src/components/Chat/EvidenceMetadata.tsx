export interface Bulletin {
  id: string;
  club: string;
  subject: string;
  kind: string;
  status?: string | null;
  published?: string | null;
  verified_at?: string | null;
  superseded_by?: {
    id: string;
    ref: string;
    published?: string | null;
    verified_at?: string | null;
    status?: string | null;
  };
}

const dateOnly = /^\d{4}-\d{2}-\d{2}$/;
const localTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const relativeTime = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

export function RecordTime({ value, age = false }: { value: string; age?: boolean }) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return <>{value}</>;
  const dayPrecision = dateOnly.test(value);
  const elapsedHours = Math.floor((Date.now() - date.getTime()) / 3_600_000);
  let relative = "";
  if (age && elapsedHours >= 0) {
    relative = dayPrecision || elapsedHours >= 24
      ? relativeTime.format(-Math.floor(elapsedHours / 24), "day")
      : elapsedHours === 0 ? "less than an hour ago" : relativeTime.format(-elapsedHours, "hour");
  }
  return (
    <>
      <time dateTime={value}>{dayPrecision ? value : localTime.format(date)}</time>
      {relative && <> ({relative})</>}
    </>
  );
}

export function EvidenceDates({ published, checked, fetched }: {
  published?: string | null;
  checked?: string | null;
  fetched?: string | null;
}) {
  return (
    <>
      {published && <p>Published <RecordTime value={published} age /></p>}
      {checked && <p>Source checked <RecordTime value={checked} age /></p>}
      {fetched && fetched !== checked && <p>Observed <RecordTime value={fetched} age /></p>}
    </>
  );
}

export function BulletinDetails({ bulletins, inspect }: {
  bulletins: Bulletin[];
  inspect: (ref: string) => void;
}) {
  return (
    <div className="bulletin-evidence">
      <h3>Club bulletins</h3>
      <ul>
        {bulletins.map((bulletin) => {
          const newer = bulletin.superseded_by;
          return (
            <li key={bulletin.club + "/" + bulletin.id}>
              <strong dir="auto">{bulletin.subject}</strong>
              {bulletin.status && <p>Reported status · {bulletin.status.replaceAll("_", " ")}</p>}
              <EvidenceDates published={bulletin.published} />
              {bulletin.verified_at && <p>Verified <RecordTime value={bulletin.verified_at} age /></p>}
              {newer && (
                <>
                  <p>Superseded by a newer bulletin
                    {newer.published && <> published <RecordTime value={newer.published} /></>}
                    {newer.status && <> · {newer.status.replaceAll("_", " ")}</>}
                  </p>
                  {newer.verified_at && <p>Replacement verified <RecordTime value={newer.verified_at} /></p>}
                  <button type="button" className="bulletin-link" onClick={() => inspect(newer.ref)}>
                    Open newer bulletin
                  </button>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
