import React, { useState, useMemo } from 'react';
import OptimizationResults from './OptimizationResults';

const addDurationToDateStr = (dateStr, amount, unit) => {
    const [y, m, d] = dateStr.split('-').map(Number);
    if (!y || !m || !d) return dateStr;
    const num = Number(amount);
    if (!num || num <= 0) return dateStr;

    if (unit === 'days') {
        const dt = new Date(Date.UTC(y, m - 1, d + num));
        return dt.toISOString().split('T')[0];
    }

    const monthsToAdd = unit === 'years' ? num * 12 : num;
    const totalMonths = (y * 12 + (m - 1)) + monthsToAdd;
    const targetYear = Math.floor(totalMonths / 12);
    const targetMonth = totalMonths % 12; // 0-indexed
    const daysInTargetMonth = new Date(Date.UTC(targetYear, targetMonth + 1, 0)).getUTCDate();
    const clampedDay = Math.min(d, daysInTargetMonth);
    const dt = new Date(Date.UTC(targetYear, targetMonth, clampedDay));
    return dt.toISOString().split('T')[0];
};

const subtractOneDay = (dateStr) => {
    const [y, m, d] = dateStr.split('-').map(Number);
    if (!y || !m || !d) return dateStr;
    const dt = new Date(Date.UTC(y, m - 1, d - 1));
    return dt.toISOString().split('T')[0];
};

const countRangeSteps = (minVal, maxVal, stepVal, isFloat = false) => {
    const min = isFloat ? parseFloat(minVal) : parseInt(minVal, 10);
    const max = isFloat ? parseFloat(maxVal) : parseInt(maxVal, 10);
    const step = isFloat ? parseFloat(stepVal) : parseInt(stepVal, 10);
    if (Number.isNaN(min) || Number.isNaN(max) || Number.isNaN(step) || step <= 0 || max < min) {
        return 0;
    }
    return Math.floor((max - min + (isFloat ? 1e-9 : 0)) / step) + 1;
};

const OptimizationView = ({ onRunOptimization, isLoading, onBack, results }) => {
    const todayStr = new Date().toISOString().split('T')[0];
    const [dateRangeMode, setDateRangeMode] = useState('single'); // 'single' | 'multiple'
    const [startDate, setStartDate] = useState('2026-01-01');
    const [endDate, setEndDate] = useState(todayStr); // Same as Backtest tab (today)

    // Multiple date ranges state
    const [dateRanges, setDateRanges] = useState([
        { id: 1, start_date: '2025-01-01', end_date: todayStr, label: '' }
    ]);
    const [nextRangeId, setNextRangeId] = useState(2);

    // Rolling window generator state
    const [genStartDate, setGenStartDate] = useState('2020-01-01');
    const [genMaxEndDate, setGenMaxEndDate] = useState(todayStr);
    const [genPeriodLength, setGenPeriodLength] = useState(12);
    const [genPeriodUnit, setGenPeriodUnit] = useState('months');
    const [genStepLength, setGenStepLength] = useState(6);
    const [genStepUnit, setGenStepUnit] = useState('months');
    const [genOnlyFullPeriods, setGenOnlyFullPeriods] = useState(false);
    const [genInclusiveEndDate, setGenInclusiveEndDate] = useState(true);

    // Broker presets
    const [bossaEnabled, setBossaEnabled] = useState(true);
    const [ibEnabled, setIbEnabled] = useState(false);

    // Number of tickers range
    const [nTickersMin, setNTickersMin] = useState(5);
    const [nTickersMax, setNTickersMax] = useState(5);
    const [nTickersStep, setNTickersStep] = useState(1);

    // Stop loss range (optional)
    const [stopLossEnabled, setStopLossEnabled] = useState(false);
    const [stopLossMin, setStopLossMin] = useState(10);
    const [stopLossMax, setStopLossMax] = useState(10);
    const [stopLossStep, setStopLossStep] = useState(1);

    // Rebalance period range (in months)
    const [rebalancePeriodMin, setRebalancePeriodMin] = useState(1);
    const [rebalancePeriodMax, setRebalancePeriodMax] = useState(1);
    const [rebalancePeriodStep, setRebalancePeriodStep] = useState(1);

    // Keep Profitable Positions ranges (optional)
    const [rebalanceKeepEnabled, setRebalanceKeepEnabled] = useState(false);
    const [rebalanceKeepProfitMonthsMin, setRebalanceKeepProfitMonthsMin] = useState(0);
    const [rebalanceKeepProfitMonthsMax, setRebalanceKeepProfitMonthsMax] = useState(6);
    const [rebalanceKeepProfitMonthsStep, setRebalanceKeepProfitMonthsStep] = useState(1);
    const [rebalanceKeepProfitPctMin, setRebalanceKeepProfitPctMin] = useState(2);
    const [rebalanceKeepProfitPctMax, setRebalanceKeepProfitPctMax] = useState(5);
    const [rebalanceKeepProfitPctStep, setRebalanceKeepProfitPctStep] = useState(1);
    const [rebalanceKeepMaxMonthsMin, setRebalanceKeepMaxMonthsMin] = useState(2);
    const [rebalanceKeepMaxMonthsMax, setRebalanceKeepMaxMonthsMax] = useState(6);
    const [rebalanceKeepMaxMonthsStep, setRebalanceKeepMaxMonthsStep] = useState(1);

    // Momentum lookback period range (in days)
    const [momentumLookbackMin, setMomentumLookbackMin] = useState(120);
    const [momentumLookbackMax, setMomentumLookbackMax] = useState(120);
    const [momentumLookbackStep, setMomentumLookbackStep] = useState(20);
    const [filterNegativeMomentumEnabled, setFilterNegativeMomentumEnabled] = useState(false); // Test with filter=True
    const [filterNegativeMomentumDisabled, setFilterNegativeMomentumDisabled] = useState(true); // Test with filter=False
    const [smaPeriodMin, setSmaPeriodMin] = useState(-1);
    const [smaPeriodMax, setSmaPeriodMax] = useState(-1);
    const [smaPeriodStep, setSmaPeriodStep] = useState(100);

    // Margin trading
    const [marginEnabled, setMarginEnabled] = useState(false);

    // Strategies (multi-select)
    const [scoringEnabled, setScoringEnabled] = useState(false);
    const [momentumEnabled, setMomentumEnabled] = useState(true);

    // Position sizing (multi-select)
    const [equalWeightEnabled, setEqualWeightEnabled] = useState(true);
    const [riskParityEnabled, setRiskParityEnabled] = useState(false);

    // Auto-save
    const [autoSaveAfterOptimization, setAutoSaveAfterOptimization] = useState(false);


    // Progress tracking removed




    const handleAddDateRange = () => {
        const last = dateRanges[dateRanges.length - 1];
        const newStart = last ? last.start_date : startDate;
        const newEnd = last ? last.end_date : endDate;
        setDateRanges((prev) => [
            ...prev,
            { id: nextRangeId, start_date: newStart, end_date: newEnd, label: '' }
        ]);
        setNextRangeId((id) => id + 1);
    };

    const handleUpdateDateRange = (id, field, value) => {
        setDateRanges((prev) =>
            prev.map((r) => (r.id === id ? { ...r, [field]: value } : r))
        );
    };

    const handleRemoveDateRange = (id) => {
        setDateRanges((prev) => prev.filter((r) => r.id !== id));
    };

    const handleGenerateRollingRanges = (replace = true) => {
        const periodLen = parseInt(genPeriodLength, 10);
        const stepLen = parseInt(genStepLength, 10);
        if (!genStartDate || !genMaxEndDate || genStartDate >= genMaxEndDate) {
            alert('Generator Start Date must be before Max End Date.');
            return;
        }
        if (!periodLen || periodLen <= 0 || !stepLen || stepLen <= 0) {
            alert('Period length and Step must be positive numbers.');
            return;
        }

        const generated = [];
        let curStart = genStartDate;
        let idCounter = nextRangeId;
        const MAX_GENERATED = 200;

        while (curStart < genMaxEndDate && generated.length < MAX_GENERATED) {
            let curEnd = addDurationToDateStr(curStart, periodLen, genPeriodUnit);
            if (genInclusiveEndDate) {
                curEnd = subtractOneDay(curEnd);
            }
            if (curEnd <= curStart) break;

            if (curEnd > genMaxEndDate) {
                if (genOnlyFullPeriods) {
                    break;
                }
                curEnd = genMaxEndDate;
                if (curStart < curEnd) {
                    generated.push({
                        id: idCounter++,
                        start_date: curStart,
                        end_date: curEnd,
                        label: ''
                    });
                }
                break;
            }

            generated.push({
                id: idCounter++,
                start_date: curStart,
                end_date: curEnd,
                label: ''
            });

            const nextStart = addDurationToDateStr(curStart, stepLen, genStepUnit);
            if (nextStart <= curStart) break;
            curStart = nextStart;
        }

        if (generated.length === 0) {
            alert('No date ranges generated with the current settings. Try a shorter period length or wider date span.');
            return;
        }

        setNextRangeId(idCounter);
        if (replace) {
            setDateRanges(generated);
        } else {
            setDateRanges((prev) => [...prev, ...generated]);
        }
    };

    const getActiveDateRanges = () => {
        if (dateRangeMode === 'single') {
            return [{ start_date: startDate, end_date: endDate, label: '' }];
        }
        return dateRanges.map(({ start_date, end_date, label }) => ({
            start_date,
            end_date,
            label: label ? label.trim() : ''
        }));
    };

    const estimatedTests = useMemo(() => {
        const brokersCount = (bossaEnabled ? 1 : 0) + (ibEnabled ? 1 : 0);
        const sizingCount = (equalWeightEnabled ? 1 : 0) + (riskParityEnabled ? 1 : 0);
        const nTickersCount = countRangeSteps(nTickersMin, nTickersMax, nTickersStep);
        const rebalCount = countRangeSteps(rebalancePeriodMin, rebalancePeriodMax, rebalancePeriodStep);
        const slCount = stopLossEnabled ? countRangeSteps(stopLossMin, stopLossMax, stopLossStep, true) : 1;

        let strategySub = 0;
        if (scoringEnabled) strategySub += 1;
        if (momentumEnabled) {
            const lbCount = countRangeSteps(momentumLookbackMin, momentumLookbackMax, momentumLookbackStep);
            const filtCount = (filterNegativeMomentumEnabled ? 1 : 0) + (filterNegativeMomentumDisabled ? 1 : 0);
            const smaCount = countRangeSteps(smaPeriodMin, smaPeriodMax, smaPeriodStep);
            strategySub += lbCount * filtCount * smaCount;
        }

        let keepCount = 1;
        if (rebalanceKeepEnabled) {
            keepCount =
                countRangeSteps(rebalanceKeepProfitMonthsMin, rebalanceKeepProfitMonthsMax, rebalanceKeepProfitMonthsStep) *
                countRangeSteps(rebalanceKeepProfitPctMin, rebalanceKeepProfitPctMax, rebalanceKeepProfitPctStep, true) *
                countRangeSteps(rebalanceKeepMaxMonthsMin, rebalanceKeepMaxMonthsMax, rebalanceKeepMaxMonthsStep);
        }

        const paramCombos = brokersCount * nTickersCount * rebalCount * slCount * sizingCount * strategySub * keepCount;
        const rangesCount = dateRangeMode === 'single' ? 1 : dateRanges.length;
        return {
            paramCombos,
            rangesCount,
            total: paramCombos * rangesCount
        };
    }, [
        dateRangeMode, dateRanges.length,
        bossaEnabled, ibEnabled,
        equalWeightEnabled, riskParityEnabled,
        nTickersMin, nTickersMax, nTickersStep,
        rebalancePeriodMin, rebalancePeriodMax, rebalancePeriodStep,
        stopLossEnabled, stopLossMin, stopLossMax, stopLossStep,
        scoringEnabled, momentumEnabled,
        momentumLookbackMin, momentumLookbackMax, momentumLookbackStep,
        filterNegativeMomentumEnabled, filterNegativeMomentumDisabled,
        smaPeriodMin, smaPeriodMax, smaPeriodStep,
        rebalanceKeepEnabled,
        rebalanceKeepProfitMonthsMin, rebalanceKeepProfitMonthsMax, rebalanceKeepProfitMonthsStep,
        rebalanceKeepProfitPctMin, rebalanceKeepProfitPctMax, rebalanceKeepProfitPctStep,
        rebalanceKeepMaxMonthsMin, rebalanceKeepMaxMonthsMax, rebalanceKeepMaxMonthsStep
    ]);

    const buildParams = (validate = false) => {
        const activeRanges = getActiveDateRanges();

        if (validate) {
            if (activeRanges.length === 0) {
                alert('Please add at least one date range');
                return null;
            }
            for (let i = 0; i < activeRanges.length; i++) {
                const r = activeRanges[i];
                if (!r.start_date || !r.end_date || r.start_date >= r.end_date) {
                    alert(`Invalid date range #${i + 1}: Start Date must be before End Date`);
                    return null;
                }
            }
            if (!bossaEnabled && !ibEnabled) {
                alert('Please select at least one broker');
                return null;
            }
            if (!scoringEnabled && !momentumEnabled) {
                alert('Please select at least one strategy');
                return null;
            }
            if (!equalWeightEnabled && !riskParityEnabled) {
                alert('Please select at least one sizing method');
                return null;
            }
        }

        const brokers = [];
        if (bossaEnabled) brokers.push('bossa');
        if (ibEnabled) brokers.push('interactive_brokers');

        const strategies = [];
        if (scoringEnabled) strategies.push('scoring');
        if (momentumEnabled) strategies.push('momentum');

        const sizingMethods = [];
        if (equalWeightEnabled) sizingMethods.push('equal');
        if (riskParityEnabled) sizingMethods.push('var');

        const filterNegativeMomentum = [];
        if (filterNegativeMomentumEnabled) filterNegativeMomentum.push(true);
        if (filterNegativeMomentumDisabled) filterNegativeMomentum.push(false);

        if (validate && momentumEnabled && filterNegativeMomentum.length === 0) {
            alert('Please select at least one option for Filter Negative Momentum');
            return null;
        }
        if (!momentumEnabled && filterNegativeMomentum.length === 0) {
            filterNegativeMomentum.push(false);
        }

        const firstRange = activeRanges[0] || { start_date: startDate, end_date: endDate };

        return {
            start_date: firstRange.start_date,
            end_date: firstRange.end_date,
            date_ranges: activeRanges.map((r) => ({
                start_date: r.start_date,
                end_date: r.end_date,
                ...(r.label ? { label: r.label } : {})
            })),
            brokers: brokers,
            n_tickers_range: {
                min: parseInt(nTickersMin),
                max: parseInt(nTickersMax),
                step: parseInt(nTickersStep)
            },
            stop_loss_range: stopLossEnabled ? {
                min: parseFloat(stopLossMin),
                max: parseFloat(stopLossMax),
                step: parseFloat(stopLossStep)
            } : null,
            rebalance_period_range: {
                min: parseInt(rebalancePeriodMin),
                max: parseInt(rebalancePeriodMax),
                step: parseInt(rebalancePeriodStep)
            },
            momentum_lookback_range: {
                min: parseInt(momentumLookbackMin),
                max: parseInt(momentumLookbackMax),
                step: parseInt(momentumLookbackStep)
            },
            sma_period_range: {
                min: parseInt(smaPeriodMin),
                max: parseInt(smaPeriodMax),
                step: parseInt(smaPeriodStep)
            },
            filter_negative_momentum: filterNegativeMomentum,
            margin_enabled: marginEnabled,
            strategies: strategies,
            sizing_methods: sizingMethods,
            rebalance_keep_position_enabled: rebalanceKeepEnabled,
            rebalance_keep_profit_months_range: rebalanceKeepEnabled ? {
                min: parseInt(rebalanceKeepProfitMonthsMin),
                max: parseInt(rebalanceKeepProfitMonthsMax),
                step: parseInt(rebalanceKeepProfitMonthsStep)
            } : null,
            rebalance_keep_profit_pct_range: rebalanceKeepEnabled ? {
                min: parseFloat(rebalanceKeepProfitPctMin),
                max: parseFloat(rebalanceKeepProfitPctMax),
                step: parseFloat(rebalanceKeepProfitPctStep)
            } : null,
            rebalance_keep_max_months_range: rebalanceKeepEnabled ? {
                min: parseInt(rebalanceKeepMaxMonthsMin),
                max: parseInt(rebalanceKeepMaxMonthsMax),
                step: parseInt(rebalanceKeepMaxMonthsStep)
            } : null
        };
    };

    const handleRunOptimization = () => {
        const params = buildParams(true);
        if (!params) return;
        onRunOptimization(params, autoSaveAfterOptimization);
    };

    const handleSaveResults = async () => {
        if (!results) return;
        const params = buildParams(false);
        if (!params) return;

        try {
            const saveData = {
                params: params,
                results: results
            };

            const response = await fetch('http://127.0.0.1:8000/api/save_optimization_results', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(saveData),
            });

            if (response.ok) {
                const data = await response.json();
                alert(`Results saved to: ${data.filename}`);
            } else {
                alert('Failed to save results');
            }
        } catch (error) {
            console.error('Error saving results:', error);
            alert('Error saving results' + error);
        }
    };

    return (
        <div className="p-4 bg-white shadow rounded-lg">
            <div className="flex justify-between items-center mb-4">
                <h2 className="text-2xl font-bold">Parameter Optimization</h2>
                <button
                    onClick={onBack}
                    className="px-4 py-2 bg-gray-200 text-gray-700 rounded hover:bg-gray-300 transition"
                >
                    ← Back to Dashboard
                </button>
            </div>

            <div className="space-y-6">
                {/* Date Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <div className="flex flex-wrap justify-between items-center gap-2 mb-3">
                        <h3 className="text-lg font-semibold text-gray-700">Date Ranges</h3>
                        <div className="inline-flex rounded-md shadow-sm" role="group">
                            <button
                                type="button"
                                onClick={() => setDateRangeMode('single')}
                                className={`px-3 py-1.5 text-sm font-medium rounded-l-md border ${
                                    dateRangeMode === 'single'
                                        ? 'bg-blue-600 text-white border-blue-600'
                                        : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-100'
                                }`}
                            >
                                Single Range
                            </button>
                            <button
                                type="button"
                                onClick={() => setDateRangeMode('multiple')}
                                className={`px-3 py-1.5 text-sm font-medium rounded-r-md border-t border-b border-r ${
                                    dateRangeMode === 'multiple'
                                        ? 'bg-blue-600 text-white border-blue-600'
                                        : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-100'
                                }`}
                            >
                                Multiple / Rolling ({dateRanges.length})
                            </button>
                        </div>
                    </div>

                    {dateRangeMode === 'single' ? (
                        <div className="grid grid-cols-2 gap-4">
                            <div>
                                <label className="block text-sm font-medium text-gray-700">Start Date</label>
                                <input
                                    type="date"
                                    value={startDate}
                                    onChange={(e) => setStartDate(e.target.value)}
                                    className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                />
                            </div>
                            <div>
                                <label className="block text-sm font-medium text-gray-700">End Date</label>
                                <input
                                    type="date"
                                    value={endDate}
                                    onChange={(e) => setEndDate(e.target.value)}
                                    className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                />
                            </div>
                        </div>
                    ) : (
                        <div className="space-y-4">
                            {/* Rolling Window Generator */}
                            <div className="p-3 bg-blue-50/70 rounded-md border border-blue-200 space-y-3">
                                <div className="flex justify-between items-center">
                                    <h4 className="text-sm font-semibold text-blue-900">
                                        Rolling Window Generator (Start + Period + Step)
                                    </h4>
                                </div>
                                <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                                    <div>
                                        <label className="block text-xs font-medium text-gray-700">Start Date</label>
                                        <input
                                            type="date"
                                            value={genStartDate}
                                            onChange={(e) => setGenStartDate(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-xs font-medium text-gray-700">Max End Date</label>
                                        <input
                                            type="date"
                                            value={genMaxEndDate}
                                            onChange={(e) => setGenMaxEndDate(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-xs font-medium text-gray-700">Period Length</label>
                                        <div className="mt-1 flex gap-1">
                                            <input
                                                type="number"
                                                min="1"
                                                value={genPeriodLength}
                                                onChange={(e) => setGenPeriodLength(e.target.value)}
                                                className="w-20 border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                            />
                                            <select
                                                value={genPeriodUnit}
                                                onChange={(e) => setGenPeriodUnit(e.target.value)}
                                                className="flex-1 border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                            >
                                                <option value="days">days</option>
                                                <option value="months">months</option>
                                                <option value="years">years</option>
                                            </select>
                                        </div>
                                    </div>
                                    <div>
                                        <label className="block text-xs font-medium text-gray-700">Step</label>
                                        <div className="mt-1 flex gap-1">
                                            <input
                                                type="number"
                                                min="1"
                                                value={genStepLength}
                                                onChange={(e) => setGenStepLength(e.target.value)}
                                                className="w-20 border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                            />
                                            <select
                                                value={genStepUnit}
                                                onChange={(e) => setGenStepUnit(e.target.value)}
                                                className="flex-1 border border-gray-300 rounded-md shadow-sm p-1.5 text-sm bg-white"
                                            >
                                                <option value="days">days</option>
                                                <option value="months">months</option>
                                                <option value="years">years</option>
                                            </select>
                                        </div>
                                    </div>
                                </div>
                                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                                    <div className="flex flex-wrap items-center gap-4">
                                        <label className="flex items-center space-x-2 text-xs text-gray-700 cursor-pointer">
                                            <input
                                                type="checkbox"
                                                checked={genInclusiveEndDate}
                                                onChange={(e) => setGenInclusiveEndDate(e.target.checked)}
                                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                                            />
                                            <span>Inclusive end date (-1 day, e.g. Jan 1 → Dec 31)</span>
                                        </label>
                                        <label className="flex items-center space-x-2 text-xs text-gray-700 cursor-pointer">
                                            <input
                                                type="checkbox"
                                                checked={genOnlyFullPeriods}
                                                onChange={(e) => setGenOnlyFullPeriods(e.target.checked)}
                                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                                            />
                                            <span>Only full periods (skip truncated final window)</span>
                                        </label>
                                    </div>
                                    <div className="flex gap-2">
                                        <button
                                            type="button"
                                            onClick={() => handleGenerateRollingRanges(true)}
                                            className="px-3 py-1.5 text-xs font-semibold bg-blue-600 text-white rounded hover:bg-blue-700 transition"
                                        >
                                            Generate (Replace List)
                                        </button>
                                        <button
                                            type="button"
                                            onClick={() => handleGenerateRollingRanges(false)}
                                            className="px-3 py-1.5 text-xs font-semibold bg-white text-blue-700 border border-blue-300 rounded hover:bg-blue-100 transition"
                                        >
                                            + Append to List
                                        </button>
                                    </div>
                                </div>
                            </div>

                            {/* Active Date Ranges List */}
                            <div className="space-y-2">
                                <div className="flex justify-between items-center">
                                    <h4 className="text-sm font-semibold text-gray-700">
                                        Active Date Ranges ({dateRanges.length})
                                    </h4>
                                    <div className="flex gap-2">
                                        <button
                                            type="button"
                                            onClick={handleAddDateRange}
                                            className="px-3 py-1 text-xs font-semibold bg-green-600 text-white rounded hover:bg-green-700 transition"
                                        >
                                            + Add Range
                                        </button>
                                        {dateRanges.length > 0 && (
                                            <button
                                                type="button"
                                                onClick={() => setDateRanges([])}
                                                className="px-3 py-1 text-xs font-semibold bg-gray-200 text-gray-700 rounded hover:bg-gray-300 transition"
                                            >
                                                Clear All
                                            </button>
                                        )}
                                    </div>
                                </div>

                                {dateRanges.length === 0 ? (
                                    <div className="p-3 text-sm text-gray-500 bg-white border border-dashed border-gray-300 rounded text-center">
                                        No date ranges defined. Use the generator above or click "+ Add Range".
                                    </div>
                                ) : (
                                    <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                                        {dateRanges.map((range, idx) => {
                                            const isInvalid = !range.start_date || !range.end_date || range.start_date >= range.end_date;
                                            return (
                                                <div
                                                    key={range.id}
                                                    className={`grid grid-cols-12 gap-2 items-center p-2 rounded border ${
                                                        isInvalid ? 'bg-red-50 border-red-300' : 'bg-white border-gray-200'
                                                    }`}
                                                >
                                                    <span className="col-span-1 text-xs font-semibold text-gray-500 text-center">
                                                        #{idx + 1}
                                                    </span>
                                                    <div className="col-span-4">
                                                        <input
                                                            type="date"
                                                            value={range.start_date}
                                                            onChange={(e) => handleUpdateDateRange(range.id, 'start_date', e.target.value)}
                                                            className="block w-full border border-gray-300 rounded p-1.5 text-sm"
                                                        />
                                                    </div>
                                                    <div className="col-span-4">
                                                        <input
                                                            type="date"
                                                            value={range.end_date}
                                                            onChange={(e) => handleUpdateDateRange(range.id, 'end_date', e.target.value)}
                                                            className="block w-full border border-gray-300 rounded p-1.5 text-sm"
                                                        />
                                                    </div>
                                                    <div className="col-span-2">
                                                        <input
                                                            type="text"
                                                            placeholder="Label (opt.)"
                                                            value={range.label}
                                                            onChange={(e) => handleUpdateDateRange(range.id, 'label', e.target.value)}
                                                            className="block w-full border border-gray-300 rounded p-1.5 text-xs"
                                                        />
                                                    </div>
                                                    <div className="col-span-1 flex justify-end">
                                                        <button
                                                            type="button"
                                                            onClick={() => handleRemoveDateRange(range.id)}
                                                            title="Remove range"
                                                            className="px-2 py-1 text-xs font-bold text-red-600 hover:bg-red-100 rounded transition"
                                                        >
                                                            ✕
                                                        </button>
                                                    </div>
                                                </div>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>
                        </div>
                    )}
                </div>

                {/* Broker Presets */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Broker Presets</h3>
                    <div className="space-y-2">
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={bossaEnabled}
                                onChange={(e) => setBossaEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">
                                Bossa (0.29% fee, no tax)
                            </span>
                        </label>
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={ibEnabled}
                                onChange={(e) => setIbEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">
                                Interactive Brokers ($1 fee, 19% tax)
                            </span>
                        </label>
                    </div>
                </div>

                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Tickers</h3>
                    <div className="p-3 bg-blue-50 text-blue-700 text-sm rounded border border-blue-200">
                        Using defined Ticker Groups from database. The universe of available tickers will change over time based on group definitions.
                    </div>
                </div>


                {/* Number of Tickers Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Number of Tickers to Select</h3>
                    <div className="grid grid-cols-3 gap-4">
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Min</label>
                            <input
                                type="number"
                                value={nTickersMin}
                                onChange={(e) => setNTickersMin(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Max</label>
                            <input
                                type="number"
                                value={nTickersMax}
                                onChange={(e) => setNTickersMax(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Step</label>
                            <input
                                type="number"
                                value={nTickersStep}
                                onChange={(e) => setNTickersStep(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                    </div>
                </div>

                {/* Rebalance Period Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Rebalance Period (months)</h3>
                    <div className="grid grid-cols-3 gap-4">
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Min</label>
                            <input
                                type="number"
                                value={rebalancePeriodMin}
                                onChange={(e) => setRebalancePeriodMin(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Max</label>
                            <input
                                type="number"
                                value={rebalancePeriodMax}
                                onChange={(e) => setRebalancePeriodMax(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Step</label>
                            <input
                                type="number"
                                value={rebalancePeriodStep}
                                onChange={(e) => setRebalancePeriodStep(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                    </div>
                </div>

                {/* Keep Profitable Positions Option */}
                <div className="p-4 bg-green-50/40 rounded-lg border border-green-200">
                    <label className="flex items-center space-x-2 cursor-pointer">
                        <input
                            type="checkbox"
                            checked={rebalanceKeepEnabled}
                            onChange={(e) => setRebalanceKeepEnabled(e.target.checked)}
                            className="h-4 w-4 text-green-600 border-gray-300 rounded focus:ring-green-500"
                        />
                        <span className="text-lg font-semibold text-gray-700">
                            Keep Profitable Positions <span className="text-gray-500 font-normal italic text-sm">(skip rebalance sell)</span>
                        </span>
                    </label>

                    {rebalanceKeepEnabled && (
                        <div className="mt-4 space-y-4 pl-4 border-l-2 border-green-200">
                            <div>
                                <h4 className="text-sm font-semibold text-gray-700 mb-2">
                                    Profit Period (mo.) <span className="text-xs font-normal text-gray-500">(0 = since purchase)</span>
                                </h4>
                                <div className="grid grid-cols-3 gap-4">
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Min</label>
                                        <input
                                            type="number"
                                            min="0"
                                            value={rebalanceKeepProfitMonthsMin}
                                            onChange={(e) => setRebalanceKeepProfitMonthsMin(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Max</label>
                                        <input
                                            type="number"
                                            min="0"
                                            value={rebalanceKeepProfitMonthsMax}
                                            onChange={(e) => setRebalanceKeepProfitMonthsMax(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Step</label>
                                        <input
                                            type="number"
                                            min="1"
                                            value={rebalanceKeepProfitMonthsStep}
                                            onChange={(e) => setRebalanceKeepProfitMonthsStep(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                </div>
                            </div>

                            <div>
                                <h4 className="text-sm font-semibold text-gray-700 mb-2">Min. Profit (%)</h4>
                                <div className="grid grid-cols-3 gap-4">
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Min</label>
                                        <input
                                            type="number"
                                            min="0"
                                            step="0.1"
                                            value={rebalanceKeepProfitPctMin}
                                            onChange={(e) => setRebalanceKeepProfitPctMin(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Max</label>
                                        <input
                                            type="number"
                                            min="0"
                                            step="0.1"
                                            value={rebalanceKeepProfitPctMax}
                                            onChange={(e) => setRebalanceKeepProfitPctMax(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Step</label>
                                        <input
                                            type="number"
                                            min="0.1"
                                            step="0.1"
                                            value={rebalanceKeepProfitPctStep}
                                            onChange={(e) => setRebalanceKeepProfitPctStep(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                </div>
                            </div>

                            <div>
                                <h4 className="text-sm font-semibold text-gray-700 mb-2">Max Extension (mo.)</h4>
                                <div className="grid grid-cols-3 gap-4">
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Min</label>
                                        <input
                                            type="number"
                                            min="1"
                                            value={rebalanceKeepMaxMonthsMin}
                                            onChange={(e) => setRebalanceKeepMaxMonthsMin(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Max</label>
                                        <input
                                            type="number"
                                            min="1"
                                            value={rebalanceKeepMaxMonthsMax}
                                            onChange={(e) => setRebalanceKeepMaxMonthsMax(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium text-gray-700">Step</label>
                                        <input
                                            type="number"
                                            min="1"
                                            value={rebalanceKeepMaxMonthsStep}
                                            onChange={(e) => setRebalanceKeepMaxMonthsStep(e.target.value)}
                                            className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2 bg-white"
                                        />
                                    </div>
                                </div>
                            </div>
                        </div>
                    )}
                </div>

                {/* Momentum Lookback Period Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Momentum Lookback Period (days)</h3>
                    <div className="grid grid-cols-3 gap-4">
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Min</label>
                            <input
                                type="number"
                                value={momentumLookbackMin}
                                onChange={(e) => setMomentumLookbackMin(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Max</label>
                            <input
                                type="number"
                                value={momentumLookbackMax}
                                onChange={(e) => setMomentumLookbackMax(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Step</label>
                            <input
                                type="number"
                                value={momentumLookbackStep}
                                onChange={(e) => setMomentumLookbackStep(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                    </div>
                    <p className="text-xs text-gray-500 mt-2">
                        Used only when Momentum strategy is selected
                    </p>

                    <div className="mt-4 border-t border-gray-200 pt-4">
                        <h4 className="text-sm font-medium text-gray-700 mb-2">Filter Negative Momentum</h4>
                        <div className="flex space-x-4">
                            <label className="flex items-center space-x-2">
                                <input
                                    type="checkbox"
                                    checked={filterNegativeMomentumEnabled}
                                    onChange={(e) => setFilterNegativeMomentumEnabled(e.target.checked)}
                                    className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                                />
                                <span className="text-sm text-gray-700">Test Enabled (True)</span>
                            </label>
                            <label className="flex items-center space-x-2">
                                <input
                                    type="checkbox"
                                    checked={filterNegativeMomentumDisabled}
                                    onChange={(e) => setFilterNegativeMomentumDisabled(e.target.checked)}
                                    className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                                />
                                <span className="text-sm text-gray-700">Test Disabled (False)</span>
                            </label>
                        </div>
                    </div>
                </div>

                {/* SMA Filter Period Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">SMA Filter Period (days) [Momentum]</h3>
                    <div className="grid grid-cols-3 gap-4">
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Min</label>
                            <input
                                type="number"
                                value={smaPeriodMin}
                                onChange={(e) => setSmaPeriodMin(e.target.value)}
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                                title="Set to -1 to disable filter"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Max</label>
                            <input
                                type="number"
                                value={smaPeriodMax}
                                onChange={(e) => setSmaPeriodMax(e.target.value)}
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                        <div>
                            <label className="block text-sm font-medium text-gray-700">Step</label>
                            <input
                                type="number"
                                value={smaPeriodStep}
                                onChange={(e) => setSmaPeriodStep(e.target.value)}
                                min="1"
                                className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                            />
                        </div>
                    </div>
                    <p className="text-xs text-gray-500 mt-2">
                        Set Min=-1, Max=-1 to disable filter. Use positive values (e.g. Min=200, Max=200) to enable.
                    </p>
                </div>

                {/* Stop Loss Range */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <div className="flex items-center justify-between mb-3">
                        <h3 className="text-lg font-semibold text-gray-700">Stop Loss (%)</h3>
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={stopLossEnabled}
                                onChange={(e) => setStopLossEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">Enable</span>
                        </label>
                    </div>
                    {stopLossEnabled && (
                        <div className="grid grid-cols-3 gap-4">
                            <div>
                                <label className="block text-sm font-medium text-gray-700">Min (%)</label>
                                <input
                                    type="number"
                                    value={stopLossMin}
                                    onChange={(e) => setStopLossMin(e.target.value)}
                                    min="0"
                                    step="0.1"
                                    className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                                />
                            </div>
                            <div>
                                <label className="block text-sm font-medium text-gray-700">Max (%)</label>
                                <input
                                    type="number"
                                    value={stopLossMax}
                                    onChange={(e) => setStopLossMax(e.target.value)}
                                    min="0"
                                    step="0.1"
                                    className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                                />
                            </div>
                            <div>
                                <label className="block text-sm font-medium text-gray-700">Step (%)</label>
                                <input
                                    type="number"
                                    value={stopLossStep}
                                    onChange={(e) => setStopLossStep(e.target.value)}
                                    min="0.1"
                                    step="0.1"
                                    className="mt-1 block w-full border border-gray-300 rounded-md shadow-sm p-2"
                                />
                            </div>
                        </div>
                    )}
                </div>

                {/* Margin Trading */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <label className="flex items-center space-x-2">
                        <input
                            type="checkbox"
                            checked={marginEnabled}
                            onChange={(e) => setMarginEnabled(e.target.checked)}
                            className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                        />
                        <span className="text-sm font-medium text-gray-700">
                            Enable Margin Trading (Leverage)
                        </span>
                    </label>
                    <p className="text-xs text-gray-500 ml-6 mt-1">
                        If enabled, buys extra shares using borrowed funds (3% interest).
                    </p>
                </div>

                {/* Strategy Selection */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Strategy</h3>
                    <div className="space-y-2">
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={scoringEnabled}
                                onChange={(e) => setScoringEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">Scoring</span>
                        </label>
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={momentumEnabled}
                                onChange={(e) => setMomentumEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">Momentum</span>
                        </label>
                    </div>
                </div>

                {/* Position Sizing */}
                <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                    <h3 className="text-lg font-semibold text-gray-700 mb-3">Position Sizing</h3>
                    <div className="space-y-2">
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={equalWeightEnabled}
                                onChange={(e) => setEqualWeightEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">Equal Weight (1/N)</span>
                        </label>
                        <label className="flex items-center space-x-2">
                            <input
                                type="checkbox"
                                checked={riskParityEnabled}
                                onChange={(e) => setRiskParityEnabled(e.target.checked)}
                                className="h-4 w-4 text-blue-600 border-gray-300 rounded"
                            />
                            <span className="text-sm font-medium text-gray-700">Risk Parity (Inverse VaR)</span>
                        </label>
                    </div>
                </div>

                {/* Run Button */}
                <div className="flex flex-col items-center pt-4 space-y-3">
                    <div className="text-sm text-gray-600 bg-gray-50 border border-gray-200 rounded px-4 py-2">
                        Estimated tests: <strong className="text-gray-900">{estimatedTests.total}</strong>
                        <span className="text-gray-500 ml-1">
                            ({estimatedTests.paramCombos} param {estimatedTests.paramCombos === 1 ? 'combination' : 'combinations'} × {estimatedTests.rangesCount} date {estimatedTests.rangesCount === 1 ? 'range' : 'ranges'})
                        </span>
                    </div>

                    <label className="flex items-center space-x-2">
                        <input
                            type="checkbox"
                            checked={autoSaveAfterOptimization}
                            onChange={(e) => setAutoSaveAfterOptimization(e.target.checked)}
                            className="h-4 w-4 text-green-600 border-gray-300 rounded"
                        />
                        <span className="text-sm font-medium text-gray-700">Auto-save results after completion</span>
                    </label>

                    <button
                        onClick={handleRunOptimization}
                        disabled={isLoading}
                        className="bg-green-500 hover:bg-green-700 text-white font-bold py-3 px-8 rounded-lg focus:outline-none focus:shadow-outline disabled:bg-gray-400 disabled:cursor-not-allowed"
                    >
                        {isLoading ? 'Optimization in progress...' : 'Run Optimization'}
                    </button>
                </div>
            </div>

            <OptimizationResults results={results} onSave={handleSaveResults} />
        </div >
    );
};

export default OptimizationView;
