import { useCallback, useEffect, useMemo, useState } from "react";
import { LoginPage } from "./LoginPage";
import { PlatformShell, type PlatformRoute } from "./PlatformShell";
import { createAgentRunnerApi } from "../shared/api/client";
import { createSettingsApi } from "../shared/api/settings";
import { createDemoApi } from "../modules/agent-runner/demo";
import { AgentRunnerPage } from "../modules/agent-runner/pages/AgentRunnerPage";
import { SettingsPage } from "../modules/settings/SettingsPage";
import { createDemoSettingsApi } from "../modules/settings/demo";
import { Icon } from "../shared/components/Icon";

type Session = { mode: "demo" } | { mode: "live"; apiKey: string };

interface PlatformConfiguration {
  agentRunnerVisible: boolean;
  masterEnabled: boolean;
  reviewEnabled: boolean;
}

const defaultConfiguration: PlatformConfiguration = {
  agentRunnerVisible: true,
  masterEnabled: true,
  reviewEnabled: true,
};

function initialSession(): Session | null {
  const params = new URLSearchParams(window.location.search);
  if (params.get("demo") === "1") return { mode: "demo" };
  const apiKey = sessionStorage.getItem("nexa.apiKey");
  return apiKey ? { mode: "live", apiKey } : null;
}

function routeFromLocation(): PlatformRoute {
  const hashRoute = window.location.hash.replace(/^#\/?/, "");
  if (hashRoute === "settings" || window.location.pathname === "/settings") return "settings";
  return "agent-runner";
}

export default function App() {
  const [session, setSession] = useState<Session | null>(initialSession);
  const [route, setRoute] = useState<PlatformRoute>(routeFromLocation);
  const [configuration, setConfiguration] = useState<PlatformConfiguration>(defaultConfiguration);
  const [configurationStatus, setConfigurationStatus] = useState<"loading" | "ready" | "error">("loading");
  const [configurationError, setConfigurationError] = useState<string | null>(null);
  const configuredWorkspaceId = (import.meta.env.VITE_WORKSPACE_ID ?? "").trim();
  const workspaceId = session?.mode === "demo" ? configuredWorkspaceId || "workspace-1" : configuredWorkspaceId;
  const api = useMemo(
    () =>
      session?.mode === "demo"
        ? createDemoApi()
        : session
          ? createAgentRunnerApi(session.apiKey, workspaceId)
          : null,
    [session, workspaceId],
  );
  const settingsApi = useMemo(
    () => session?.mode === "demo"
      ? createDemoSettingsApi()
      : session
        ? createSettingsApi(session.apiKey)
        : null,
    [session],
  );

  const loadConfiguration = useCallback(async () => {
    if (!settingsApi) return;
    setConfigurationStatus("loading");
    setConfigurationError(null);
    if (!workspaceId) {
      setConfigurationError("VITE_WORKSPACE_ID must identify an existing PostgreSQL Workspace.");
      setConfigurationStatus("error");
      return;
    }
    try {
      const [menu, master, flags] = await Promise.all([
        settingsApi.getSetting("platform.ui.menu.agent_runner.visible"),
        settingsApi.getSetting("platform.feature.agent_runner.enabled"),
        settingsApi.listFeatureFlags(workspaceId),
      ]);
      setConfiguration({
        agentRunnerVisible: menu.effective_value === true,
        masterEnabled: master.effective_value === true,
        reviewEnabled: flags.find((flag) => flag.code === "agent_runner.review.enabled")?.effective_value ?? false,
      });
      setConfigurationStatus("ready");
    } catch (cause) {
      setConfigurationError(cause instanceof Error ? cause.message : "Platform configuration is unavailable.");
      setConfigurationStatus("error");
    }
  }, [settingsApi, workspaceId]);

  useEffect(() => {
    void loadConfiguration();
  }, [loadConfiguration]);

  useEffect(() => {
    const handlePopState = () => setRoute(routeFromLocation());
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const navigate = useCallback((next: PlatformRoute) => {
    window.history.pushState({}, "", next === "settings" ? "#/settings" : "#/agent-runner");
    setRoute(next);
  }, []);

  const disconnect = () => {
    sessionStorage.removeItem("nexa.apiKey");
    setSession(null);
  };

  if (!session || !api || !settingsApi) {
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

  const setupTitle = configurationStatus === "loading"
    ? "Loading Agent Runner configuration…"
    : configurationStatus === "error"
      ? "Agent Runner configuration is unavailable"
      : !configuration.masterEnabled
        ? "Agent Runner is not enabled"
        : "Review execution is not enabled";
  const setupDescription = configurationStatus === "loading"
    ? "Checking effective Settings and Feature Flags before allowing Review execution."
    : configurationStatus === "error"
      ? "Settings could not be loaded. Review execution is paused instead of falling back to local configuration."
      : !configuration.masterEnabled
        ? "Enable the Agent Runner feature in Settings to use Reviews, Workers, and Findings."
        : "Enable Review execution in Settings to create and run PR Reviews.";
  const showSetupGate = route === "agent-runner" && configurationStatus !== "ready";
  const missingWorkspace = session.mode === "live" && !workspaceId;

  return (
    <PlatformShell
      demo={session.mode === "demo"}
      route={route}
      agentRunnerVisible={configuration.agentRunnerVisible}
      configurationError={route === "agent-runner" ? configurationError : null}
      onNavigate={navigate}
      onDisconnect={disconnect}
    >
      {route === "settings" ? (
        missingWorkspace ? (
          <section className="setup-gate">
            <span className="setup-gate-icon"><Icon name="grid" size={28} /></span>
            <span className="eyebrow">Platform setup</span>
            <h1>Workspace configuration required</h1>
            <p>Set <code>VITE_WORKSPACE_ID</code> to an existing PostgreSQL Workspace UUID before opening the live Settings Console.</p>
          </section>
        ) : (
          <SettingsPage
            api={settingsApi}
            workspaceId={workspaceId}
            demo={session.mode === "demo"}
            onConfigurationChange={() => void loadConfiguration()}
          />
        )
      ) : showSetupGate ? (
        <section className="setup-gate">
          <span className="setup-gate-icon"><Icon name="bot" size={28} /></span>
          <span className="eyebrow">Platform setup</span>
          <h1>{setupTitle}</h1>
          <p>{setupDescription}</p>
          <div className="setup-gate-actions">
            <button className="button button-primary" onClick={() => navigate("settings")}>Open Settings</button>
            {configurationStatus === "error" && (
              <button className="button button-secondary" onClick={() => void loadConfiguration()}>Retry configuration</button>
            )}
          </div>
        </section>
      ) : (
        <AgentRunnerPage api={api} demo={session.mode === "demo"} reviewEnabled={configuration.reviewEnabled && configuration.masterEnabled} masterEnabled={configuration.masterEnabled} />
      )}
    </PlatformShell>
  );
}
