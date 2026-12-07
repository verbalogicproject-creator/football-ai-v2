import { useEffect, useState } from "react";
import { RecordTime } from "../components/Chat/EvidenceMetadata";

type CheckResult = "pass" | "fail" | "skip";
type Timing = { before_ms: number; after_ms: number };
type Counts = { passed: number; total: number };

interface Receipt {
  schema_version: "pack-verification-receipt/v1";
  project: string;
  domain: string;
  generated_at: string;
  edition_sha256: string;
  source_revisions: { id: string; revision: string }[];
  before: Counts;
  after: Counts;
  checks: { id: string; before: CheckResult; after: CheckResult }[];
  missing_evidence: { check_id: string; source_id: string }[];
  latency: { cold: Timing | null; warm: (Timing & { limit_ms: number }) | null };
  digest: string;
}

export interface VerificationState {
  state: "absent" | "invalid" | "stale" | "ready";
  receipt?: Receipt;
}

const statusText: Record<VerificationState["state"], string> = {
  absent: "No verification receipt is available for this project.",
  invalid: "The verification receipt for this project is invalid.",
  stale: "This verification receipt is stale.",
  ready: "Verification receipt is current.",
};

const checkText: Record<CheckResult, string> = { pass: "Pass", fail: "Fail", skip: "Skipped" };

export function useProjectVerification(api: string) {
  const [verification, setVerification] = useState<VerificationState>();
  useEffect(() => {
    const controller = new AbortController();
    fetch(api + "/verification", { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (response.ok) {
          const data: VerificationState = await response.json();
          if (!controller.signal.aborted) setVerification(data);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setVerification(undefined);
      });
    return () => controller.abort();
  }, [api]);
  return verification;
}

export function Verification({ verification }: { verification: VerificationState }) {
  const { state, receipt } = verification;
  return (
    <section className="verification" aria-labelledby="verification-title">
      <h2 id="verification-title">Pack verification</h2>
      <p className="verification-status" data-state={state} role="status">{statusText[state]}</p>
      {receipt && (
        <>
          <dl>
            <div><dt>Project</dt><dd>{receipt.project}</dd></div>
            <div><dt>Domain</dt><dd>{receipt.domain}</dd></div>
            <div><dt>Generated</dt><dd><RecordTime value={receipt.generated_at} age /></dd></div>
            <div><dt>Before</dt><dd>{receipt.before.passed} of {receipt.before.total} passed</dd></div>
            <div><dt>After</dt><dd>{receipt.after.passed} of {receipt.after.total} passed</dd></div>
          </dl>
          <h3>Frozen source revisions</h3>
          {receipt.source_revisions.length > 0 ? (
            <dl>
              {receipt.source_revisions.map(({ id, revision }) => (
                <div key={id}><dt>{id}</dt><dd><code>{revision}</code></dd></div>
              ))}
            </dl>
          ) : <p>No source revisions recorded.</p>}
          <details>
            <summary>Receipt fingerprints</summary>
            <dl>
              <div><dt>Edition SHA-256</dt><dd><code>{receipt.edition_sha256}</code></dd></div>
              <div><dt>Receipt digest</dt><dd><code>{receipt.digest}</code></dd></div>
            </dl>
          </details>
          {receipt.checks.length > 0 ? (
            <table>
              <caption>Per-check results</caption>
              <thead>
                <tr><th scope="col">Check</th><th scope="col">Before</th><th scope="col">After</th></tr>
              </thead>
              <tbody>
                {receipt.checks.map(({ id, before, after }) => (
                  <tr key={id}>
                    <th scope="row">{id}</th>
                    <td data-result={before}>{checkText[before]}</td>
                    <td data-result={after}>{checkText[after]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>No individual checks recorded.</p>}
          <h3>Missing evidence</h3>
          {receipt.missing_evidence.length > 0 ? (
            <ul>
              {receipt.missing_evidence.map(({ check_id, source_id }) => (
                <li key={JSON.stringify([check_id, source_id])}>Check <code>{check_id}</code> · Source <code>{source_id}</code></li>
              ))}
            </ul>
          ) : <p>No missing evidence recorded.</p>}
          <table>
            <caption>Latency</caption>
            <thead>
              <tr><th scope="col">Run</th><th scope="col">Before</th><th scope="col">After</th></tr>
            </thead>
            <tbody>
              {(["cold", "warm"] as const).map((run) => {
                const timing = receipt.latency[run];
                return (
                  <tr key={run}>
                    <th scope="row">{run === "cold" ? "Cold" : "Warm"}</th>
                    {timing ? <><td>{timing.before_ms} ms</td><td>{timing.after_ms} ms</td></>
                      : <td colSpan={2}>Not measured</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {receipt.latency.warm && (
            <p>Warm diagnostic limit · {receipt.latency.warm.limit_ms} ms</p>
          )}
        </>
      )}
    </section>
  );
}
