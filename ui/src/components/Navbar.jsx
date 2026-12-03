import { FaHands } from "react-icons/fa6";

const TURN = {
  signer: { icon: "🤟", label: "Signing…" },
  speaker: { icon: "🎤", label: "Speaking…" },
  idle: { icon: "💬", label: "Your turn" },
};

export default function Navbar({ connection = "connecting", turn = "idle" }) {
  const label = {
    online: "AI ready",
    connecting: "Connecting",
    offline: "Offline",
    error: "Needs attention",
  }[connection];
  const current = TURN[turn] || TURN.idle;

  return (
    <header className="topbar">
      <div className="brand-lockup">
        <span className="brand-mark"><FaHands /></span>
        <div>
          <h1>SignBridge</h1>
          <p>Bi-directional communication prototype</p>
        </div>
      </div>
      <div className={`turn-badge turn-${turn}`} role="status" aria-live="polite">
        <span aria-hidden="true">{current.icon}</span>
        {current.label}
      </div>
      <div className={`connection-pill connection-${connection}`}>
        <span />
        {label}
      </div>
    </header>
  );
}
