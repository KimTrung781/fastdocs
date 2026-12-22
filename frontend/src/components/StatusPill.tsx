import { DOC_STATUS_LABEL, STATUS_LABEL } from "../types";
import type { DocStatus, Status } from "../types";

export default function StatusPill({ status }: { status: Status }) {
  return <span className={`pill pill-${status}`}>{STATUS_LABEL[status]}</span>;
}

const DOC_PILL: Record<DocStatus, string> = {
  queued: "pill",
  processing: "pill pill-in_progress",
  done: "pill pill-done",
  failed: "pill pill-failed",
};

export function DocStatusPill({ status }: { status: DocStatus }) {
  return <span className={DOC_PILL[status]}>{DOC_STATUS_LABEL[status]}</span>;
}
