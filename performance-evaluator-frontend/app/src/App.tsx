import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, operatorToken, setOperatorToken } from "./api/client";
import { HashRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { MissionControlPage } from "./pages/MissionControlPage";
import { RunHistoryPage } from "./pages/RunHistoryPage";
import { RunDetailPage } from "./pages/RunDetailPage";
import { ArchitecturePage } from "./pages/ArchitecturePage";
import { ComparisonPage } from "./pages/ComparisonPage";
import { CampaignPage } from "./pages/CampaignPage";
import { ExternalTargetsPage } from "./pages/ExternalTargetsPage";

export default function App() {
  const [signedIn, setSignedIn] = useState(() => Boolean(operatorToken()));
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    const ended = () => setSignedIn(false);
    window.addEventListener("operator-session-ended", ended);
    return () => window.removeEventListener("operator-session-ended", ended);
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setChecking(true);
    setError("");
    setOperatorToken(token.trim());
    try {
      await api.get("/intents/workload-limits");
      setSignedIn(true);
      setToken("");
    } catch (cause) {
      setOperatorToken(null);
      setError(cause instanceof Error ? cause.message : "Unable to verify operator access");
    } finally {
      setChecking(false);
    }
  }

  if (!signedIn) return (
    <main className="mx-auto max-w-md space-y-4 p-8">
      <h1 className="text-2xl font-semibold">Performance Evaluator</h1>
      <p>Plan a k6 workload, approve it and compare measured results on authorized targets.</p>
      <form className="space-y-3" onSubmit={signIn}>
        <label className="block" htmlFor="operator-token">Local operator token</label>
        <input id="operator-token" className="block w-full rounded border bg-transparent p-2"
          type="password" autoComplete="off" required value={token}
          onChange={event => setToken(event.target.value)} />
        <button className="rounded border px-4 py-2" type="submit" disabled={checking}>
          {checking ? "Verifying..." : "Sign in"}
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
    </main>
  );
  return (
    <HashRouter>
      <AppShell>
        <button className="self-end rounded border px-3 py-1" type="button" onClick={() => {
          setOperatorToken(null);
          setSignedIn(false);
        }}>Sign out</button>
        <Routes>
          <Route path="/" element={<MissionControlPage />} />
          <Route path="/history" element={<RunHistoryPage />} />
          <Route path="/history/:runId" element={<RunDetailPage />} />
          <Route path="/architecture" element={<ArchitecturePage />} />
          <Route path="/comparisons" element={<ComparisonPage />} />
          <Route path="/campaigns" element={<CampaignPage />} />
          <Route path="/targets" element={<ExternalTargetsPage />} />
        </Routes>
      </AppShell>
    </HashRouter>
  );
}
