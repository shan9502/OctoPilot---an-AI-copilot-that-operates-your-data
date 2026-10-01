import React, { useState, useMemo } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Search,
  Download,
  Copy,
  Check,
  Table as TableIcon,
  Layers,
  ArrowUpDown,
} from 'lucide-react';

interface DataTableProps {
  columns: string[];
  rows: Record<string, any>[];
  title?: string;
  limit?: number;
  offset?: number;
  totalCount?: number | null;
  hasMore?: boolean;
  onNextPage?: () => void;
  onPrevPage?: () => void;
  isLoading?: boolean;
}

export const DataTable: React.FC<DataTableProps> = ({
  columns,
  rows,
  title,
  limit = 50,
  offset = 0,
  totalCount,
  hasMore = false,
  onNextPage,
  onPrevPage,
  isLoading = false,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [copiedCell, setCopiedCell] = useState<string | null>(null);
  const [sortColumn, setSortColumn] = useState<string | null>(null);
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('asc');

  // Filter rows by search
  const filteredRows = useMemo(() => {
    if (!searchQuery.trim()) return rows;
    const q = searchQuery.toLowerCase();
    return rows.filter((row) =>
      Object.values(row).some((val) =>
        val !== null && val !== undefined ? String(val).toLowerCase().includes(q) : false
      )
    );
  }, [rows, searchQuery]);

  // Sort rows
  const sortedRows = useMemo(() => {
    if (!sortColumn) return filteredRows;
    return [...filteredRows].sort((a, b) => {
      const valA = a[sortColumn];
      const valB = b[sortColumn];
      if (valA === valB) return 0;
      if (valA === null || valA === undefined) return 1;
      if (valB === null || valB === undefined) return -1;

      if (typeof valA === 'number' && typeof valB === 'number') {
        return sortDirection === 'asc' ? valA - valB : valB - valA;
      }
      return sortDirection === 'asc'
        ? String(valA).localeCompare(String(valB))
        : String(valB).localeCompare(String(valA));
    });
  }, [filteredRows, sortColumn, sortDirection]);

  const handleSort = (col: string) => {
    if (sortColumn === col) {
      if (sortDirection === 'asc') {
        setSortDirection('desc');
      } else {
        setSortColumn(null);
      }
    } else {
      setSortColumn(col);
      setSortDirection('asc');
    }
  };

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedCell(id);
    setTimeout(() => setCopiedCell(null), 1500);
  };

  const exportCSV = () => {
    if (!columns.length || !rows.length) return;
    const header = columns.join(',');
    const csvRows = rows.map((r) =>
      columns.map((col) => {
        const val = r[col];
        if (val === null || val === undefined) return '""';
        return `"${String(val).replace(/"/g, '""')}"`;
      }).join(',')
    );
    const blob = new Blob([[header, ...csvRows].join('\n')], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${title || 'export'}_page_${Math.floor(offset / limit) + 1}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const currentPage = Math.floor(offset / limit) + 1;
  const startRecord = rows.length > 0 ? offset + 1 : 0;
  const endRecord = offset + rows.length;

  return (
    <div className="data-table-container">
      {/* Header controls */}
      <div className="data-table-header">
        <div className="data-table-title">
          <TableIcon size={18} className="icon-indigo" />
          <span>{title || 'Query Results'}</span>
          <span className="badge-count">
            {rows.length} {rows.length === 1 ? 'row' : 'rows'}
          </span>
          <span className="badge-limit">Max 50/req</span>
        </div>

        <div className="data-table-actions">
          {/* Quick search */}
          <div className="search-box">
            <Search size={14} className="search-icon" />
            <input
              type="text"
              placeholder="Filter current view..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="search-input"
            />
          </div>

          {/* Export CSV */}
          <button
            onClick={exportCSV}
            disabled={rows.length === 0}
            className="btn-secondary btn-sm"
            title="Export this page as CSV"
          >
            <Download size={14} />
            <span>CSV</span>
          </button>
        </div>
      </div>

      {/* Table grid */}
      <div className="table-scroll-area">
        {isLoading ? (
          <div className="table-loading-spinner">
            <div className="spinner"></div>
            <span>Fetching records...</span>
          </div>
        ) : sortedRows.length === 0 ? (
          <div className="table-empty-state">
            <Layers size={28} className="empty-icon" />
            <p>{searchQuery ? 'No matching rows in this page' : 'No records returned'}</p>
          </div>
        ) : (
          <table className="db-data-table">
            <thead>
              <tr>
                <th className="th-row-num">#</th>
                {columns.map((col) => (
                  <th
                    key={col}
                    onClick={() => handleSort(col)}
                    className="th-sortable"
                    title={`Sort by ${col}`}
                  >
                    <div className="th-content">
                      <span>{col}</span>
                      <ArrowUpDown size={12} className={sortColumn === col ? 'sort-active' : 'sort-idle'} />
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedRows.map((row, rIdx) => {
                const globalIdx = offset + rIdx + 1;
                return (
                  <tr key={rIdx} className="table-row">
                    <td className="td-row-num">{globalIdx}</td>
                    {columns.map((col) => {
                      const val = row[col];
                      const displayVal =
                        val === null ? (
                          <span className="val-null">NULL</span>
                        ) : typeof val === 'object' ? (
                          JSON.stringify(val)
                        ) : (
                          String(val)
                        );
                      const cellId = `${rIdx}-${col}`;
                      const isCopied = copiedCell === cellId;

                      return (
                        <td
                          key={col}
                          className="table-cell"
                          onClick={() => val !== null && copyToClipboard(String(val), cellId)}
                          title="Click to copy value"
                        >
                          <span className="cell-content">{displayVal}</span>
                          {val !== null && (
                            <span className="copy-hint">
                              {isCopied ? <Check size={11} className="copied" /> : <Copy size={11} />}
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Pagination Footer */}
      <div className="data-table-footer">
        <div className="pagination-info">
          {totalCount !== null && totalCount !== undefined ? (
            <span>
              Showing <strong>{startRecord}</strong> - <strong>{endRecord}</strong> of{' '}
              <strong>{totalCount}</strong> records
            </span>
          ) : (
            <span>
              Showing <strong>{startRecord}</strong> - <strong>{endRecord}</strong> records
              {hasMore && ' (more available)'}
            </span>
          )}
        </div>

        <div className="pagination-controls">
          <button
            onClick={onPrevPage}
            disabled={offset === 0 || isLoading}
            className="btn-pagination"
            title="Previous Page (50 records)"
          >
            <ChevronLeft size={16} />
            <span>Prev 50</span>
          </button>

          <span className="page-indicator">Page {currentPage}</span>

          <button
            onClick={onNextPage}
            disabled={!hasMore || isLoading}
            className="btn-pagination"
            title="Next Page (50 records)"
          >
            <span>Next 50</span>
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
    </div>
  );
};
