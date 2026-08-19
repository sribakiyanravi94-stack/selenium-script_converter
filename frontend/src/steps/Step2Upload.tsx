import { useState } from "react";
import axios from "axios";

export function Step2Upload({ onDone }: { onDone: (result: any) => void }) {
  const [status, setStatus] = useState("");

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setStatus("Converting...");
    const form = new FormData();
    form.append("file", file);
    const { data } = await axios.post('/api/convert', form);
    setStatus(`Done — confidence: ${(data.validation.confidence * 100).toFixed(0)}% (${data.validation.grade})`);
    onDone(data);
  };

  return (
    <div>
      <h2 className="text-lg font-semibold mb-4">Upload monitoring script file</h2>
      <input type="file" accept=".side,.json,.py,.js,.ts,.csv,.yaml,.yml,.txt,.zip" onChange={handleFile} />
      {status && <p className="mt-3 text-sm text-gray-600">{status}</p>}
    </div>
  );
}
