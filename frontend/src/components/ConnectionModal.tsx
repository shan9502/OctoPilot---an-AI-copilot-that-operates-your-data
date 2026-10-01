import React, { useState } from 'react';
import { Database, X, CheckCircle, AlertCircle, RefreshCw, Sparkles } from 'lucide-react';
import { api } from '../api';
import type { Connection, ConnectionCreate } from '../types';


interface ConnectionModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConnectionCreated: (connection: Connection) => void;
}

export const ConnectionModal: React.FC<ConnectionModalProps> = ({
  isOpen,
  onClose,
  onConnectionCreated,
}) => {
  const [formData, setFormData] = useState<ConnectionCreate>({
    name: 'PostgreSQL Production',
    database_type: 'postgresql',
    host: 'localhost',
    port: 5432,
    database: 'postgres',
    user: 'postgres',
    password: '',
    sslmode: 'prefer',
  });

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; message: string } | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);


  if (!isOpen) return null;

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({
      ...prev,
      [name]: name === 'port' ? parseInt(value) || 5432 : value,
    }));
    setTestResult(null);
    setErrorMsg(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setErrorMsg(null);

    try {
      // 1. Create connection
      const conn = await api.createConnection(formData);

      // 2. Automatically test connectivity
      try {
        await api.testConnection(conn.id);
        // 3. Automatically trigger schema discovery
        await api.discoverSchema(conn.id);
      } catch (err: any) {
        console.warn('Post-creation test/discovery note:', err);
      }

      onConnectionCreated(conn);
      onClose();
    } catch (err: any) {
      setErrorMsg(err.message || 'Failed to create database connection');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-content connection-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">
            <Database size={20} className="icon-indigo" />
            <h3>Connect Target Database</h3>
          </div>
          <button className="btn-icon-close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-form">
          <p className="modal-subtitle">
            Register a PostgreSQL database. Password credentials are stored safely in the local system keyring.
          </p>

          {errorMsg && (
            <div className="alert-box alert-error">
              <AlertCircle size={16} />
              <span>{errorMsg}</span>
            </div>
          )}

          {testResult && (
            <div className={`alert-box ${testResult.success ? 'alert-success' : 'alert-error'}`}>
              {testResult.success ? <CheckCircle size={16} /> : <AlertCircle size={16} />}
              <span>{testResult.message}</span>
            </div>
          )}

          <div className="form-grid">
            <div className="form-group full-width">
              <label>Connection Name</label>
              <input
                type="text"
                name="name"
                value={formData.name}
                onChange={handleChange}
                placeholder="e.g. Sales Production DB"
                required
              />
            </div>

            <div className="form-group">
              <label>Host</label>
              <input
                type="text"
                name="host"
                value={formData.host}
                onChange={handleChange}
                placeholder="localhost or 127.0.0.1"
                required
              />
            </div>

            <div className="form-group">
              <label>Port</label>
              <input
                type="number"
                name="port"
                value={formData.port}
                onChange={handleChange}
                placeholder="5432"
                required
              />
            </div>

            <div className="form-group">
              <label>Database Name</label>
              <input
                type="text"
                name="database"
                value={formData.database}
                onChange={handleChange}
                placeholder="database_name"
                required
              />
            </div>

            <div className="form-group">
              <label>Database Type</label>
              <select name="database_type" value={formData.database_type} onChange={handleChange}>
                <option value="postgresql">PostgreSQL</option>
              </select>
            </div>

            <div className="form-group">
              <label>Username</label>
              <input
                type="text"
                name="user"
                value={formData.user}
                onChange={handleChange}
                placeholder="postgres"
                required
              />
            </div>

            <div className="form-group">
              <label>Password</label>
              <input
                type="password"
                name="password"
                value={formData.password}
                onChange={handleChange}
                placeholder="••••••••••••"
              />
            </div>

            <div className="form-group full-width">
              <label>SSL Mode</label>
              <select name="sslmode" value={formData.sslmode} onChange={handleChange}>
                <option value="prefer">Prefer (Default)</option>
                <option value="require">Require</option>
                <option value="disable">Disable</option>
              </select>
            </div>
          </div>

          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={isSubmitting}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary"
              disabled={isSubmitting || !formData.name || !formData.host}
            >
              {isSubmitting ? (
                <>
                  <RefreshCw size={14} className="spin-icon" />
                  <span>Connecting &amp; Discovering...</span>
                </>
              ) : (
                <>
                  <Sparkles size={14} />
                  <span>Connect &amp; Discover Schema</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
