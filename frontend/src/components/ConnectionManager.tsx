import React, { useState } from "react";
import {
  Database,
  Pencil,
  Trash2,
  RefreshCw,
  CheckCircle,
  XCircle,
  AlertTriangle,
  Check,
  X,
  Plus,
  Wifi,
  WifiOff,
  Clock,
  Server,
  User,
  Hash,
} from "lucide-react";
import type { Connection } from "../types";
import { api } from "../api";

interface ConnectionManagerProps {
  connections: Connection[];
  activeConnectionId: string | null;
  onSelectConnection: (id: string) => void;
  onOpenAddModal: () => void;
  onConnectionsChanged: (updated: Connection[]) => void;
}

type ActionState =
  | { type: "idle" }
  | { type: "loading"; label: string }
  | { type: "success"; label: string }
  | { type: "error"; message: string };

interface ConnCardState {
  actionState: ActionState;
  isEditing: boolean;
  editName: string;
  showDeleteConfirm: boolean;
}

export const ConnectionManager: React.FC<ConnectionManagerProps> = ({
  connections,
  activeConnectionId,
  onSelectConnection,
  onOpenAddModal,
  onConnectionsChanged,
}) => {
  const [cardStates, setCardStates] = useState<Record<string, ConnCardState>>(
    () => {
      const init: Record<string, ConnCardState> = {};
      connections.forEach((c) => {
        init[c.id] = {
          actionState: { type: "idle" },
          isEditing: false,
          editName: c.name,
          showDeleteConfirm: false,
        };
      });
      return init;
    }
  );

  const getState = (id: string, name: string): ConnCardState =>
    cardStates[id] ?? {
      actionState: { type: "idle" },
      isEditing: false,
      editName: name,
      showDeleteConfirm: false,
    };

  const patchCard = (id: string, patch: Partial<ConnCardState>) =>
    setCardStates((prev) => ({
      ...prev,
      [id]: { ...getState(id, ""), ...patch },
    }));

  const startEdit = (conn: Connection) =>
    patchCard(conn.id, {
      isEditing: true,
      editName: conn.name,
      showDeleteConfirm: false,
    });

  const cancelEdit = (conn: Connection) =>
    patchCard(conn.id, { isEditing: false, editName: conn.name });

  const saveEdit = async (conn: Connection) => {
    const state = getState(conn.id, conn.name);
    const newName = state.editName.trim();
    if (!newName || newName === conn.name) {
      patchCard(conn.id, { isEditing: false });
      return;
    }
    patchCard(conn.id, { actionState: { type: "loading", label: "Saving..." } });
    try {
      const updated = await api.updateConnection(conn.id, { name: newName });
      onConnectionsChanged(
        connections.map((c) => (c.id === updated.id ? updated : c))
      );
      patchCard(conn.id, {
        actionState: { type: "success", label: "Renamed" },
        isEditing: false,
        editName: updated.name,
      });
      setTimeout(() => patchCard(conn.id, { actionState: { type: "idle" } }), 2000);
    } catch (err: any) {
      patchCard(conn.id, {
        actionState: { type: "error", message: err.message || "Rename failed" },
      });
      setTimeout(() => patchCard(conn.id, { actionState: { type: "idle" } }), 3000);
    }
  };

  const confirmDelete = (id: string) =>
    patchCard(id, { showDeleteConfirm: true, isEditing: false });
  const cancelDelete = (id: string) =>
    patchCard(id, { showDeleteConfirm: false });

  const executeDelete = async (conn: Connection) => {
    patchCard(conn.id, {
      actionState: { type: "loading", label: "Deleting..." },
      showDeleteConfirm: false,
    });
    try {
      await api.deleteConnection(conn.id);
      const remaining = connections.filter((c) => c.id !== conn.id);
      onConnectionsChanged(remaining);
      if (activeConnectionId === conn.id && remaining.length > 0) {
        onSelectConnection(remaining[0].id);
      }
    } catch (err: any) {
      patchCard(conn.id, {
        actionState: { type: "error", message: err.message || "Delete failed" },
      });
      setTimeout(() => patchCard(conn.id, { actionState: { type: "idle" } }), 3000);
    }
  };

  const reconnect = async (conn: Connection) => {
    patchCard(conn.id, {
      actionState: { type: "loading", label: "Reconnecting..." },
    });
    try {
      const result = await api.reconnect(conn.id);
      if (result.success) {
        const refreshed = await api.getConnections();
        onConnectionsChanged(refreshed);
        patchCard(conn.id, {
          actionState: { type: "success", label: "Connected & schema refreshed" },
        });
      } else {
        patchCard(conn.id, {
          actionState: { type: "error", message: result.message },
        });
      }
    } catch (err: any) {
      patchCard(conn.id, {
        actionState: { type: "error", message: err.message || "Reconnect failed" },
      });
    }
    setTimeout(() => patchCard(conn.id, { actionState: { type: "idle" } }), 3500);
  };

  const statusMeta: Record<
    string,
    { icon: React.ReactNode; label: string; cls: string }
  > = {
    active: { icon: <Wifi size={13} />, label: "Active", cls: "conn-status-active" },
    pending: { icon: <Clock size={13} />, label: "Pending", cls: "conn-status-pending" },
    error: { icon: <WifiOff size={13} />, label: "Error", cls: "conn-status-error" },
  };

  return (
    <div className="conn-manager-page">
      <div className="conn-manager-header">
        <div className="conn-manager-title-block">
          <div className="conn-manager-icon">
            <Database size={24} className="text-indigo-400" />
          </div>
          <div>
            <h1>Connection Manager</h1>
            <p className="conn-manager-subtitle">
              {connections.length} database connection
              {connections.length !== 1 ? "s" : ""} registered
            </p>
          </div>
        </div>
        <button className="btn-primary btn-sm" onClick={onOpenAddModal}>
          <Plus size={15} />
          <span>Add Connection</span>
        </button>
      </div>

      {connections.length === 0 ? (
        <div className="conn-manager-empty">
          <Database size={48} className="text-indigo-400 opacity-50" />
          <h3>No connections yet</h3>
          <p>Register your first database connection to get started.</p>
          <button className="btn-primary" onClick={onOpenAddModal}>
            <Plus size={15} />
            <span>Add First Connection</span>
          </button>
        </div>
      ) : (
        <div className="conn-cards-grid">
          {connections.map((conn) => {
            const cs = getState(conn.id, conn.name);
            const sm = statusMeta[conn.status] ?? statusMeta.pending;
            const isActive = conn.id === activeConnectionId;

            return (
              <div
                key={conn.id}
                className={`conn-card ${isActive ? "conn-card-active" : ""}`}
              >
                <div
                  className={`conn-card-accent ${isActive ? "accent-active" : ""}`}
                />

                <div className="conn-card-header">
                  <div className="conn-card-db-icon">
                    <Server size={18} className="text-indigo-400" />
                  </div>
                  <div className="conn-card-title-area">
                    {cs.isEditing ? (
                      <div className="conn-edit-row">
                        <input
                          className="conn-edit-input"
                          value={cs.editName}
                          onChange={(e) =>
                            patchCard(conn.id, { editName: e.target.value })
                          }
                          onKeyDown={(e) => {
                            if (e.key === "Enter") saveEdit(conn);
                            if (e.key === "Escape") cancelEdit(conn);
                          }}
                          autoFocus
                        />
                        <button
                          className="btn-icon-mini btn-confirm"
                          onClick={() => saveEdit(conn)}
                          title="Save"
                        >
                          <Check size={13} />
                        </button>
                        <button
                          className="btn-icon-mini btn-discard"
                          onClick={() => cancelEdit(conn)}
                          title="Cancel"
                        >
                          <X size={13} />
                        </button>
                      </div>
                    ) : (
                      <h3 className="conn-card-name">{conn.name}</h3>
                    )}
                    <span className="conn-card-type">{conn.database_type}</span>
                  </div>
                  <div className={`conn-status-badge ${sm.cls}`}>
                    {sm.icon}
                    <span>{sm.label}</span>
                  </div>
                </div>

                <div className="conn-card-meta">
                  {conn.host && (
                    <div className="conn-meta-row">
                      <Database size={11} className="text-slate-500" />
                      <span className="conn-meta-key">Host</span>
                      <span className="conn-meta-val">
                        {conn.host}:{conn.port ?? 5432}
                      </span>
                    </div>
                  )}
                  {conn.database && (
                    <div className="conn-meta-row">
                      <Hash size={11} className="text-slate-500" />
                      <span className="conn-meta-key">Database</span>
                      <span className="conn-meta-val">{conn.database}</span>
                    </div>
                  )}
                  {conn.user && (
                    <div className="conn-meta-row">
                      <User size={11} className="text-slate-500" />
                      <span className="conn-meta-key">User</span>
                      <span className="conn-meta-val">{conn.user}</span>
                    </div>
                  )}
                  <div className="conn-meta-row">
                    <Clock size={11} className="text-slate-500" />
                    <span className="conn-meta-key">Added</span>
                    <span className="conn-meta-val">
                      {new Date(conn.created_at).toLocaleDateString(undefined, {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                      })}
                    </span>
                  </div>
                </div>

                {cs.actionState.type !== "idle" && (
                  <div
                    className={`conn-action-feedback ${
                      cs.actionState.type === "loading"
                        ? "feedback-loading"
                        : cs.actionState.type === "success"
                        ? "feedback-success"
                        : "feedback-error"
                    }`}
                  >
                    {cs.actionState.type === "loading" && (
                      <RefreshCw size={12} className="spin-icon" />
                    )}
                    {cs.actionState.type === "success" && <CheckCircle size={12} />}
                    {cs.actionState.type === "error" && <XCircle size={12} />}
                    <span>
                      {cs.actionState.type === "loading"
                        ? cs.actionState.label
                        : cs.actionState.type === "success"
                        ? cs.actionState.label
                        : cs.actionState.message}
                    </span>
                  </div>
                )}

                {cs.showDeleteConfirm && (
                  <div className="conn-delete-confirm">
                    <AlertTriangle size={14} className="text-amber-400" />
                    <span>
                      Remove <strong>{conn.name}</strong>? This cannot be undone.
                    </span>
                    <div className="conn-confirm-actions">
                      <button
                        className="btn-danger-sm"
                        onClick={() => executeDelete(conn)}
                      >
                        Delete
                      </button>
                      <button
                        className="btn-ghost-sm"
                        onClick={() => cancelDelete(conn.id)}
                      >
                        Keep
                      </button>
                    </div>
                  </div>
                )}

                <div className="conn-card-footer">
                  <div className="conn-card-actions-left">
                    <button
                      className={`btn-conn-action ${
                        isActive ? "btn-conn-use-active" : "btn-conn-use"
                      }`}
                      onClick={() => onSelectConnection(conn.id)}
                      disabled={isActive}
                    >
                      {isActive ? (
                        <CheckCircle size={13} />
                      ) : (
                        <Database size={13} />
                      )}
                      <span>{isActive ? "In Use" : "Use This"}</span>
                    </button>
                    <button
                      className="btn-conn-action btn-conn-reconnect"
                      onClick={() => reconnect(conn)}
                      disabled={cs.actionState.type === "loading"}
                      title="Test connection and refresh schema"
                    >
                      <RefreshCw
                        size={13}
                        className={
                          cs.actionState.type === "loading" ? "spin-icon" : ""
                        }
                      />
                      <span>Reconnect</span>
                    </button>
                  </div>
                  <div className="conn-card-actions-right">
                    <button
                      className="btn-icon-subtle"
                      onClick={() => startEdit(conn)}
                      disabled={cs.actionState.type === "loading"}
                      title="Rename connection"
                    >
                      <Pencil size={14} />
                    </button>
                    <button
                      className="btn-icon-danger"
                      onClick={() => confirmDelete(conn.id)}
                      disabled={cs.actionState.type === "loading"}
                      title="Delete connection"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
