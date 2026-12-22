import { useWorkspaceSurface } from "./WorkspaceAppearance";

export const horizontalLogo = "/brand/pathodesk-horizontal.svg";
const darkHorizontalLogo = "/brand/pathodesk-horizontal-dark.svg";
const monogram = "/brand/pathodesk-monogram.svg";

type LogoProps = {
  variant?: "horizontal" | "monogram";
  decorative?: boolean;
  surface?: "light" | "dark";
};

export function Logo({ variant = "horizontal", decorative = false, surface }: LogoProps) {
  const workspaceSurface = useWorkspaceSurface();
  const horizontal = (surface ?? workspaceSurface) === "dark" ? darkHorizontalLogo : horizontalLogo;
  return <img className={`pathodesk-logo pathodesk-logo--${variant}`}
    src={variant === "monogram" ? monogram : horizontal}
    alt={decorative ? "" : "PathoDesk"} aria-hidden={decorative || undefined} />;
}
