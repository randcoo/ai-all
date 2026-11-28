import { useMemo, useState } from "react";
import { LoginPage } from "./LoginPage";
import { PlatformShell } from "./PlatformShell";
import { createAgentRunnerApi } from "../shared/api/client";
import { createDemoApi } from "../modules/agent-runner/demo";
import { AgentRunnerPage } from "../modules/agent-runner/pages/AgentRunnerPage";

type Session = { mode: "demo" } | { mode: "live"; apiKey: string };

function initialSession(): Session | null {
  const params = new URLSearchParams(window.location.search);
  if (params.get("demo") === "1") return { mode: "demo" };
  const apiKey = sessionStorage.getItem("nexa.apiKey");
  return apiKey ? { mode: "live", apiKey } : null;
}

export default function App() {
  const [session, setSession] = useState<Session | null>(initialSession);
  const api = useMemo(
    () =>
      session?.mode === "demo"
        ? createDemoApi()
        : session
          ? createAgentRunnerApi(session.apiKey)
          : null,
    [session],
  );

  const disconnect = () => {
    sessionStorage.removeItem("nexa.apiKey");
    setSession(null);
  };

  if (!session || !api) {
    return (
      <LoginPage
        onConnect={(apiKey) => {
          sessionStorage.setItem("nexa.apiKey", apiKey);
          setSession({ mode: "live", apiKey });
        }}
        onDemo={() => setSession({ mode: "demo" })}
      />
    );
  }

  return (
    <PlatformShell demo={session.mode === "demo"} onDisconnect={disconnect}>
      <AgentRunnerPage api={api} demo={session.mode === "demo"} />
    </PlatformShell>
  );
}
