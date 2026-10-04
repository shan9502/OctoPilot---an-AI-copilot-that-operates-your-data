import React, { useState } from 'react';
import {
  Info,
  CheckCircle2,
  AlertTriangle,
  AlertOctagon,
  ChevronDown,
  ChevronUp,
  FileSearch,
  Sparkles,
} from 'lucide-react';
import type { InsightPayload } from '../../types/analytics';
import { formatFullNumber } from '../../utils/formatters';

interface InsightCardProps {
  insight: InsightPayload;
}

export const InsightCard: React.FC<InsightCardProps> = ({ insight }) => {
  const [showEvidence, setShowEvidence] = useState(false);
  const { text, severity, confidence, evidence } = insight;

  const isEstimate = /projected|estimated|forecast|prediction/i.test(text);
  const confPercent =
    confidence !== undefined && confidence !== null && !isNaN(confidence)
      ? Math.round(confidence * 100)
      : null;

  const getSeverityIcon = () => {
    switch (severity) {
      case 'positive':
        return <CheckCircle2 size={16} className="text-emerald-400" />;
      case 'warning':
        return <AlertTriangle size={16} className="text-amber-400" />;
      case 'critical':
        return <AlertOctagon size={16} className="text-rose-400" />;
      case 'info':
      default:
        return <Info size={16} className="text-indigo-400" />;
    }
  };

  return (
    <div className={`analytics-insight-card insight-${severity}`}>
      <div className="insight-top">
        <div className="insight-icon-col">{getSeverityIcon()}</div>
        <div className="insight-text-col">
          <p className="insight-text">{text}</p>
        </div>
        <div className="insight-badge-col">
          {isEstimate ? (
            <span className="insight-estimate-pill" title="This insight describes an estimated future projection.">
              <Sparkles size={11} />
              <span>Estimate</span>
            </span>
          ) : confPercent !== null ? (
            <span className="insight-conf-pill" title="Mathematically calculated statistical confidence corridor">
              {confPercent}% Confidence
            </span>
          ) : (
            <span className="insight-verified-pill" title="Evidence-driven calculation directly verified from database records">
              Verified Data{evidence?.sample_size ? ` (${evidence.sample_size})` : ''}
            </span>
          )}
        </div>
      </div>

      {evidence && (
        <div className="insight-evidence-section">
          <button
            type="button"
            className="btn-toggle-evidence"
            onClick={() => setShowEvidence((prev) => !prev)}
            title="Inspect underlying data calculations"
          >
            <FileSearch size={13} />
            <span>{showEvidence ? 'Hide Calculation Proof' : 'Show Data Evidence'}</span>
            {showEvidence ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </button>

          {showEvidence && (
            <div className="evidence-panel">
              <div className="evidence-grid">
                <div className="evidence-item">
                  <span className="ev-label">Metric</span>
                  <span className="ev-val">{evidence.metric.replace('_', ' ').toUpperCase()}</span>
                </div>
                {evidence.dimension && (
                  <div className="evidence-item">
                    <span className="ev-label">Dimension</span>
                    <span className="ev-val">{evidence.dimension}</span>
                  </div>
                )}
                {evidence.period && evidence.period.length >= 2 && (
                  <div className="evidence-item">
                    <span className="ev-label">Period</span>
                    <span className="ev-val">
                      {evidence.period[0]} → {evidence.period[1]}
                    </span>
                  </div>
                )}
                {evidence.baseline !== undefined && evidence.baseline !== null && (
                  <div className="evidence-item">
                    <span className="ev-label">Baseline</span>
                    <span className="ev-val">
                      {formatFullNumber(evidence.baseline)}
                    </span>
                  </div>
                )}
                {evidence.target !== undefined && evidence.target !== null && (
                  <div className="evidence-item">
                    <span className="ev-label">Target / Current</span>
                    <span className="ev-val">
                      {formatFullNumber(evidence.target)}
                    </span>
                  </div>
                )}
                {evidence.delta_percentage !== undefined && evidence.delta_percentage !== null && (
                  <div className="evidence-item">
                    <span className="ev-label">Change</span>
                    <span className="ev-val">
                      {evidence.delta_percentage > 0
                        ? `+${evidence.delta_percentage}%`
                        : `${evidence.delta_percentage}%`}
                    </span>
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
