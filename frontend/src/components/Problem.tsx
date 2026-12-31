import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { tr } from "../i18n";

interface Props {
  at: string; // the page's address: another page gets a fresh start
  children: ReactNode;
}

/** If a page breaks, say so and offer a way on, instead of leaving an empty window. */
export default class Problem extends Component<Props, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack);
  }

  componentDidUpdate(before: Props) {
    if (this.state.broken && before.at !== this.props.at) this.setState({ broken: false });
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="page narrow">
        <h1>{tr("Something went wrong on this page")}</h1>
        <p>{tr("What you saved earlier is safe. Go back to the dashboard and try again.")}</p>
        <button
          className="btn btn-primary"
          onClick={() => {
            window.location.hash = "#/";
            window.location.reload();
          }}
        >
          {tr("Go to the dashboard")}
        </button>
      </div>
    );
  }
}
