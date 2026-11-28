import { useState, type FormEvent } from "react";
import { Icon } from "../shared/components/Icon";

interface LoginPageProps {
  onConnect: (apiKey: string) => void;
  onDemo: () => void;
}

export function LoginPage({ onConnect, onDemo }: LoginPageProps) {
  const [apiKey, setApiKey] = useState("");

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (apiKey.trim()) onConnect(apiKey.trim());
  };

  return (
    <main className="login-page">
      <section className="login-story">
        <a className="brand login-brand" href="/">
          <span className="brand-mark">N</span>
          <span>
            <strong>Nexa</strong>
            <small>Assistant Platform</small>
          </span>
        </a>
        <div className="login-copy">
          <span className="eyebrow">
            <Icon name="sparkles" size={14} />
            Human-in-the-loop AI
          </span>
          <h1>AI reviews.<br />Humans decide.</h1>
          <p>
            Nexa turns agent output into structured, prioritized findings and
            keeps a human approval gate before anything reaches your pull requests.
          </p>
        </div>
        <div className="login-flow" aria-label="Review workflow">
          <span><Icon name="git" /> GitHub polling</span>
          <Icon name="chevron" size={14} />
          <span><Icon name="bot" /> Qoder</span>
          <Icon name="chevron" size={14} />
          <span><Icon name="shield" /> Human review</span>
          <Icon name="chevron" size={14} />
          <span><Icon name="send" /> Inline comment</span>
        </div>
        <p className="login-footnote">
          SQLite queue · Two workers · No external services
        </p>
      </section>

      <section className="login-panel">
        <div className="login-card">
          <span className="login-icon"><Icon name="key" size={23} /></span>
          <h2>Connect your workspace</h2>
          <p>Enter the API key configured on your Nexa backend.</p>
          <form onSubmit={submit}>
            <label htmlFor="api-key">API key</label>
            <input
              id="api-key"
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder="Enter X-API-Key"
              autoComplete="off"
              required
            />
            <button className="button button-primary button-full" type="submit">
              Connect to Nexa
              <Icon name="chevron" size={16} />
            </button>
          </form>
          <div className="login-separator"><span>or</span></div>
          <button className="button button-secondary button-full" onClick={onDemo}>
            <Icon name="sparkles" size={17} />
            Explore interactive demo
          </button>
          <p className="security-note">
            <Icon name="shield" size={14} />
            Your key stays in this tab’s session storage and is sent only to the Nexa API.
          </p>
          <a className="docs-link" href="/docs" target="_blank" rel="noreferrer">
            <Icon name="book" size={15} />
            Browse the Swagger API
            <Icon name="external" size={12} />
          </a>
        </div>
      </section>
    </main>
  );
}
