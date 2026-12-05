// ================================================================
// ModelStatusBar.jsx — Online / offline bar for the fine-tuned model
// ================================================================
// Props:
//   status — what useModelStatus() returns ({ kind, label, detail, refresh })
// StatusDot is the coloured dot used next to "FretBot".
// ================================================================

const DOT = {
  fine_tuned: 'bg-green-400 shadow-[0_0_6px_2px_rgba(74,222,128,0.5)]',
  other: 'bg-amber-400 shadow-[0_0_6px_2px_rgba(251,191,36,0.5)]',
  mock: 'bg-amber-400 shadow-[0_0_6px_2px_rgba(251,191,36,0.5)]',
  offline: 'bg-red-500 shadow-[0_0_6px_2px_rgba(239,68,68,0.5)]',
  checking: 'bg-gray-400',
};

const BAR = {
  fine_tuned: 'bg-green-400/10',
  other: 'bg-amber-400/10',
  mock: 'bg-amber-400/10',
  offline: 'bg-red-500/10',
  checking: 'bg-card',
};

export const STATUS_TEXT = {
  fine_tuned: 'text-green-400',
  other: 'text-amber-400',
  mock: 'text-amber-400',
  offline: 'text-red-400',
  checking: 'text-muted-foreground',
};

export function StatusDot({ kind, className = '' }) {
  return <span className={`inline-block w-2 h-2 shrink-0 rounded-full ${DOT[kind] || DOT.checking} ${className}`} aria-hidden="true" />;
}

// Shown only while the back end is starting or offline. When the model is ready there is no bar (Jay, 2026-12-05).
export default function ModelStatusBar({ status }) {
  if (status.kind !== 'offline' && status.kind !== 'checking') return null;
  return (
    <div className={`shrink-0 border-b border-border ${BAR[status.kind] || BAR.checking}`} role="status" aria-live="polite">
      <div className="mx-auto max-w-7xl lg:max-w-none flex flex-wrap items-center gap-x-3 gap-y-1 px-4 sm:px-6 py-2 font-chat text-xs">
        <StatusDot kind={status.kind} />
        <span className="font-semibold text-foreground">{status.label}</span>
        {status.detail && <span className="min-w-0 text-muted-foreground">{status.detail}</span>}
        <button
          type="button"
          onClick={status.refresh}
          className="ml-auto rounded-lg border border-border bg-secondary px-2.5 py-1 text-xs text-foreground hover:opacity-85"
        >
          Check again
        </button>
      </div>
    </div>
  );
}
