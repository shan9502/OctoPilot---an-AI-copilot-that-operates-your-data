import React from 'react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { Sparkles } from 'lucide-react';
import type { ForecastArtifact } from '../../types/analytics';
import { formatCompactNumber, formatFullNumber, formatAxisLabel } from '../../utils/formatters';

interface ForecastChartProps {
  artifact: ForecastArtifact;
}

export const ForecastChart: React.FC<ForecastChartProps> = ({ artifact }) => {
  const { title, series, confidence_level } = artifact;

  const isCurrency = typeof title === 'string' && /salary|revenue|cost|price|budget/i.test(title);

  const chartData = series.map((pt) => ({
    timestamp: pt.timestamp,
    observed: pt.status === 'observed' ? pt.value : null,
    predicted: pt.status === 'predicted' ? pt.value : (pt.status === 'observed' ? pt.value : null),
    lower_bound: pt.lower_bound ?? null,
    upper_bound: pt.upper_bound ?? null,
    status: pt.status,
  }));

  const confPercent = Math.round(confidence_level * 100);

  return (
    <div className="analytics-chart-card analytics-forecast-card">
      <div className="chart-card-header forecast-header">
        <div className="forecast-title-row">
          <Sparkles size={16} className="text-amber-400" />
          <h4>{title}</h4>
        </div>
        <div className="forecast-badge">
          <span className="badge-estimate-tag">Projected Forecast</span>
          <span className="conf-pill">{confPercent}% Confidence</span>
        </div>
      </div>

      <div className="chart-card-canvas">
        <ResponsiveContainer width="100%" height={270}>
          <LineChart data={chartData} margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
            <XAxis dataKey="timestamp" stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
            <YAxis
              stroke="#94a3b8"
              fontSize={12}
              tickLine={false}
              domain={['auto', 'auto']}
              tickFormatter={(v) => formatCompactNumber(v, { isCurrency })}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                borderColor: '#d97706',
                borderRadius: '8px',
                color: '#f8fafc',
                boxShadow: '0 8px 24px rgba(0,0,0,0.5)',
              }}
              formatter={(value: any, name: any) => {
                if (value === null || value === undefined) return ['—', name];
                const num = Number(value);
                if (isNaN(num)) return [String(value), name];
                const compact = formatCompactNumber(num, { isCurrency });
                const full = formatFullNumber(num, { isCurrency });
                return [`${compact} (${full})`, name];
              }}
            />
            <Legend wrapperStyle={{ paddingTop: '8px' }} />
            {/* Historical observed curve */}
            <Line
              type="monotone"
              dataKey="observed"
              name="Actual (Recorded)"
              stroke="#6366f1"
              strokeWidth={2.5}
              dot={{ r: 4, fill: '#6366f1' }}
              connectNulls={false}
            />
            {/* Projected prediction curve */}
            <Line
              type="monotone"
              dataKey="predicted"
              name="Projected (Estimate)"
              stroke="#f59e0b"
              strokeWidth={2.5}
              strokeDasharray="5 5"
              dot={{ r: 5, fill: '#f59e0b' }}
              connectNulls={true}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div className="forecast-legend-footer">
        <span className="footer-notice">
          Notice: Solid line represents actual recorded history. Dashed line represents projected estimates based on past trajectory.
        </span>
      </div>
    </div>
  );
};
