/**
 * Human-Friendly Number & Metric Formatters for Non-Technical Users
 *
 * Implements presentation-layer formatting:
 * - Round unnecessary decimals
 * - Sensible compact units (e.g. 1.2K, 3.5M)
 * - Clear distinction of actuals vs estimates/predictions
 * - Preservation of exact values for tooltips and deep inspection
 */

export interface FormatOptions {
  isCurrency?: boolean;
  currencySymbol?: string;
  decimals?: number;
}

/**
 * Format a number into an intuitive compact format (e.g. 1.2K, 3.5M, $45.2K).
 */
export function formatCompactNumber(
  val: number | string | null | undefined,
  options: FormatOptions = {}
): string {
  if (val === null || val === undefined || val === '') {
    return '—';
  }

  const num = typeof val === 'number' ? val : Number(val);
  if (isNaN(num)) {
    return String(val);
  }

  const { isCurrency = false, currencySymbol = '$', decimals = 1 } = options;
  const prefix = isCurrency ? currencySymbol : '';
  const absNum = Math.abs(num);
  const sign = num < 0 ? '-' : '';

  if (absNum >= 1_000_000_000) {
    const formatted = (absNum / 1_000_000_000).toFixed(decimals).replace(/\.0+$/, '');
    return `${sign}${prefix}${formatted}B`;
  }
  if (absNum >= 1_000_000) {
    const formatted = (absNum / 1_000_000).toFixed(decimals).replace(/\.0+$/, '');
    return `${sign}${prefix}${formatted}M`;
  }
  if (absNum >= 1_000) {
    const formatted = (absNum / 1_000).toFixed(decimals).replace(/\.0+$/, '');
    return `${sign}${prefix}${formatted}K`;
  }

  // Integer or small decimals
  if (Number.isInteger(num)) {
    return `${prefix}${num.toLocaleString()}`;
  }

  return `${prefix}${num.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

/**
 * Format a full precision number for tooltips and detailed views.
 */
export function formatFullNumber(
  val: number | string | null | undefined,
  options: FormatOptions = {}
): string {
  if (val === null || val === undefined || val === '') {
    return '—';
  }

  const num = typeof val === 'number' ? val : Number(val);
  if (isNaN(num)) {
    return String(val);
  }

  const { isCurrency = false, currencySymbol = '$' } = options;
  const prefix = isCurrency ? currencySymbol : '';

  return `${prefix}${num.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

/**
 * Clean up chart axis or bin labels (e.g. replacing 'undefined' or messy floats).
 */
export function formatAxisLabel(label: any): string {
  if (label === null || label === undefined) return '';
  const str = String(label).trim();
  // If it's an ISO timestamp e.g. 2024-01-01T00:00:00
  if (str.length >= 10 && str.includes('-') && !isNaN(Date.parse(str))) {
    try {
      const d = new Date(str);
      return d.toLocaleDateString(undefined, { month: 'short', year: 'numeric' });
    } catch {
      return str;
    }
  }
  return str;
}
