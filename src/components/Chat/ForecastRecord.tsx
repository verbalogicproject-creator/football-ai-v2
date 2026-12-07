import { RecordTime } from "./EvidenceMetadata";
import type { Forecast } from "./matchday";

export function ForecastRecord({ forecast, clubApi, inspect }: {
  forecast: Forecast;
  clubApi: string;
  inspect: (ref: string) => void;
}) {
  const { fixture, result, probabilities, performance } = forecast;
  const status = result?.state === "finished"
    ? `Full time · ${fixture.home} ${result.score.home}–${result.score.away} ${fixture.away}`
    : result?.state === "rescheduled" ? "Fixture rescheduled" : "Fixture cancelled";
  return (
    <>
      <p>Issued <RecordTime value={forecast.issued} /></p>
      <p>
        Home win {(100 * probabilities[0]).toFixed(1)}% · Draw {(100 * probabilities[1]).toFixed(1)}% · Away win {(100 * probabilities[2]).toFixed(1)}%
      </p>
      <p>
        <a href={clubApi + "/forecasts/" + encodeURIComponent(forecast.id) + "/view"}>
          Open forecast receipt
        </a>
      </p>
      {result ? (
        <>
          <p>{status}</p>
          <p>Result checked <RecordTime value={result.checked} /></p>
          <button type="button" className="cited" onClick={() => inspect(result.ref)}>
            Open {result.state === "finished" ? "result" : "fixture update"} source
          </button>
        </>
      ) : <p>Awaiting a confirmed result</p>}
      <details>
        <summary>Model and evaluation</summary>
        <p>{[forecast.model, forecast.version].filter(Boolean).join(" · ")}</p>
        {forecast.revision && <p>Revision <code>{forecast.revision}</code></p>}
        <p>Trained through <RecordTime value={forecast.trained_through} /></p>
        <p>Evaluation · {performance.n} fixtures</p>
        <p>Log loss {performance.log_loss.toFixed(3)} · League baseline {forecast.baseline_loss.toFixed(3)}</p>
        <p>Brier score {performance.brier.toFixed(3)}</p>
      </details>
    </>
  );
}
