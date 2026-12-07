import { Component, ReactNode, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

/** Fängt unerwartete Fehler ab: statt einer leeren Seite gibt es eine Meldung und einen Neu-laden-Knopf. */
class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div style={{ padding: 32, maxWidth: 640, margin: "10vh auto", fontFamily: "inherit" }}>
        <h2 style={{ marginTop: 0 }}>Etwas ist schiefgelaufen</h2>
        <p style={{ opacity: 0.75 }}>{this.state.error.message}</p>
        <button
          onClick={() => window.location.reload()}
          style={{ padding: "10px 20px", borderRadius: 999, border: "none", cursor: "pointer", font: "inherit" }}
        >
          Seite neu laden
        </button>
      </div>
    );
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
