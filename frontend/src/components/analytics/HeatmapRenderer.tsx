import React, { useState } from 'react';
import type { ChartArtifact, DatasetPayload } from '../../types/analytics';
import { formatCompactNumber, formatFullNumber } from '../../utils/formatters';
import { getColorTheme, getThemeInterpolatedColor, type ColorTheme } from '../../utils/colorThemes';

interface HeatmapRendererProps {
  artifact: ChartArtifact;
  dataset: DatasetPayload;
  theme?: ColorTheme;
}

export const HeatmapRenderer: React.FC<HeatmapRendererProps> = ({ artifact, dataset, theme }) => {
  const { dimensions = [], measures = [], data: customData, formatting, title } = artifact;
  const isCurrency = formatting?.is_currency ?? false;

  const rows = customData || dataset.rows || [];
  const dimX = dimensions[0] || (dataset.columns.length > 0 ? dataset.columns[0] : 'x');
  const dimY = dimensions[1] || (dataset.columns.length > 1 ? dataset.columns[1] : 'y');
  const measureKey = measures[0] || (dataset.columns.length > 2 ? dataset.columns[2] : dataset.columns[1] || 'value');

  const [hoveredCell, setHoveredCell] = useState<{ x: string; y: string; val: number } | null>(null);

  // Extract unique X and Y categories
  const xLabels = Array.from(new Set(rows.map((r) => String(r[dimX] ?? '')))).filter(Boolean);
  const yLabels = Array.from(new Set(rows.map((r) => String(r[dimY] ?? '')))).filter(Boolean);

  // Index values in a 2D map
  const matrix: Record<string, Record<string, number>> = {};
  let minVal = Infinity;
  let maxVal = -Infinity;

  rows.forEach((r) => {
    const x = String(r[dimX] ?? '');
    const y = String(r[dimY] ?? '');
    const rawVal = Number(r[measureKey]);
    const val = isNaN(rawVal) ? 0 : rawVal;

    if (!matrix[y]) matrix[y] = {};
    matrix[y][x] = val;

    if (val < minVal) minVal = val;
    if (val > maxVal) maxVal = val;
  });

  if (minVal === Infinity) minVal = 0;
  if (maxVal === -Infinity) maxVal = 100;
  const range = maxVal - minVal || 1;

  const resolvedTheme = theme || getColorTheme(
    formatting?.color_theme,
    `${measureKey} ${title || ''}`,
    false
  );

  const getCellColor = (val: number | undefined) => {
    if (val === undefined) return 'rgba(30, 41, 59, 0.4)';
    const norm = Math.min(Math.max((val - minVal) / range, 0), 1);
    return getThemeInterpolatedColor(resolvedTheme, norm);
  };

  return (
    <div className="analytics-heatmap-container">
      <div className="heatmap-header">
        <div className="heatmap-info">
          <span className="heatmap-axis-label">
            <strong>Rows:</strong> {dimY.replace('_', ' ').toUpperCase()} &nbsp;|&nbsp;{' '}
            <strong>Columns:</strong> {dimX.replace('_', ' ').toUpperCase()}
          </span>
        </div>
        {hoveredCell && (
          <div
            className="heatmap-tooltip-pill"
            style={{
              borderColor: resolvedTheme.tooltipBorder,
              boxShadow: `0 0 12px rgba(${resolvedTheme.rgb}, 0.25)`,
            }}
          >
            <span className="tooltip-coords">
              {hoveredCell.y} × {hoveredCell.x}:
            </span>
            <span className="tooltip-val" style={{ color: resolvedTheme.light }}>
              {formatFullNumber(hoveredCell.val, { isCurrency })}
            </span>
          </div>
        )}
      </div>

      <div className="heatmap-grid-scroll">
        <table className="heatmap-table">
          <thead>
            <tr>
              <th className="heatmap-corner-cell"></th>
              {xLabels.map((x) => (
                <th key={x} className="heatmap-col-header" title={x}>
                  {x}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {yLabels.map((y) => (
              <tr key={y}>
                <th className="heatmap-row-header" title={y}>
                  {y}
                </th>
                {xLabels.map((x) => {
                  const val = matrix[y]?.[x];
                  return (
                    <td
                      key={`${y}-${x}`}
                      className="heatmap-cell"
                      style={{ backgroundColor: getCellColor(val) }}
                      onMouseEnter={() => val !== undefined && setHoveredCell({ x, y, val })}
                      onMouseLeave={() => setHoveredCell(null)}
                      title={val !== undefined ? `${y} - ${x}: ${formatFullNumber(val, { isCurrency })}` : 'No data'}
                    >
                      <span className="cell-compact-val">
                        {val !== undefined ? formatCompactNumber(val, { isCurrency }) : '—'}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="heatmap-legend-bar">
        <span className="legend-bound">{formatCompactNumber(minVal, { isCurrency })} (Low)</span>
        <div className="legend-gradient"></div>
        <span className="legend-bound">{formatCompactNumber(maxVal, { isCurrency })} (High)</span>
      </div>
    </div>
  );
};
