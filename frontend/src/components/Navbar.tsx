import React from 'react';
import {
  Database,
  Plus,
  RefreshCw,
  MessageSquare,
  Layers,
  Settings2,
} from 'lucide-react';

import type { Connection, InteractionTokenUsage } from '../types';

import { TokenBadge } from './TokenBadge';
import { FluffyAvatar } from './FluffyAvatar';

interface NavbarProps {
  connections: Connection[];
  activeConnectionId: string | null;
  onSelectConnection: (id: string) => void;
  onOpenAddModal: () => void;
  onRefreshSchema: () => void;
  isRefreshingSchema: boolean;
  activeTab: 'chat' | 'tables' | 'schema' | 'connections';
  onChangeTab: (tab: 'chat' | 'tables' | 'schema' | 'connections') => void;
  lastTokenUsage?: InteractionTokenUsage;
}

export const Navbar: React.FC<NavbarProps> = ({
  connections,
  activeConnectionId,
  onSelectConnection,
  onOpenAddModal,
  onRefreshSchema,
  isRefreshingSchema,
  activeTab,
  onChangeTab,
  lastTokenUsage,
}) => {
  const activeConn = connections.find((c) => c.id === activeConnectionId);

  return (
    <header className="app-navbar">
      {/* Brand */}
      <div className="navbar-brand">
        <div className="brand-logo brand-logo-fluffy">
          <FluffyAvatar state="idle" size={28} interactive title="Fluffy Database Agent" />
        </div>
        <div className="brand-text">
          <span className="brand-title">Agentic Database Studio</span>
          <span className="brand-subtitle">Autonomous SQL &amp; CRUD</span>
        </div>
      </div>

      {/* Connection Switcher */}
      <div className="navbar-connection-control">
        <div className="connection-selector">
          <Database size={15} className="text-slate-400" />
          <select
            value={activeConnectionId || ''}
            onChange={(e) => onSelectConnection(e.target.value)}
            className="conn-dropdown"
          >
            {connections.length === 0 ? (
              <option value="" disabled>
                No Connections Found
              </option>
            ) : (
              connections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.database_type})
                </option>
              ))
            )}
          </select>
          {activeConn && (
            <span
              className={`status-dot status-dot-${activeConn.status}`}
              title={`Status: ${activeConn.status}`}
            />
          )}
        </div>

        <button
          onClick={onRefreshSchema}
          disabled={!activeConnectionId || isRefreshingSchema}
          className="btn-icon-subtle"
          title="Sync &amp; Discover Schema"
        >
          <RefreshCw size={15} className={isRefreshingSchema ? 'spin-icon' : ''} />
        </button>

        <button
          onClick={onOpenAddModal}
          className="btn-primary btn-sm"
          title="Register new database connection"
        >
          <Plus size={14} />
          <span>Add Database</span>
        </button>
      </div>

      {/* Tabs */}
      <nav className="navbar-nav-tabs">
        <button
          onClick={() => onChangeTab('chat')}
          className={`nav-tab ${activeTab === 'chat' ? 'nav-tab-active' : ''}`}
        >
          <MessageSquare size={15} />
          <span>Chat Assistant</span>
        </button>
        <button
          onClick={() => onChangeTab('schema')}
          className={`nav-tab ${activeTab === 'schema' ? 'nav-tab-active' : ''}`}
        >
          <Layers size={15} />
          <span>Schema</span>
        </button>
        <button
          onClick={() => onChangeTab('connections')}
          className={`nav-tab ${activeTab === 'connections' ? 'nav-tab-active' : ''}`}
        >
          <Settings2 size={15} />
          <span>Manage</span>
        </button>
      </nav>

      {/* Right side diagnostics / token summary */}
      <div className="navbar-right">
        {lastTokenUsage && (
          <TokenBadge usage={lastTokenUsage} showTotal={true} />
        )}
      </div>
    </header>
  );
};
