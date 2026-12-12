/**
 * A link of the normal view: a plain <a> whose click goes through our router
 * (web/navigation.ts). A click with a modifier, or to another tab, stays the
 * browser's.
 */

import type { AnchorHTMLAttributes, MouseEvent, Ref } from "react";

import { navigate } from "./navigation";

interface LinkProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  href: string;
  replace?: boolean;
  ref?: Ref<HTMLAnchorElement>;
}

const plainClick = (e: MouseEvent<HTMLAnchorElement>) =>
  e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && !e.currentTarget.target;

export default function Link({ href, replace, onClick, ...rest }: LinkProps) {
  return (
    <a
      {...rest}
      href={href}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || !plainClick(e)) return;
        e.preventDefault();
        navigate(href, replace);
      }}
    />
  );
}
