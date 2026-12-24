import { useCallback, useState, type ReactNode } from "react";
import { Modal } from "./Modal";

interface Pending {
  message: string;
  confirmLabel: string;
  resolve: (ok: boolean) => void;
}

/** A modal question with two answers. Escape and the backdrop mean "no". */
function ConfirmDialog({ pending, onAnswer }: {
  pending: Pending;
  onAnswer: (ok: boolean) => void;
}) {
  return (
    <Modal label="Please confirm" role="alertdialog" describedBy="confirm-message"
      onClose={() => onAnswer(false)}>
      <p id="confirm-message">{pending.message}</p>
      <div className="row">
        {/* First, so the safe answer is the one that has the focus. */}
        <button className="quiet" onClick={() => onAnswer(false)}>Cancel</button>
        <button onClick={() => onAnswer(true)}>{pending.confirmLabel}</button>
      </div>
    </Modal>
  );
}

/**
 * An in-page replacement for window.confirm:
 *   const { confirm, dialog } = useConfirm();
 *   if (!(await confirm("Really?", "Yes, do it"))) return;
 * Render `dialog` once in the component.
 */
export function useConfirm(): {
  confirm: (message: string, confirmLabel?: string) => Promise<boolean>;
  dialog: ReactNode;
} {
  const [pending, setPending] = useState<Pending | null>(null);

  const confirm = useCallback(
    (message: string, confirmLabel = "Confirm") =>
      new Promise<boolean>((resolve) => setPending({ message, confirmLabel, resolve })),
    [],
  );
  const answer = (ok: boolean) => {
    pending?.resolve(ok);
    setPending(null);
  };
  return {
    confirm,
    dialog: pending ? <ConfirmDialog pending={pending} onAnswer={answer} /> : null,
  };
}
