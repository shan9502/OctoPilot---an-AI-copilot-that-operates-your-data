import React from 'react';
import { Download, AlertTriangle } from 'lucide-react';
import type {
  AnalyticsResult,
  KPIArtifact,
  ChartArtifact,
  ForecastArtifact,
  TableArtifact,
  AnomalyArtifact,
} from '../../types/analytics';
import { KPIWidget } from './KPIWidget';
import { ChartRenderer } from './ChartRenderer';
import { ForecastChart } from './ForecastChart';
import { InsightCard } from './InsightCard';
import { ConditionalTableRenderer } from './ConditionalTableRenderer';

interface AnalyticsCardContainerProps {
  analytics: AnalyticsResult;
}

export const AnalyticsCardContainer: React.FC<AnalyticsCardContainerProps> = ({ analytics }) => {
  const { dataset, artifacts = [], insights = [] } = analytics;

  const kpis = artifacts.filter((a): a is KPIArtifact => a.type === 'kpi');
  const charts = artifacts.filter((a): a is ChartArtifact => a.type === 'chart');
  const forecasts = artifacts.filter((a): a is ForecastArtifact => a.type === 'forecast');
  const tables = artifacts.filter((a): a is TableArtifact => a.type === 'table');
  const anomalies = artifacts.filter((a): a is AnomalyArtifact => a.type === 'anomaly');

  // If the SQL record is a single row or single record (<= 1 row),
  // suppress the analytical view completely. Single records should never display
  // separate analytical view sections, KPI widgets, or CSV toolbars.
  const rowCount = dataset?.row_count ?? (dataset?.rows ? dataset.rows.length : 0);
  if (rowCount <= 1) {
    return null;
  }

  const hasAnyData =
    kpis.length > 0 ||
    charts.length > 0 ||
    forecasts.length > 0 ||
    tables.length > 0 ||
    anomalies.length > 0 ||
    insights.length > 0;

  // Don't render anything if no analytical data is present
  if (!hasAnyData) {
    return null;
  }

  const handleDownloadCsv = () => {
    if (!dataset || !dataset.rows || dataset.rows.length === 0) return;
    const cols = dataset.columns || Object.keys(dataset.rows[0]);
    const header = cols.join(',');
    const body = dataset.rows
      .map((row) => cols.map((c) => JSON.stringify(row[c] ?? '')).join(','))
      .join('\n');
    const csvContent = 'data:text/csv;charset=utf-8,' + encodeURIComponent(`${header}\n${body}`);
    const link = document.createElement('a');
    link.setAttribute('href', csvContent);
    link.setAttribute('download', `analytics_export_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="analytics-card-container">
      {/* Subtle top toolbar only if CSV export is possible (> 1 row) */}
      {dataset?.rows && dataset.rows.length > 1 && (
        <div className="analytics-subtle-toolbar">
          <button
            type="button"
            className="btn-analytics-action-subtle"
            onClick={handleDownloadCsv}
            title="Export dataset to CSV"
          >
            <Download size={13} />
            <span>Export CSV</span>
          </button>
        </div>
      )}

      {/* KPI metric cards row */}
      {kpis.length > 0 && (
        <div className="analytics-kpi-grid">
          {kpis.map((kpi) => (
            <KPIWidget key={kpi.id} artifact={kpi} />
          ))}
        </div>
      )}

      {/* Chart renderers */}
      {charts.length > 0 && (
        <div className="analytics-charts-grid">
          {charts.map((chart) => (
            <ChartRenderer key={chart.id} artifact={chart} dataset={dataset} />
          ))}
        </div>
      )}

      {/* Forecast predictions */}
      {forecasts.length > 0 && (
        <div className="analytics-forecasts-grid">
          {forecasts.map((fc) => (
            <ForecastChart key={fc.id} artifact={fc} />
          ))}
        </div>
      )}

      {/* Anomaly callout cards */}
      {anomalies.length > 0 && (
        <div className="analytics-anomalies-list">
          {anomalies.map((anom) => (
            <div key={anom.id} className="anomaly-card">
              <div className="anomaly-header">
                <AlertTriangle size={16} className="text-amber-400" />
                <h4>{anom.title}</h4>
                <span className="anomaly-count-pill">{anom.anomaly_count} detected</span>
              </div>
              <div className="anomaly-points-grid">
                {anom.anomalous_points.map((pt, pIdx) => (
                  <div key={pIdx} className="anomaly-pt-item">
                    <span className="pt-id">Record #{pt.identifier}</span>
                    <span className="pt-val">Observed: {pt.observed_value}</span>
                    {pt.expected_value !== undefined && (
                      <span className="pt-exp">Expected: {pt.expected_value}</span>
                    )}
                    {pt.reason && <span className="pt-reason">{pt.reason}</span>}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Structured / conditional formatted tables */}
      {tables.length > 0 && (
        <div className="analytics-tables-grid">
          {tables.map((tbl) => (
            <ConditionalTableRenderer
              key={tbl.id}
              artifact={tbl}
              dataset={{
                columns: tbl.columns,
                rows: tbl.rows,
                row_count: tbl.row_count,
              }}
              title={tbl.title}
            />
          ))}
        </div>
      )}

      {/* Evidence-backed insights (without redundant parent header) */}
      {insights.length > 0 && (
        <div className="analytics-insights-list">
          {insights.map((ins) => (
            <InsightCard key={ins.id} insight={ins} />
          ))}
        </div>
      )}
    </div>
  );
};
