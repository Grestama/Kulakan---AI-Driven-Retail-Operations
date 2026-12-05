/**
 * Programmatic Kulakan Material You Design Tokens mirror.
 * Primary seed: #305a9c | Secondary accent seed: #ffc95f.
 */

export const KULAKAN_COLORS = {
  primary: "#305A9C",
  primaryHover: "#254880",
  primaryActive: "#1C3967",
  primarySoft: "#E8EFFA",
  primaryBorder: "#C5D7F2",
  secondary: "#FFC95F",
  secondaryHover: "#F2B741",
  secondarySoft: "#FFF6DF",
  secondaryForeground: "#2E2000",
  tape: "#FFF1C7",
  background: "#F4F6FA",
  surface: "#FFFFFF",
  surfaceSubtle: "#EDF1F7",
  border: "#D7DFEC",
  borderStrong: "#B4C2D6",
  textPrimary: "#131B26",
  textSecondary: "#465266",
  textMuted: "#667387",
  success: "#166F45",
  successSoft: "#E8F6EE",
  warning: "#8A5300",
  warningSoft: "#FFF4DC",
  danger: "#B42318",
  dangerSoft: "#FDEEEE",
  info: "#305A9C",
  infoSoft: "#E8EFFA",
  neutral: "#465266",
  neutralSoft: "#EDF1F7",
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

export type SemanticTone = "success" | "warning" | "danger" | "info" | "neutral";
