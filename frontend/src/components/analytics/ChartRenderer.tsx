import React, { useState } from 'react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  AreaChart,
  Area,
  ScatterChart,
  Scatter,
  ZAxis,
  PieChart,
  Pie,
  Cell,
  ComposedChart,
  Brush,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { ShieldCheck, X } from 'lucide-react';
import type { ChartArtifact, DatasetPayload } from '../../types/analytics';
import { AnalyticsFallbackTable } from './AnalyticsFallbackTable';
import { HeatmapRenderer } from './HeatmapRenderer';
import { FunnelRenderer } from './FunnelRenderer';
import { GeoMapRenderer } from './GeoMapRenderer';
import { ConditionalTableRenderer } from './ConditionalTableRenderer';
import { formatCompactNumber, formatFullNumber, formatAxisLabel } from '../../utils/formatters';
import { getColorTheme, getThemeRgba, type ColorTheme } from '../../utils/colorThemes';

interface ChartRendererProps {
  artifact: ChartArtifact;
  dataset: DatasetPayload;
}

export const ChartRenderer: React.FC<ChartRendererProps> = ({ artifact, dataset }) => {
  const {
    chart_type,
    title,
    encoding,
    x_axis,
    y_axis,
    series = [],
    measures = [],
    metadata,
    is_estimate,
    data: customData,
    orientation = 'vertical',
    formatting,
  } = artifact;

  const [showInspector, setShowInspector] = useState(false);
  const [inspectingGroup, setInspectingGroup] = useState<string | null>(null);

  const isEstimate = Boolean(
    is_estimate ||
    (typeof title === 'string' && /estimate|projected|forecast|predicted/i.test(title))
  );

  // Intelligently resolve the curated executive color theme
  const theme: ColorTheme = getColorTheme(
    formatting?.color_theme,
    `${measures.join(' ')} ${title || ''}`,
    isEstimate
  );

  // 1. Data Resolution: use artifact.data, metadata.bins, or parent dataset.rows
  const isHistogram = chart_type === 'histogram' || Boolean(metadata?.bins && metadata.bins.length > 0);
  const rawData: Record<string, any>[] =
    (customData && customData.length > 0)
      ? customData
      : (isHistogram && metadata?.bins && metadata.bins.length > 0)
      ? metadata.bins
      : (dataset.rows && dataset.rows.length > 0 ? dataset.rows : []);

  const sampleRow = rawData[0] || {};
  const sampleKeys = Object.keys(sampleRow);

  // 2. Resolve activeXKey from x_axis, encoding, or sample keys
  let activeXKey = x_axis?.field || encoding?.x?.field;
  if (!activeXKey || !(activeXKey in sampleRow)) {
    if ('label' in sampleRow) activeXKey = 'label';
    else if ('bin' in sampleRow) activeXKey = 'bin';
    else if ('category' in sampleRow) activeXKey = 'category';
    else if ('name' in sampleRow) activeXKey = 'name';
    else {
      const strKey = sampleKeys.find((k) => typeof sampleRow[k] === 'string');
      activeXKey = strKey || sampleKeys[0] || 'x';
    }
  }

  // 3. Resolve activeYKey from y_axis, encoding, measures, or numeric keys
  let activeYKey = y_axis?.field || encoding?.y?.field || measures[0];
  if (!activeYKey || !(activeYKey in sampleRow)) {
    if ('count' in sampleRow) activeYKey = 'count';
    else if ('value' in sampleRow) activeYKey = 'value';
    else if ('amount' in sampleRow) activeYKey = 'amount';
    else if ('total' in sampleRow) activeYKey = 'total';
    else {
      const numKey = sampleKeys.find(
        (k) => k !== activeXKey && (typeof sampleRow[k] === 'number' || !isNaN(Number(sampleRow[k])))
      );
      activeYKey = numKey || sampleKeys.find((k) => k !== activeXKey) || sampleKeys[0] || 'y';
    }
  }

  const isCurrency =
    Boolean(formatting?.is_currency) ||
    Boolean(y_axis?.label && /salary|revenue|cost|price|budget|pay/i.test(y_axis.label)) ||
    Boolean(encoding?.y?.title && /salary|revenue|cost|price|budget|pay/i.test(encoding.y.title)) ||
    /salary|revenue|cost|price|budget|pay/i.test(activeYKey);

  // 4. Interactive element inspection handler
  const handleElementClick = (entry: any) => {
    let groupKey = '';
    if (entry) {
      if (entry.payload && activeXKey && entry.payload[activeXKey] !== undefined) {
        groupKey = String(entry.payload[activeXKey]);
      } else if (activeXKey && entry[activeXKey] !== undefined) {
        groupKey = String(entry[activeXKey]);
      } else if (entry.name !== undefined) {
        groupKey = String(entry.name);
      } else if (entry.payload && entry.payload.name !== undefined) {
        groupKey = String(entry.payload.name);
      } else if (entry.label !== undefined) {
        groupKey = String(entry.label);
      }
    }
    if (groupKey) {
      setInspectingGroup(groupKey);
      setShowInspector(true);
    }
  };

  // 5. Common Header with Title, Theme Badge, and Provenance Badge
  const renderCardHeader = () => (
    <div className="chart-card-header">
      <div className="chart-title-group" style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
        <h4>{title}</h4>
        <span
          className="chart-theme-badge"
          title={`Active Palette: ${theme.name} — ${theme.description}`}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '5px',
            fontSize: '0.68rem',
            fontWeight: 500,
            padding: '2px 7px',
            borderRadius: '9999px',
            background: `rgba(${theme.rgb}, 0.12)`,
            color: theme.secondary,
            border: `1px solid rgba(${theme.rgb}, 0.28)`,
          }}
        >
          <span
            style={{
              width: 6,
              height: 6,
              borderRadius: '50%',
              backgroundColor: theme.primary,
              boxShadow: `0 0 6px ${theme.primary}`,
            }}
          />
          {theme.name}
        </span>
      </div>
      <div className="chart-header-actions" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        {artifact.provenance && (
          <button
            type="button"
            className={`btn-provenance-badge ${showInspector ? 'active' : ''}`}
            onClick={() => {
              setShowInspector((prev) => !prev);
              if (showInspector) setInspectingGroup(null);
            }}
            title="Inspect deterministic calculation provenance & underlying database records"
          >
            <ShieldCheck size={13} className="text-emerald-400" />
            <span>
              {artifact.provenance.aggregation === 'sql_preaggregated'
                ? 'SQL Verified'
                : `${artifact.provenance.aggregation.toUpperCase()} (${artifact.provenance.raw_row_count} rows)`}
            </span>
          </button>
        )}
        {isEstimate && (
          <span className="chart-estimate-tag" title="Projected forecast values based on analytical modeling">
            Projected Estimate
          </span>
        )}
      </div>
    </div>
  );

  // 6. Interactive Underlying Records Inspector Drawer
  const renderUnderlyingRecordsInspector = () => {
    const prov = artifact.provenance;
    const recordsMap = prov?.records_by_group;

    let targetRows: Record<string, any>[] = [];
    let groupTitle = inspectingGroup;

    if (inspectingGroup && recordsMap && recordsMap[inspectingGroup]) {
      targetRows = recordsMap[inspectingGroup];
    } else if (inspectingGroup && dataset.rows) {
      targetRows = dataset.rows.filter(
        (r) => String(r[activeXKey]) === inspectingGroup || String(r[activeYKey]) === inspectingGroup
      );
    } else if (dataset.rows && dataset.rows.length > 0) {
      targetRows = dataset.rows;
      groupTitle = 'All Query Records';
    } else if (rawData && rawData.length > 0) {
      targetRows = rawData;
      groupTitle = 'All Dataset Points';
    }

    let valSum = 0;
    let valCount = 0;

    targetRows.forEach((r) => {
      const v = r[activeYKey];
      if (v !== undefined && v !== null) {
        const num = Number(v);
        if (!isNaN(num)) {
          valSum += num;
          valCount += 1;
        }
      }
    });

    const valAvg = valCount > 0 ? valSum / valCount : 0;
    const cols =
      prov?.source_columns && prov.source_columns.length > 0
        ? prov.source_columns
        : targetRows.length > 0
        ? Object.keys(targetRows[0]).filter((k) => !k.startsWith('_'))
        : [];

    return (
      <div className="chart-provenance-inspector">
        <div className="inspector-header">
          <div className="inspector-title-row">
            <div className="inspector-title-left">
              <ShieldCheck size={16} className="text-emerald-400" />
              <h5>Data Provenance & Underlying Records</h5>
              {groupTitle && (
                <span className="inspector-group-tag">
                  {groupTitle} ({targetRows.length} {targetRows.length === 1 ? 'row' : 'rows'})
                </span>
              )}
            </div>
            <button
              type="button"
              className="btn-inspector-close"
              onClick={() => {
                setShowInspector(false);
                setInspectingGroup(null);
              }}
              title="Close records inspector"
            >
              <X size={15} />
            </button>
          </div>
          <div className="inspector-provenance-bar">
            <div className="provenance-item">
              <span className="prov-lbl">Calculation:</span>
              <span className="prov-val">{prov?.calculation_method || 'Deterministic Grouping'}</span>
            </div>
            <div className="provenance-item">
              <span className="prov-lbl">Aggregation:</span>
              <span className="prov-val badge-agg">{prov?.aggregation?.toUpperCase() || 'EXPLICIT'}</span>
            </div>
            <div className="provenance-item">
              <span className="prov-lbl">Total Dataset Records:</span>
              <span className="prov-val">{prov?.raw_row_count || dataset.row_count || targetRows.length}</span>
            </div>
            {valCount > 1 && (
              <>
                <div className="provenance-item">
                  <span className="prov-lbl">Constituent Sum:</span>
                  <span className="prov-val">{formatFullNumber(valSum, { isCurrency })}</span>
                </div>
                <div className="provenance-item">
                  <span className="prov-lbl">Constituent Mean:</span>
                  <span className="prov-val">{formatFullNumber(valAvg, { isCurrency })}</span>
                </div>
              </>
            )}
          </div>
        </div>

        {targetRows.length === 0 ? (
          <p className="inspector-empty">No underlying raw records available for this cell.</p>
        ) : (
          <div className="inspector-table-wrapper">
            <table className="inspector-table">
              <thead>
                <tr>
                  <th style={{ width: 40 }}>#</th>
                  {cols.map((col) => (
                    <th key={col}>{col.replace(/_/g, ' ').toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {targetRows.slice(0, 50).map((row, idx) => (
                  <tr key={idx}>
                    <td className="row-num">{idx + 1}</td>
                    {cols.map((col) => {
                      const val = row[col];
                      const isNum = typeof val === 'number' || (val !== '' && !isNaN(Number(val)));
                      return (
                        <td key={col} className={isNum ? 'num-cell' : 'text-cell'}>
                          {val === null || val === undefined
                            ? '—'
                            : isNum
                            ? Number(val).toLocaleString()
                            : String(val)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            {targetRows.length > 50 && (
              <p className="inspector-more-hint">
                Showing first 50 of {targetRows.length} constituent records.
              </p>
            )}
          </div>
        )}
      </div>
    );
  };

  // 7. Dispatch specialized custom visualization engines
  if (chart_type === 'heatmap') {
    return (
      <div className="analytics-chart-card">
        {renderCardHeader()}
        <HeatmapRenderer artifact={artifact} dataset={dataset} theme={theme} />
        {showInspector && renderUnderlyingRecordsInspector()}
      </div>
    );
  }

  if (chart_type === 'funnel') {
    return (
      <div className="analytics-chart-card">
        {renderCardHeader()}
        <FunnelRenderer artifact={artifact} dataset={dataset} theme={theme} />
        {showInspector && renderUnderlyingRecordsInspector()}
      </div>
    );
  }

  if (chart_type === 'geo_map') {
    return (
      <div className="analytics-chart-card">
        {renderCardHeader()}
        <GeoMapRenderer artifact={artifact} dataset={dataset} theme={theme} />
        {showInspector && renderUnderlyingRecordsInspector()}
      </div>
    );
  }

  if (chart_type === 'table') {
    return (
      <div className="analytics-chart-card">
        {renderCardHeader()}
        <ConditionalTableRenderer
          dataset={dataset}
          title={title}
        />
        {showInspector && renderUnderlyingRecordsInspector()}
      </div>
    );
  }

  if (!rawData || rawData.length === 0) {
    return (
      <AnalyticsFallbackTable
        dataset={dataset}
        title={title}
        reason="No data points available for chart"
      />
    );
  }

  // 8. Normalize dataset numbers for plotting
  const data = rawData.map((row) => {
    const item = { ...row };
    if (activeYKey && item[activeYKey] !== undefined) {
      const parsed = Number(item[activeYKey]);
      item[activeYKey] = isNaN(parsed) ? 0 : parsed;
    }
    if ((chart_type === 'scatter' || chart_type === 'bubble') && activeXKey && item[activeXKey] !== undefined) {
      const parsedX = Number(item[activeXKey]);
      item[activeXKey] = isNaN(parsedX) ? 0 : parsedX;
    }
    return item;
  });

  const ySeriesName = y_axis?.label || encoding?.y?.title || (isHistogram ? 'Frequency' : activeYKey.replace(/_/g, ' ').toUpperCase());

  const formatTooltip = (value: any, name: any) => {
    if (value === null || value === undefined) return ['—', name || ySeriesName];
    const num = Number(value);
    if (isNaN(num)) return [String(value), name || ySeriesName];
    const compact = formatCompactNumber(num, { isCurrency });
    const full = formatFullNumber(num, { isCurrency });
    return [`${compact} (${full})`, name || ySeriesName];
  };

  const commonTooltipStyle = {
    backgroundColor: '#0f172a',
    borderColor: theme.tooltipBorder,
    borderRadius: '8px',
    color: '#f8fafc',
    boxShadow: '0 8px 24px rgba(0,0,0,0.5)',
  };

  const renderChart = () => {
    try {
      switch (chart_type) {
        // ── Horizontal Bar Chart ──
        case 'horizontal_bar':
          return (
            <BarChart data={data} layout="vertical" margin={{ top: 12, right: 30, left: 10, bottom: 10 }}>
              <defs>
                <linearGradient id={`hBarGrad_${theme.id}`} x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor={theme.secondary} stopOpacity={0.95} />
                  <stop offset="100%" stopColor={theme.accent} stopOpacity={0.8} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} horizontal={false} />
              <XAxis
                type="number"
                stroke="#94a3b8"
                fontSize={12}
                tickLine={false}
                tick={{ fill: '#cbd5e1' }}
                tickFormatter={(v) => formatCompactNumber(v, { isCurrency })}
              />
              <YAxis
                type="category"
                dataKey={activeXKey}
                stroke="#94a3b8"
                fontSize={12}
                tickLine={false}
                tick={{ fill: '#cbd5e1' }}
                width={110}
                tickFormatter={formatAxisLabel}
              />
              <Tooltip
                cursor={{ fill: getThemeRgba(theme, 0.08) }}
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Bar
                dataKey={activeYKey}
                name={ySeriesName}
                fill={`url(#hBarGrad_${theme.id})`}
                radius={[0, 6, 6, 0]}
                maxBarSize={32}
                onClick={handleElementClick}
                cursor="pointer"
              />
            </BarChart>
          );

        // ── Vertical Bar Chart & Histogram ──
        case 'bar':
        case 'histogram':
          if (orientation === 'horizontal') {
            return (
              <BarChart data={data} layout="vertical" margin={{ top: 12, right: 30, left: 10, bottom: 10 }}>
                <defs>
                  <linearGradient id={`hBarGrad2_${theme.id}`} x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor={theme.secondary} stopOpacity={0.95} />
                    <stop offset="100%" stopColor={theme.accent} stopOpacity={0.8} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} horizontal={false} />
                <XAxis type="number" stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
                <YAxis type="category" dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} width={110} tickFormatter={formatAxisLabel} />
                <Tooltip cursor={{ fill: getThemeRgba(theme, 0.08) }} contentStyle={commonTooltipStyle} formatter={formatTooltip} />
                <Legend wrapperStyle={{ paddingTop: '8px' }} />
                <Bar
                  dataKey={activeYKey}
                  name={ySeriesName}
                  fill={`url(#hBarGrad2_${theme.id})`}
                  radius={[0, 6, 6, 0]}
                  maxBarSize={32}
                  onClick={handleElementClick}
                  cursor="pointer"
                />
              </BarChart>
            );
          }
          return (
            <BarChart data={data} margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
              <defs>
                <linearGradient id={`vBarGrad_${theme.id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={theme.secondary} stopOpacity={0.95} />
                  <stop offset="100%" stopColor={theme.accent} stopOpacity={0.8} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
              <XAxis dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
              <YAxis stroke="#94a3b8" fontSize={12} tickLine={false} domain={[0, 'auto']} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
              <Tooltip
                cursor={{ fill: getThemeRgba(theme, 0.08) }}
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Bar
                dataKey={activeYKey}
                name={ySeriesName}
                fill={`url(#vBarGrad_${theme.id})`}
                radius={[6, 6, 0, 0]}
                maxBarSize={56}
                onClick={handleElementClick}
                cursor="pointer"
              />
            </BarChart>
          );

        // ── Line Chart & Stepped Line ──
        case 'line':
        case 'stepped_line':
          const isStepped = chart_type === 'stepped_line';
          return (
            <LineChart data={data} margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
              <XAxis dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
              <YAxis stroke="#94a3b8" fontSize={12} tickLine={false} domain={['auto', 'auto']} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
              <Tooltip
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Line
                type={isStepped ? 'stepAfter' : 'monotone'}
                dataKey={activeYKey}
                name={ySeriesName}
                stroke={theme.primary}
                strokeWidth={3}
                strokeDasharray={isEstimate ? '5 5' : undefined}
                dot={{ r: 4, fill: theme.primary, stroke: theme.dark, strokeWidth: 2 }}
                activeDot={{ r: 6, fill: theme.light, onClick: (_: any, p: any) => handleElementClick(p) }}
                cursor="pointer"
              />
            </LineChart>
          );

        // ── Area Chart & Stacked Area ──
        case 'area':
        case 'stacked_area':
          const isStacked = chart_type === 'stacked_area';
          return (
            <AreaChart data={data} margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
              <defs>
                <linearGradient id={`areaGrad_${theme.id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={theme.primary} stopOpacity={theme.areaGradient.fromOpacity} />
                  <stop offset="100%" stopColor={theme.primary} stopOpacity={theme.areaGradient.toOpacity} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
              <XAxis dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
              <YAxis stroke="#94a3b8" fontSize={12} domain={['auto', 'auto']} tickLine={false} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
              <Tooltip
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Area
                type="monotone"
                dataKey={activeYKey}
                name={ySeriesName}
                stackId={isStacked ? '1' : undefined}
                stroke={theme.primary}
                strokeWidth={2.5}
                fill={`url(#areaGrad_${theme.id})`}
                activeDot={{ r: 6, fill: theme.light, onClick: (_: any, p: any) => handleElementClick(p) }}
                cursor="pointer"
              />
            </AreaChart>
          );

        // ── Time Series with Brush Zoom/Pan Slider ──
        case 'time_series':
          return (
            <AreaChart data={data} margin={{ top: 12, right: 20, left: 10, bottom: 10 }}>
              <defs>
                <linearGradient id={`tsGrad_${theme.id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={theme.primary} stopOpacity={theme.areaGradient.fromOpacity} />
                  <stop offset="100%" stopColor={theme.primary} stopOpacity={theme.areaGradient.toOpacity} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
              <XAxis dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
              <YAxis stroke="#94a3b8" fontSize={12} domain={['auto', 'auto']} tickLine={false} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
              <Tooltip
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Area
                type="monotone"
                dataKey={activeYKey}
                name={ySeriesName}
                stroke={theme.primary}
                strokeWidth={2.5}
                fill={`url(#tsGrad_${theme.id})`}
                activeDot={{ r: 6, fill: theme.light, onClick: (_: any, p: any) => handleElementClick(p) }}
                cursor="pointer"
              />
              <Brush
                dataKey={activeXKey}
                height={26}
                stroke={theme.secondary}
                fill="#1e293b"
                tickFormatter={formatAxisLabel}
              />
            </AreaChart>
          );

        // ── Pie & Donut Charts ──
        case 'pie':
        case 'donut':
          const isDonut = chart_type === 'donut';
          return (
            <PieChart margin={{ top: 10, right: 20, left: 10, bottom: 10 }}>
              <Tooltip
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Pie
                data={data}
                dataKey={activeYKey}
                nameKey={activeXKey}
                cx="50%"
                cy="50%"
                innerRadius={isDonut ? 65 : 0}
                outerRadius={95}
                paddingAngle={2}
                onClick={handleElementClick}
                cursor="pointer"
              >
                {data.map((_, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={theme.tonalRamp[index % theme.tonalRamp.length]}
                    stroke="#0f172a"
                    strokeWidth={1.5}
                  />
                ))}
              </Pie>
            </PieChart>
          );

        // ── Scatter & Bubble Charts ──
        case 'scatter':
        case 'bubble':
          const isBubble = chart_type === 'bubble';
          const zKey = isBubble ? (measures[2] || sampleKeys.find((k) => k !== activeXKey && k !== activeYKey)) : undefined;
          return (
            <ScatterChart margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
              <XAxis dataKey={activeXKey} name={activeXKey} stroke="#94a3b8" fontSize={12} tickFormatter={formatAxisLabel} />
              <YAxis dataKey={activeYKey} name={activeYKey} stroke="#94a3b8" fontSize={12} tickFormatter={(v) => formatCompactNumber(v, { isCurrency })} />
              {isBubble && zKey && <ZAxis dataKey={zKey} range={[60, 450]} name={zKey} />}
              <Tooltip
                cursor={{ strokeDasharray: '3 3' }}
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Scatter name={title} data={data} fill={theme.primary} onClick={handleElementClick} cursor="pointer" />
            </ScatterChart>
          );

        // ── Combo Chart (Dual-Axis Bar + Line) ──
        case 'combo':
          const barSeries = series.find((s) => s.type === 'bar') || { field: activeYKey, name: ySeriesName };
          const lineSeries = series.find((s) => s.type === 'line') || {
            field: measures[1] || sampleKeys.find((k) => k !== activeXKey && k !== barSeries.field) || activeYKey,
            name: (measures[1] || 'Trend').replace(/_/g, ' ').toUpperCase(),
          };

          const isLineCurr = /salary|revenue|cost|price|budget|pay/i.test(lineSeries.field);
          return (
            <ComposedChart data={data} margin={{ top: 12, right: 20, left: 10, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} vertical={false} />
              <XAxis dataKey={activeXKey} stroke="#94a3b8" fontSize={12} tickLine={false} tickFormatter={formatAxisLabel} dy={6} />
              <YAxis
                yAxisId="left"
                stroke={theme.secondary}
                fontSize={12}
                tickLine={false}
                tickFormatter={(v) => formatCompactNumber(v, { isCurrency })}
              />
              <YAxis
                yAxisId="right"
                orientation="right"
                stroke={theme.comboSecondary}
                fontSize={12}
                tickLine={false}
                tickFormatter={(v) => formatCompactNumber(v, { isCurrency: isLineCurr })}
              />
              <Tooltip
                contentStyle={commonTooltipStyle}
                formatter={formatTooltip}
              />
              <Legend wrapperStyle={{ paddingTop: '8px' }} />
              <Bar
                yAxisId="left"
                dataKey={barSeries.field}
                name={barSeries.name}
                fill={theme.primary}
                radius={[4, 4, 0, 0]}
                maxBarSize={48}
                onClick={handleElementClick}
                cursor="pointer"
              />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey={lineSeries.field}
                name={lineSeries.name}
                stroke={theme.comboSecondary}
                strokeWidth={3}
                dot={{ r: 4, fill: theme.comboSecondary }}
                activeDot={{ r: 6, fill: theme.light, onClick: (_: any, p: any) => handleElementClick(p) }}
                cursor="pointer"
              />
            </ComposedChart>
          );

        default:
          return (
            <AnalyticsFallbackTable
              dataset={dataset}
              title={title}
              reason={`Displaying as table (${chart_type})`}
            />
          );
      }
    } catch (err) {
      console.warn('Chart rendering error, falling back to table:', err);
      return (
        <AnalyticsFallbackTable
          dataset={dataset}
          title={title}
          reason="Rendering error - degraded to tabular view"
        />
      );
    }
  };

  return (
    <div className="analytics-chart-card">
      {renderCardHeader()}
      <div className="chart-card-canvas">
        <ResponsiveContainer width="100%" height={280}>
          {renderChart()}
        </ResponsiveContainer>
      </div>
      {showInspector && renderUnderlyingRecordsInspector()}
    </div>
  );
};
