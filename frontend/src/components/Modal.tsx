import { useEffect, useRef, type ReactNode } from "react";

const FOCUSABLE = "button:not(:disabled), input:not(:disabled), select:not(:disabled), "
  + "textarea:not(:disabled), summary, a[href], [tabindex='0']";
/** Open windows, the last one on top: only that one answers the keyboard. */
const open: symbol[] = [];

/**
 * A window over the page. Focus moves to its first control and goes back afterwards, Tab stays
 * inside, and Escape or a click beside it closes it.
 */
export function Modal({ label, role = "dialog", describedBy, className = "", onClose, children }: {
  label: string;
  role?: "dialog" | "alertdialog";
  describedBy?: string;
  className?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    // Hand focus back to whatever had it, so keyboard users keep their place.
    const before = document.activeElement as HTMLElement | null;
    const me = Symbol(label);
    open.push(me);
    const items = () => Array.from(box.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    items()[0]?.focus();
    // On the document: a button that disables itself while busy drops the focus to the page.
    const onKey = (event: KeyboardEvent) => {
      if (open[open.length - 1] !== me) return;
      if (event.key === "Escape") {
        close.current();
      } else if (event.key === "Tab") {
        const all = items();
        const at = all.indexOf(document.activeElement as HTMLElement);
        if (at < 0 || at === (event.shiftKey ? 0 : all.length - 1)) {
          event.preventDefault();
          all[event.shiftKey ? all.length - 1 : 0]?.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      open.splice(open.indexOf(me), 1);
      before?.focus?.();
    };
  }, [label]);

  return (
    <div className="modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className={`panel modal ${className}`} role={role} aria-modal="true"
        aria-label={label} aria-describedby={describedBy}>
        {children}
      </div>
    </div>
  );
}
