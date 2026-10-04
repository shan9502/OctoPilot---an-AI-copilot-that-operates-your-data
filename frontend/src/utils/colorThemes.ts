/**
 * Curated Executive Color Themes for Analytics Visualizations
 *
 * Implements professional, cohesive palette ramps that eliminate high-contrast,
 * random rainbow "candy shop" artifacts. Provides semantic contextual matching
 * (e.g., revenue -> emerald growth, churn -> warm amber, traffic -> oceanic cyan).
 */

export interface ColorTheme {
  id: string;
  name: string;
  description: string;
  primary: string;       // Dominant visual element (bars, main lines)
  secondary: string;     // Supporting element / hover state
  accent: string;        // Deep accent or border highlight
  dark: string;          // Deep background or contrast anchor
  light: string;         // Light tint
  rgb: string;           // R, G, B components for transparent overlays
  gradient: {
    from: string;
    to: string;
  };
  areaGradient: {
    fromOpacity: number;
    toOpacity: number;
  };
  // Tonal ramp for single-family categorical composition (Pie, Donut, Funnel, Stacked Area)
  tonalRamp: string[];
  // Complementary secondary series color for combo charts (harmonious pair)
  comboSecondary: string;
  tooltipBorder: string;
}

export const COLOR_THEMES: Record<string, ColorTheme> = {
  corporate_indigo: {
    id: 'corporate_indigo',
    name: 'Corporate Indigo',
    description: 'Executive navy & indigo tones for corporate operations and compensation',
    primary: '#6366f1',
    secondary: '#818cf8',
    accent: '#4f46e5',
    dark: '#312e81',
    light: '#c7d2fe',
    rgb: '99, 102, 241',
    gradient: {
      from: '#818cf8',
      to: '#4338ca',
    },
    areaGradient: {
      fromOpacity: 0.45,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#3730a3', // 700 - Deep primary slice
      '#4f46e5', // 600
      '#6366f1', // 500
      '#818cf8', // 400
      '#a5b4fc', // 300
      '#c7d2fe', // 200
      '#e0e7ff', // 100 - Subtlest slice
    ],
    comboSecondary: '#38bdf8', // Harmonious oceanic sky
    tooltipBorder: '#4338ca',
  },

  emerald_growth: {
    id: 'emerald_growth',
    name: 'Emerald Growth',
    description: 'Refined forest, emerald & jade tones for revenue, margin & financial expansion',
    primary: '#10b981',
    secondary: '#34d399',
    accent: '#059669',
    dark: '#064e3b',
    light: '#a7f3d0',
    rgb: '16, 185, 129',
    gradient: {
      from: '#34d399',
      to: '#047857',
    },
    areaGradient: {
      fromOpacity: 0.48,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#065f46', // 800
      '#047857', // 700
      '#059669', // 600
      '#10b981', // 500
      '#34d399', // 400
      '#6ee7b7', // 300
      '#a7f3d0', // 200
    ],
    comboSecondary: '#0ea5e9', // Deep cyan
    tooltipBorder: '#059669',
  },

  oceanic_cyan: {
    id: 'oceanic_cyan',
    name: 'Oceanic Cyan',
    description: 'Crisp azure, teal & sky tones for traffic, operations, and geography',
    primary: '#0ea5e9',
    secondary: '#38bdf8',
    accent: '#0284c7',
    dark: '#0c4a6e',
    light: '#bae6fd',
    rgb: '14, 165, 233',
    gradient: {
      from: '#38bdf8',
      to: '#0284c7',
    },
    areaGradient: {
      fromOpacity: 0.42,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#075985', // 800
      '#0284c7', // 700
      '#0ea5e9', // 500
      '#38bdf8', // 400
      '#7dd3fc', // 300
      '#bae6fd', // 200
      '#e0f2fe', // 100
    ],
    comboSecondary: '#818cf8', // Periwinkle indigo
    tooltipBorder: '#0284c7',
  },

  amber_executive: {
    id: 'amber_executive',
    name: 'Executive Amber',
    description: 'Warm terracotta, bronze & amber for expenses, churn, and operational risk',
    primary: '#d97706',
    secondary: '#f59e0b',
    accent: '#b45309',
    dark: '#78350f',
    light: '#fde68a',
    rgb: '217, 119, 6',
    gradient: {
      from: '#fbbf24',
      to: '#b45309',
    },
    areaGradient: {
      fromOpacity: 0.40,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#78350f', // 900
      '#92400e', // 800
      '#b45309', // 700
      '#d97706', // 600
      '#f59e0b', // 500
      '#fbbf24', // 400
      '#fde68a', // 200
    ],
    comboSecondary: '#6366f1', // Indigo anchor
    tooltipBorder: '#b45309',
  },

  royal_violet: {
    id: 'royal_violet',
    name: 'Royal Violet',
    description: 'Deep amethyst & violet for predictive estimates, AI, and executive forecasts',
    primary: '#8b5cf6',
    secondary: '#a78bfa',
    accent: '#7c3aed',
    dark: '#4c1d95',
    light: '#c4b5fd',
    rgb: '139, 92, 246',
    gradient: {
      from: '#a78bfa',
      to: '#6d28d9',
    },
    areaGradient: {
      fromOpacity: 0.44,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#5b21b6', // 800
      '#6d28d9', // 700
      '#7c3aed', // 600
      '#8b5cf6', // 500
      '#a78bfa', // 400
      '#c4b5fd', // 300
      '#ede9fe', // 100
    ],
    comboSecondary: '#34d399', // Mint accent
    tooltipBorder: '#7c3aed',
  },

  slate_steel: {
    id: 'slate_steel',
    name: 'Slate Steel',
    description: 'Minimalist graphite & cool slate for neutral benchmarks and distributions',
    primary: '#64748b',
    secondary: '#94a3b8',
    accent: '#475569',
    dark: '#1e293b',
    light: '#cbd5e1',
    rgb: '100, 116, 139',
    gradient: {
      from: '#94a3b8',
      to: '#475569',
    },
    areaGradient: {
      fromOpacity: 0.35,
      toOpacity: 0.02,
    },
    tonalRamp: [
      '#334155', // 700
      '#475569', // 600
      '#64748b', // 500
      '#94a3b8', // 400
      '#cbd5e1', // 300
      '#e2e8f0', // 200
    ],
    comboSecondary: '#6366f1', // Indigo accent
    tooltipBorder: '#475569',
  },
};

/**
 * Calibrated categorical palette for charts with multiple distinct series
 * that require visual separation without resorting to neon / candy shop hues.
 */
export const HARMONIC_CATEGORICAL_PALETTE = [
  '#6366f1', // Indigo
  '#0ea5e9', // Oceanic Sky
  '#10b981', // Emerald
  '#f59e0b', // Amber
  '#8b5cf6', // Violet
  '#06b6d4', // Teal/Cyan
  '#64748b', // Slate
];

/**
 * Resolve the appropriate color theme using explicit request or semantic cues.
 */
export function getColorTheme(
  themeName?: string,
  metricOrTitle?: string,
  isEstimate?: boolean
): ColorTheme {
  // 1. Explicit theme match
  if (themeName && COLOR_THEMES[themeName]) {
    return COLOR_THEMES[themeName];
  }

  // 2. Projected forecast or estimate -> Royal Violet
  if (isEstimate) {
    return COLOR_THEMES.royal_violet;
  }

  const text = (metricOrTitle || '').replace(/_/g, ' ').toLowerCase();

  // 3. Forecast / prediction / intelligence / score -> Royal Violet
  if (/\b(forecast|predict|estimate|projection|trend|score|ai|model|confidence)\b/.test(text)) {
    return COLOR_THEMES.royal_violet;
  }

  // 4. Financial gain / revenue / profit / sales -> Emerald Growth
  if (/\b(revenue|profit|margin|sales|gain|growth|earning|income|surplus|arr|mrr)\b/.test(text)) {
    return COLOR_THEMES.emerald_growth;
  }

  // 5. Expenses / churn / risk / cost / cancellation -> Executive Amber
  if (/\b(cost|expense|churn|loss|risk|defect|latency|bounce|drop|fail|cancel|debt|overrun)\b/.test(text)) {
    return COLOR_THEMES.amber_executive;
  }

  // 6. Operations / traffic / visits / geography / network -> Oceanic Cyan
  if (/\b(user|traffic|visit|session|click|stream|country|region|geo|city|node|device|location)\b/.test(text)) {
    return COLOR_THEMES.oceanic_cyan;
  }

  // 7. Distributions / benchmark -> Slate Steel
  if (/\b(distribution|histogram|frequency|benchmark)\b/.test(text)) {
    return COLOR_THEMES.slate_steel;
  }

  // 8. Default corporate indigo
  return COLOR_THEMES.corporate_indigo;
}

/**
 * Return an RGBA string for a given theme and opacity.
 */
export function getThemeRgba(theme: ColorTheme, opacity: number): string {
  return `rgba(${theme.rgb}, ${Math.min(Math.max(opacity, 0), 1)})`;
}

/**
 * Interpolate a cell color for heatmaps / density grids based on the theme.
 */
export function getThemeInterpolatedColor(theme: ColorTheme, normalizedValue: number): string {
  const norm = Math.min(Math.max(normalizedValue, 0), 1);
  const opacity = 0.12 + norm * 0.76;
  return `rgba(${theme.rgb}, ${opacity.toFixed(2)})`;
}
