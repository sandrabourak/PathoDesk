export const horizontalLogo = "/brand/pathodesk-horizontal.svg";
const monogram = "/brand/pathodesk-monogram.svg";

type LogoProps = {
  variant?: "horizontal" | "monogram";
  decorative?: boolean;
};

export function Logo({ variant = "horizontal", decorative = false }: LogoProps) {
  return <img className={`pathodesk-logo pathodesk-logo--${variant}`}
    src={variant === "monogram" ? monogram : horizontalLogo}
    alt={decorative ? "" : "PathoDesk"} aria-hidden={decorative || undefined} />;
}
