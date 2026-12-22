import { useId, useLayoutEffect, useRef, useState, type ComponentPropsWithRef, type MouseEvent } from "react";
import { Icon, IconGlyph, type IconName } from "./icons";
import type { LucideIcon } from "lucide-react";
import { ariaShortcut, shortcutLabel, type Shortcut } from "./shortcuts";

type Variant = "primary" | "secondary" | "contextual" | "ghost" | "outlined" | "destructive";
type ButtonProps = Omit<ComponentPropsWithRef<"button">, "title"> & {
  variant?: Variant;
  size?: "standard" | "compact";
  icon?: IconName | LucideIcon;
  iconSize?: "inline";
  pending?: boolean;
  feedback?: { confirmed: boolean; pendingLabel?: string; confirmedLabel?: string };
  tooltipContext?: string;
  tooltipSide?: "right";
  shortcut?: Shortcut;
};

let activeTooltip: { trigger: HTMLElement; hide: () => void } | undefined;

function escapeTooltip(event: KeyboardEvent) {
  if (event.key !== "Escape" || event.isComposing || !activeTooltip) return;
  const modal = document.activeElement?.closest("dialog:modal");
  if (!modal || modal.contains(activeTooltip.trigger)) {
    event.preventDefault();
    event.stopPropagation();
  }
  activeTooltip.hide();
}

export function ShortcutLabel({ shortcut }: { shortcut: Shortcut }) {
  return <kbd className="shortcut-label">{shortcutLabel(shortcut)}</kbd>;
}

function Action({ variant = "secondary", size = "standard", icon, iconSize, pending = false, feedback,
  tooltipContext, shortcut, iconLabel, className = "", type = "button", children, disabled,
  link, info, tooltipSide,
  onFocus, onBlur, onPointerEnter, onPointerLeave, onClick, "aria-describedby": description,
  ...props }: ButtonProps & { iconLabel?: string; link?: NavLinkTarget; info?: string }) {
  const tooltipId = useId();
  const [visible, setVisible] = useState(false);
  const anchor = useRef<HTMLElement>(null);
  const bubble = useRef<HTMLSpanElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const keyboard = useRef(false);
  const unavailable = disabled || pending || props["aria-disabled"] === true || props["aria-disabled"] === "true";
  const context = tooltipContext?.trim();
  const confirmed = Boolean(feedback?.confirmed) && !pending;
  const activeShortcut = !unavailable && !confirmed ? shortcut : undefined;
  const hasTooltip = Boolean(context || activeShortcut || iconLabel) && !unavailable && !confirmed;
  const shown = visible && hasTooltip;
  const described = Boolean(activeShortcut || context);
  const glyph = pending ? "loading" : confirmed ? "check" : icon;
  const labelState = pending && feedback?.pendingLabel ? "pending"
    : confirmed && feedback?.confirmedLabel ? "confirmed" : "ready";

  function hide() {
    window.clearTimeout(timer.current);
    setVisible(false);
  }

  function leave() {
    window.clearTimeout(timer.current);
    if (!keyboard.current) timer.current = window.setTimeout(hide, 150);
  }

  useLayoutEffect(() => {
    if (!hasTooltip) {
      keyboard.current = false;
      window.clearTimeout(timer.current);
      setVisible(false);
    }
    return () => window.clearTimeout(timer.current);
  }, [hasTooltip]);

  useLayoutEffect(() => {
    const element = bubble.current;
    const trigger = anchor.current;
    if (!shown || !element || !trigger) return;
    // A native popover shares the top layer with modal dialogs and remains in its theme scope.
    activeTooltip?.hide();
    activeTooltip = { trigger, hide };
    element.showPopover();
    function place() {
      if (!element || !trigger) return;
      const rect = trigger.getBoundingClientRect();
      const viewport = window.visualViewport;
      const left = viewport?.offsetLeft ?? 0;
      const top = viewport?.offsetTop ?? 0;
      const width = viewport?.width ?? document.documentElement.clientWidth;
      const height = viewport?.height ?? document.documentElement.clientHeight;
      const gap = 5;
      const inset = 8;
      if (rect.bottom < top || rect.top > top + height ||
          trigger.closest("[hidden], [inert]") || trigger.getClientRects().length === 0) {
        hide();
        return;
      }
      element.style.maxInlineSize = `${Math.max(1, width - inset * 2)}px`;
      const bounds = element.getBoundingClientRect();
      const below = rect.bottom + gap;
      const above = rect.top - gap - bounds.height;
      const centered = rect.left + (rect.width - bounds.width) / 2;
      const x = Math.max(left + inset, Math.min(centered, left + width - inset - bounds.width));
      const fitsBelow = below + bounds.height <= top + height - inset;
      const fitsAbove = above >= top + inset;
      if (tooltipSide === "right" && rect.right + gap + bounds.width <= left + width - inset) {
        element.style.left = `${rect.right + gap}px`;
        element.style.top = `${Math.max(top + inset, Math.min(rect.top + (rect.height - bounds.height) / 2,
          top + height - inset - bounds.height))}px`;
        return;
      }
      const coversControl = (y: number) => [.2, .5, .8].some(fraction =>
        document.elementsFromPoint(x + bounds.width * fraction, y + bounds.height / 2).some(node =>
          node.closest("button, a[href], input, select, textarea")));
      // Prefer the other side when the default would obscure an adjacent action.
      const y = fitsAbove && (!fitsBelow || (coversControl(below) && !coversControl(above))) ? above : below;
      element.style.left = `${x}px`;
      element.style.top = `${Math.max(top + inset, Math.min(y, top + height - inset - bounds.height))}px`;
    }
    const observer = new IntersectionObserver(([entry]) => { if (!entry.isIntersecting) hide(); });
    observer.observe(trigger);
    const resize = new ResizeObserver(place);
    resize.observe(trigger);
    resize.observe(element);
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    window.visualViewport?.addEventListener("resize", place);
    window.visualViewport?.addEventListener("scroll", place);
    window.addEventListener("popstate", hide);
    document.addEventListener("keydown", escapeTooltip, true);
    return () => {
      if (activeTooltip?.hide === hide) {
        activeTooltip = undefined;
        document.removeEventListener("keydown", escapeTooltip, true);
      }
      element.hidePopover();
      observer.disconnect();
      resize.disconnect();
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
      window.visualViewport?.removeEventListener("resize", place);
      window.visualViewport?.removeEventListener("scroll", place);
      window.removeEventListener("popstate", hide);
    };
  }, [shown, tooltipSide]);

  function enter(trigger: HTMLElement, pointer: string) {
    if (hasTooltip && pointer !== "touch") {
      anchor.current = trigger;
      window.clearTimeout(timer.current);
      if (!shown) timer.current = window.setTimeout(() => setVisible(true), 380);
    }
  }
  function focus(trigger: HTMLElement) {
    keyboard.current = hasTooltip && trigger.matches(":focus-visible");
    if (keyboard.current) {
      anchor.current = trigger;
      window.clearTimeout(timer.current);
      setVisible(true);
    }
  }
  function blur() { keyboard.current = false; hide(); }

  const navigationContent = <>
    {typeof icon === "string" && <Icon name={icon} size="inline" />}
    {children && <span>{children}</span>}
  </>;

  return <>
    {link ? <a {...link} className={className} aria-label={iconLabel}
      aria-current={props["aria-current"]} onPointerEnter={event => enter(event.currentTarget, event.pointerType)}
      onPointerLeave={leave} onFocus={event => focus(event.currentTarget)} onBlur={blur}
      onClick={event => { hide(); link.onClick?.(event); }}>{navigationContent}</a>
    : info ? <span className={className} role="group" tabIndex={0} aria-label={info}
      onPointerEnter={event => enter(event.currentTarget, event.pointerType)} onPointerLeave={leave}
      onFocus={event => focus(event.currentTarget)} onBlur={blur}>{navigationContent}</span>
    : <button {...props} className={`action-button ${className}`} type={type}
      data-variant={variant} data-size={size} data-icon-only={Boolean(iconLabel) || undefined}
      aria-label={iconLabel ?? props["aria-label"]}
      disabled={disabled} aria-busy={pending || props["aria-busy"]}
      aria-disabled={pending || props["aria-disabled"]}
      data-confirmed={confirmed || undefined}
      aria-keyshortcuts={activeShortcut ? ariaShortcut(activeShortcut) : undefined}
      aria-describedby={[description, shown && described ? tooltipId : undefined].filter(Boolean).join(" ") || undefined}
      onPointerEnter={event => {
        onPointerEnter?.(event);
        enter(event.currentTarget, event.pointerType);
      }}
      onPointerLeave={event => { onPointerLeave?.(event); leave(); }}
      onFocus={event => {
        onFocus?.(event);
        focus(event.currentTarget);
      }}
      onBlur={event => { onBlur?.(event); blur(); }}
      onClick={event => {
        hide();
        if (pending || props["aria-disabled"] === true || props["aria-disabled"] === "true") {
          event.preventDefault();
          event.stopPropagation();
        } else onClick?.(event);
      }}>
      {icon && glyph && <span className="action-icon" aria-hidden="true">
        {typeof glyph === "string"
          ? <Icon name={glyph} size={iconSize ?? (size === "compact" ? "small" : iconLabel ? "standard" : "inline")} />
          : <IconGlyph glyph={glyph} size={iconSize ?? (size === "compact" ? "small" : iconLabel ? "standard" : "inline")} />}
      </span>}
      {children && (feedback ? <span className="action-label">
        <span data-current={labelState === "ready"}>{children}</span>
        {feedback.pendingLabel && <span data-current={labelState === "pending"}>{feedback.pendingLabel}</span>}
        {feedback.confirmedLabel && <span data-current={labelState === "confirmed"}>{feedback.confirmedLabel}</span>}
      </span> : <span>{children}</span>)}
    </button>}
    {hasTooltip && <span ref={bubble} id={tooltipId} role="tooltip" popover="manual" className="action-tooltip"
      onPointerEnter={() => window.clearTimeout(timer.current)} onPointerLeave={leave}>
      {iconLabel && <span aria-hidden={described || undefined}>{iconLabel}</span>}
      {context && <span>{context}</span>}
      {activeShortcut && <ShortcutLabel shortcut={activeShortcut} />}
    </span>}
  </>;
}

export function Button(props: ButtonProps) {
  return <Action {...props} />;
}

export function IconButton({ label, variant = "ghost", ...props }:
  Omit<ButtonProps, "children" | "aria-label" | "icon"> & { label: string; icon: IconName | LucideIcon }) {
  return <Action {...props} variant={variant} iconLabel={label} />;
}

type NavLinkTarget = { href: string; target?: "_blank"; rel?: string; onClick?: (event: MouseEvent<HTMLAnchorElement>) => void };
export function NavigationLink({ link, label, icon, compact, current }: {
  link: NavLinkTarget; label: string; icon: IconName; compact: boolean; current?: boolean;
}) {
  return <Action link={link} className="shell-nav-row" icon={icon} iconLabel={compact ? label : undefined}
    tooltipSide="right" aria-current={current ? "page" : undefined}>{!compact && label}</Action>;
}

export function IdentityTooltip({ label, initials }: { label: string; initials: string }) {
  return <Action info={label} iconLabel={label} tooltipSide="right" className="shell-identity">{initials}</Action>;
}
