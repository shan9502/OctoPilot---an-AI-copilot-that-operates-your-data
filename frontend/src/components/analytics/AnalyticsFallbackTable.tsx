import React from 'react';
import { AlertCircle, Table as TableIcon } from 'lucide-react';
import type { DatasetPayload } from '../../types/analytics';

interface AnalyticsFallbackTableProps {
  dataset: DatasetPayload;
  title?: string;
  reason?: string;
}

export const AnalyticsFallbackTable: React.FC<AnalyticsFallbackTableProps> = ({
  dataset,
  title = 'Data View',
  reason,
}) => {
  const columns = dataset.columns || (dataset.rows.length > 0 ? Object.keys(dataset.rows[0]) : []);
  const rows = dataset.rows || [];

  return (
    <div className="analytics-fallback-container">
      <div className="fallback-header">
        <div className="fallback-title-row">
          <TableIcon size={16} className="text-indigo-400" />
          <h4>{title}</h4>
        </div>
        {reason && (
          <div className="fallback-badge">
            <AlertCircle size={12} />
            <span>{reason}</span>
          </div>
        )}
      </div>

      <div className="fallback-table-wrapper">
        <table className="analytics-table">
          <thead>
            <tr>
              {columns.map((col) => (
                <th key={col}>{col.replace(/_/g, ' ').toUpperCase()}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 50).map((row, idx) => (
              <tr key={idx}>
                {columns.map((col) => {
                  const val = row[col];
                  if (val === null || val === undefined) {
                    return (
                      <td key={col} className="cell-null" title="Not available">
                        —
                      </td>
                    );
                  }
                  if (typeof val === 'number') {
                    const formatted = Number.isInteger(val)
                      ? val.toLocaleString()
                      : val.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
                    return (
                      <td key={col} className="cell-number" title={`Exact: ${val}`}>
                        {formatted}
                      </td>
                    );
                  }
                  return <td key={col}>{String(val)}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length > 50 && (
          <div className="fallback-footer">
            <span>Showing first 50 of {rows.length} rows</span>
          </div>
        )}
      </div>
    </div>
  );
};
