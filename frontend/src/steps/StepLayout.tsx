const STEPS = [
  "Pick Source", "Connect", "Discover", "Fill Gaps",
  "Convert & Validate", "Dry Run", "Import", "Verify"
];

export function StepLayout({ current, children }: { current: number; children: React.ReactNode }) {
  return (
    <div className="max-w-4xl mx-auto p-6">
      <ol className="flex gap-2 mb-8">
        {STEPS.map((label, i) => (
          <li key={i} className={`flex-1 text-center text-xs py-2 rounded ${
            i === current ? "bg-blue-600 text-white" :
            i < current  ? "bg-green-500 text-white" : "bg-gray-200"
          }`}>{label}</li>
        ))}
      </ol>
      {children}
    </div>
  );
}
