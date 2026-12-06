/**
 * Programmatic Kulakan Design & Motion Tokens mirror (Phase 17 & 18).
 * Palette: Nordic Slate Navy (#39455B) & Steel Blue (#485D72 / #5D6F87)
 *          paired with Warm Terracotta Coral (#F08F5C).
 * Both Light & Dark palettes share the exact same hue family (~214 deg slate, ~21 deg coral).
 */

export const KULAKAN_COLORS = {
  primary: "#39455B",
  primaryMid: "#485D72",
  primaryLight: "#5D6F87",
  primaryHover: "#2D384B",
  primaryActive: "#253042",
  primarySoft: "#EBF0F5",
  primaryBorder: "#6F829B",
  secondary: "#F08F5C",
  secondaryHover: "#E27A46",
  secondaryActive: "#D36A36",
  secondarySoft: "#FDF1EA",
  secondaryBorder: "#DF8654",
  secondaryForeground: "#2A160B",
  tape: "#FDEBE0",
  tapeBorder: "#CF723E",
  background: "#F3F4F7",
  surface: "#FFFFFF",
  surfaceElevated: "#FCFCFD",
  surfaceSubtle: "#EAEFF4",
  surfaceHover: "#DFE6EE",
  border: "#8A9BB0",
  borderSubtle: "#B1BFD0",
  borderStrong: "#5D6F87",
  textPrimary: "#253042",
  textSecondary: "#4E5E72",
  textMuted: "#667588",
  success: "#2E694C",
  successSoft: "#EBF4EF",
  warning: "#964B1B",
  warningSoft: "#FDF1E7",
  danger: "#B2352C",
  dangerSoft: "#FDEEEC",
  info: "#485D72",
  infoSoft: "#EBF0F5",
  neutral: "#4E5E72",
  neutralSoft: "#EAEFF4",
} as const;

export const KULAKAN_DARK_COLORS = {
  primary: "#9AB4CF",
  primaryMid: "#7D9AB8",
  primaryLight: "#B4C8DE",
  primaryHover: "#AEC5DD",
  primaryActive: "#839FBA",
  primarySoft: "#223044",
  primaryBorder: "#637C9A",
  secondary: "#E99668",
  secondaryHover: "#F0A77E",
  secondaryActive: "#DC8353",
  secondarySoft: "#2E221D",
  secondaryBorder: "#C2744A",
  secondaryForeground: "#231209",
  tape: "#34261F",
  tapeBorder: "#CF7D52",
  background: "#111720",
  surfaceSidebar: "#151D28",
  surface: "#1B2432",
  surfaceInput: "#161F2B",
  surfaceOverlay: "#202B3B",
  surfaceElevated: "#232F41",
  surfaceSubtle: "#243143",
  surfaceHover: "#2D3C52",
  border: "#556A84",
  borderSubtle: "#38485E",
  borderStrong: "#748BA7",
  textPrimary: "#E8EDF4",
  textSecondary: "#B4C0CF",
  textMuted: "#8F9FB3",
  success: "#6EC999",
  successSoft: "#172E24",
  warning: "#F0AB6A",
  warningSoft: "#312418",
  danger: "#F08A82",
  dangerSoft: "#331D1E",
  info: "#9AB4CF",
  infoSoft: "#1E2D40",
  neutral: "#B4C0CF",
  neutralSoft: "#243143",
} as const;

/**
 * Theme-aware CSS variable references for SVG charts and inline styles.
 * Resolves to exact Light Mode values in :root and adapted Dark Mode values under html[data-theme="dark"].
 */
export const KULAKAN_CHART_COLORS = {
  primary: "var(--color-primary)",
  primaryLight: "var(--color-primary-light)",
  secondary: "var(--color-secondary)",
  success: "var(--color-success)",
  warning: "var(--color-warning)",
  danger: "var(--color-danger)",
  info: "var(--color-info)",
  textSecondary: "var(--color-text-secondary)",
  textMuted: "var(--color-text-muted)",
  borderStrong: "var(--color-border-strong)",
} as const;

export const KULAKAN_BREAKPOINTS = {
  xs: 320,
  sm: 375,
  md: 768,
  lg: 1024,
  xl: 1280,
  "2xl": 1440,
} as const;

export const KULAKAN_DIMENSIONS = {
  sidebarWidthPx: 272,
  topbarHeightPx: 68,
  minTouchTargetPx: 44,
  containerMaxWidthPx: 1312,
} as const;

export const KULAKAN_MOTION = {
  durationInstantMs: 110,
  durationFastMs: 160,
  durationNormalMs: 220,
  durationSlowMs: 340,
  durationOverlayExitMs: 140,
  durationNavDebounceMs: 140,
  durationLoaderMs: 1500,
  easeStandard: "cubic-bezier(0.2, 0, 0, 1)",
  easeEmphasizedDecel: "cubic-bezier(0.05, 0.7, 0.1, 1)",
  easeEmphasizedAccel: "cubic-bezier(0.3, 0, 0.8, 0.15)",
  easeSpringSoft: "cubic-bezier(0.22, 1, 0.36, 1)",
  easePop: "cubic-bezier(0.34, 1.56, 0.64, 1)",
} as const;

export const KULAKAN_RADII = {
  sm: "0.625rem",
  md: "0.875rem",
  lg: "1.25rem",
  xl: "1.5rem",
  "2xl": "1.75rem",
  full: "9999px",
} as const;

export type SemanticTone = "success" | "warning" | "danger" | "info" | "neutral";
