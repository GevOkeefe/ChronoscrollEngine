import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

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
  const box = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // Hand focus back to whatever had it, so keyboard users keep their place.
    const before = document.activeElement as HTMLElement | null;
    cancel.current?.focus(); // the safe answer is the one under the cursor
    return () => before?.focus?.();
  }, []);

  const onKey = (event: React.KeyboardEvent) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onAnswer(false);
    } else if (event.key === "Tab") {
      // Keep Tab inside the dialog.
      const buttons = Array.from(box.current?.querySelectorAll("button") ?? []);
      const first = buttons[0];
      const last = buttons[buttons.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
  };

  return (
    <div className="modal-backdrop" onClick={() => onAnswer(false)}>
      <div
        ref={box} className="panel modal" role="alertdialog" aria-modal="true"
        aria-label="Please confirm" aria-describedby="confirm-message"
        onKeyDown={onKey} onClick={(e) => e.stopPropagation()}
      >
        <p id="confirm-message">{pending.message}</p>
        <div className="row">
          <button ref={cancel} className="quiet" onClick={() => onAnswer(false)}>Cancel</button>
          <button onClick={() => onAnswer(true)}>{pending.confirmLabel}</button>
        </div>
      </div>
    </div>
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
