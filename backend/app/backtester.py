from __future__ import annotations
import pandas as pd
import numpy as np
from typing import List, Dict, Any
from dateutil.relativedelta import relativedelta
from app.strategies import Strategy

class Portfolio:
    def __init__(self, initial_capital: float, transaction_fee_enabled: bool = False, transaction_fee_type: str = 'percentage', transaction_fee_value: float = 0.0, capital_gains_tax_enabled: bool = False, capital_gains_tax_pct: float = 0.0, margin_enabled: bool = True, sizing_method: str = 'equal', record_rebalance_history: bool = True):
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.holdings = {} # {ticker: quantity}
        self.cost_basis = {} # {ticker: total_cost}
        self.entry_prices = {} # {ticker: price_per_share}
        self.entry_dates = {} # {ticker: purchase_date}
        self.extended_months = {} # {ticker: cumulative months position was kept past rebalance}
        self.history = [] # List of {date, total_value, cash, holdings_value}
        self.rebalance_history = [] # List of {date, sold_pnl, new_tickers}
        self.transaction_fee_enabled = transaction_fee_enabled
        self.transaction_fee_type = transaction_fee_type
        self.transaction_fee_value = transaction_fee_value
        self.capital_gains_tax_enabled = capital_gains_tax_enabled
        self.capital_gains_tax_pct = capital_gains_tax_pct
        self.annual_realized_pnl = 0.0  # Track annual profit/loss for tax settlement
        self.loss_carryforward = []  # List of (year, remaining_loss) tuples for tax loss carryforward
        self.margin_interest_rate_annual = 0.03 # 3% annual interest on negative cash balance
        self.margin_enabled = margin_enabled
        self.sizing_method = sizing_method
        self.record_rebalance_history = record_rebalance_history

    def get_total_value(self, current_prices: dict) -> float:
        holdings_value = sum(self.holdings.get(t, 0) * p for t, p in current_prices.items() if t in self.holdings)
        return self.cash + holdings_value

    def sell_ticker(self, ticker, price, date, reason="rebalance"):
        if ticker not in self.holdings:
            return None
            
        quantity = self.holdings[ticker]
        revenue = quantity * price
        
        # Calculate fee
        fee = 0.0
        if self.transaction_fee_enabled:
            if self.transaction_fee_type == 'percentage':
                fee = revenue * (self.transaction_fee_value / 100)
            else:  # fixed
                fee = self.transaction_fee_value
        
        # Calculate PnL (net profit after fee)
        cost = self.cost_basis.get(ticker, 0)
        pnl = revenue - cost - fee
        pnl_percent = (pnl / cost) if cost > 0 else 0
        
        # Accumulate net profit for annual tax settlement
        if self.capital_gains_tax_enabled:
            self.annual_realized_pnl += pnl
        
        sold_record = {
            "revenue": revenue,
            "profit": pnl,
            "return_pct": pnl_percent,
            "fee": fee
        }

        self.cash += (revenue - fee)
        del self.holdings[ticker]
        del self.cost_basis[ticker]
        if ticker in self.entry_prices:
            del self.entry_prices[ticker]
        if ticker in self.entry_dates:
            del self.entry_dates[ticker]
        if ticker in self.extended_months:
            del self.extended_months[ticker]
            
        return sold_record

    def buy_ticker(self, ticker, amount, price, score, date, var=None):
        if price <= 0: return None
        is_new_position = ticker not in self.holdings
        
        # Calculate quantity (whole shares only)
        # Margin Trading: Buy 1 extra share beyond what cash allows IF enabled
        if self.margin_enabled:
            quantity = int(amount // price) + 1
        else:
            quantity = int(amount // price)
        
        if quantity <= 0: # Should be at least 1 now, but safe check
            return None

        # Recalculate actual cost based on whole shares
        actual_cost = quantity * price

        # Recalculate fee based on actual cost
        fee = 0.0
        if self.transaction_fee_enabled:
            if self.transaction_fee_type == 'percentage':
                fee = actual_cost * (self.transaction_fee_value / 100)
            else:  # fixed
                fee = self.transaction_fee_value
        
        # Check if we have enough cash (cost + fee)
        # Note: 'amount' was the target allocation, but we might need slightly less or more depending on fee calculation order.
        # Here we assume 'amount' was the max we wanted to spend including fee? 
        # Or 'amount' is raw capital allocation. 
        # Let's stick to: we spend 'actual_cost' + 'fee'.
        
        self.holdings[ticker] = quantity
        self.cost_basis[ticker] = actual_cost
        self.entry_prices[ticker] = price
        if is_new_position:
            self.entry_dates[ticker] = date
            self.extended_months[ticker] = 0
        self.cash -= (actual_cost + fee)
        
        return {
            "ticker": ticker,
            "quantity": quantity,
            "price": price,
            "score": score,
            "fee": fee,
            "var": var
        }

    def settle_annual_tax(self, date):
        """
        Settle annual capital gains tax in January with loss carryforward.
        Losses can be carried forward for 5 years, max 50% deductible per year.
        """
        if not self.capital_gains_tax_enabled:
            return
        
        current_year = date.year
        tax = 0.0
        taxable_profit = self.annual_realized_pnl
        loss_deductions_applied = []
        
        # Clean up expired losses (older than 5 years)
        self.loss_carryforward = [(year, loss) for year, loss in self.loss_carryforward if current_year - year < 5]
        
        # If we have a loss this year, add it to carryforward
        if self.annual_realized_pnl < 0:
            self.loss_carryforward.append((current_year, abs(self.annual_realized_pnl)))
        
        # If we have profit, apply loss carryforward (max 50% of each loss)
        elif self.annual_realized_pnl > 0 and self.loss_carryforward:
            remaining_profit = self.annual_realized_pnl
            updated_losses = []
            
            for loss_year, loss_amount in self.loss_carryforward:
                if remaining_profit <= 0:
                    # No more profit to offset, keep the loss for future
                    updated_losses.append((loss_year, loss_amount))
                else:
                    # Can deduct max 50% of this loss
                    max_deduction = loss_amount * 0.5
                    actual_deduction = min(max_deduction, remaining_profit)
                    
                    loss_deductions_applied.append({
                        "year": loss_year,
                        "original_loss": loss_amount,
                        "deduction": actual_deduction
                    })
                    
                    remaining_profit -= actual_deduction
                    remaining_loss = loss_amount - actual_deduction
                    
                    if remaining_loss > 0.01:  # Keep losses > 1 cent
                        updated_losses.append((loss_year, remaining_loss))
            
            self.loss_carryforward = updated_losses
            taxable_profit = remaining_profit
        
        # Calculate tax on taxable profit (after loss deductions)
        if taxable_profit > 0:
            tax = taxable_profit * (self.capital_gains_tax_pct / 100)
            self.cash -= tax
        
        # Record tax settlement
        if self.record_rebalance_history and (tax > 0 or self.annual_realized_pnl != 0 or loss_deductions_applied):
            self.rebalance_history.append({
                "date": date,
                "type": "tax_settlement",
                "annual_pnl": self.annual_realized_pnl,
                "taxable_profit": taxable_profit,
                "loss_deductions": loss_deductions_applied,
                "remaining_losses": [(y, l) for y, l in self.loss_carryforward],
                "tax": tax,
                "sold": {},
                "bought": [],
                "cash": float(self.cash)
            })
        
        # Reset annual P&L for new year
        self.annual_realized_pnl = 0.0

    def get_stop_loss_candidates(self, trigger_prices: dict, stop_loss_pct: float) -> list[str]:
        if stop_loss_pct is None:
            return []

        candidates = []
        for ticker, quantity in self.holdings.items():
            # Check condition using trigger_prices (Previous Day Close)
            if ticker in trigger_prices and not pd.isna(trigger_prices[ticker]):
                trigger_price = trigger_prices[ticker]
                entry_price = self.entry_prices.get(ticker, 0)
                
                # Stop Loss Condition: Trigger Price < Entry Price * (1 - SL%)
                if entry_price > 0 and trigger_price < entry_price * (1 - stop_loss_pct):
                    candidates.append(ticker)
        return candidates

    def rebalance(self, target_tickers_with_scores: list[tuple[str, float]], current_prices: dict, date, var_map: dict = None, should_buy: bool = True, keep_position_config: dict = None, full_close_prices: pd.DataFrame = None, rebalance_period_months: int = 1):
        sold_performance = {}
        kept_positions = []  # Track positions kept due to keep-position rule
        
        target_tickers = [t for t, s in target_tickers_with_scores]
        target_tickers_set = set(target_tickers)
        scores_map = {t: s for t, s in target_tickers_with_scores}
        
        # Reset extended_months for tickers that are back in TOP N
        for ticker in list(self.holdings.keys()):
            if ticker in target_tickers_set and ticker in self.extended_months:
                self.extended_months[ticker] = 0
        
        # 1. Sell ONLY tickers that are NOT in the new target list
        # (with optional keep-position exemption)
        for ticker in list(self.holdings.keys()):
            if ticker not in target_tickers_set:
                should_sell = True
                
                # Check keep-position conditions
                if keep_position_config and keep_position_config.get('enabled', False):
                    profit_months = keep_position_config.get('profit_months', 0)
                    min_profit_pct = keep_position_config.get('profit_pct', 1.0) / 100.0  # Convert from % to decimal
                    max_extend_months = keep_position_config.get('max_months', 5)
                    
                    current_extended = self.extended_months.get(ticker, 0)
                    
                    if current_extended < max_extend_months:
                        # Calculate profit
                        if ticker in current_prices and not pd.isna(current_prices[ticker]):
                            current_price = current_prices[ticker]
                            
                            if profit_months == 0:
                                # Use entry price (profit since purchase)
                                entry_price = self.entry_prices.get(ticker, 0)
                                if entry_price > 0:
                                    profit_pct = (current_price - entry_price) / entry_price
                                else:
                                    profit_pct = 0.0
                            else:
                                # Use price from X months ago
                                if full_close_prices is not None and ticker in full_close_prices.columns:
                                    lookback_date = date - relativedelta(months=profit_months)
                                    # Find closest available date
                                    available = full_close_prices.index[full_close_prices.index <= lookback_date]
                                    if not available.empty:
                                        ref_date = available[-1]
                                        ref_price = full_close_prices.loc[ref_date, ticker]
                                        if not pd.isna(ref_price) and ref_price > 0:
                                            profit_pct = (current_price - ref_price) / ref_price
                                        else:
                                            profit_pct = 0.0
                                    else:
                                        profit_pct = 0.0
                                else:
                                    profit_pct = 0.0
                            
                            if profit_pct >= min_profit_pct:
                                should_sell = False
                                self.extended_months[ticker] = current_extended + rebalance_period_months
                                kept_positions.append({
                                    'ticker': ticker,
                                    'profit_pct': profit_pct,
                                    'extended_months': self.extended_months[ticker]
                                })
                
                if should_sell:
                    if ticker in current_prices and not pd.isna(current_prices[ticker]):
                        price = current_prices[ticker]
                        record = self.sell_ticker(ticker, price, date, reason="rebalance")
                        if record:
                            sold_performance[ticker] = record
        
        # 2. Buy ONLY tickers that we don't own yet (from the target list)
        bought_performance = []
        tickers_to_buy = []
        
        if should_buy:
             available_to_buy = [t for t in target_tickers if t not in self.holdings]
             max_to_buy = max(0, len(target_tickers) - len(self.holdings))
             tickers_to_buy = available_to_buy[:max_to_buy]
        
        if tickers_to_buy:
             # Allocate available cash (including recent sales) among new buys
             
            if self.sizing_method == 'var' and var_map:
                # Risk Parity: Allocation proportional to 1 / |VaR|
                # Calculate weights
                inverse_vars = {}
                total_inverse_var = 0.0
                
                for ticker in tickers_to_buy:
                    # Default to a small risk if VaR is missing or 0 to avoid division by zero
                    # If VaR is -0.05 (5%), absolute is 0.05.
                    if ticker in var_map and var_map[ticker] is not None and abs(var_map[ticker]) > 0.0001:
                        inv_var = 1.0 / abs(var_map[ticker])
                    else:
                        # Fallback for missing/zero VaR: Assume it's average or high risk?
                        # Let's give it median weight or equal weight equivalent?
                        # For safety, let's treat it as "Average Risk" -> imply some default VaR e.g. 5%
                        inv_var = 1.0 / 0.05 
                    
                    inverse_vars[ticker] = inv_var
                    total_inverse_var += inv_var
                
                if total_inverse_var > 0:
                     allocations = {t: (self.cash * (inv / total_inverse_var)) for t, inv in inverse_vars.items()}
                else:
                     # Fallback to equal
                     allocations = {t: self.cash / len(tickers_to_buy) for t in tickers_to_buy}
                     
            else:
                # Equal Weighting
                allocations = {t: self.cash / len(tickers_to_buy) for t in tickers_to_buy}
            
            for ticker in tickers_to_buy:
                if ticker in current_prices and not pd.isna(current_prices[ticker]):
                    price = current_prices[ticker]
                    # Get allocation for this ticker
                    allocation = allocations.get(ticker, 0.0)
                    
                    buy_record = self.buy_ticker(ticker, allocation, price, scores_map.get(ticker, 0.0), date, var=(var_map.get(ticker) if var_map else None))
                    if buy_record:
                        bought_performance.append(buy_record)

        if self.record_rebalance_history:
            rebalance_record = {
                "date": date,
                "type": "rebalance",
                "sold": sold_performance,
                "bought": bought_performance,
                "cash": float(self.cash)
            }
            if kept_positions:
                rebalance_record["kept_positions"] = kept_positions
            self.rebalance_history.append(rebalance_record)

    def record_history(self, date, current_prices):
        total_value = self.get_total_value(current_prices)
        self.history.append({
            "date": date,
            "total_value": total_value,
            "cash": self.cash
        })

    def apply_daily_interest(self):
        """
        Apply daily interest if cash balance is negative (margin loan).
        Interest is 3% annually.
        """
        if self.margin_enabled and self.cash < 0:
            daily_rate = self.margin_interest_rate_annual / 365.25
            interest = abs(self.cash) * daily_rate
            self.cash -= interest

def run_backtest(strategy: Strategy, data: pd.DataFrame, initial_capital: float, start_date: str, end_date: str, stop_loss_pct: float = None, smart_stop_loss: bool = False, transaction_fee_enabled: bool = False, transaction_fee_type: str = 'percentage', transaction_fee_value: float = 0.0, capital_gains_tax_enabled: bool = False, capital_gains_tax_pct: float = 0.0, margin_enabled: bool = True, sizing_method: str = 'equal', sell_on_profit_enabled: bool = False, sell_on_profit_threshold_pct: float = None, smart_sell_on_profit_enabled: bool = False, smart_sell_on_profit_threshold_pct: float = None, smart_sell_on_profit_check_freq: int = 1, ticker_groups: List[Dict[str, Any]] = None, market_regime_filter_enabled: bool = False, market_regime_sma_period: int = 200, rebalance_keep_position_enabled: bool = False, rebalance_keep_profit_months: int = 0, rebalance_keep_profit_pct: float = 1.0, rebalance_keep_max_months: int = 5, verbose: bool = True, record_rebalance_history: bool = True, precomputed_close_prices: pd.DataFrame = None, var_cache: dict = None):
    # Preprocessing to get Close prices only
    if precomputed_close_prices is not None:
        full_close_prices = precomputed_close_prices
    else:
        if isinstance(data.columns, pd.MultiIndex):
            try:
                full_close_prices = data.xs('Close', level=1, axis=1)
            except KeyError:
                try:
                    full_close_prices = data['Close']
                except KeyError:
                     raise ValueError("Could not find 'Close' prices in data")
        else:
            full_close_prices = data

    close_prices = full_close_prices.loc[start_date:end_date]
    
    # Pre-calculate Market Regime Filter (S&P 500 SMA)
    gspc_regime = None
    if market_regime_filter_enabled:
        if '^GSPC' in full_close_prices.columns:
            gspc_series = full_close_prices['^GSPC']
            gspc_sma = gspc_series.rolling(window=market_regime_sma_period).mean()
            # Align with the backtest date range
            gspc_regime = gspc_sma.loc[start_date:end_date]
            if verbose:
                print(f"Market Regime Filter enabled (S&P 500 SMA {market_regime_sma_period})")
        else:
            if verbose:
                print("Warning: Market Regime Filter enabled but '^GSPC' not found in data. Skipping filter.")
    
    if verbose:
        print(f"Starting backtest from {start_date} to {end_date} with initial capital {initial_capital}")
        if stop_loss_pct:
            print(f"Stop Loss enabled: {stop_loss_pct*100}% (Smart: {smart_stop_loss})")
        if transaction_fee_enabled:
            print(f"Transaction Fee enabled: {transaction_fee_value}{'%' if transaction_fee_type == 'percentage' else ' (fixed)'}")
        if capital_gains_tax_enabled:
            print(f"Capital Gains Tax enabled: {capital_gains_tax_pct}%")
        
        print(f"Margin Trading enabled: {margin_enabled}")
        if smart_sell_on_profit_enabled:
            print(f"Smart Sell on Profit enabled: {smart_sell_on_profit_threshold_pct*100}%")
    
    # Prepare keep-position config
    keep_position_config = None
    if rebalance_keep_position_enabled:
        keep_position_config = {
            'enabled': True,
            'profit_months': rebalance_keep_profit_months,
            'profit_pct': rebalance_keep_profit_pct,
            'max_months': rebalance_keep_max_months
        }
        if verbose:
            print(f"Rebalance Keep Position enabled: profit_months={rebalance_keep_profit_months}, profit_pct={rebalance_keep_profit_pct}%, max_months={rebalance_keep_max_months}")
    
    # Calculate rebalance period in months for extended_months tracking
    rebalance_period_months = strategy.rebalance_period
    if hasattr(strategy, 'rebalance_period_unit'):
        if strategy.rebalance_period_unit == 'days':
            rebalance_period_months = max(1, strategy.rebalance_period // 30)
        elif strategy.rebalance_period_unit == 'weeks':
            rebalance_period_months = max(1, (strategy.rebalance_period * 7) // 30)
        # else 'months' -> already correct
    
    portfolio = Portfolio(initial_capital, transaction_fee_enabled, transaction_fee_type, transaction_fee_value, capital_gains_tax_enabled, capital_gains_tax_pct, margin_enabled, sizing_method, record_rebalance_history=record_rebalance_history)
    last_rebalance_date = None
    prev_prices = None
    
    today_index = 0
    
    # Sort ticker groups by date descending and pre-convert tickers to frozensets
    if ticker_groups:
        sorted_groups = [
            (g['valid_from'], frozenset(g['tickers']))
            for g in sorted(ticker_groups, key=lambda x: x['valid_from'], reverse=True)
        ]
    else:
        sorted_groups = []

    for date, prices in close_prices.iterrows():
        today_index += 1
        current_prices = prices.to_dict()
        
        # Check Market Regime
        is_bull_market = True
        if gspc_regime is not None and date in gspc_regime.index:
            current_gspc = current_prices.get('^GSPC')
            current_sma = gspc_regime[date]
            if not pd.isna(current_gspc) and not pd.isna(current_sma):
                is_bull_market = current_gspc > current_sma
                # Optional: log regime change
                # if today_index > 1 and is_bull_market != previous_bull:
                #    print(f"[{date.date()}] Regime change: {'Bull' if is_bull_market else 'Bear'}")
        
        # Determine active ticker group for current date
        active_tickers = None
        if sorted_groups:
            date_str = date.strftime('%Y-%m-%d')
            for valid_from, group_tickers in sorted_groups:
                if valid_from <= date_str:
                    active_tickers = group_tickers
                    break
        
        # Filter current_prices based on active group - REMOVED to allow holding/selling of tickers not in active group
        # The filtering will happen when selecting *new* tickers to buy
        # if active_tickers is not None:
        #     current_prices = {t: p for t, p in current_prices.items() if t in active_tickers}
        
        # Check Stop Loss (using previous day's close as trigger)
        if stop_loss_pct and prev_prices:
             candidates = portfolio.get_stop_loss_candidates(prev_prices, stop_loss_pct)
             
             if candidates:
                 # If smart SL, we need strategy top tickers
                 top_tickers_with_scores = []
                 top_tickers_set = set()
                 if smart_stop_loss:
                     available_tickers = [t for t, p in current_prices.items() if not pd.isna(p)]
                     # Apply Ticker Group filtering for Smart SL replacements
                     if active_tickers is not None:
                         available_tickers = [t for t in available_tickers if t in active_tickers]
                     
                     top_tickers_with_scores = strategy.select_tickers(available_tickers, date)
                     top_tickers_set = {t for t, s in top_tickers_with_scores}
                 
                 sold_performance = {}
                 bought_performance = []
                 
                 for ticker in candidates:
                     should_sell = True
                     if smart_stop_loss:
                         if ticker in top_tickers_set:
                             should_sell = False
                             # print(f"Smart SL: Holding {ticker} despite drop")
                     
                     if should_sell:
                         # Execute sell
                         if ticker in current_prices and not pd.isna(current_prices[ticker]):
                             price = current_prices[ticker]
                             record = portfolio.sell_ticker(ticker, price, date, reason="stop_loss")
                             if record:
                                 sold_performance[ticker] = record
                                 
                                 # Smart SL: Buy replacement
                                 if smart_stop_loss:
                                     # Find best ticker from top_tickers that we don't own
                                     replacement = None
                                     replacement_score = 0
                                     for t, s in top_tickers_with_scores:
                                         if t not in portfolio.holdings and t != ticker:
                                             replacement = t
                                             replacement_score = s
                                             break
                                     
                                     if replacement and replacement in current_prices:
                                         if is_bull_market:
                                             buy_amount = record['revenue']
                                             buy_price = current_prices[replacement]
                                             buy_record = portfolio.buy_ticker(replacement, buy_amount, buy_price, replacement_score, date)
                                             if buy_record:
                                                 bought_performance.append(buy_record)
                                         else:
                                             # Skip buy during bear market
                                             pass

                 if record_rebalance_history and (sold_performance or bought_performance):
                     portfolio.rebalance_history.append({
                         "date": date,
                         "type": "stop_loss_smart" if smart_stop_loss else "stop_loss",
                         "sold": sold_performance,
                         "bought": bought_performance,
                         "cash": float(portfolio.cash)
                     })
        
        # Check Smart Sell on Profit (Take Profit)
        # Check only if enabled AND frequency condition met
        should_check_smart_tp = smart_sell_on_profit_enabled and smart_sell_on_profit_threshold_pct and prev_prices
        
        if should_check_smart_tp and (today_index % smart_sell_on_profit_check_freq == 0 or smart_sell_on_profit_check_freq <= 1):
            profit_candidates = []
            for ticker, quantity in portfolio.holdings.items():
                if ticker in prev_prices and not pd.isna(prev_prices[ticker]):
                    trigger_price = prev_prices[ticker]
                    entry_price = portfolio.entry_prices.get(ticker, 0)
                    
                    if entry_price > 0:
                        current_return = (trigger_price - entry_price) / entry_price

                        if current_return >= smart_sell_on_profit_threshold_pct:
                            profit_candidates.append(ticker)
            
            if profit_candidates:
                # We need top picks for today to check if candidates are still in top picks
                available_tickers = [t for t, p in current_prices.items() if not pd.isna(p)]
                # Apply Ticker Group filtering for Smart TP replacements
                if active_tickers is not None:
                    available_tickers = [t for t in available_tickers if t in active_tickers]

                top_tickers_with_scores = strategy.select_tickers(available_tickers, date)
                top_tickers_set = {t for t, s in top_tickers_with_scores}

                
                sold_performance = {}
                bought_performance = []
                
                for ticker in profit_candidates:
                    # Condition: return > threshold AND not in top picks
                    if ticker not in top_tickers_set:

                        if ticker in current_prices and not pd.isna(current_prices[ticker]):
                            price = current_prices[ticker]
                            record = portfolio.sell_ticker(ticker, price, date, reason="smart_sell_on_profit")
                            if record:
                                sold_performance[ticker] = record
                                
                                # Buy replacement from top picks
                                replacement = None
                                replacement_score = 0
                                for t, s in top_tickers_with_scores:
                                    if t not in portfolio.holdings and t != ticker:
                                        replacement = t
                                        replacement_score = s
                                        break
                                
                                if replacement and replacement in current_prices:
                                    if is_bull_market:
                                        buy_amount = record['revenue']
                                        buy_price = current_prices[replacement]
                                        buy_record = portfolio.buy_ticker(replacement, buy_amount, buy_price, replacement_score, date)
                                        if buy_record:
                                            bought_performance.append(buy_record)
                                    else:
                                        # Skip buy during bear market
                                        pass
                
                if record_rebalance_history and (sold_performance or bought_performance):
                    portfolio.rebalance_history.append({
                        "date": date,
                        "type": "smart_sell_on_profit",
                        "sold": sold_performance,
                        "bought": bought_performance,
                        "cash": float(portfolio.cash)
                    })

        # Check Sell on Profit (Take Profit) - Old simple logic
        # Logic: If yesterday's close (trigger) >= entry * (1 + threshold), sell at today's close.
        if sell_on_profit_enabled and sell_on_profit_threshold_pct and prev_prices:
             profit_candidates = []
             for ticker, quantity in portfolio.holdings.items():
                 if ticker in prev_prices and not pd.isna(prev_prices[ticker]):
                     trigger_price = prev_prices[ticker]
                     entry_price = portfolio.entry_prices.get(ticker, 0)
                     
                     if entry_price > 0:
                         current_return = (trigger_price - entry_price) / entry_price
                         if current_return >= sell_on_profit_threshold_pct:
                             profit_candidates.append(ticker)
             
             if profit_candidates:
                 sold_performance = {}
                 for ticker in profit_candidates:
                     if ticker in current_prices and not pd.isna(current_prices[ticker]):
                         price = current_prices[ticker]
                         record = portfolio.sell_ticker(ticker, price, date, reason="sell_on_profit")
                         if record:
                             sold_performance[ticker] = record
                 
                 if record_rebalance_history and sold_performance:
                     portfolio.rebalance_history.append({
                         "date": date,
                         "type": "sell_on_profit",
                         "sold": sold_performance,
                         "bought": [], # No buying on profit taking, cash is held
                         "cash": float(portfolio.cash)
                     })
        
        # Settle annual tax in January (before rebalancing)
        if capital_gains_tax_enabled and date.month == 1:
            # Only settle once per year (check if we haven't settled yet this year)
            # We check if last_rebalance_date is None or from previous year
            if last_rebalance_date is None or last_rebalance_date.year < date.year:
                annual_pnl = portfolio.annual_realized_pnl
                portfolio.settle_annual_tax(date)
                if verbose:
                    print(f"[{date.date()}] Annual tax settlement: PnL={annual_pnl:.2f}, Tax enabled={capital_gains_tax_enabled}")
        
        if strategy.should_rebalance(date, last_rebalance_date):
            if verbose:
                print(f"[{date.date()}] Rebalancing...")
            available_tickers = [t for t, p in current_prices.items() if not pd.isna(p)]
            
            # Apply Ticker Group filtering for NEW selections
            if active_tickers is not None:
                available_tickers = [t for t in available_tickers if t in active_tickers]
                
            target_tickers_with_scores = strategy.select_tickers(available_tickers, date)
            if verbose:
                print(f"  Target tickers: {target_tickers_with_scores}")
            # Calculate VaR for target tickers only when needed (var sizing or detailed history)
            var_map = {}
            if sizing_method == 'var' or record_rebalance_history:
                lookback_days = 252
                history_window = None
                
                for ticker, _ in target_tickers_with_scores:
                    cache_key = (date, ticker)
                    if var_cache is not None and cache_key in var_cache:
                        cached_var = var_cache[cache_key]
                        if cached_var is not None:
                            var_map[ticker] = cached_var
                        continue

                    if history_window is None:
                        if date in full_close_prices.index:
                            current_loc = full_close_prices.index.get_loc(date)
                            start_loc = max(0, current_loc - lookback_days)
                            history_window = full_close_prices.iloc[start_loc : current_loc + 1]
                        else:
                            history_window = False

                    computed_var = None
                    if history_window is not False and ticker in history_window.columns:
                        series = history_window[ticker].dropna()
                        if len(series) > 1:
                            returns = series.pct_change().dropna()
                            if not returns.empty:
                                # 95% Confidence VaR (5th percentile)
                                computed_var = float(np.percentile(returns, 5))
                                var_map[ticker] = computed_var

                    if var_cache is not None:
                        var_cache[cache_key] = computed_var

            portfolio.rebalance(target_tickers_with_scores, current_prices, date, var_map, should_buy=is_bull_market, keep_position_config=keep_position_config, full_close_prices=full_close_prices, rebalance_period_months=rebalance_period_months)
            last_rebalance_date = date
            if verbose:
                print(f"  Portfolio Value: {portfolio.get_total_value(current_prices):.2f}")
        
        portfolio.apply_daily_interest()
        portfolio.record_history(date, current_prices)
        prev_prices = current_prices
        
    if verbose:
        print("Backtest completed.")
    return portfolio


def calculate_metrics(portfolio: Portfolio):
    history_df = pd.DataFrame(portfolio.history)
    if history_df.empty:
        return {}
    
    # Ensure date is datetime
    history_df['date'] = pd.to_datetime(history_df['date'])
    history_df.set_index('date', inplace=True)
    
    # Daily returns
    history_df['daily_return'] = history_df['total_value'].pct_change()
    
    # Total Return
    start_value = history_df['total_value'].iloc[0]
    end_value = history_df['total_value'].iloc[-1]
    total_return = (end_value - start_value) / start_value
    
    # CAGR
    days = (history_df.index[-1] - history_df.index[0]).days
    years = days / 365.25
    if years > 0:
        cagr = (end_value / start_value) ** (1 / years) - 1
    else:
        cagr = 0
        
    # Max Drawdown
    running_max = history_df['total_value'].cummax()
    drawdown = (history_df['total_value'] - running_max) / running_max
    max_drawdown = drawdown.min()
    
    # Identify Max Drawdown dates
    max_drawdown_end = drawdown.idxmin()
    max_drawdown_start = history_df.loc[:max_drawdown_end, 'total_value'].idxmax()

    # Identify Top 10 Drawdowns with Recovery Periods
    drawdowns_list = []
    
    # Simple algorithm to find distinct drawdown periods (Peak to Peak)
    # 1. Identify where we are in a drawdown (value < cummax)
    # 2. For each drawdown period, find the trough and the recovery date
    
    is_in_dd = False
    current_peak_val = -1
    current_peak_date = None
    trough_val = float('inf')
    trough_date = None
    
    for date, row in history_df.iterrows():
        val = row['total_value']
        # If we hit a new high or equal to current peak, we are not in/out of a drawdown
        if val >= current_peak_val:
            if is_in_dd:
                # We just recovered!
                drawdowns_list.append({
                    'drawdown': (trough_val - current_peak_val) / current_peak_val,
                    'peak_date': current_peak_date.strftime('%Y-%m-%d'),
                    'trough_date': trough_date.strftime('%Y-%m-%d'),
                    'recovery_date': date.strftime('%Y-%m-%d'),
                    'days_to_trough': (trough_date - current_peak_date).days,
                    'days_to_recover': (date - trough_date).days,
                    'total_days': (date - current_peak_date).days
                })
                is_in_dd = False
            
            current_peak_val = val
            current_peak_date = date
            trough_val = val
            trough_date = date
        else:
            # We are below the peak
            is_in_dd = True
            if val < trough_val:
                trough_val = val
                trough_date = date
    
    # Special case: If we are CURRENTLY in a drawdown at the end of the history
    if is_in_dd:
        drawdowns_list.append({
            'drawdown': (trough_val - current_peak_val) / current_peak_val,
            'peak_date': current_peak_date.strftime('%Y-%m-%d'),
            'trough_date': trough_date.strftime('%Y-%m-%d'),
            'recovery_date': None, # Still in drawdown
            'days_to_trough': (trough_date - current_peak_date).days,
            'days_to_recover': None,
            'total_days': (history_df.index[-1] - current_peak_date).days
        })
    
    # Sort by drawdown (most negative first) and take top 10
    top_10_drawdowns = sorted(drawdowns_list, key=lambda x: x['drawdown'])[:10]

    # Format dates for JSON
    max_drawdown_start_str = max_drawdown_start.strftime('%Y-%m-%d') if not pd.isna(max_drawdown_start) else None
    max_drawdown_end_str = max_drawdown_end.strftime('%Y-%m-%d') if not pd.isna(max_drawdown_end) else None
        
    # Monthly Returns
    monthly_returns = history_df['daily_return'].resample('M').apply(lambda x: (1 + x).prod() - 1)
    
    # Format monthly returns for easier JSON serialization
    monthly_returns_dict = {k.strftime('%Y-%m'): float(v) for k, v in monthly_returns.items()}
    
    # Sanitize history for JSON
    history_records = history_df.reset_index().to_dict(orient='records')
    for record in history_records:
        for k, v in record.items():
            if pd.isna(v):
                record[k] = None
            elif isinstance(v, pd.Timestamp):
                record[k] = v.strftime('%Y-%m-%d')
            elif hasattr(v, 'item'): # Handle numpy types
                record[k] = v.item()



    # Generate annual summaries for backtest as well
    annual_summaries = []
    try:
        if not history_df.empty:
            history_df['year'] = history_df.index.year
            years = history_df['year'].unique()
            
            for year in years:
                year_data = history_df[history_df['year'] == year]
                if year_data.empty: continue
                
                start_val = year_data['total_value'].iloc[0]
                end_val = year_data['total_value'].iloc[-1]
                
                # Try to get previous year end for accurate start
                prev_year_mask = history_df['year'] == (year - 1)
                if prev_year_mask.any():
                    start_val = history_df.loc[prev_year_mask, 'total_value'].iloc[-1]
                
                pnl = end_val - start_val
                pnl_pct = (pnl / start_val) if start_val != 0 else 0.0
                
                annual_summaries.append({
                    "date": f"{year}-12-31",
                    "type": "annual_summary",
                    "year": int(year),
                    "year_start_value": float(start_val),
                    "year_end_value": float(end_val),
                    "annual_pnl_dollars": float(pnl),
                    "annual_pnl_percent": float(pnl_pct)
                })
    except Exception as e:
        print(f"Error calculating backtest annual summaries: {e}")

    # Combine rebalance history with annual summaries
    combined_history = [
        {
            **r,
            "date": r["date"].strftime('%Y-%m-%d'),
            "type": r.get("type", "rebalance"),
        } for r in portfolio.rebalance_history
    ] + annual_summaries

    return {
        "total_return": float(total_return),
        "cagr": float(cagr),
        "max_drawdown": float(max_drawdown),
        "max_drawdown_start": max_drawdown_start_str,
        "max_drawdown_end": max_drawdown_end_str,
        "top_10_drawdowns": top_10_drawdowns,
        "final_value": float(end_value),
        "monthly_returns": monthly_returns_dict,
        "history": history_records,
        "rebalance_history": combined_history
    }


def calculate_fast_metrics(portfolio: Portfolio) -> dict:
    """
    Lightweight metrics calculation for optimization runs.
    Computes only total_return, cagr, max_drawdown, and final_value directly in NumPy.
    """
    if not portfolio.history:
        return {}

    values = np.fromiter(
        (h["total_value"] for h in portfolio.history),
        dtype=np.float64,
        count=len(portfolio.history),
    )
    start_value = values[0]
    end_value = values[-1]
    total_return = (end_value - start_value) / start_value

    days = (portfolio.history[-1]["date"] - portfolio.history[0]["date"]).days
    years = days / 365.25
    if years > 0:
        cagr = (end_value / start_value) ** (1 / years) - 1
    else:
        cagr = 0.0

    running_max = np.maximum.accumulate(values)
    drawdown = (values - running_max) / running_max
    max_drawdown = float(drawdown.min())

    return {
        "total_return": float(total_return),
        "cagr": float(cagr),
        "max_drawdown": max_drawdown,
        "final_value": float(end_value),
    }
