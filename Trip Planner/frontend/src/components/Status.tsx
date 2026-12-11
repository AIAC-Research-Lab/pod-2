import { LoaderCircle } from "lucide-react";

export function Loading({ label = "Loading your travel details…" }: { label?: string }) {
  return (
    <div className="state-card" role="status">
      <LoaderCircle className="spin" size={20} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="state-card state-error" role="alert">
      <span>{message}</span>
      {retry && <button className="button button-outline" onClick={retry}>Try again</button>}
    </div>
  );
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <div className="state-card state-empty">
      <strong>{title}</strong>
      <span>{message}</span>
    </div>
  );
}
