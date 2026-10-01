import React, { useState } from 'react';
import {
  Code,
  ShieldAlert,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Clock,
  ChevronDown,
  ChevronUp,
  Copy,
  Check,
  Maximize2,
  Minimize2,
} from 'lucide-react';
import type { InteractionTechnicalDetails } from '../types';


interface TechnicalDetailsProps {
  details: InteractionTechnicalDetails;
}

export const TechnicalDetailsDrawer: React.FC<TechnicalDetailsProps> = ({ details }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [isMaximized, setIsMaximized] = useState(false);
  const [copiedSql, setCopiedSql] = useState(false);

  const {
    sql,
    intent,
    execution_result,
    safety_report,
    verification_report,
    error,
    approval_status,
  } = details;

  const copySql = () => {
    if (sql) {
      navigator.clipboard.writeText(sql);
      setCopiedSql(true);
      setTimeout(() => setCopiedSql(false), 1500);
    }
  };

  const hasContent = Boolean(sql || safety_report || verification_report || error || execution_result);
  if (!hasContent) return null;

  return (
    <div
      className={`drawer-container tech-details-container ${
        isOpen ? 'is-open' : ''
      } ${isMaximized ? 'is-maximized' : ''}`}
    >
      <button
        type="button"
        className="drawer-toggle tech-details-toggle"
        onClick={() => setIsOpen(!isOpen)}
        title={isOpen ? 'Collapse technical diagnostics' : 'Expand technical diagnostics'}
      >
        <div className="drawer-toggle-left tech-toggle-left">
          <Code size={13} className="text-indigo-400 shrink-0" />
          <span className="drawer-title">Technical Diagnostics</span>
          {intent && <span className="badge-intent">{intent.toUpperCase()}</span>}
          {execution_result?.duration_ms !== undefined && (
            <span className="badge-duration">
              <Clock size={11} />
              {execution_result.duration_ms}ms
            </span>
          )}
          {approval_status && (
            <span className={`badge-status status-${approval_status}`}>
              {approval_status}
            </span>
          )}
        </div>
        <div className="drawer-toggle-right tech-toggle-right">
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
        <div className="tech-details-body">
          {/* Error if present */}
          {error && (
            <div className="tech-section tech-error-box">
              <div className="tech-section-title text-rose-400">
                <AlertTriangle size={14} />
                <span>Error Details</span>
              </div>
              <p className="tech-error-text">{error}</p>
            </div>
          )}

          {/* Generated SQL */}
          {sql && (
            <div className="tech-section">
              <div className="tech-section-title">
                <Code size={14} />
                <span>Generated SQL Query</span>
                <button type="button" onClick={copySql} className="btn-copy-mini">
                  {copiedSql ? <Check size={11} className="text-emerald-400" /> : <Copy size={11} />}
                  <span>{copiedSql ? 'Copied' : 'Copy SQL'}</span>
                </button>
              </div>
              <pre className="tech-sql-block">
                <code>{sql}</code>
              </pre>
            </div>
          )}

          {/* Safety Pre-Read Report */}
          {safety_report && (
            <div className="tech-section">
              <div className="tech-section-title">
                {safety_report.is_safe_to_proceed ? (
                  <ShieldCheck size={14} className="text-emerald-400" />
                ) : (
                  <ShieldAlert size={14} className="text-rose-400" />
                )}
                <span>Safety Impact Assessment</span>
              </div>
              <div className="tech-meta-grid">
                <div>
                  <span className="meta-key">Target Table:</span>{' '}
                  <span className="meta-val">{safety_report.target_table || 'N/A'}</span>
                </div>
                <div>
                  <span className="meta-key">Records Pre-read:</span>{' '}
                  <span className="meta-val">{safety_report.affected_count ?? 0}</span>
                </div>
                <div>
                  <span className="meta-key">Risk Level:</span>{' '}
                  <span className="meta-val">{safety_report.risk_assessment || 'safe'}</span>
                </div>
                <div>
                  <span className="meta-key">Safe to Proceed:</span>{' '}
                  <span className="meta-val">{safety_report.is_safe_to_proceed ? 'Yes' : 'No'}</span>
                </div>
              </div>
              {safety_report.validation_errors && safety_report.validation_errors.length > 0 && (
                <div className="validation-blockers">
                  <span className="text-xs text-rose-400 font-semibold">Blockers:</span>
                  <ul>
                    {safety_report.validation_errors.map((err, i) => (
                      <li key={i}>{err}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Verification Report */}
          {verification_report && (
            <div className="tech-section">
              <div className="tech-section-title">
                <CheckCircle2 size={14} className="text-indigo-400" />
                <span>Post-Execution Verification</span>
              </div>
              <div className="tech-meta-grid">
                <div>
                  <span className="meta-key">Verified:</span>{' '}
                  <span className="meta-val">{verification_report.verified ? 'Yes' : 'No'}</span>
                </div>
                <div>
                  <span className="meta-key">Actual Affected:</span>{' '}
                  <span className="meta-val">{verification_report.actual_affected ?? 0}</span>
                </div>
                {verification_report.diagnosis && (
                  <div className="col-span-2">
                    <span className="meta-key">Diagnosis:</span>{' '}
                    <span className="meta-val">{verification_report.diagnosis}</span>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
