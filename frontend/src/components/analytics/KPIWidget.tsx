import React from 'react';
import { TrendingUp, TrendingDown, Minus, Sparkles } from 'lucide-react';
import type { KPIArtifact } from '../../types/analytics';
import { formatCompactNumber, formatFullNumber } from '../../utils/formatters';

interface KPIWidgetProps {
  artifact: KPIArtifact;
}

export const KPIWidget: React.FC<KPIWidgetProps> = ({ artifact }) => {
  const { title, value, unit, delta, is_estimate } = artifact;

  const isCurrency = unit === 'USD' || (typeof title === 'string' && /salary|revenue|cost|price|budget/i.test(title));
  const isEstimate = Boolean(
    is_estimate ||
    (typeof title === 'string' && /estimate|projected|forecast|predicted/i.test(title))
  );

  const compactDisplay = formatCompactNumber(value, { isCurrency });
  const exactDisplay = formatFullNumber(value, { isCurrency });

  return (
    <div className={`analytics-kpi-card ${isEstimate ? 'kpi-card-estimate' : ''}`} title={`Exact Value: ${exactDisplay}`}>
      <div className="kpi-header">
        <span className="kpi-title">{title}</span>
        {isEstimate ? (
          <span className="kpi-estimate-badge" title="This metric is an estimated projection, not historical fact.">
            <Sparkles size={11} />
            <span>Estimate</span>
          </span>
        ) : null}
      </div>
      <div className="kpi-body">
        <span className="kpi-value">{compactDisplay}</span>
        {unit && unit !== 'USD' && <span className="kpi-unit">{unit}</span>}
      </div>
      {delta && (
        <div className={`kpi-delta kpi-delta-${delta.direction}`}>
          {delta.direction === 'up' && <TrendingUp size={13} />}
          {delta.direction === 'down' && <TrendingDown size={13} />}
          {delta.direction === 'flat' && <Minus size={13} />}
          <span className="delta-val">
            {delta.value > 0 ? `${delta.value}%` : `${delta.value}`}
          </span>
          {delta.comparison && (
            <span className="delta-cmp">{delta.comparison}</span>
          )}
        </div>
      )}
    </div>
  );
};
