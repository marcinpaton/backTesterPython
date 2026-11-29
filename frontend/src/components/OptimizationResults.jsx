import React from 'react';

const OptimizationResults = ({ results, onSave }) => {
    if (!results) {
        return null;
    }

    const { total_tests, completed_tests, results: testResults } = results;

    const showStopLoss = testResults?.some((r) => r.stop_loss_pct != null);
    const showSma = testResults?.some((r) => r.sma_period != null && r.sma_period !== -1);
    const showKeepPosition = testResults?.some((r) => r.rebalance_keep_position_enabled);

    return (
        <div className="mt-6 p-4 bg-white shadow rounded-lg">
            <div className="flex justify-between items-center mb-4">
                <h2 className="text-2xl font-bold">Optimization Results</h2>
                {onSave && (
                    <button
                        onClick={onSave}
                        className="px-4 py-2 bg-green-600 text-white rounded hover:bg-green-700 transition flex items-center"
                    >
                        <span className="mr-2">💾</span> Save Results
                    </button>
                )}
            </div>

            <div className="mb-4 p-3 bg-blue-50 rounded border border-blue-200">
                <p className="text-sm font-semibold">
                    Completed: {completed_tests} / {total_tests} tests
                </p>
            </div>

            {testResults && testResults.length > 0 ? (
                <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-gray-200">
                        <thead className="bg-gray-50">
                            <tr>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">#</th>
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
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider bg-red-50">Max DD</th>
                                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Final Value</th>
                            </tr>
                        </thead>
                        <tbody className="bg-white divide-y divide-gray-200">
                            {testResults.map((result, index) => (
                                <tr key={index} className="hover:bg-gray-50">
                                    <td className="px-3 py-3 text-sm text-gray-900">{index + 1}</td>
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
