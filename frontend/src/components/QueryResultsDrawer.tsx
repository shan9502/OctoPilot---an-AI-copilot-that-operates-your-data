import React, { useState } from 'react';
import {
  Table as TableIcon,
  ChevronDown,
  ChevronUp,
  Maximize2,
  Minimize2,
} from 'lucide-react';
import { DataTable } from './DataTable';

interface QueryResultsDrawerProps {
  columns: string[];
  rows: Record<string, any>[];
  totalCount?: number | null;
  limit?: number;
  offset?: number;
  hasMore?: boolean;
  onNextPage?: () => void;
  onPrevPage?: () => void;
  isLoading?: boolean;
}

export const QueryResultsDrawer: React.FC<QueryResultsDrawerProps> = ({
  columns,
  rows,
  totalCount,
  limit = 50,
  offset = 0,
  hasMore = false,
  onNextPage,
  onPrevPage,
  isLoading = false,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [isMaximized, setIsMaximized] = useState(false);

  const count = totalCount ?? rows.length;

  return (
    <div
      className={`drawer-container query-results-container ${
        isOpen ? 'is-open' : ''
      } ${isMaximized ? 'is-maximized' : ''}`}
    >
      <button
        type="button"
        className="drawer-toggle query-results-toggle"
        onClick={() => setIsOpen(!isOpen)}
        title={isOpen ? 'Collapse query results' : 'Expand query results'}
      >
        <div className="drawer-toggle-left query-toggle-left">
          <TableIcon size={13} className="text-emerald-400 shrink-0" />
          <span className="drawer-title">Query Results</span>
          <span className="badge-results-count">
            {count} {count === 1 ? 'row' : 'rows'}
          </span>
          {limit && (
            <span className="badge-limit-pill">Limit {limit}</span>
          )}
        </div>
        <div className="drawer-toggle-right query-toggle-right">
          {isOpen && (
            <button
              type="button"
              className="btn-drawer-action"
              onClick={(e) => {
                e.stopPropagation();
                setIsMaximized(!isMaximized);
              }}
              title={isMaximized ? 'Exit full width' : 'Expand to full width'}
            >
              {isMaximized ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
            </button>
          )}
          {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </div>
      </button>

      {isOpen && (
        <div className="query-results-drawer-body">
          <DataTable
            columns={columns}
            rows={rows}
            title="Result Data"
            limit={limit}
            offset={offset}
            totalCount={totalCount}
            hasMore={hasMore}
            onNextPage={onNextPage}
            onPrevPage={onPrevPage}
            isLoading={isLoading}
          />
        </div>
      )}
    </div>
  );
};
