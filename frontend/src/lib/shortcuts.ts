/** Keyboard shortcuts, listed on the settings page. */
const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
const MOD = isMac ? "⌘" : "Ctrl";

export const SHORTCUTS: { keys: string[]; action: string }[] = [
  { keys: [MOD, "K"], action: "New conversation" },
  { keys: ["/"], action: "Focus the question box" },
  { keys: ["Enter"], action: "Send question" },
  { keys: ["Shift", "Enter"], action: "New line in question" },
  { keys: ["Esc"], action: "Close the source viewer / stop answering" },
];
