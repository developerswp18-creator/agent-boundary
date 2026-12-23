import { Badge } from "@/components/ui";

type CaseResult = {
  name: string;
  expected: string;
  actual: string;
  passed: boolean;
  reasons: unknown[];
};

export type TestReport = {
  status: "not_tested" | "passed" | "failed";
  results: CaseResult[];
  total: number;
  failed: number;
  evaluator_version: string;
};

export function TestCaseTable({ report }: { report: TestReport }) {
  const { status, results } = report;
  if (status === "not_tested" || !results.length) {
    return (
      <p role="status" data-testid="tests-status">
        <Badge tone="hold">Not tested</Badge> No saved test cases were evaluated for this version.
      </p>
    );
  }
  return (
    <>
      <p role="status" data-testid="tests-status">
        {status === "passed" ? <Badge tone="ok">Passed</Badge> : <Badge tone="deny">Failed</Badge>}
        {" "}{report.total - report.failed} of {report.total} cases passed · Evaluator {report.evaluator_version}
      </p>
      <div className="table-wrap">
        <table aria-label="Saved policy test results">
          <thead><tr>{["Case", "Expected", "Actual", "Result", "Reasons"].map((name) =>
            <th scope="col" key={name}>{name}</th>)}</tr></thead>
          <tbody>{results.map((result) => (
            <tr key={result.name}>
              <th scope="row" className="wrap">{result.name}</th>
              <td className="mono">{result.expected}</td>
              <td className="mono">{result.actual}</td>
              <td><Badge tone={result.passed ? "ok" : "deny"}>{result.passed ? "Passed" : "Failed"}</Badge></td>
              <td>{result.reasons.length ? <details>
                <summary>Reasons ({result.reasons.length})</summary>
                <pre className="wrap">{JSON.stringify(result.reasons, null, 2)}</pre>
              </details> : "None"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </>
  );
}
