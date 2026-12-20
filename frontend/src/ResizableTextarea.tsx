import { useLayoutEffect, useRef, type ComponentPropsWithRef } from "react";

type Props = ComponentPropsWithRef<"textarea"> & { maxAutoRows?: number; resizeContext?: string };

export function ResizableTextarea({ rows = 3, maxAutoRows = 10, resizeContext, ref, className = "", onInput, ...props }: Props) {
  const control = useRef<HTMLTextAreaElement>(null);
  const sizes = useRef(new Map<string, number>());
  const applied = useRef("");
  const context = resizeContext ?? "";
  const measure = useRef<() => void>(() => {});

  useLayoutEffect(() => {
    const node = control.current;
    if (!node) return;
    node.style.height = "";
    applied.current = "";
    function resize() {
      if (!node || !node.clientWidth) return;
      if (node.style.height && node.style.height !== applied.current) {
        sizes.current.set(context, parseFloat(node.style.height));
      }
      const style = getComputedStyle(node);
      const line = parseFloat(style.lineHeight);
      const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
      const borders = parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
      const minimum = Math.ceil(rows * line + padding + borders);
      const manual = sizes.current.get(context);
      let next = manual === undefined ? minimum : Math.max(Math.ceil(line + padding + borders), manual);
      if (manual === undefined) {
        const scroll = node.scrollTop;
        node.style.height = "auto";
        const limit = Math.ceil(Math.max(rows, maxAutoRows) * line + padding + borders);
        next = Math.max(minimum, Math.min(limit, node.scrollHeight + borders));
        node.style.height = `${next}px`;
        node.scrollTop = scroll;
      }
      applied.current = `${next}px`;
      if (node.style.height !== applied.current) node.style.height = applied.current;
    }
    resize();
    measure.current = resize;
    let width = node.clientWidth;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      if (width === node.clientWidth && node.style.height === applied.current) return;
      width = node.clientWidth;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(resize);
    });
    observer.observe(node);
    const appearance = new MutationObserver(resize);
    appearance.observe(document.documentElement, { attributes: true, attributeFilter: ["data-report-reading-size", "style"] });
    return () => {
      if (node.style.height && node.style.height !== applied.current) sizes.current.set(context, parseFloat(node.style.height));
      observer.disconnect();
      appearance.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [context, rows, maxAutoRows]);

  useLayoutEffect(() => { measure.current(); }, [props.value]);
  return <textarea {...props} className={`resizable-textarea ${className}`} rows={rows}
    ref={node => {
      control.current = node;
      if (typeof ref === "function") return ref(node);
      if (ref) ref.current = node;
    }} onInput={event => { onInput?.(event); measure.current(); }} />;
}
