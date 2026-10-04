import React, { useState } from 'react';
import { Cpu, X, Zap } from 'lucide-react';
import type { InteractionTokenUsage } from '../types';


interface TokenBadgeProps {
  usage?: InteractionTokenUsage;
  compact?: boolean;
  showTotal?: boolean;
}

export const TokenBadge: React.FC<TokenBadgeProps> = ({
  usage,
  compact = false,
  showTotal,
}) => {
  const [isOpen, setIsOpen] = useState(false);

  if (!usage) return null;

  const { current_interaction, conversation_total, model_calls } = usage;

  // If showTotal is specified, respect it; otherwise navbar (!compact) defaults to total conversation tokens,
  // and message bubble (compact) defaults to current turn tokens.
  const isTotalMode = showTotal !== undefined ? showTotal : !compact;
  const displayTokens = isTotalMode
    ? (conversation_total?.total_tokens ?? current_interaction?.total_tokens ?? 0)
    : (current_interaction?.total_tokens ?? 0);

  return (
    <>
      <div
        className={`token-badge ${compact ? 'token-badge-compact' : ''}`}
        onClick={() => setIsOpen(true)}
        title={
          isTotalMode
            ? `Total conversation tokens: ${displayTokens.toLocaleString()} (click for diagnostics)`
            : `Interaction tokens: ${displayTokens.toLocaleString()} (click for diagnostics)`
        }
      >
        <Zap size={12} className="text-amber-400" />
        <span className="token-label">Tokens:</span>
        <span className="token-curr">
          {displayTokens}
        </span>
      </div>

      {isOpen && (
        <div className="modal-backdrop" onClick={() => setIsOpen(false)}>
          <div className="modal-content token-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div className="modal-title">
                <Cpu size={18} className="icon-indigo" />
                <h3>Token Usage Diagnostics</h3>
              </div>
              <button
                className="btn-icon-close"
                onClick={() => setIsOpen(false)}
                title="Close"
              >
                <X size={18} />
              </button>
            </div>

            <div className="token-summary-grid">
              {/* Current Interaction */}
              <div className="token-card card-current">
                <div className="card-badge">Current Interaction</div>
                <div className="metric-row">
                  <span className="metric-label">Input Tokens:</span>
                  <span className="metric-val">{current_interaction?.input_tokens ?? 0}</span>
                </div>
                <div className="metric-row">
                  <span className="metric-label">Output Tokens:</span>
                  <span className="metric-val">{current_interaction?.output_tokens ?? 0}</span>
                </div>
                <div className="metric-row metric-total">
                  <span className="metric-label">Total / Combined:</span>
                  <span className="metric-val-total">{current_interaction?.total_tokens ?? 0}</span>
                </div>
              </div>

              {/* Conversation Cumulative Total */}
              <div className="token-card card-cumulative">
                <div className="card-badge">Conversation Cumulative</div>
                <div className="metric-row">
                  <span className="metric-label">Cumulative Input:</span>
                  <span className="metric-val">{conversation_total?.input_tokens ?? 0}</span>
                </div>
                <div className="metric-row">
                  <span className="metric-label">Cumulative Output:</span>
                  <span className="metric-val">{conversation_total?.output_tokens ?? 0}</span>
                </div>
                <div className="metric-row metric-total">
                  <span className="metric-label">Cumulative Total:</span>
                  <span className="metric-val-total">{conversation_total?.total_tokens ?? 0}</span>
                </div>
              </div>
            </div>

            {/* Individual Model Calls */}
            {model_calls && model_calls.length > 0 && (
              <div className="model-calls-section">
                <h4>Individual Model Calls ({model_calls.length})</h4>
                <div className="model-calls-table-wrapper">
                  <table className="model-calls-table">
                    <thead>
                      <tr>
                        <th>Model</th>
                        <th>Input</th>
                        <th>Output</th>
                        <th>Total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {model_calls.map((call, idx) => (
                        <tr key={idx}>
                          <td className="model-name-cell">{call.model || 'Default'}</td>
                          <td>{call.input_tokens}</td>
                          <td>{call.output_tokens}</td>
                          <td className="font-semibold text-indigo-400">{call.total_tokens}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="modal-footer">
              <button className="btn-primary" onClick={() => setIsOpen(false)}>
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
