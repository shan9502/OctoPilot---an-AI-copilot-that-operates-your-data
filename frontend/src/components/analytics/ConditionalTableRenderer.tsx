import React, { useState } from 'react';
import { ArrowUpDown, Table as TableIcon } from 'lucide-react';
import type { TableArtifact, DatasetPayload } from '../../types/analytics';

interface ConditionalTableRendererProps {
  artifact?: TableArtifact;
  dataset: DatasetPayload;
  title?: string;
}

export const ConditionalTableRenderer: React.FC<ConditionalTableRendererProps> = ({
  artifact,
  dataset,
  title = 'Data View',
}) => {
  const columns = artifact?.columns || dataset.columns || (dataset.rows.length > 0 ? Object.keys(dataset.rows[0]) : []);
  const initialRows = artifact?.rows || dataset.rows || [];
  const rules = artifact?.conditional_formats || [];

  const [sortCol, setSortCol] = useState<string | null>(artifact?.sort_by || null);
  const [sortAsc, setSortAsc] = useState<boolean>(artifact?.sort_direction !== 'desc');

  // Sorting
  const sortedRows = [...initialRows].sort((a, b) => {
    if (!sortCol) return 0;
    const vA = a[sortCol];
    const vB = b[sortCol];
    if (vA === vB) return 0;
    if (vA === null || vA === undefined) return 1;
    if (vB === null || vB === undefined) return -1;
    if (typeof vA === 'number' && typeof vB === 'number') {
      return sortAsc ? vA - vB : vB - vA;
    }
    return sortAsc ? String(vA).localeCompare(String(vB)) : String(vB).localeCompare(String(vA));
  });

  const handleSort = (col: string) => {
    if (sortCol === col) {
      setSortAsc(!sortAsc);
    } else {
      setSortCol(col);
      setSortAsc(true);
    }
  };

  const getCellFormatClass = (col: string, val: any): string => {
    const rule = rules.find((r) => r.field === col);
    if (!rule || typeof val !== 'number') return '';

    if (rule.rule_type === 'threshold' && rule.threshold !== undefined) {
      return val >= rule.threshold ? 'cell-highlight-high' : 'cell-highlight-low';
    }
    return '';
  };

  return (
    <div className="analytics-conditional-table-container">
      <div className="table-header-bar">
        <div className="table-title-row">
          <TableIcon size={16} className="text-indigo-400" />
          <h4>{artifact?.title || title}</h4>
        </div>
        <div className="table-row-count-badge">
          <span>{sortedRows.length} Rows</span>
        </div>
      </div>

      <div className="conditional-table-wrapper">
        <table className="analytics-table conditional-table">
          <thead>
            <tr>
              {columns.map((col) => (
                <th
                  key={col}
                  onClick={() => handleSort(col)}
                  className="sortable-header"
                  title="Click to sort"
                >
                  <div className="th-content">
                    <span>{col.replace(/_/g, ' ').toUpperCase()}</span>
                    <ArrowUpDown size={12} className="sort-icon" />
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sortedRows.slice(0, 50).map((row, idx) => (
              <tr key={idx}>
                {columns.map((col) => {
                  const val = row[col];
                  const formatClass = getCellFormatClass(col, val);

                  if (val === null || val === undefined) {
                    return (
                      <td key={col} className="cell-null" title="Not available">
                        —
                      </td>
                    );
                  }

                  if (typeof val === 'number') {
                    const isCurrency = /salary|revenue|cost|price|budget|pay/i.test(col);
                    const formatted = Number.isInteger(val)
                      ? val.toLocaleString()
                      : val.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 });

                    return (
                      <td key={col} className={`cell-number ${formatClass}`} title={`Exact: ${val}`}>
                        {isCurrency ? `$${formatted}` : formatted}
                      </td>
                    );
                  }

                  return (
                    <td key={col} className={formatClass}>
                      {String(val)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sortedRows.length > 50 && (
        <div className="fallback-footer">
          <span>Showing first 50 of {sortedRows.length} records</span>
        </div>
      )}
    </div>
  );
};
