import React, { useState } from 'react';
import { MapPin, Globe } from 'lucide-react';
import type { ChartArtifact, DatasetPayload } from '../../types/analytics';
import { formatCompactNumber, formatFullNumber } from '../../utils/formatters';
import { getColorTheme, type ColorTheme } from '../../utils/colorThemes';

interface GeoMapRendererProps {
  artifact: ChartArtifact;
  dataset: DatasetPayload;
  theme?: ColorTheme;
}

export const GeoMapRenderer: React.FC<GeoMapRendererProps> = ({ artifact, dataset, theme }) => {
  const { dimensions = [], measures = [], data: customData, formatting, title } = artifact;
  const isCurrency = formatting?.is_currency ?? false;

  const rows = customData || dataset.rows || [];
  const locKey = dimensions[0] || (dataset.columns.length > 0 ? dataset.columns[0] : 'location');
  const measureKey = measures[0] || (dataset.columns.length > 1 ? dataset.columns[1] : 'value');

  const resolvedTheme = theme || getColorTheme(
    formatting?.color_theme,
    `${locKey} ${measureKey} ${title || ''}`,
    false
  );

  const [activeLocation, setActiveLocation] = useState<string | null>(null);

  // Compute max value for scaling
  const values = rows.map((r) => Number(r[measureKey]) || 0);
  const maxVal = Math.max(...values, 1);
  const totalVal = values.reduce((acc, v) => acc + v, 0) || 1;

  // Sort descending by measure
  const sortedRows = [...rows].sort((a, b) => (Number(b[measureKey]) || 0) - (Number(a[measureKey]) || 0));

  return (
    <div className="analytics-geomap-container">
      <div className="geomap-top-banner">
        <div className="banner-title-row">
          <Globe size={16} style={{ color: resolvedTheme.secondary }} />
          <span className="banner-title">Geographic Intensity & Regional Spread</span>
        </div>
        <div className="banner-summary">
          <span style={{ color: resolvedTheme.secondary }}>{rows.length} Regions Mapped</span>
        </div>
      </div>

      {/* Interactive Stylized Map Visualizer */}
      <div className="geomap-svg-canvas">
        <svg viewBox="0 0 500 240" className="geomap-svg" aria-label="Geographic Map Visualization">
          <defs>
            <radialGradient id="geoGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor={resolvedTheme.secondary} stopOpacity={0.45} />
              <stop offset="100%" stopColor={resolvedTheme.dark} stopOpacity={0.0} />
            </radialGradient>
          </defs>

          {/* Continents / World Outline Silhouette */}
          <g className="map-landmass" opacity="0.3" fill="#334155" stroke="#475569" strokeWidth="0.8">
            {/* North America */}
            <path d="M50 40 Q80 20 120 40 T160 80 T100 130 T60 90 Z" />
            {/* South America */}
            <path d="M120 135 Q150 145 140 190 T120 220 T95 160 Z" />
            {/* Europe */}
            <path d="M220 40 Q260 30 280 60 T240 90 T210 60 Z" />
            {/* Africa */}
            <path d="M220 95 Q270 100 280 150 T240 210 T200 140 Z" />
            {/* Asia */}
            <path d="M280 40 Q380 20 440 60 T420 140 T320 110 Z" />
            {/* Australia */}
            <path d="M380 170 Q430 160 440 195 T390 220 T360 190 Z" />
          </g>

          {/* Location Hotspot Nodes positioned across the map */}
          {sortedRows.slice(0, 10).map((row, idx) => {
            const locName = String(row[locKey] ?? `Loc ${idx}`);
            const val = Number(row[measureKey]) || 0;
            const intensityRatio = Math.max(val / maxVal, 0.2);
            const radius = 6 + intensityRatio * 14;

            // Deterministic placement based on location name hash
            let hash = 0;
            for (let i = 0; i < locName.length; i++) {
              hash = (hash << 5) - hash + locName.charCodeAt(i);
              hash |= 0;
            }
            const cx = 70 + Math.abs(hash % 360);
            const cy = 50 + Math.abs((hash >> 3) % 150);

            const isSelected = activeLocation === locName;

            return (
              <g
                key={locName}
                className="geo-node-group"
                onMouseEnter={() => setActiveLocation(locName)}
                onMouseLeave={() => setActiveLocation(null)}
                style={{ cursor: 'pointer' }}
              >
                <circle cx={cx} cy={cy} r={radius * 1.8} fill="url(#geoGlow)" />
                <circle
                  cx={cx}
                  cy={cy}
                  r={radius}
                  fill={isSelected ? resolvedTheme.secondary : resolvedTheme.primary}
                  opacity={isSelected ? 1 : 0.85}
                  stroke="#ffffff"
                  strokeWidth={isSelected ? 2 : 1}
                />
                <text
                  x={cx}
                  y={cy - radius - 4}
                  textAnchor="middle"
                  fill="#e2e8f0"
                  fontSize="10"
                  fontWeight="600"
                >
                  {locName}
                </text>
              </g>
            );
          })}
        </svg>

        {activeLocation && (
          <div
            className="geomap-floating-tooltip"
            style={{
              borderColor: resolvedTheme.tooltipBorder,
              boxShadow: `0 4px 16px rgba(${resolvedTheme.rgb}, 0.25)`,
            }}
          >
            <MapPin size={12} style={{ color: resolvedTheme.secondary }} />
            <span className="tooltip-loc-title">{activeLocation}:</span>
            <span className="tooltip-loc-val" style={{ color: resolvedTheme.light }}>
              {formatFullNumber(
                Number(sortedRows.find((r) => String(r[locKey]) === activeLocation)?.[measureKey] || 0),
                { isCurrency }
              )}
            </span>
          </div>
        )}
      </div>

      {/* Regional Ranked Breakdown List */}
      <div className="geomap-rankings-section">
        <h5 className="rankings-header">Top Locations by {measureKey.replace(/_/g, ' ').toUpperCase()}</h5>
        <div className="rankings-grid">
          {sortedRows.slice(0, 6).map((row, idx) => {
            const loc = String(row[locKey]);
            const val = Number(row[measureKey]) || 0;
            const pct = Math.round((val / totalVal) * 100);
            const barW = Math.max(Math.round((val / maxVal) * 100), 8);
            const isSelected = activeLocation === loc;

            return (
              <div
                key={loc}
                className={`ranking-card ${isSelected ? 'ranking-card-active' : ''}`}
                style={{
                  borderColor: isSelected ? resolvedTheme.secondary : undefined,
                  boxShadow: isSelected ? `0 0 12px rgba(${resolvedTheme.rgb}, 0.3)` : undefined,
                }}
                onMouseEnter={() => setActiveLocation(loc)}
                onMouseLeave={() => setActiveLocation(null)}
              >
                <div className="ranking-card-top">
                  <span className="rank-idx">#{idx + 1}</span>
                  <span className="rank-name">{loc}</span>
                  <span className="rank-val">{formatCompactNumber(val, { isCurrency })}</span>
                  <span className="rank-share">{pct}%</span>
                </div>
                <div className="rank-bar-bg">
                  <div
                    className="rank-bar-fill"
                    style={{
                      width: `${barW}%`,
                      background: `linear-gradient(90deg, ${resolvedTheme.primary}, ${resolvedTheme.secondary})`,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
