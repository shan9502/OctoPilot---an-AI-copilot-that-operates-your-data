import React from 'react';
import { ArrowDown } from 'lucide-react';
import type { ChartArtifact, DatasetPayload } from '../../types/analytics';
import { formatCompactNumber, formatFullNumber } from '../../utils/formatters';
import { getColorTheme, type ColorTheme } from '../../utils/colorThemes';

interface FunnelRendererProps {
  artifact: ChartArtifact;
  dataset: DatasetPayload;
  theme?: ColorTheme;
}

export const FunnelRenderer: React.FC<FunnelRendererProps> = ({ artifact, dataset, theme }) => {
  const { dimensions = [], measures = [], data: customData, formatting, title } = artifact;
  const isCurrency = formatting?.is_currency ?? false;

  const rows = customData || dataset.rows || [];
  const stageKey = dimensions[0] || (dataset.columns.length > 0 ? dataset.columns[0] : 'stage');
  const countKey = measures[0] || (dataset.columns.length > 1 ? dataset.columns[1] : 'count');

  const resolvedTheme = theme || getColorTheme(
    formatting?.color_theme,
    `${countKey} ${title || ''}`,
    false
  );

  if (!rows || rows.length === 0) {
    return <div className="p-4 text-center text-slate-400">No funnel data available</div>;
  }

  const baseCount = Number(rows[0][countKey]) || 1;

  return (
    <div className="analytics-funnel-container">
      <div className="funnel-stages-wrapper">
        {rows.map((row, idx) => {
          const stageName = String(row[stageKey] ?? `Stage ${idx + 1}`);
          const count = Number(row[countKey]) || 0;
          const prevCount = idx > 0 ? Number(rows[idx - 1][countKey]) || 0 : count;

          const pctOfTop = Math.round((count / baseCount) * 100);
          const dropOffPct = prevCount > 0 ? Math.round(((prevCount - count) / prevCount) * 100) : 0;
          const barWidthPercent = Math.max(pctOfTop, 12);

          return (
            <React.Fragment key={idx}>
              {idx > 0 && (
                <div className="funnel-connector">
                  <ArrowDown size={14} className="text-slate-500" />
                  {dropOffPct > 0 && (
                    <span className="dropoff-badge">-{dropOffPct}% drop</span>
                  )}
                </div>
              )}
              <div
                className="funnel-stage-card"
                title={`${stageName}: ${formatFullNumber(count, { isCurrency })} (${pctOfTop}% of total)`}
              >
                <div className="stage-meta">
                  <span className="stage-name">{stageName}</span>
                  <div className="stage-values">
                    <span className="stage-count">
                      {formatCompactNumber(count, { isCurrency })}
                    </span>
                    <span className="stage-pct">{pctOfTop}%</span>
                  </div>
                </div>
                <div className="stage-bar-track">
                  <div
                    className="stage-bar-fill"
                    style={{
                      width: `${barWidthPercent}%`,
                      background: `linear-gradient(90deg, ${resolvedTheme.primary}, ${resolvedTheme.tonalRamp[idx % resolvedTheme.tonalRamp.length]})`,
                      boxShadow: `0 0 10px rgba(${resolvedTheme.rgb}, 0.2)`,
                    }}
                  />
                </div>
              </div>
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
};
