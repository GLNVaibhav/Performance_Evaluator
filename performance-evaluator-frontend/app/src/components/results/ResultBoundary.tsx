import { Component, type ReactNode } from "react";

// Optional result extensions can evolve independently. Never leave a blank
// dashboard or retain a partial successful presentation if rendering fails.
export class ResultBoundary extends Component<{children: ReactNode}, {failed: boolean}> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <p role="alert">Unable to display result: incompatible API evidence. Reload after checking backend compatibility. No measurements are assumed.</p>
      : this.props.children;
  }
}
