import React, { useState, useEffect } from 'react';
import { Database, RefreshCw, AlertCircle, Layers, Sparkles } from 'lucide-react';
import { api } from '../api';
import { DataTable } from './DataTable';
import type { TableDataResponse } from '../types';


interface TableExplorerProps {
  connectionId: string | null;
  tableNames: string[];
  onSchemaDiscovered?: () => void;
}

export const TableExplorer: React.FC<TableExplorerProps> = ({
  connectionId,
  tableNames,
  onSchemaDiscovered,
}) => {
  const [selectedTable, setSelectedTable] = useState<string>('');
  const [tableData, setTableData] = useState<TableDataResponse | null>(null);
  const [offset, setOffset] = useState<number>(0);
  const [limit] = useState<number>(50);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isDiscovering, setIsDiscovering] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Auto-select first table if none selected
  useEffect(() => {
    if (tableNames.length > 0 && !selectedTable) {
      setSelectedTable(tableNames[0]);
      setOffset(0);
    }
  }, [tableNames, selectedTable]);

  // Fetch table data on selectedTable or offset change
  useEffect(() => {
    if (!connectionId || !selectedTable) {
      setTableData(null);
      return;
    }

    let isMounted = true;
    setIsLoading(true);
    setError(null);

    api
      .getTableData(connectionId, selectedTable, limit, offset)
      .then((data) => {
        if (isMounted) {
          setTableData(data);
        }
      })
      .catch((err: any) => {
        if (isMounted) {
          setError(err.message || 'Failed to fetch table records');
          setTableData(null);
        }
      })
      .finally(() => {
        if (isMounted) setIsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [connectionId, selectedTable, offset, limit]);

  const handleTableChange = (table: string) => {
    setSelectedTable(table);
    setOffset(0);
  };

  const handleNextPage = () => {
    if (tableData && tableData.has_more) {
      setOffset((prev) => prev + limit);
    }
  };

  const handlePrevPage = () => {
    setOffset((prev) => Math.max(0, prev - limit));
  };

  const handleRunDiscovery = async () => {
    if (!connectionId) return;
    setIsDiscovering(true);
    setError(null);
    try {
      await api.discoverSchema(connectionId);
      onSchemaDiscovered?.();
    } catch (err: any) {
      setError(err.message || 'Schema discovery failed');
    } finally {
      setIsDiscovering(false);
    }
  };

  if (!connectionId) {
    return (
      <div className="empty-panel-state">
        <Database size={36} className="empty-icon text-indigo-400" />
        <h3>No Database Selected</h3>
        <p>Please select an active connection from the header to browse tables.</p>
      </div>
    );
  }

  if (tableNames.length === 0) {
    return (
      <div className="empty-panel-state">
        <Layers size={36} className="empty-icon text-amber-400" />
        <h3>No Tables Discovered</h3>
        <p>Run schema discovery to load the list of tables from your database.</p>
        <button
          className="btn-primary btn-sm"
          onClick={handleRunDiscovery}
          disabled={isDiscovering}
        >
          {isDiscovering ? (
            <><RefreshCw size={14} className="spin-icon" /><span>Discovering...</span></>
          ) : (
            <><Sparkles size={14} /><span>Run Schema Discovery</span></>
          )}
        </button>
        {error && (
          <p className="empty-error-hint">{error}</p>
        )}
      </div>
    );
  }

  return (
    <div className="table-explorer-panel">
      {/* Table Selector Bar */}
      <div className="table-selector-bar">
        <div className="selector-group">
          <label htmlFor="table-select">Select Table:</label>
          <select
            id="table-select"
            value={selectedTable}
            onChange={(e) => handleTableChange(e.target.value)}
            className="table-dropdown"
          >
            {tableNames.map((tbl) => (
              <option key={tbl} value={tbl}>
                {tbl}
              </option>
            ))}
          </select>
        </div>

        <button
          onClick={() => {
            if (selectedTable) {
              setIsLoading(true);
              api
                .getTableData(connectionId, selectedTable, limit, offset)
                .then(setTableData)
                .catch((e) => setError(e.message))
                .finally(() => setIsLoading(false));
            }
          }}
          className="btn-secondary btn-sm"
          title="Refresh current page"
          disabled={isLoading}
        >
          <RefreshCw size={14} className={isLoading ? 'spin-icon' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      {error && (
        <div className="alert-box alert-error m-4">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {/* Paginated Table Display */}
      {tableData && (
        <DataTable
          columns={tableData.columns}
          rows={tableData.rows}
          title={tableData.table}
          limit={tableData.limit}
          offset={tableData.offset}
          totalCount={tableData.total_count}
          hasMore={tableData.has_more}
          onNextPage={handleNextPage}
          onPrevPage={handlePrevPage}
          isLoading={isLoading}
        />
      )}
    </div>
  );
};
