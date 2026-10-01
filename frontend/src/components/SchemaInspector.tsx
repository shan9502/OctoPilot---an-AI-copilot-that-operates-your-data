import React, { useState } from 'react';
import type { SchemaData } from '../types';

import { Key, Link, Search, Columns, Database, Sparkles, RefreshCw } from 'lucide-react';

interface SchemaInspectorProps {
  schemaData: SchemaData | null;
  connectionName: string;
  connectionId?: string | null;
  onRunDiscovery?: () => Promise<void>;
}

export const SchemaInspector: React.FC<SchemaInspectorProps> = ({
  schemaData,
  connectionName,
  connectionId,
  onRunDiscovery,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [discoverError, setDiscoverError] = useState<string | null>(null);

  const handleRunDiscovery = async () => {
    if (!onRunDiscovery) return;
    setIsDiscovering(true);
    setDiscoverError(null);
    try {
      await onRunDiscovery();
    } catch (err: any) {
      setDiscoverError(err.message || 'Discovery failed');
    } finally {
      setIsDiscovering(false);
    }
  };

  if (!schemaData || !schemaData.tables || schemaData.tables.length === 0) {
    return (
      <div className="empty-panel-state">
        <Database size={36} className="empty-icon text-indigo-400" />
        <h3>No Schema Information Available</h3>
        <p>Run automatic discovery to inspect tables, columns, and relations for <strong>{connectionName}</strong>.</p>
        {onRunDiscovery && connectionId && (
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
        )}
        {discoverError && <p className="empty-error-hint">{discoverError}</p>}
      </div>
    );
  }

  const filteredTables = schemaData.tables.filter((t) => {
    const term = searchTerm.toLowerCase();
    const matchName = t.name.toLowerCase().includes(term);
    const matchCol = t.columns.some((c) => c.name.toLowerCase().includes(term));
    return matchName || matchCol;
  });

  return (
    <div className="schema-inspector-panel">
      <div className="schema-header">
        <div className="schema-meta">
          <h3>Schema Architecture</h3>
          <span className="badge-count">{schemaData.tables.length} tables discovered</span>
        </div>
        <div className="search-box">
          <Search size={14} className="search-icon" />
          <input
            type="text"
            placeholder="Search tables or columns..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="search-input"
          />
        </div>
      </div>

      <div className="schema-tables-grid">
        {filteredTables.map((table) => {
          const pkSet = new Set(table.primary_key || []);
          return (
            <div key={table.name} className="schema-table-card">
              <div className="table-card-header">
                <div className="table-name-group">
                  <Columns size={16} className="text-indigo-400" />
                  <h4>{table.name}</h4>
                </div>
                <span className="col-count">{table.columns.length} columns</span>
              </div>

              {table.description && (
                <p className="table-description">{table.description}</p>
              )}

              <div className="columns-list">
                {table.columns.map((col) => {
                  const isPk = pkSet.has(col.name) || col.is_primary_key;
                  return (
                    <div key={col.name} className="column-row">
                      <div className="col-name-group">
                        {isPk && (
                          <span title="Primary Key">
                            <Key size={12} className="text-amber-400" />
                          </span>
                        )}
                        <span className={`col-name ${isPk ? 'font-bold text-amber-200' : ''}`}>
                          {col.name}
                        </span>
                      </div>
                      <div className="col-type-group">
                        <span className="col-type">{col.data_type}</span>
                        {!col.nullable && <span className="col-notnull">NOT NULL</span>}
                      </div>
                    </div>
                  );
                })}
              </div>

              {table.foreign_keys && table.foreign_keys.length > 0 && (
                <div className="fk-relations-section">
                  <span className="fk-title">Foreign Keys</span>
                  {table.foreign_keys.map((fk, idx) => (
                    <div key={idx} className="fk-row">
                      <Link size={12} className="text-cyan-400" />
                      <span>
                        <code>{fk.column}</code> &rarr; <code>{fk.target_table}.{fk.target_column}</code>
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
