"use client";

/**
 * Confirming on the button itself, instead of a dialog: the first click turns it into
 * "Confirmar?" for a few seconds, the second one does it. For things that can't be undone
 * (deleting conversations, projects, procedures, memory).
 *
 *   <ConfirmButton onConfirm={...}>Apagar</ConfirmButton>
 *
 *   const { armed, press } = useArmed();     several on one list (menu items)
 *   onSelect={(e) => press(chat.id, e) && remove(chat)}  label: armed(chat.id) ? "Confirmar?" : "Apagar"
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

const ARMED_MS = 4000;

export function useArmed(ms = ARMED_MS) {
  const [key, setKey] = useState<string | null>(null);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const armed = useCallback((k: string) => key === k, [key]);
  /** True when this is the confirming click; the first one arms (and keeps a menu open). */
  const press = useCallback(
    (k: string, e?: { preventDefault(): void }) => {
      window.clearTimeout(timer.current);
      if (key === k) {
        setKey(null);
        return true;
      }
      e?.preventDefault();
      setKey(k);
      timer.current = window.setTimeout(() => setKey(null), ms);
      return false;
    },
    [key, ms],
  );
  return { armed, press };
}

export function ConfirmButton({
  onConfirm,
  children,
  confirmLabel = "Confirmar?",
  ...props
}: Omit<React.ComponentProps<typeof Button>, "onClick"> & { onConfirm: () => void; confirmLabel?: string }) {
  const { armed, press } = useArmed();
  return (
    <Button
      {...props}
      aria-live="polite"
      onClick={() => press("it") && onConfirm()}
      className={[props.className, armed("it") ? "text-destructive font-semibold" : ""].filter(Boolean).join(" ")}
    >
      {armed("it") ? confirmLabel : children}
    </Button>
  );
}
