import React, { useState, useMemo, useEffect } from 'react';

const OptimizationResults = ({ results, onSave }) => {
    const [viewMode, setViewMode] = useState('aggregated'); // 'aggregated' | 'flat'
    const [expandedRows, setExpandedRows] = useState({});
    const [selectedDateRange, setSelectedDateRange] = useState('ALL');
    const [aggSortKey, setAggSortKey] = useState('avg_cagr');
    const [aggSortDir, setAggSortDir] = useState('desc');

    const dateRanges = results?.date_ranges || [];
    const aggregatedResults = results?.aggregated_results || [];
    const testResults = results?.results || [];

    const isMultiRange = dateRanges.length > 1 && aggregatedResults.length > 0;

    // Reset local UI state when a new optimization result arrives
    useEffect(() => {
        setViewMode(dateRanges.length > 1 ? 'aggregated' : 'flat');
        setExpandedRows({});
        setSelectedDateRange('ALL');
        setAggSortKey('avg_cagr');
        setAggSortDir('desc');
    }, [results]);

    const sortedAggregated = useMemo(() => {
        if (!aggregatedResults.length) return [];
        const copy = [...aggregatedResults];
        copy.sort((a, b) => {
            const valA = a[aggSortKey] ?? 0;
            const valB = b[aggSortKey] ?? 0;
            if (valA === valB) {
                return (b.worst_max_drawdown ?? 0) - (a.worst_max_drawdown ?? 0);
            }
            return aggSortDir === 'desc' ? valB - valA : valA - valB;
        });
        return copy;
    }, [aggregatedResults, aggSortKey, aggSortDir]);

    const filteredFlatResults = useMemo(() => {
        if (selectedDateRange === 'ALL') return testResults;
        return testResults.filter((r) => {
            const label = r.date_range_label || `${r.start_date} → ${r.end_date}`;
            return label === selectedDateRange;
        });
    }, [testResults, selectedDateRange]);

    if (!results) {
        return null;
    }

    const { total_tests, completed_tests, benchmark_ticker } = results;

    const showStopLoss = testResults.some((r) => r.stop_loss_pct != null);
    const showSma = testResults.some((r) => r.sma_period != null && r.sma_period !== -1);
    const showKeepPosition = testResults.some((r) => r.rebalance_keep_position_enabled);
    const showSp500 = testResults.some((r) => r.sp500_cagr != null);

    const formatPct = (val) => (val != null ? `${(val * 100).toFixed(2)}%` : '-');
    const formatSignedPct = (val) =>
        val != null ? `${val >= 0 ? '+' : ''}${(val * 100).toFixed(2)}%` : '-';

    const handleAggSort = (key) => {
        if (aggSortKey === key) {
            setAggSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
        } else {
            setAggSortKey(key);
            setAggSortDir('desc');
        }
    };

    const toggleExpand = (idx) => {
        setExpandedRows((prev) => ({
            ...prev,
            [idx]: !prev[idx]
        }));
    };

    const sortIndicator = (key) => {
        if (aggSortKey !== key) return '';
        return aggSortDir === 'desc' ? ' ↓' : ' ↑';
    };

    const aggTotalCols =
        10 + // #, Broker, N Tickers, Rebalance, Lookback, Filter, Strategy, Sizing, Periods, expand
        (showStopLoss ? 1 : 0) +
        (showSma ? 1 : 0) +
        (showKeepPosition ? 3 : 0) +
        (showSp500 ? 2 : 0) + // SP500 CAGR, vs SP500
        6; // Avg CAGR, Median CAGR, Min CAGR, Worst DD, Avg DD, Win Rate

    return (
        <div className="mt-6 p-4 bg-white shadow rounded-lg">
            <div className="flex flex-wrap justify-between items-center gap-3 mb-4">
                <h2 className="text-2xl font-bold">Optimization Results</h2>
                <div className="flex items-center gap-3">
                    {isMultiRange && (
                        <div className="inline-flex rounded-md shadow-sm" role="group">
                            <button
                                type="button"
                                onClick={() => setViewMode('aggregated')}
                                className={`px-3 py-1.5 text-sm font-medium rounded-l-md border ${
                                    viewMode === 'aggregated'
                                        ? 'bg-blue-600 text-white border-blue-600'
                                        : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-100'
                                }`}
                            >
                                Aggregated ({aggregatedResults.length})
                            </button>
                            <button
                                type="button"
                                onClick={() => setViewMode('flat')}
                                className={`px-3 py-1.5 text-sm font-medium rounded-r-md border-t border-b border-r ${
                                    viewMode === 'flat'
                                        ? 'bg-blue-600 text-white border-blue-600'
                                        : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-100'
                                }`}
                            >
                                All Runs ({testResults.length})
                            </button>
                        </div>
                    )}
                    {onSave && (
                        <button
                            onClick={onSave}
                            className="px-4 py-2 bg-green-600 text-white rounded hover:bg-green-700 transition flex items-center"
                        >
                            <span className="mr-2">💾</span> Save Results
                        </button>
                    )}
                </div>
            </div>

            <div className="mb-4 p-3 bg-blue-50 rounded border border-blue-200 flex flex-wrap justify-between items-center gap-2">
                <p className="text-sm font-semibold text-blue-900">
                    Completed: {completed_tests} / {total_tests} tests
                    {dateRanges.length > 1 && (
                        <span className="font-normal text-blue-800 ml-2">
                            ({aggregatedResults.length} parameter sets × {dateRanges.length} date ranges)
                        </span>
                    )}
                    {showSp500 && benchmark_ticker && (
                        <span className="font-normal text-indigo-800 ml-3">
                            • Benchmark: <span className="font-semibold">{benchmark_ticker}</span>
                            {dateRanges.length === 1 && dateRanges[0]?.sp500_cagr != null && (
                                <span className="ml-1">
                                    (CAGR: {formatPct(dateRanges[0].sp500_cagr)}, Total: {formatPct(dateRanges[0].sp500_total_return)})
                                </span>
                            )}
                        </span>
                    )}
                </p>
                {isMultiRange && viewMode === 'flat' && (
                    <div className="flex items-center gap-2">
                        <label className="text-xs font-medium text-blue-900">Date Range:</label>
                        <select
                            value={selectedDateRange}
                            onChange={(e) => setSelectedDateRange(e.target.value)}
                            className="border border-blue-300 rounded px-2 py-1 text-xs bg-white"
                        >
                            <option value="ALL">All ({dateRanges.length} ranges)</option>
                            {dateRanges.map((dr, i) => {
                                const label = dr.label || `${dr.start_date} → ${dr.end_date}`;
                                return (
                                    <option key={i} value={label}>
                                        {label}
                                    </option>
                                );
                            })}
                        </select>
                    </div>
                )}
            </div>

            {isMultiRange && viewMode === 'aggregated' ? (
                sortedAggregated.length > 0 ? (
                    <div className="overflow-x-auto">
                        <p className="text-xs text-gray-500 mb-2">
                            Click any row to expand per-period results. Click highlighted metric headers to sort.
                        </p>
                        <table className="min-w-full divide-y divide-gray-200">
                            <thead className="bg-gray-50">
                                <tr>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider"></th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">#</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Broker</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">N</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Reb. (mo)</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Lookback</th>
                                    {showStopLoss && (
                                        <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">SL (%)</th>
                                    )}
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Neg. Mom.</th>
                                    {showSma && (
                                        <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">SMA</th>
                                    )}
                                    {showKeepPosition && (
                                        <>
                                            <th className="px-2 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Profit (mo)</th>
                                            <th className="px-2 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Min. (%)</th>
                                            <th className="px-2 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Max Ext.</th>
                                        </>
                                    )}
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Strategy</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Sizing</th>
                                    <th className="px-2 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Periods</th>
                                    <th
                                        onClick={() => handleAggSort('avg_cagr')}
                                        className="px-2 py-3 text-left text-xs font-medium text-green-800 uppercase tracking-wider bg-green-100 cursor-pointer select-none hover:bg-green-200"
                                    >
                                        Avg CAGR{sortIndicator('avg_cagr')}
                                    </th>
                                    {showSp500 && (
                                        <>
                                            <th
                                                onClick={() => handleAggSort('sp500_avg_cagr')}
                                                className="px-2 py-3 text-left text-xs font-medium text-indigo-800 uppercase tracking-wider bg-indigo-50 cursor-pointer select-none hover:bg-indigo-100"
                                            >
                                                SP500 CAGR{sortIndicator('sp500_avg_cagr')}
                                            </th>
                                            <th
                                                onClick={() => handleAggSort('avg_vs_sp500_cagr')}
                                                className="px-2 py-3 text-left text-xs font-medium text-indigo-900 uppercase tracking-wider bg-indigo-100 cursor-pointer select-none hover:bg-indigo-200"
                                            >
                                                vs SP500{sortIndicator('avg_vs_sp500_cagr')}
                                            </th>
                                        </>
                                    )}
                                    <th
                                        onClick={() => handleAggSort('median_cagr')}
                                        className="px-2 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50 cursor-pointer select-none hover:bg-green-100"
                                    >
                                        Med. CAGR{sortIndicator('median_cagr')}
                                    </th>
                                    <th
                                        onClick={() => handleAggSort('min_cagr')}
                                        className="px-2 py-3 text-left text-xs font-medium text-amber-800 uppercase tracking-wider bg-amber-50 cursor-pointer select-none hover:bg-amber-100"
                                    >
                                        Min CAGR{sortIndicator('min_cagr')}
                                    </th>
                                    <th
                                        onClick={() => handleAggSort('worst_max_drawdown')}
                                        className="px-2 py-3 text-left text-xs font-medium text-red-800 uppercase tracking-wider bg-red-100 cursor-pointer select-none hover:bg-red-200"
                                    >
                                        Worst DD{sortIndicator('worst_max_drawdown')}
                                    </th>
                                    <th
                                        onClick={() => handleAggSort('avg_max_drawdown')}
                                        className="px-2 py-3 text-left text-xs font-medium text-red-700 uppercase tracking-wider bg-red-50 cursor-pointer select-none hover:bg-red-100"
                                    >
                                        Avg DD{sortIndicator('avg_max_drawdown')}
                                    </th>
                                    <th
                                        onClick={() => handleAggSort('win_rate')}
                                        className="px-2 py-3 text-left text-xs font-medium text-blue-800 uppercase tracking-wider bg-blue-50 cursor-pointer select-none hover:bg-blue-100"
                                    >
                                        Win Rate{sortIndicator('win_rate')}
                                    </th>
                                </tr>
                            </thead>
                            <tbody className="bg-white divide-y divide-gray-200">
                                {sortedAggregated.map((agg, index) => {
                                    const isExpanded = !!expandedRows[index];
                                    return (
                                        <React.Fragment key={index}>
                                            <tr
                                                onClick={() => toggleExpand(index)}
                                                className="hover:bg-gray-50 cursor-pointer"
                                            >
                                                <td className="px-2 py-3 text-xs text-gray-500">
                                                    {isExpanded ? '▼' : '▶'}
                                                </td>
                                                <td className="px-2 py-3 text-sm text-gray-900">{index + 1}</td>
                                                <td className="px-2 py-3 text-sm text-gray-900">
                                                    {agg.broker === 'interactive_brokers' ? 'IB' : agg.broker}
                                                </td>
                                                <td className="px-2 py-3 text-sm text-gray-900">{agg.n_tickers}</td>
                                                <td className="px-2 py-3 text-sm text-gray-900">{agg.rebalance_period}</td>
                                                <td className="px-2 py-3 text-sm text-gray-900">
                                                    {agg.momentum_lookback_days || '-'}
                                                </td>
                                                {showStopLoss && (
                                                    <td className="px-2 py-3 text-sm text-gray-900">
                                                        {agg.stop_loss_pct ? `${agg.stop_loss_pct}%` : '-'}
                                                    </td>
                                                )}
                                                <td className="px-2 py-3 text-sm text-gray-900">
                                                    {agg.filter_negative_momentum !== undefined ? (agg.filter_negative_momentum ? 'Yes' : 'No') : '-'}
                                                </td>
                                                {showSma && (
                                                    <td className="px-2 py-3 text-sm text-gray-900">
                                                        {agg.sma_period && agg.sma_period !== -1 ? agg.sma_period : '-'}
                                                    </td>
                                                )}
                                                {showKeepPosition && (
                                                    <>
                                                        <td className="px-2 py-3 text-sm text-gray-900 bg-green-50/30">
                                                            {agg.rebalance_keep_position_enabled ? agg.rebalance_keep_profit_months : '-'}
                                                        </td>
                                                        <td className="px-2 py-3 text-sm text-gray-900 bg-green-50/30">
                                                            {agg.rebalance_keep_position_enabled ? `${agg.rebalance_keep_profit_pct}%` : '-'}
                                                        </td>
                                                        <td className="px-2 py-3 text-sm text-gray-900 bg-green-50/30">
                                                            {agg.rebalance_keep_position_enabled ? agg.rebalance_keep_max_months : '-'}
                                                        </td>
                                                    </>
                                                )}
                                                <td className="px-2 py-3 text-sm text-gray-900">{agg.strategy}</td>
                                                <td className="px-2 py-3 text-sm text-gray-900">{agg.sizing_method}</td>
                                                <td className="px-2 py-3 text-sm text-gray-700">
                                                    {agg.periods_completed}/{agg.periods_total}
                                                </td>
                                                <td className="px-2 py-3 text-sm font-bold text-green-800 bg-green-50">
                                                    {(agg.avg_cagr * 100).toFixed(2)}%
                                                </td>
                                                {showSp500 && (
                                                    <>
                                                        <td className="px-2 py-3 text-sm font-medium text-indigo-800 bg-indigo-50/40">
                                                            {formatPct(agg.sp500_avg_cagr)}
                                                        </td>
                                                        <td className={`px-2 py-3 text-sm font-bold bg-indigo-50 ${agg.avg_vs_sp500_cagr == null ? 'text-gray-500' : agg.avg_vs_sp500_cagr >= 0 ? 'text-green-700' : 'text-red-700'}`}>
                                                            {formatSignedPct(agg.avg_vs_sp500_cagr)}
                                                        </td>
                                                    </>
                                                )}
                                                <td className="px-2 py-3 text-sm font-semibold text-green-700 bg-green-50/40">
                                                    {(agg.median_cagr * 100).toFixed(2)}%
                                                </td>
                                                <td className={`px-2 py-3 text-sm font-semibold bg-amber-50/40 ${agg.min_cagr < 0 ? 'text-red-700' : 'text-amber-800'}`}>
                                                    {(agg.min_cagr * 100).toFixed(2)}%
                                                </td>
                                                <td className="px-2 py-3 text-sm font-bold text-red-800 bg-red-50">
                                                    {(agg.worst_max_drawdown * 100).toFixed(2)}%
                                                </td>
                                                <td className="px-2 py-3 text-sm text-red-700 bg-red-50/40">
                                                    {(agg.avg_max_drawdown * 100).toFixed(2)}%
                                                </td>
                                                <td className="px-2 py-3 text-sm font-semibold text-blue-800 bg-blue-50/40">
                                                    {agg.positive_periods}/{agg.periods_completed} ({(agg.win_rate * 100).toFixed(0)}%)
                                                </td>
                                            </tr>
                                            {isExpanded && (
                                                <tr className="bg-gray-50">
                                                    <td colSpan={aggTotalCols} className="px-6 py-3">
                                                        <div className="border border-gray-200 rounded bg-white overflow-hidden">
                                                            <table className="min-w-full divide-y divide-gray-200 text-xs">
                                                                <thead className="bg-gray-100">
                                                                    <tr>
                                                                        <th className="px-3 py-2 text-left font-semibold text-gray-600">Date Range</th>
                                                                        <th className="px-3 py-2 text-left font-semibold text-gray-600">Start</th>
                                                                        <th className="px-3 py-2 text-left font-semibold text-gray-600">End</th>
                                                                        <th className="px-3 py-2 text-left font-semibold text-green-700">CAGR</th>
                                                                        {showSp500 && (
                                                                            <>
                                                                                <th className="px-3 py-2 text-left font-semibold text-indigo-700">SP500 CAGR</th>
                                                                                <th className="px-3 py-2 text-left font-semibold text-indigo-900">vs SP500</th>
                                                                            </>
                                                                        )}
                                                                        <th className="px-3 py-2 text-left font-semibold text-red-700">Max DD</th>
                                                                        <th className="px-3 py-2 text-left font-semibold text-gray-600">Total Return</th>
                                                                        {showSp500 && (
                                                                            <th className="px-3 py-2 text-left font-semibold text-indigo-700">SP500 Total Return</th>
                                                                        )}
                                                                        <th className="px-3 py-2 text-left font-semibold text-gray-600">Final Value</th>
                                                                    </tr>
                                                                </thead>
                                                                <tbody className="divide-y divide-gray-100">
                                                                    {(agg.runs || []).map((run, rIdx) => (
                                                                        <tr key={rIdx} className="hover:bg-gray-50">
                                                                            <td className="px-3 py-1.5 font-medium text-gray-800">
                                                                                {run.date_range_label || `${run.start_date} → ${run.end_date}`}
                                                                            </td>
                                                                            <td className="px-3 py-1.5 text-gray-600">{run.start_date}</td>
                                                                            <td className="px-3 py-1.5 text-gray-600">{run.end_date}</td>
                                                                            <td className={`px-3 py-1.5 font-semibold ${run.cagr >= 0 ? 'text-green-700' : 'text-red-700'}`}>
                                                                                {(run.cagr * 100).toFixed(2)}%
                                                                            </td>
                                                                            {showSp500 && (
                                                                                <>
                                                                                    <td className="px-3 py-1.5 text-indigo-800">
                                                                                        {formatPct(run.sp500_cagr)}
                                                                                    </td>
                                                                                    <td className={`px-3 py-1.5 font-semibold ${run.vs_sp500_cagr == null ? 'text-gray-500' : run.vs_sp500_cagr >= 0 ? 'text-green-700' : 'text-red-700'}`}>
                                                                                        {formatSignedPct(run.vs_sp500_cagr)}
                                                                                    </td>
                                                                                </>
                                                                            )}
                                                                            <td className="px-3 py-1.5 font-semibold text-red-700">
                                                                                {(run.max_drawdown * 100).toFixed(2)}%
                                                                            </td>
                                                                            <td className="px-3 py-1.5 text-gray-700">
                                                                                {((run.total_return ?? 0) * 100).toFixed(2)}%
                                                                            </td>
                                                                            {showSp500 && (
                                                                                <td className="px-3 py-1.5 text-indigo-800">
                                                                                    {formatPct(run.sp500_total_return)}
                                                                                </td>
                                                                            )}
                                                                            <td className="px-3 py-1.5 text-gray-900">
                                                                                ${run.final_value.toFixed(2)}
                                                                            </td>
                                                                        </tr>
                                                                    ))}
                                                                </tbody>
                                                            </table>
                                                        </div>
                                                    </td>
                                                </tr>
                                            )}
                                        </React.Fragment>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                ) : (
                    <p className="text-gray-500">No aggregated results to display.</p>
                )
            ) : filteredFlatResults.length > 0 ? (
                <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-gray-200">
                        <thead className="bg-gray-50">
                            <tr>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">#</th>
                                {isMultiRange && (
                                    <th className="px-3 py-3 text-left text-xs font-medium text-blue-700 uppercase tracking-wider bg-blue-50/50">Date Range</th>
                                )}
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Broker</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">N Tickers</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Rebalance (mo)</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Lookback (d)</th>
                                {showStopLoss && (
                                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Stop Loss (%)</th>
                                )}
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Filter Neg. Mom.</th>
                                {showSma && (
                                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">SMA</th>
                                )}
                                {showKeepPosition && (
                                    <>
                                        <th className="px-3 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Profit Period (mo)</th>
                                        <th className="px-3 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Min. Profit (%)</th>
                                        <th className="px-3 py-3 text-left text-xs font-medium text-green-700 uppercase tracking-wider bg-green-50/50">Max Ext. (mo)</th>
                                    </>
                                )}
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Strategy</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Sizing</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider bg-green-50">CAGR</th>
                                {showSp500 && (
                                    <>
                                        <th className="px-3 py-3 text-left text-xs font-medium text-indigo-800 uppercase tracking-wider bg-indigo-50/70">SP500 CAGR</th>
                                        <th className="px-3 py-3 text-left text-xs font-medium text-indigo-900 uppercase tracking-wider bg-indigo-100/70">vs SP500</th>
                                    </>
                                )}
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider bg-red-50">Max DD</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Final Value</th>
                            </tr>
                        </thead>
                        <tbody className="bg-white divide-y divide-gray-200">
                            {filteredFlatResults.map((result, index) => (
                                <tr key={index} className="hover:bg-gray-50">
                                    <td className="px-3 py-3 text-sm text-gray-900">{index + 1}</td>
                                    {isMultiRange && (
                                        <td className="px-3 py-3 text-xs font-medium text-blue-900 bg-blue-50/30 whitespace-nowrap">
                                            {result.date_range_label || `${result.start_date} → ${result.end_date}`}
                                        </td>
                                    )}
                                    <td className="px-3 py-3 text-sm text-gray-900">
                                        {result.broker === 'interactive_brokers' ? 'IB' : result.broker}
                                    </td>
                                    <td className="px-3 py-3 text-sm text-gray-900">{result.n_tickers}</td>
                                    <td className="px-3 py-3 text-sm text-gray-900">{result.rebalance_period}</td>
                                    <td className="px-3 py-3 text-sm text-gray-900">
                                        {result.momentum_lookback_days || '-'}
                                    </td>
                                    {showStopLoss && (
                                        <td className="px-3 py-3 text-sm text-gray-900">
                                            {result.stop_loss_pct ? `${result.stop_loss_pct}%` : '-'}
                                        </td>
                                    )}
                                    <td className="px-3 py-3 text-sm text-gray-900">
                                        {result.filter_negative_momentum !== undefined ? (result.filter_negative_momentum ? 'Yes' : 'No') : '-'}
                                    </td>
                                    {showSma && (
                                        <td className="px-3 py-3 text-sm text-gray-900">
                                            {result.sma_period && result.sma_period !== -1 ? result.sma_period : '-'}
                                        </td>
                                    )}
                                    {showKeepPosition && (
                                        <>
                                            <td className="px-3 py-3 text-sm text-gray-900 bg-green-50/30">
                                                {result.rebalance_keep_position_enabled ? result.rebalance_keep_profit_months : '-'}
                                            </td>
                                            <td className="px-3 py-3 text-sm text-gray-900 bg-green-50/30">
                                                {result.rebalance_keep_position_enabled ? `${result.rebalance_keep_profit_pct}%` : '-'}
                                            </td>
                                            <td className="px-3 py-3 text-sm text-gray-900 bg-green-50/30">
                                                {result.rebalance_keep_position_enabled ? result.rebalance_keep_max_months : '-'}
                                            </td>
                                        </>
                                    )}
                                    <td className="px-3 py-3 text-sm text-gray-900">{result.strategy}</td>
                                    <td className="px-3 py-3 text-sm text-gray-900">{result.sizing_method}</td>
                                    <td className="px-3 py-3 text-sm font-semibold text-green-700 bg-green-50">
                                        {(result.cagr * 100).toFixed(2)}%
                                    </td>
                                    {showSp500 && (
                                        <>
                                            <td className="px-3 py-3 text-sm font-medium text-indigo-800 bg-indigo-50/40">
                                                {formatPct(result.sp500_cagr)}
                                            </td>
                                            <td className={`px-3 py-3 text-sm font-semibold bg-indigo-50 ${result.vs_sp500_cagr == null ? 'text-gray-500' : result.vs_sp500_cagr >= 0 ? 'text-green-700' : 'text-red-700'}`}>
                                                {formatSignedPct(result.vs_sp500_cagr)}
                                            </td>
                                        </>
                                    )}
                                    <td className="px-3 py-3 text-sm font-semibold text-red-700 bg-red-50">
                                        {(result.max_drawdown * 100).toFixed(2)}%
                                    </td>
                                    <td className="px-3 py-3 text-sm text-gray-900">
                                        ${result.final_value.toFixed(2)}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            ) : (
                <p className="text-gray-500">No results to display.</p>
            )}
        </div>
    );
};

export default OptimizationResults;
