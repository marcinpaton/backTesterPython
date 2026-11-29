from __future__ import annotations
from fastapi import FastAPI, HTTPException
from typing import Optional, List, Any, Dict
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from app.data_loader import smart_download_data, load_data, DATA_DIR, download_currency_rates, DATA_FILE, PORTFOLIO_DATA_FILE, PORTFOLIO_CURRENCY_DATA_FILE, CURRENCY_DATA_FILE
from app.portfolio_replayer import PortfolioReplayer
import uvicorn
import os
import json
import pandas as pd
from datetime import datetime
from app.currency_utils import infer_currency
from app.ticker_group_parser import parse_ticker_group_file

app = FastAPI()

TRANSACTIONS_FILE = os.path.join(DATA_DIR, "transactions.csv")

class Transaction(BaseModel):
    id: str
    date: str # ISO format YYYY-MM-DD HH:MM
    type: str # 'DEPOSIT', 'BUY', 'SELL'
    
    # Deposit specific
    amount_pln: Optional[float] = None
    currency: str = 'PLN' # 'USD', 'GBP', 'EUR', 'PLN'
    
    # Buy/Sell specific
    ticker: Optional[str] = None
    quantity: Optional[float] = None
    price: Optional[float] = None # Price in PLN
    fee_pln: Optional[float] = 0.0

class TransactionList(BaseModel):
    transactions: List[Transaction]



class TickerGroup(BaseModel):
    id: Optional[str] = None
    name: str
    valid_from: str
    tickers: List[str]

class ImportTickerGroupsRequest(BaseModel):
    files: List[Dict[str, str]] # List of {filename: str, content: str}

ImportTickerGroupsRequest.model_rebuild()

@app.get("/api/portfolio/performance")
def get_portfolio_performance():
    try:
        # Load transactions from Supabase
        from app.db_transactions import get_all_transactions
        transactions = get_all_transactions()
        print(f"Performance Debug: Loaded {len(transactions)} transactions from Supabase.")
        
        if not transactions:
            print("Performance Debug: No transactions.")
            return {}
            
        # Calculate oldest transaction date to optimize data loading
        oldest_tx_date = min([t['date'] for t in transactions if t.get('date')])
        if isinstance(oldest_tx_date, datetime):
            oldest_tx_date = oldest_tx_date.strftime('%Y-%m-%d')
        elif isinstance(oldest_tx_date, str):
            # Ensure it's just YYYY-MM-DD
            oldest_tx_date = oldest_tx_date.split('T')[0]
            
        print(f"Performance Debug: Oldest transaction date: {oldest_tx_date}")
        
        # Load Price Data - SPECIFICALLY FOR PORTFOLIO from CSV
        unique_tickers = list(set([t['ticker'] for t in transactions if t.get('ticker')]))
        price_df = load_data(filename=PORTFOLIO_DATA_FILE, tickers=unique_tickers, start_date=oldest_tx_date)
        
        if price_df is None or price_df.empty:
             print("Performance Debug: Portfolio price data is empty or None.")
             return {"error": "No portfolio price data available. Please 'Download Prices' in Transactions tab first."}
        
        # Load Currency Data from CSV - Only for currencies present in transactions
        from app.data_loader import load_currency_data
        unique_currencies = list(set([t.get('currency', 'PLN') for t in transactions]))
        currency_df = load_currency_data(start_date=oldest_tx_date, currencies=unique_currencies, filename=PORTFOLIO_CURRENCY_DATA_FILE)
        
        # If currency_df is None (e.g. only PLN), create an empty DF with correct index to avoid errors
        if currency_df is None or currency_df.empty:
             if any(curr != 'PLN' for curr in unique_currencies):
                 print("Performance Debug: Currency data is empty but foreign currencies exist.")
                 return {"error": "No currency data available. Please 'Download Prices' in Transactions tab first."}
             else:
                 # Only PLN, create empty DF with dates from price_df
                 currency_df = pd.DataFrame(index=price_df.index)
        
        print(f"Performance Debug: Price data shape: {price_df.shape}")
        
        # Calculate Logic using Replayer
        replayer = PortfolioReplayer(transactions, price_df, currency_df)
        results = replayer.calculate_history()
        
        if results is None:
            print("Performance Debug: Replayer returned None.")
            return {}

        # --- Intraday Update Logic ---
        try:
            from app.data_loader import get_intraday_prices
            
            history = results.get('history', [])
            if history:
                latest = history[-1]
                # Identify currently held tickers (shares > 0)
                current_holdings = [item for item in latest['details'] if item['shares'] > 0]
                current_tickers = [item['ticker'] for item in current_holdings]
                
                if current_tickers:
                    print(f"Performance Debug: Fetching intraday prices for {len(current_tickers)} tickers...")
                    intraday_data = get_intraday_prices(current_tickers)
                    
                    if intraday_data:
                        # Check if we should append a new record or update the existing one
                        first_ticker_data = list(intraday_data.values())[0]
                        intraday_ts = first_ticker_data['timestamp'] # String "YYYY-MM-DD HH:MM:SS"
                        intraday_date_str = intraday_ts.split(' ')[0]
                        
                        latest_date_str = latest['date'] # "YYYY-MM-DD"

                        record_to_update = latest
                        
                        if intraday_date_str > latest_date_str:
                             # Create a new record for "Today"
                             # Deep copy would be ideal but simple dict copy + details copy is enough
                             import copy
                             new_record = copy.deepcopy(latest)
                             new_record['date'] = intraday_date_str
                             history.append(new_record)
                             record_to_update = new_record
                             print(f"Performance Debug: Appended new history record for {intraday_date_str}")
                        
                        # Apply updates to the chosen record
                        new_total_value = record_to_update['cash']
                        new_holdings_value = 0.0
                        is_updated = False
                        
                        # Let's rebuild the rate map briefly if currency_df exists
                        rate_map_perf = {}
                        if currency_df is not None and not currency_df.empty:
                            last_rates = currency_df.iloc[-1]
                            
                            def get_rate(ticker_str):
                                if ticker_str in last_rates:
                                    val = last_rates[ticker_str]
                                    if isinstance(val, pd.Series):
                                        return float(val.iloc[0])
                                    return float(val)
                                return None

                            usd_rate = get_rate('USDPLN=X')
                            if usd_rate: rate_map_perf['USD'] = usd_rate
                            
                            eur_rate = get_rate('EURPLN=X')
                            if eur_rate: rate_map_perf['EUR'] = eur_rate
                            
                            gbp_rate = get_rate('GBPPLN=X')
                            if gbp_rate: rate_map_perf['GBP'] = gbp_rate
                        
                        for item in record_to_update['details']:
                            t = item['ticker']
                            if item['shares'] > 0:
                                if t in intraday_data:
                                    # Use the currency recorded in the transaction if available
                                    curr = item.get('currency', infer_currency(t))
                                    live_price = intraday_data[t]['price']
                                else:
                                    print(f"Performance Warning: No intraday price for held ticker {t}")
                                    continue
                                
                                # Special handling for GBP (LSE stocks usually in pence)
                                if curr == 'GBP':
                                    live_price = live_price / 100.0
                                
                                # Update price
                                item['price_native'] = live_price 
                                
                                rate = 1.0
                                if curr != 'PLN':
                                    rate = rate_map_perf.get(curr, 1.0)
                                    # Previously divided rate by 100 here, but now we ajusted price directly above
                                
                                # Update PLN values
                                item['price_pln'] = live_price * rate
                                item['value_pln'] = item['shares'] * item['price_pln']
                                
                                # Recalculate return_pct using total_cost from details
                                total_cost = item.get('total_cost', 0.0)
                                if total_cost > 0:
                                    item['return_pct'] = (item['value_pln'] - total_cost) / total_cost
                                else:
                                    item['return_pct'] = 0.0
                                
                                is_updated = True
                                
                            new_holdings_value += item['value_pln']
                            
                        if is_updated:
                            new_total_value = record_to_update['cash'] + new_holdings_value
                            record_to_update['total_value'] = new_total_value
                            record_to_update['holdings_value'] = new_holdings_value
                            
                            # 5. Recalculate MTD Return (Period-Start Logic)
                            current_dt = datetime.strptime(record_to_update['date'], '%Y-%m-%d')
                            current_month = current_dt.month
                            current_year = current_dt.year
                            
                            # Find the FIRST record of the current month in the history
                            first_of_month = next((h for h in history if 
                                                datetime.strptime(h['date'], '%Y-%m-%d').month == current_month and 
                                                datetime.strptime(h['date'], '%Y-%m-%d').year == current_year), record_to_update)
                            
                            month_start_value = first_of_month['total_value']

                            if month_start_value > 0:
                                record_to_update['mtd_return'] = (new_total_value - month_start_value) / month_start_value
                            else:
                                record_to_update['mtd_return'] = 0.0
                            
                            results['is_intraday'] = True
                            results['price_timestamp'] = intraday_ts
                            
                            # Also update summary metrics (Final Value)
                            results['final_value'] = new_total_value
                            
                            # Recalculate global Return/CAGR based on new final value
                            # simplistic update
                            initial_val = 10000 # default fallback
                            if history:
                                initial_val = history[0]['total_value']
                            
                            if initial_val > 0:
                                results['total_return'] = (new_total_value - initial_val) / initial_val
                            
                            print(f"Performance Debug: Updated record {record_to_update['date']} with intraday data. New Total: {new_total_value}")
                            
        except Exception as e:
            print(f"Performance Debug: Error applying intraday prices: {e}")
            import traceback
            traceback.print_exc()

        return results

    except Exception as e:
        print(f"Error calculating performance: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/portfolio/current-tickers")
def get_portfolio_current_tickers():
    try:
        from app.db_transactions import get_all_transactions
        from app.currency_utils import infer_currency
        from app.portfolio_replayer import PortfolioReplayer
        
        transactions = get_all_transactions()
        if not transactions:
            return []
            
        oldest_tx_date = min([t['date'] for t in transactions if t.get('date')])
        if isinstance(oldest_tx_date, datetime):
            oldest_tx_date = oldest_tx_date.strftime('%Y-%m-%d')
        elif isinstance(oldest_tx_date, str):
            oldest_tx_date = oldest_tx_date.split('T')[0]
            
        unique_tickers = list(set([t['ticker'] for t in transactions if t.get('ticker')]))
        price_df = load_data(filename=PORTFOLIO_DATA_FILE, tickers=unique_tickers, start_date=oldest_tx_date)
        
        if price_df is None or price_df.empty:
             return []
        
        from app.data_loader import load_currency_data
        unique_currencies = list(set([t.get('currency', 'PLN') for t in transactions]))
        currency_df = load_currency_data(start_date=oldest_tx_date, currencies=unique_currencies, filename=PORTFOLIO_CURRENCY_DATA_FILE)
        
        if currency_df is None or currency_df.empty:
            currency_df = pd.DataFrame(index=price_df.index)
            
        replayer = PortfolioReplayer(transactions, price_df, currency_df)
        results = replayer.calculate_history()
        
        if results and results.get('history'):
            latest = results['history'][-1]
            current_tickers = [item['ticker'] for item in latest['details'] if item['shares'] > 0]
            return sorted(list(set(current_tickers)))
            
        return []
    except Exception as e:
        print(f"Error getting current tickers: {e}")
        return []

@app.get("/api/portfolio/transactions")
def get_transactions():
    try:
        from app.db_transactions import get_all_transactions
        transactions = get_all_transactions()
        return transactions
    except Exception as e:
        print(f"Error reading transactions: {e}")
        import traceback
        traceback.print_exc()
        return []


@app.get("/api/ticker-groups")
def get_ticker_groups():
    try:
        from app.db_tickers import get_all_ticker_groups
        return get_all_ticker_groups()
    except Exception as e:
        print(f"Error fetching ticker groups: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/ticker-groups")
def save_ticker_group_endpoint(group: TickerGroup):
    try:
        from app.db_tickers import save_ticker_group
        success = save_ticker_group(group.name, group.valid_from, group.tickers, group.id)
        if success:
            return success
        else:
            raise HTTPException(status_code=500, detail="Failed to save ticker group")
    except Exception as e:
        print(f"Error saving ticker group: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/ticker-groups/{group_id}")
def delete_ticker_group_endpoint(group_id: str):
    try:
        from app.db_tickers import delete_ticker_group
        success = delete_ticker_group(group_id)
        if success:
            return {"message": "Ticker group deleted successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to delete ticker group")
    except Exception as e:
        print(f"Error deleting ticker group: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class BulkDeleteRequest(BaseModel):
    ids: List[str]

@app.post("/api/ticker-groups/bulk-delete")
def bulk_delete_ticker_groups_endpoint(request: BulkDeleteRequest):
    try:
        from app.db_tickers import delete_ticker_groups_bulk
        success = delete_ticker_groups_bulk(request.ids)
        if success:
            return {"message": f"Successfully deleted {len(request.ids)} ticker groups"}
        else:
            raise HTTPException(status_code=500, detail="Failed to delete ticker groups in bulk")
    except Exception as e:
        print(f"Error in bulk deletion: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/ticker-groups/import")
def import_ticker_groups(request: ImportTickerGroupsRequest):
    try:
        from app.db_tickers import save_ticker_group, get_ticker_group_by_date
        
        results = []
        import_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        
        for file_data in request.files:
            filename = file_data.get('filename', 'unknown')
            content = file_data.get('content', '')
            
            valid_from, tickers = parse_ticker_group_file(content)
            
            if not valid_from:
                results.append({"filename": filename, "status": "error", "message": "Could not parse date from file"})
                continue
                
            if not tickers:
                results.append({"filename": filename, "status": "error", "message": "No tickers found in file"})
                continue
                
            # Check if group already exists for this date
            existing = get_ticker_group_by_date(valid_from)
            if existing:
                results.append({
                    "filename": filename, 
                    "status": "skipped", 
                    "message": f"Group for {valid_from} already exists: {existing['name']}",
                    "date": valid_from
                })
                continue
                
            # Save new group
            group_name = f"imported {import_date}"
            success = save_ticker_group(group_name, valid_from, tickers)
            
            if success:
                results.append({
                    "filename": filename, 
                    "status": "success", 
                    "message": f"Imported {len(tickers)} tickers for {valid_from}",
                    "date": valid_from
                })
            else:
                results.append({"filename": filename, "status": "error", "message": "Database save failed"})
                
        return {"results": results}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/portfolio/transactions")
def save_transactions(request: TransactionList):
    try:
        from app.db_transactions import save_all_transactions
        
        data = [t.dict() for t in request.transactions]
        success = save_all_transactions(data)
        
        if success:
            return {"message": "Transactions saved successfully", "count": len(data)}
        else:
            raise HTTPException(status_code=500, detail="Failed to save transactions")
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class DownloadRequest(BaseModel):
    tickers: List[str]
    start_date: str
    end_date: str
    filename: Optional[str] = None
    currency_filename: Optional[str] = None
    use_transaction_file: bool = False

@app.get("/api/ticker-groups/active")
def get_active_ticker_group_endpoint(date: str):
    try:
        from app.db_tickers import get_active_ticker_group_for_date
        group = get_active_ticker_group_for_date(date)
        if not group:
            raise HTTPException(status_code=404, detail=f"No active ticker group found for date {date}")
        return group
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/ticker-groups/unique-tickers")
def get_unique_tickers_endpoint():
    try:
        from app.db_tickers import get_unique_tickers_from_groups
        from app.db_custom_tickers import get_custom_tickers
        
        group_tickers = get_unique_tickers_from_groups()
        custom_tickers = get_custom_tickers()
        
        # Merge and remove duplicates
        all_tickers = list(set(group_tickers + custom_tickers))
        return sorted(all_tickers)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/custom-tickers")
def get_custom_tickers_endpoint():
    try:
        from app.db_custom_tickers import get_custom_tickers
        return get_custom_tickers()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class CustomTickersRequest(BaseModel):
    tickers: List[str]

@app.post("/api/custom-tickers")
def save_custom_tickers_endpoint(request: CustomTickersRequest):
    try:
        from app.db_custom_tickers import save_custom_tickers
        success = save_custom_tickers(request.tickers)
        if success:
            return {"message": "Custom tickers saved successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to save custom tickers")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/download")
def download_stock_data(request: DownloadRequest):
    try:
        # Determine target filename
        target_file = request.filename if request.filename else DATA_FILE
        # If it's a relative path name like "portfolio_stock_prices.csv", prepend DATA_DIR
        if target_file and not os.path.isabs(target_file):
            target_file = os.path.join(DATA_DIR, target_file)
            
        # Use smart incremental download – only fetches what is missing
        result = smart_download_data(request.tickers, request.start_date, request.end_date, filename=target_file)
        
        # Also download currency rates to CSV
        currency_target = request.currency_filename if request.currency_filename else CURRENCY_DATA_FILE
        # If relative, prepend DATA_DIR
        if currency_target and not os.path.isabs(currency_target):
            currency_target = os.path.join(DATA_DIR, currency_target)
            
        download_currency_rates(filename=currency_target, start_date=request.start_date)
        
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class MomentumScanRequest(BaseModel):
    tickers: List[str]
    analysis_date: str
    momentum_lookback_days: int = 120
    n_best_tickers: int = 5
    filter_negative_momentum: bool = False
    sma_period: int = -1
    excluded_tickers: Optional[List[str]] = []

@app.post("/api/momentum_scan")
def scan_momentum(request: MomentumScanRequest):
    from dateutil.relativedelta import relativedelta
    
    # Calculate start_date for optimization
    # Formula: lookback_days / 22 + 2 months back
    analysis_dt = datetime.strptime(request.analysis_date, '%Y-%m-%d')
    months_back = int(request.momentum_lookback_days / 22) + 2
    start_date_dt = analysis_dt - relativedelta(months=months_back)
    start_date = start_date_dt.strftime('%Y-%m-%d')
    
    # Load ALL data from CSV
    df = load_data()
    if df is None:
        raise HTTPException(status_code=404, detail="No data found. Please download data first.")
    
    # Initialize Momentum Strategy
    # We only need it for selection, rebalance period doesn't matter here so passing dummy 1 month
    strategy = MomentumStrategy(
        n_tickers=request.n_best_tickers,
        rebalance_period=1, 
        rebalance_period_unit='months', 
        data=df, 
        lookback_days=request.momentum_lookback_days,
        filter_negative_momentum=request.filter_negative_momentum, # Return raw momentum even if negative, user can see valid vs bad
        sma_period=request.sma_period
    )
    
    try:
        analysis_dt = datetime.strptime(request.analysis_date, '%Y-%m-%d')
        print(f"--- Momentum Scan Started for Date: {request.analysis_date} ---")
        
        excluded = [t.strip().upper() for t in request.excluded_tickers] if request.excluded_tickers else []
        tickers_to_scan = [t for t in request.tickers if t.upper() not in excluded]
        
        print(f"Scanning {len(tickers_to_scan)} tickers (excluding {len(excluded)}: {', '.join(excluded)})...")
        
        # Use new detailed method - strategy handles loose date matching per ticker
        detailed_results = strategy.get_detailed_momentum(tickers_to_scan, analysis_dt)
        
        # Take top N
        best_results = detailed_results[:request.n_best_tickers]
        
        return best_results
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/market_status")
def get_market_status(date: str):
    from datetime import datetime
    import pandas as pd
    from app.data_loader import load_data, smart_download_data
    
    try:
        # Load local data first
        df = load_data()
        
        # Check if ^GSPC is present and has enough data
        # We need at least 200 observation points before the date
        needs_download = False
        if df is None or '^GSPC' not in df.columns:
            needs_download = True
        else:
            # Check if we have enough history for SMA200
            target_dt = pd.to_datetime(date)
            available_history = df.index[df.index <= target_dt]
            if len(available_history) < 200:
                needs_download = True

        if needs_download:
            print(f"S&P 500 data missing or insufficient for {date}. Downloading...")
            target_dt = pd.to_datetime(date)
            # Fetch 1.5 years to be safe for 200 business days
            start_dt = target_dt - pd.Timedelta(days=550) 
            smart_download_data(['^GSPC'], start_dt.strftime('%Y-%m-%d'), date)
            df = load_data()

        if df is None or '^GSPC' not in df.columns:
            raise HTTPException(status_code=404, detail="^GSPC data still missing after download attempt")
            
        gspc = df['^GSPC']
        sma200 = gspc.rolling(window=200).mean()
        
        # Determine actual date (might be a weekend/holiday)
        # Use simple floor-matching
        target_dt = pd.to_datetime(date)
        valid_dates = gspc.index[gspc.index <= target_dt]
        if valid_dates.empty:
            raise HTTPException(status_code=404, detail=f"No data available for date {date}")
        
        actual_date = valid_dates[-1]
        current_price = float(gspc.loc[actual_date])
        current_sma = float(sma200.loc[actual_date])
        
        if pd.isna(current_sma):
            raise HTTPException(status_code=400, detail=f"Insufficient historical data to calculate SMA200 for {date}")
            
        diff_pct = ((current_price - current_sma) / current_sma) * 100
        
        # Recommendation logic
        status_type = "success"
        recommendation = "✅ Dobra koniunktura (nad SMA200). Warunki sprzyjające strategii momentum."
        
        if diff_pct < 0:
            status_type = "danger"
            recommendation = "🚫 Rynek pod SMA200. Wysokie ryzyko kontynuacji spadków. Filtr Market Regime sugeruje wstrzymanie się od zakupów."
        elif diff_pct > 8.5:
            status_type = "warning"
            recommendation = "⚠️ Rynek przegrzany (>8.5% nad SMA200). Zachowaj dużą ostrożność przy nowych wejściach."
            
        return {
            "price": current_price,
            "sma200": current_sma,
            "diff_pct": diff_pct,
            "status_type": status_type,
            "recommendation": recommendation,
            "date": actual_date.strftime('%Y-%m-%d')
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

class ScannerAllocationRequest(BaseModel):
    tickers: List[str]

@app.post("/api/scanner/allocation_data")
def get_allocation_data(request: ScannerAllocationRequest):
    """
    Returns data needed for allocation calculation:
    1. Current Portfolio Value and Holdings (from transactions & portfolio prices)
    2. Latest prices for candidate tickers (from intraday Yahoo Finance data)
    """
    try:
        # 1. Get Portfolio State from Supabase
        from app.db_transactions import get_all_transactions
        transactions = get_all_transactions()
        
        if not transactions:
            return {"error": "No transactions found. Cannot calculate allocation."}
        
        # Load Portfolio Prices from Database
        from app.data_loader import load_currency_data, get_intraday_prices
        
        # Calculate oldest transaction date
        oldest_tx_date = min([t['date'] for t in transactions if t.get('date')])
        if isinstance(oldest_tx_date, datetime):
            oldest_tx_date = oldest_tx_date.strftime('%Y-%m-%d')
        elif isinstance(oldest_tx_date, str):
            oldest_tx_date = oldest_tx_date.split('T')[0]
            
        unique_tickers = list(set([t['ticker'] for t in transactions if t.get('ticker')]))
        portfolio_prices = load_data(filename=PORTFOLIO_DATA_FILE, tickers=unique_tickers, start_date=oldest_tx_date)
        
        # Load Currency Data from CSV - Only for currencies present in transactions
        unique_currencies = list(set([t.get('currency', 'PLN') for t in transactions]))
        currency_df = load_currency_data(start_date=oldest_tx_date, currencies=unique_currencies, filename=PORTFOLIO_CURRENCY_DATA_FILE)
        
        if currency_df is None or currency_df.empty:
             if any(curr != 'PLN' for curr in unique_currencies):
                 return {"error": "No currency data available. Please 'Download Prices' in Transactions tab first."}
             else:
                 # Only PLN, create empty DF with dates from portfolio_prices
                 currency_df = pd.DataFrame(index=portfolio_prices.index)

        # Calculate Portfolio History to get current state
        replayer = PortfolioReplayer(transactions, portfolio_prices, currency_df)
        history = replayer.calculate_history()
        
        if not history or not history.get('history'):
            return {"error": "Failed to calculate portfolio state. Ensure 'Download Prices' is run in Portfolio view."}

        latest_record = history['history'][-1]
        total_portfolio_value = latest_record['total_value']
        current_cash = latest_record['cash']
        
        current_holdings = {}
        for item in latest_record['details']:
            t = item['ticker']
            qty = item.get('shares', 0.0)
            if qty > 0.0001:
                current_holdings[t] = qty
        
        # 2. Get Latest Prices for Candidates using INTRADAY data
        # Combine requested tickers with current holdings to ensure we have data for selling
        owned_tickers = list(current_holdings.keys())
        all_tickers = list(set(request.tickers + owned_tickers))
        
        # Fetch intraday prices from Yahoo Finance
        intraday_prices = get_intraday_prices(all_tickers)
        
        # Prepare Rate Map from Currency DF
        rate_map = {'PLN': 1.0}
        if currency_df is not None and not currency_df.empty:
            last_rates = currency_df.iloc[-1]
            # Map standard codes to Yahoo pairs
            # USD -> USDPLN=X
            if 'USDPLN=X' in last_rates: rate_map['USD'] = float(last_rates['USDPLN=X'])
            if 'EURPLN=X' in last_rates: rate_map['EUR'] = float(last_rates['EURPLN=X'])
            if 'GBPPLN=X' in last_rates: rate_map['GBP'] = float(last_rates['GBPPLN=X'])
            # Add others if available or needed (e.g. SEK, CAD usually not default in that file but logic is extensible)

        candidates_data = []
        price_timestamp = None  # Track timestamp of price data
        
        # If intraday fetch failed, fallback to daily prices
        if not intraday_prices:
            print("Warning: Intraday prices not available, falling back to daily prices")
            general_prices = load_data(DATA_FILE)
            
            if general_prices is not None and not general_prices.empty:
                last_prices = general_prices.iloc[-1]
                price_timestamp = general_prices.index[-1].strftime('%Y-%m-%d')
                is_multi = isinstance(general_prices.columns, pd.MultiIndex)
                
                for t in all_tickers:
                    price = 0.0
                    if is_multi:
                        if (t, 'Close') in last_prices.index:
                             price = float(last_prices[(t, 'Close')])
                        elif t in last_prices.index: 
                             try:
                                 price = float(last_prices[t]['Close']) 
                             except:
                                 pass
                    else:
                        if t in last_prices.index:
                            price = float(last_prices[t])
                        elif 'Close' in last_prices.index: 
                             price = float(last_prices['Close'])

                    curr = infer_currency(t)
                    rate = rate_map.get(curr, 1.0) # Default to 1.0 if not found (or user edit)
                    
                    # Special handling for GBP (LSE stocks usually in pence)
                    if curr == 'GBP':
                        price = price / 100.0
                    
                    candidates_data.append({
                        "ticker": t,
                        "price": price,
                        "currency": curr,
                        "rate": rate
                    })
        else:
            # Use intraday prices
            for t in all_tickers:
                if t in intraday_prices:
                    price = intraday_prices[t]['price']
                    if price_timestamp is None:
                        price_timestamp = intraday_prices[t]['timestamp']
                else:
                    price = 0.0
                
                curr = infer_currency(t)
                rate = rate_map.get(curr, 1.0)
                
                # Special handling for GBP (LSE stocks usually in pence)
                if curr == 'GBP':
                    price = price / 100.0
                
                candidates_data.append({
                    "ticker": t,
                    "price": price,
                    "currency": curr,
                    "rate": rate
                })

        # Recalculate accurate total_portfolio_value using the latest prices we just fetched
        correct_holdings_value = 0.0
        for cand in candidates_data:
            t = cand['ticker']
            if t in current_holdings:
                qty = current_holdings[t]
                price = cand['price']
                rate = cand['rate']
                correct_holdings_value += (qty * price * rate)
                
        accurate_total_portfolio_value = current_cash + correct_holdings_value

        return {
            "total_portfolio_value": accurate_total_portfolio_value,
            "cash": current_cash,
            "holdings": current_holdings,
            "candidates": candidates_data,
            "latest_date": latest_record['date'],
            "price_timestamp": price_timestamp,  # Add timestamp info
            "is_intraday": bool(intraday_prices)  # Flag to indicate if intraday prices were used
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

from app.backtester import run_backtest, calculate_metrics, calculate_fast_metrics
from app.strategies import RandomSelectionStrategy, MomentumStrategy, ScoringStrategy
import pandas as pd

class BacktestRequest(BaseModel):
    n_tickers: int
    rebalance_period: int
    rebalance_period_unit: str # 'days', 'weeks', 'months'
    initial_capital: float
    start_date: str
    end_date: str
    stop_loss_pct: Optional[float] = None # Optional Stop Loss percentage (e.g., 0.10 for 10%)
    smart_stop_loss: bool = False # If True, only sell if not in top tickers
    transaction_fee_enabled: bool = False
    transaction_fee_type: str = 'percentage' # 'percentage' or 'fixed'
    transaction_fee_value: float = 0.0
    capital_gains_tax_enabled: bool = False
    capital_gains_tax_pct: float = 0.0
    margin_enabled: bool = True
    strategy: str = 'scoring' # 'random', 'momentum', 'scoring'
    sizing_method: str = 'equal' # 'equal', 'var'
    momentum_lookback_days: int = 30 # Lookback period for momentum strategy
    filter_negative_momentum: bool = False # If True, skip tickers with negative momentum
    sma_period: int = -1
    sell_on_profit_enabled: bool = False
    sell_on_profit_threshold_pct: Optional[float] = None
    smart_sell_on_profit_enabled: bool = False
    smart_sell_on_profit_threshold_pct: Optional[float] = None
    smart_sell_on_profit_check_freq: int = 1 # Default to daily check
    market_regime_filter_enabled: bool = False
    market_regime_sma_period: int = 200
    rebalance_keep_position_enabled: bool = False
    rebalance_keep_profit_months: int = 0
    rebalance_keep_profit_pct: float = 1.0
    rebalance_keep_max_months: int = 5

@app.post("/api/backtest")
def run_backtest_endpoint(request: BacktestRequest):
    # Ensure we load from CSV for backtest as requested
    df = load_data()
    if df is None:
        raise HTTPException(status_code=404, detail="No data found. Please download data first.")
    
    if request.strategy == 'random':
        strategy = RandomSelectionStrategy(request.n_tickers, request.rebalance_period, request.rebalance_period_unit)
    elif request.strategy == 'momentum' or request.strategy == 'momentum_smart_tp':
        strategy = MomentumStrategy(request.n_tickers, request.rebalance_period, request.rebalance_period_unit, df, request.momentum_lookback_days, request.filter_negative_momentum, request.sma_period)
    elif request.strategy == 'scoring':
        strategy = ScoringStrategy(request.n_tickers, request.rebalance_period, request.rebalance_period_unit, df)
    else:
        # Default to scoring if unknown
        strategy = ScoringStrategy(request.n_tickers, request.rebalance_period, request.rebalance_period_unit, df)
    
    try:
        # Fetch ticker groups for the backtest
        from app.db_tickers import get_all_ticker_groups
        ticker_groups = get_all_ticker_groups()
        
        # Coverage check
        if not ticker_groups:
             raise HTTPException(status_code=400, detail="No ticker groups defined. Please add ticker groups first.")
        
        # Sort by valid_from to check coverage
        sorted_groups = sorted(ticker_groups, key=lambda x: x['valid_from'])
        simulation_start = request.start_date
        simulation_end = request.end_date
        
        # Check if first group starts before or at simulation start
        if sorted_groups[0]['valid_from'] > simulation_start:
             raise HTTPException(status_code=400, detail=f"No ticker group data for the period before {sorted_groups[0]['valid_from']}. Please adjust start date or add earlier ticker group.")

        portfolio = run_backtest(
            strategy, 
            df, 
            request.initial_capital, 
            request.start_date, 
            request.end_date,
            request.stop_loss_pct,
            request.smart_stop_loss,
            request.transaction_fee_enabled,
            request.transaction_fee_type,
            request.transaction_fee_value,
            request.capital_gains_tax_enabled,
            request.capital_gains_tax_pct,
            request.margin_enabled,
            sizing_method=request.sizing_method,
            sell_on_profit_enabled=request.sell_on_profit_enabled,
            sell_on_profit_threshold_pct=request.sell_on_profit_threshold_pct,
            smart_sell_on_profit_enabled=request.smart_sell_on_profit_enabled or request.strategy == 'momentum_smart_tp',
            smart_sell_on_profit_threshold_pct=request.smart_sell_on_profit_threshold_pct,
            smart_sell_on_profit_check_freq=request.smart_sell_on_profit_check_freq,
            ticker_groups=ticker_groups,
            market_regime_filter_enabled=request.market_regime_filter_enabled,
            market_regime_sma_period=request.market_regime_sma_period,
            rebalance_keep_position_enabled=request.rebalance_keep_position_enabled,
            rebalance_keep_profit_months=request.rebalance_keep_profit_months,
            rebalance_keep_profit_pct=request.rebalance_keep_profit_pct,
            rebalance_keep_max_months=request.rebalance_keep_max_months
        )
        metrics = calculate_metrics(portfolio)
        return metrics
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

class OptimizationRangeRequest(BaseModel):
    min: float
    max: float
    step: float

class DateRangeItem(BaseModel):
    start_date: str
    end_date: str
    label: Optional[str] = None

class OptimizationRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    date_ranges: Optional[List[DateRangeItem]] = None
    brokers: List[str]  # ['bossa', 'interactive_brokers']
    n_tickers_range: OptimizationRangeRequest
    stop_loss_range: Optional[OptimizationRangeRequest] = None
    rebalance_period_range: OptimizationRangeRequest  # In months
    momentum_lookback_range: OptimizationRangeRequest  # In days
    filter_negative_momentum: List[bool] = [False] # Default to False if not provided
    sma_period_range: Optional[OptimizationRangeRequest] = None # Optional, defaults to -1 if not provided
    margin_enabled: bool
    strategies: List[str]  # ['scoring', 'momentum']
    sizing_methods: List[str]  # ['equal', 'var']
    rebalance_keep_position_enabled: bool = False
    rebalance_keep_profit_months_range: Optional[OptimizationRangeRequest] = None
    rebalance_keep_profit_pct_range: Optional[OptimizationRangeRequest] = None
    rebalance_keep_max_months_range: Optional[OptimizationRangeRequest] = None


@app.post("/api/optimize")
def run_optimization_endpoint(request: OptimizationRequest):
    df = load_data()
    if df is None:
        raise HTTPException(status_code=404, detail="No data found. Please download data first.")
    
    # Always use ticker groups from database (same as /api/backtest)
    from app.db_tickers import get_all_ticker_groups
    ticker_groups = get_all_ticker_groups()
    if not ticker_groups:
         print("Warning: no ticker groups found.")
    
    # Broker presets
    broker_configs = {
        'bossa': {
            'transaction_fee_enabled': True,
            'transaction_fee_type': 'percentage',
            'transaction_fee_value': 0.29,
            'capital_gains_tax_enabled': False,
            'capital_gains_tax_pct': 0.0
        },
        'interactive_brokers': {
            'transaction_fee_enabled': True,
            'transaction_fee_type': 'fixed',
            'transaction_fee_value': 1.0,
            'capital_gains_tax_enabled': True,
            'capital_gains_tax_pct': 19.0
        }
    }
    
    # Generate parameter combinations
    import numpy as np
    
    # Number of tickers range
    n_tickers_values = list(range(
        int(request.n_tickers_range.min),
        int(request.n_tickers_range.max) + 1,
        int(request.n_tickers_range.step)
    ))
    
    # Rebalance period range (in months)
    rebalance_period_values = list(range(
        int(request.rebalance_period_range.min),
        int(request.rebalance_period_range.max) + 1,
        int(request.rebalance_period_range.step)
    ))
    
    # Momentum lookback range (in days)
    momentum_lookback_values = list(range(
        int(request.momentum_lookback_range.min),
        int(request.momentum_lookback_range.max) + 1,
        int(request.momentum_lookback_range.step)
    ))
    
    # Stop loss range (optional)
    if request.stop_loss_range:
        stop_loss_values = list(np.arange(
            request.stop_loss_range.min,
            request.stop_loss_range.max + request.stop_loss_range.step,
            request.stop_loss_range.step
        ))
        stop_loss_values = [round(v, 2) for v in stop_loss_values]
    else:
        stop_loss_values = [None]
        
    # SMA Period range (optional)
    if request.sma_period_range:
        sma_period_values = list(range(
            int(request.sma_period_range.min),
            int(request.sma_period_range.max) + 1,
            int(request.sma_period_range.step)
        ))
    else:
        sma_period_values = [-1]
    
    # Keep Profitable Positions ranges (optional)
    if request.rebalance_keep_position_enabled:
        pm_range = request.rebalance_keep_profit_months_range
        pp_range = request.rebalance_keep_profit_pct_range
        mm_range = request.rebalance_keep_max_months_range

        keep_profit_months_values = list(range(
            int(pm_range.min), int(pm_range.max) + 1, int(pm_range.step)
        )) if pm_range else [0]

        if pp_range:
            keep_profit_pct_values = []
            v = float(pp_range.min)
            step = float(pp_range.step)
            while v <= float(pp_range.max) + 1e-9:
                keep_profit_pct_values.append(round(v, 2))
                v += step
        else:
            keep_profit_pct_values = [1.0]

        keep_max_months_values = list(range(
            int(mm_range.min), int(mm_range.max) + 1, int(mm_range.step)
        )) if mm_range else [5]

        keep_position_combinations = [
            (True, pm, pp, mm)
            for pm in keep_profit_months_values
            for pp in keep_profit_pct_values
            for mm in keep_max_months_values
        ]
    else:
        keep_position_combinations = [(False, 0, 1.0, 5)]

    # Resolve effective date ranges
    if request.date_ranges and len(request.date_ranges) > 0:
        effective_date_ranges = []
        for idx, dr in enumerate(request.date_ranges):
            if not dr.start_date or not dr.end_date or dr.start_date >= dr.end_date:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid date range #{idx + 1}: start_date ({dr.start_date}) must be before end_date ({dr.end_date})."
                )
            effective_date_ranges.append(DateRangeItem(
                start_date=dr.start_date,
                end_date=dr.end_date,
                label=(dr.label.strip() if dr.label and dr.label.strip() else f"{dr.start_date} → {dr.end_date}")
            ))
    elif request.start_date and request.end_date:
        if request.start_date >= request.end_date:
            raise HTTPException(status_code=400, detail="start_date must be before end_date.")
        effective_date_ranges = [DateRangeItem(
            start_date=request.start_date,
            end_date=request.end_date,
            label=f"{request.start_date} → {request.end_date}"
        )]
    else:
        raise HTTPException(status_code=400, detail="At least one date range (or start_date and end_date) must be provided.")

    # Generate all combinations
    results = []
    aggregated_results = []
    strategy_sub_combinations = 0
    for strategy_name in request.strategies:
        if strategy_name == 'momentum':
            strategy_sub_combinations += (
                len(momentum_lookback_values) *
                len(request.filter_negative_momentum) *
                len(sma_period_values)
            )
        else:
            strategy_sub_combinations += 1

    total_combinations = (
        len(request.brokers) *
        len(n_tickers_values) *
        len(rebalance_period_values) *
        len(stop_loss_values) *
        len(request.sizing_methods) *
        strategy_sub_combinations *
        len(keep_position_combinations) *
        len(effective_date_ranges)
    )
    
    # Initialize progress tracker - removed

    
    current_test = 0
    last_progress_update = 0

    # Pre-extract Close prices once for the entire optimization run
    if isinstance(df.columns, pd.MultiIndex):
        try:
            precomputed_close_prices = df.xs('Close', level=1, axis=1)
        except KeyError:
            try:
                precomputed_close_prices = df['Close']
            except KeyError:
                precomputed_close_prices = df
    else:
        precomputed_close_prices = df

    scoring_close_prices = precomputed_close_prices.ffill() if 'scoring' in request.strategies else None

    # Precompute S&P 500 benchmark metrics once per date range.
    # Prefer ^SP500TR (Total Return, includes dividends) if present with valid data; otherwise fall back to ^GSPC.
    def _compute_benchmark_for_ticker(ticker: str) -> Optional[Dict[tuple, Dict[str, float]]]:
        if ticker not in precomputed_close_prices.columns:
            return None
        col = precomputed_close_prices[ticker]
        metrics_map: Dict[tuple, Dict[str, float]] = {}
        for dr in effective_date_ranges:
            series = col.loc[dr.start_date:dr.end_date].dropna()
            if len(series) < 2:
                return None
            start_val = float(series.iloc[0])
            end_val = float(series.iloc[-1])
            if start_val <= 0 or pd.isna(start_val) or pd.isna(end_val):
                return None
            total_ret = (end_val - start_val) / start_val
            days = (series.index[-1] - series.index[0]).days
            years = days / 365.25
            cagr_val = ((end_val / start_val) ** (1 / years) - 1) if years > 0 else 0.0
            metrics_map[(dr.start_date, dr.end_date)] = {
                'cagr': float(cagr_val),
                'total_return': float(total_ret),
            }
        return metrics_map

    benchmark_ticker: Optional[str] = None
    benchmark_by_range: Dict[tuple, Dict[str, float]] = {}
    for candidate_ticker in ('^SP500TR', '^GSPC'):
        computed = _compute_benchmark_for_ticker(candidate_ticker)
        if computed is not None:
            benchmark_ticker = candidate_ticker
            benchmark_by_range = computed
            break

    # Fallback: if neither ticker covered ALL ranges, still compute partial coverage for ^SP500TR or ^GSPC
    if benchmark_ticker is None:
        for candidate_ticker in ('^SP500TR', '^GSPC'):
            if candidate_ticker in precomputed_close_prices.columns:
                col = precomputed_close_prices[candidate_ticker]
                partial_map: Dict[tuple, Dict[str, float]] = {}
                for dr in effective_date_ranges:
                    series = col.loc[dr.start_date:dr.end_date].dropna()
                    if len(series) >= 2:
                        start_val = float(series.iloc[0])
                        end_val = float(series.iloc[-1])
                        if start_val > 0 and not pd.isna(start_val) and not pd.isna(end_val):
                            total_ret = (end_val - start_val) / start_val
                            days = (series.index[-1] - series.index[0]).days
                            years = days / 365.25
                            cagr_val = ((end_val / start_val) ** (1 / years) - 1) if years > 0 else 0.0
                            partial_map[(dr.start_date, dr.end_date)] = {
                                'cagr': float(cagr_val),
                                'total_return': float(total_ret),
                            }
                if partial_map:
                    benchmark_ticker = candidate_ticker
                    benchmark_by_range = partial_map
                    break

    # Shared caches across all parameter combinations:
    # - ranking_caches[(strategy_name, lookback_days, filter_neg_mom, sma_period)] -> {(date, tickers): full_sorted_ranking}
    # - var_cache[(date, ticker)] -> float | None
    ranking_caches: Dict[Any, Dict[Any, Any]] = {}
    var_cache: Dict[Any, Any] = {}
    
    try:
        for broker in request.brokers:
            broker_config = broker_configs[broker]
            
            for n_tickers in n_tickers_values:
                for rebalance_period in rebalance_period_values:
                    for stop_loss_pct in stop_loss_values:
                        for strategy_name in request.strategies:
                            for sizing_method in request.sizing_methods:
                                # For momentum, iterate over lookback values and filter options
                                lookback_values = momentum_lookback_values if strategy_name == 'momentum' else [30]
                                filter_values = request.filter_negative_momentum if strategy_name == 'momentum' else [False]
                                sma_values = sma_period_values if strategy_name == 'momentum' else [-1]
                                
                                for lookback_days in lookback_values:
                                    for filter_neg_mom in filter_values:
                                        for sma_period in sma_values:
                                            ranking_key = (strategy_name, lookback_days, filter_neg_mom, sma_period)
                                            ranking_cache = ranking_caches.setdefault(ranking_key, {})

                                            for keep_enabled, keep_profit_months, keep_profit_pct, keep_max_months in keep_position_combinations:
                                                # Create strategy once per parameter combination
                                                if strategy_name == 'momentum':
                                                    strategy = MomentumStrategy(
                                                        n_tickers,
                                                        rebalance_period,
                                                        'months',
                                                        df,
                                                        lookback_days,
                                                        filter_neg_mom,
                                                        sma_period,
                                                        verbose=False,
                                                        ranking_cache=ranking_cache,
                                                        precomputed_close_prices=precomputed_close_prices,
                                                    )
                                                elif strategy_name == 'scoring':
                                                    strategy = ScoringStrategy(
                                                        n_tickers,
                                                        rebalance_period,
                                                        'months',
                                                        df,
                                                        verbose=False,
                                                        ranking_cache=ranking_cache,
                                                        precomputed_close_prices=scoring_close_prices,
                                                    )
                                                else:
                                                    continue

                                                combo_runs = []
                                                for dr in effective_date_ranges:
                                                    current_test += 1
                                                    
                                                    # Run backtest
                                                    try:
                                                        portfolio = run_backtest(
                                                            strategy,
                                                            df,
                                                            10000,  # Fixed initial capital
                                                            dr.start_date,
                                                            dr.end_date,
                                                            stop_loss_pct / 100 if stop_loss_pct else None,
                                                            False,  # smart_stop_loss
                                                            broker_config['transaction_fee_enabled'],
                                                            broker_config['transaction_fee_type'],
                                                            broker_config['transaction_fee_value'],
                                                            broker_config['capital_gains_tax_enabled'],
                                                            broker_config['capital_gains_tax_pct'],
                                                            request.margin_enabled,
                                                            sizing_method,
                                                            ticker_groups=ticker_groups,
                                                            rebalance_keep_position_enabled=keep_enabled,
                                                            rebalance_keep_profit_months=keep_profit_months,
                                                            rebalance_keep_profit_pct=keep_profit_pct,
                                                            rebalance_keep_max_months=keep_max_months,
                                                            verbose=False,
                                                            record_rebalance_history=False,
                                                            precomputed_close_prices=precomputed_close_prices,
                                                            var_cache=var_cache,
                                                        )
                                                        
                                                        metrics = calculate_fast_metrics(portfolio)
                                                        
                                                        bm = benchmark_by_range.get((dr.start_date, dr.end_date))
                                                        sp500_cagr = bm['cagr'] if bm is not None else None
                                                        sp500_total_return = bm['total_return'] if bm is not None else None
                                                        run_cagr = metrics.get('cagr', 0)
                                                        run_total_return = metrics.get('total_return', 0)
                                                        vs_sp500_cagr = (run_cagr - sp500_cagr) if sp500_cagr is not None else None
                                                        vs_sp500_total_return = (run_total_return - sp500_total_return) if sp500_total_return is not None else None

                                                        # Store result with parameters
                                                        result = {
                                                            'test_number': current_test,
                                                            'start_date': dr.start_date,
                                                            'end_date': dr.end_date,
                                                            'date_range_label': dr.label,
                                                            'broker': broker,
                                                            'n_tickers': n_tickers,
                                                            'rebalance_period': rebalance_period,
                                                            'stop_loss_pct': stop_loss_pct,
                                                            'strategy': strategy_name,
                                                            'sizing_method': sizing_method,
                                                            'margin_enabled': request.margin_enabled,
                                                            'rebalance_keep_position_enabled': keep_enabled,
                                                            'cagr': run_cagr,
                                                            'max_drawdown': metrics.get('max_drawdown', 0),
                                                            'final_value': metrics.get('final_value', 0),
                                                            'total_return': run_total_return,
                                                            'sp500_cagr': sp500_cagr,
                                                            'sp500_total_return': sp500_total_return,
                                                            'vs_sp500_cagr': vs_sp500_cagr,
                                                            'vs_sp500_total_return': vs_sp500_total_return,
                                                        }
                                                        
                                                        if keep_enabled:
                                                            result['rebalance_keep_profit_months'] = keep_profit_months
                                                            result['rebalance_keep_profit_pct'] = keep_profit_pct
                                                            result['rebalance_keep_max_months'] = keep_max_months
                                                        
                                                        # Add momentum specific params
                                                        if strategy_name == 'momentum':
                                                            result['momentum_lookback_days'] = lookback_days
                                                            result['filter_negative_momentum'] = filter_neg_mom
                                                            result['sma_period'] = sma_period
                                                        
                                                        results.append(result)
                                                        combo_runs.append(result)
                                                    except Exception as e:
                                                        import traceback
                                                        print(f"Error in test {current_test} ({dr.start_date}..{dr.end_date}): {e}")
                                                        traceback.print_exc()
                                                        # Continue with next combination
                                                        continue

                                                if combo_runs:
                                                    cagrs = [r['cagr'] for r in combo_runs]
                                                    dds = [r['max_drawdown'] for r in combo_runs]
                                                    final_vals = [r['final_value'] for r in combo_runs]
                                                    positive_count = sum(1 for c in cagrs if c > 0)
                                                    sp500_cagrs = [r['sp500_cagr'] for r in combo_runs if r.get('sp500_cagr') is not None]
                                                    vs_sp500_cagrs = [r['vs_sp500_cagr'] for r in combo_runs if r.get('vs_sp500_cagr') is not None]
                                                    beat_sp500_count = sum(1 for v in vs_sp500_cagrs if v > 0) if vs_sp500_cagrs else None

                                                    agg = {
                                                        'broker': broker,
                                                        'n_tickers': n_tickers,
                                                        'rebalance_period': rebalance_period,
                                                        'stop_loss_pct': stop_loss_pct,
                                                        'strategy': strategy_name,
                                                        'sizing_method': sizing_method,
                                                        'margin_enabled': request.margin_enabled,
                                                        'rebalance_keep_position_enabled': keep_enabled,
                                                        'periods_completed': len(combo_runs),
                                                        'periods_total': len(effective_date_ranges),
                                                        'avg_cagr': float(np.mean(cagrs)),
                                                        'median_cagr': float(np.median(cagrs)),
                                                        'min_cagr': float(np.min(cagrs)),
                                                        'max_cagr': float(np.max(cagrs)),
                                                        'std_cagr': float(np.std(cagrs)),
                                                        'avg_max_drawdown': float(np.mean(dds)),
                                                        'worst_max_drawdown': float(np.min(dds)),
                                                        'avg_final_value': float(np.mean(final_vals)),
                                                        'positive_periods': positive_count,
                                                        'win_rate': positive_count / len(combo_runs),
                                                        'sp500_avg_cagr': float(np.mean(sp500_cagrs)) if sp500_cagrs else None,
                                                        'avg_vs_sp500_cagr': float(np.mean(vs_sp500_cagrs)) if vs_sp500_cagrs else None,
                                                        'beat_sp500_periods': beat_sp500_count,
                                                        'beat_sp500_rate': (beat_sp500_count / len(vs_sp500_cagrs)) if vs_sp500_cagrs else None,
                                                        'runs': combo_runs
                                                    }

                                                    if keep_enabled:
                                                        agg['rebalance_keep_profit_months'] = keep_profit_months
                                                        agg['rebalance_keep_profit_pct'] = keep_profit_pct
                                                        agg['rebalance_keep_max_months'] = keep_max_months

                                                    if strategy_name == 'momentum':
                                                        agg['momentum_lookback_days'] = lookback_days
                                                        agg['filter_negative_momentum'] = filter_neg_mom
                                                        agg['sma_period'] = sma_period

                                                    aggregated_results.append(agg)
        
        # Sort flat results by CAGR and Max Drawdown (descending)
        results.sort(key=lambda x: (-x['cagr'], -x['max_drawdown']))
        # Sort aggregated results by Avg CAGR (descending) and Worst Max Drawdown (least severe first)
        aggregated_results.sort(key=lambda x: (-x['avg_cagr'], -x['worst_max_drawdown']))

        return {
            'total_tests': total_combinations,
            'completed_tests': len(results),
            'benchmark_ticker': benchmark_ticker,
            'date_ranges': [
                {
                    'start_date': dr.start_date,
                    'end_date': dr.end_date,
                    'label': dr.label,
                    'sp500_cagr': benchmark_by_range.get((dr.start_date, dr.end_date), {}).get('cagr'),
                    'sp500_total_return': benchmark_by_range.get((dr.start_date, dr.end_date), {}).get('total_return'),
                }
                for dr in effective_date_ranges
            ],
            'results': results,
            'aggregated_results': aggregated_results
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

OPTIMIZATION_RESULTS_DIR = os.getenv("OPTIMIZATION_RESULTS_DIR", "/home/mpaton/Projects/my/backTesterPython/backTesterPython/optimization_results")

class SaveOptimizationResultsRequest(BaseModel):
    params: OptimizationRequest
    results: Any

@app.post("/api/save_optimization_results")
async def save_optimization_results(request: SaveOptimizationResultsRequest):
    try:
        if not os.path.exists(OPTIMIZATION_RESULTS_DIR):
            os.makedirs(OPTIMIZATION_RESULTS_DIR)
            
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        filename = f"optimization_results_{timestamp}.txt"
        filepath = os.path.join(OPTIMIZATION_RESULTS_DIR, filename)
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"Optimization Results - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 50 + "\n\n")
            
            f.write("Parameters:\n")
            f.write("-" * 20 + "\n")
            if request.params.date_ranges and len(request.params.date_ranges) > 0:
                f.write(f"Date Ranges ({len(request.params.date_ranges)}):\n")
                for idx, dr in enumerate(request.params.date_ranges, 1):
                    label_part = f" [{dr.label}]" if dr.label else ""
                    f.write(f"  {idx}. {dr.start_date} -> {dr.end_date}{label_part}\n")
            else:
                f.write(f"Start Date: {request.params.start_date}\n")
                f.write(f"End Date: {request.params.end_date}\n")
            f.write(f"Brokers: {', '.join(request.params.brokers)}\n")
            f.write(f"Strategies: {', '.join(request.params.strategies)}\n")
            f.write(f"Sizing Methods: {', '.join(request.params.sizing_methods)}\n")
            f.write(f"Margin Enabled: {request.params.margin_enabled}\n")
            f.write(f"Filter Negative Momentum: {request.params.filter_negative_momentum}\n")
            
            f.write("\nRanges:\n")
            f.write(f"N Tickers: {request.params.n_tickers_range}\n")
            f.write(f"Rebalance Period: {request.params.rebalance_period_range}\n")
            f.write(f"Momentum Lookback: {request.params.momentum_lookback_range}\n")
            if request.params.stop_loss_range:
                f.write(f"Stop Loss: {request.params.stop_loss_range}\n")
            if request.params.rebalance_keep_position_enabled:
                f.write(f"Keep Profitable Positions: Period={request.params.rebalance_keep_profit_months_range}, MinProfit%={request.params.rebalance_keep_profit_pct_range}, MaxExt={request.params.rebalance_keep_max_months_range}\n")
            
            if isinstance(request.results, dict):
                results_list = request.results.get('results', [])
                agg_list = request.results.get('aggregated_results', [])
                date_ranges_res = request.results.get('date_ranges', [])
                benchmark_ticker_res = request.results.get('benchmark_ticker')
            elif isinstance(request.results, list):
                results_list = request.results
                agg_list = []
                date_ranges_res = []
                benchmark_ticker_res = None
            else:
                results_list = []
                agg_list = []
                date_ranges_res = []
                benchmark_ticker_res = None

            if benchmark_ticker_res:
                f.write(f"Benchmark: {benchmark_ticker_res}\n")

            def _fmt_pct(val, signed=False):
                if val is None:
                    return "-"
                return f"{val*100:+.2f}%" if signed else f"{val*100:.2f}%"

            if agg_list and len(date_ranges_res) > 1:
                f.write("\n" + "=" * 50 + "\n\n")
                f.write("Aggregated Results (Sorted by Avg CAGR, Top 300):\n")
                f.write("-" * 20 + "\n")
                agg_headers = ["#", "Broker", "N Tickers", "Rebalance", "Lookback", "Filter Neg Mom", "Stop Loss", "Strategy", "Sizing", "Periods", "Avg CAGR", "SP500 CAGR", "vs SP500", "Median CAGR", "Min CAGR", "Worst DD", "Win Rate"]
                agg_header_str = " | ".join(agg_headers)
                f.write(agg_header_str + "\n")
                f.write("-" * len(agg_header_str) + "\n")
                for idx, agg in enumerate(agg_list[:300], 1):
                    row = [
                        str(idx),
                        str(agg.get('broker', '')),
                        str(agg.get('n_tickers', '')),
                        str(agg.get('rebalance_period', '')),
                        str(agg.get('momentum_lookback_days', '-')),
                        'Yes' if agg.get('filter_negative_momentum') else 'No' if agg.get('filter_negative_momentum') is False else '-',
                        f"{agg.get('stop_loss_pct')}%" if agg.get('stop_loss_pct') else '-',
                        str(agg.get('strategy', '')),
                        str(agg.get('sizing_method', '')),
                        f"{agg.get('periods_completed', 0)}/{agg.get('periods_total', 0)}",
                        f"{agg.get('avg_cagr', 0)*100:.2f}%",
                        _fmt_pct(agg.get('sp500_avg_cagr')),
                        _fmt_pct(agg.get('avg_vs_sp500_cagr'), signed=True),
                        f"{agg.get('median_cagr', 0)*100:.2f}%",
                        f"{agg.get('min_cagr', 0)*100:.2f}%",
                        f"{agg.get('worst_max_drawdown', 0)*100:.2f}%",
                        f"{agg.get('win_rate', 0)*100:.0f}%"
                    ]
                    f.write(" | ".join(row) + "\n")

            f.write("\n" + "=" * 50 + "\n\n")
            f.write("Top 300 Results:\n")
            f.write("-" * 20 + "\n")
            
            # Header
            headers = ["#", "Date Range", "Broker", "N Tickers", "Rebalance", "Lookback", "Filter Neg Mom", "Stop Loss", "Strategy", "Sizing", "CAGR", "SP500 CAGR", "vs SP500", "Max DD", "Final Value"]
            header_str = " | ".join(headers)
            f.write(header_str + "\n")
            f.write("-" * len(header_str) + "\n")
            
            for res in results_list[:300]:
                dr_label = res.get('date_range_label') or (f"{res.get('start_date', '')} -> {res.get('end_date', '')}" if res.get('start_date') else '-')
                row = [
                    str(res.get('test_number', '')),
                    str(dr_label),
                    str(res.get('broker', '')),
                    str(res.get('n_tickers', '')),
                    str(res.get('rebalance_period', '')),
                    str(res.get('momentum_lookback_days', '-')),
                    'Yes' if res.get('filter_negative_momentum') else 'No' if res.get('filter_negative_momentum') is False else '-',
                    f"{res.get('stop_loss_pct')}%" if res.get('stop_loss_pct') else '-',
                    str(res.get('strategy', '')),
                    str(res.get('sizing_method', '')),
                    f"{res.get('cagr', 0)*100:.2f}%",
                    _fmt_pct(res.get('sp500_cagr')),
                    _fmt_pct(res.get('vs_sp500_cagr'), signed=True),
                    f"{res.get('max_drawdown', 0)*100:.2f}%",
                    f"${res.get('final_value', 0):.2f}"
                ]
                f.write(" | ".join(row) + "\n")
            
            # Add JSON footer for easy re-loading
            f.write("\n" + "=" * 80 + "\n")
            f.write("# JSON DATA (for re-loading results)\n")
            f.write("=" * 80 + "\n")
            f.write(json.dumps(request.results, indent=2))
            f.write("\n")
        
        return {"message": "Results saved successfully", "filename": filename, "path": filepath}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

class SimulationRequest(BaseModel):
    tickers: List[str]
    start_date: str
    end_date: str

@app.get("/api/simulation/tickers")
def get_simulation_tickers():
    try:
        all_tickers = set()
        
        # Try general stock prices
        try:
            df = load_data()
            if df is not None and not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    all_tickers.update(df.columns.get_level_values(0).unique())
                else:
                    all_tickers.update(df.columns)
        except Exception as e:
            print(f"Error loading general data: {e}")
        
        # Try portfolio stock prices
        try:
            pdf = load_data(filename=PORTFOLIO_DATA_FILE)
            if pdf is not None and not pdf.empty:
                if isinstance(pdf.columns, pd.MultiIndex):
                    all_tickers.update(pdf.columns.get_level_values(0).unique())
                else:
                    all_tickers.update(pdf.columns)
        except Exception as e:
            print(f"Error loading portfolio data: {e}")
                
        # Clean up
        result = [t for t in all_tickers if t and t != 'Date' and not pd.isna(t)]
        final_list = sorted(list(set(result)))
        print(f"Simulation tickers found: {len(final_list)}")
        return final_list
    except Exception as e:
        print(f"Error getting simulation tickers: {e}")
        return []

@app.post("/api/simulation/run")
def run_simulation(request: SimulationRequest):
    try:
        df_general = load_data()
        df_portfolio = load_data(filename=PORTFOLIO_DATA_FILE)
        
        df = None
        if df_general is not None and not df_general.empty and df_portfolio is not None and not df_portfolio.empty:
             df = pd.concat([df_general, df_portfolio], axis=1)
             df = df.loc[:, ~df.columns.duplicated()]
        elif df_general is not None and not df_general.empty:
             df = df_general
        elif df_portfolio is not None and not df_portfolio.empty:
             df = df_portfolio
             
        if df is None:
            raise HTTPException(status_code=404, detail="No data found. Please download data first.")
        
        start_dt = pd.to_datetime(request.start_date)
        end_dt = pd.to_datetime(request.end_date)
        
        # Filter dates within range
        available_dates = df.index[(df.index >= start_dt) & (df.index <= end_dt)]
        if available_dates.empty:
             raise HTTPException(status_code=400, detail="No data available for the selected date range.")
             
        actual_start_date = available_dates[0]
        actual_end_date = available_dates[-1]
        
        results = []
        initial_capital = 10000.0
        
        if not request.tickers:
            return {"error": "No tickers provided"}
            
        allocation_per_ticker = initial_capital / len(request.tickers)
        total_final_value = 0.0
        
        is_multi = isinstance(df.columns, pd.MultiIndex)
        
        for ticker in request.tickers:
            try:
                if is_multi:
                    # Check if ticker exists
                    if ticker not in df.columns.get_level_values(0):
                         results.append({"ticker": ticker, "error": "Ticker not found in data"})
                         continue
                    price_start = float(df.loc[actual_start_date, (ticker, 'Close')])
                    price_end = float(df.loc[actual_end_date, (ticker, 'Close')])
                else:
                    if ticker not in df.columns:
                         results.append({"ticker": ticker, "error": "Ticker not found in data"})
                         continue
                    price_start = float(df.loc[actual_start_date, ticker])
                    price_end = float(df.loc[actual_end_date, ticker])
                
                if pd.isna(price_start) or pd.isna(price_end):
                     results.append({
                        "ticker": ticker,
                        "error": "Missing price data for selected dates"
                     })
                     continue
                     
                shares = allocation_per_ticker / price_start
                final_value = shares * price_end
                return_pct = (price_end - price_start) / price_start if price_start != 0 else 0
                
                results.append({
                    "ticker": ticker,
                    "price_start": price_start,
                    "price_end": price_end,
                    "shares": shares,
                    "initial_value": allocation_per_ticker,
                    "final_value": final_value,
                    "return_pct": return_pct
                })
                total_final_value += final_value
            except Exception as e:
                results.append({
                    "ticker": ticker,
                    "error": str(e)
                })
                
        total_return_pct = (total_final_value - initial_capital) / initial_capital
        
        return {
            "summary": {
                "initial_capital": initial_capital,
                "final_value": total_final_value,
                "total_return_pct": total_return_pct,
                "start_date": actual_start_date.strftime('%Y-%m-%d'),
                "end_date": actual_end_date.strftime('%Y-%m-%d')
            },
            "tickers": results
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8002, reload=True)
