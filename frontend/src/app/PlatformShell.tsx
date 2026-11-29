import type { ReactNode } from "react";
import { Icon, type IconName } from "../shared/components/Icon";
import { Badge } from "../shared/components/Badge";

interface PlatformShellProps {
  children: ReactNode;
  demo: boolean;
  route: "agent-runner" | "settings";
  agentRunnerVisible: boolean;
  configurationError: string | null;
  onNavigate: (route: "agent-runner" | "settings") => void;
  onDisconnect: () => void;
}

export type PlatformRoute = "agent-runner" | "settings";

const modules: {
  name: string;
  icon: IconName;
  soon?: boolean;
}[] = [
  { name: "Agent Runner", icon: "bot" },
  { name: "Works Bot", icon: "grid", soon: true },
  { name: "Message Platform", icon: "message", soon: true },
  { name: "Graphify", icon: "graph", soon: true },
];

export function PlatformShell({
  children,
  demo,
  route,
  agentRunnerVisible,
  configurationError,
  onNavigate,
  onDisconnect,
}: PlatformShellProps) {
  return (
    <div className="platform-shell">
      <aside className="sidebar">
        <a className="brand" href="#/agent-runner" aria-label="Nexa home" onClick={(event) => { event.preventDefault(); onNavigate("agent-runner"); }}>
          <span className="brand-mark">N</span>
          <span>
            <strong>Nexa</strong>
            <small>Assistant Platform</small>
          </span>
        </a>

        <div className="workspace-card">
          <span className="workspace-avatar">NX</span>
          <span>
            <strong>Nexa Labs</strong>
            <small>Platform workspace</small>
          </span>
          <Icon name="chevron" size={14} />
        </div>

        <nav className="module-nav" aria-label="Platform modules">
          <p className="nav-label">Modules</p>
          {modules.filter((module) => module.name !== "Agent Runner" || agentRunnerVisible).map((module) => (
            <button
              key={module.name}
              className={`nav-item ${module.name === "Agent Runner" && route === "agent-runner" ? "active" : ""}`}
              disabled={module.name !== "Agent Runner"}
              aria-current={module.name === "Agent Runner" && route === "agent-runner" ? "page" : undefined}
              onClick={() => module.name === "Agent Runner" && onNavigate("agent-runner")}
            >
              <Icon name={module.icon} />
              <span>{module.name}</span>
              {module.soon && <small>Soon</small>}
            </button>
          ))}
        </nav>

        <nav className="module-nav" aria-label="Platform administration">
          <p className="nav-label">Administration</p>
          <button
            className={`nav-item ${route === "settings" ? "active" : ""}`}
            aria-current={route === "settings" ? "page" : undefined}
            onClick={() => onNavigate("settings")}
          >
            <Icon name="grid" />
            <span>Settings</span>
          </button>
        </nav>

        <div className="sidebar-spacer" />
        <a
          className="nav-item"
          href="https://docs.github.com/en/rest/pulls/comments"
          target="_blank"
          rel="noreferrer"
        >
          <Icon name="book" />
          <span>API resources</span>
          <Icon name="external" size={13} />
        </a>
        <div className="sidebar-footer">
          <span className="connection-dot" />
          <span>{demo ? "Interactive demo" : "API connected"}</span>
          <button
            className="icon-button dark"
            onClick={onDisconnect}
            aria-label="Disconnect"
            title="Disconnect"
          >
            <Icon name="logout" size={17} />
          </button>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Workspace</span>
            <Icon name="chevron" size={13} />
            <strong>{route === "settings" ? "Settings" : "Agent Runner"}</strong>
          </div>
          <div className="topbar-actions">
            {demo && <Badge tone="purple">Demo mode</Badge>}
            <a className="text-link" href="/docs" target="_blank" rel="noreferrer">
              <Icon name="book" size={16} />
              Swagger API
              <Icon name="external" size={12} />
            </a>
            <span className="topbar-divider" />
            <span className="user-avatar">OP</span>
          </div>
        </header>
        <main className="page-content">
          {configurationError && <div className="page-error" role="alert">{configurationError}</div>}
          {children}
        </main>
      </div>
    </div>
  );
}
