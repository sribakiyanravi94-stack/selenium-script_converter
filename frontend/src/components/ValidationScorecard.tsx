export function ValidationScorecard({ validation }: { validation: any }) {
  const color = { green: "bg-green-100 border-green-500", amber: "bg-yellow-100 border-yellow-500", red: "bg-red-100 border-red-500" }[validation.grade];
  return (
    <div className={`border-l-4 p-4 rounded ${color}`}>
      <p className="font-bold text-lg">{(validation.confidence * 100).toFixed(0)}% confidence — {validation.grade.toUpperCase()}</p>
      <ul className="mt-2 text-sm space-y-1">
        {validation.issues.map((issue: any, i: number) => (
          <li key={i} className={issue.severity === "error" ? "text-red-700" : "text-yellow-700"}>
            {issue.severity === "error" ? "✗" : "⚠"} {issue.msg}
          </li>
        ))}
      </ul>
    </div>
  );
}
