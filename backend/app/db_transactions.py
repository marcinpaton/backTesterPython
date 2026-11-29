"""
Database operations for transactions table.
"""
from typing import List, Dict, Any
import time
from app.supabase_client import supabase, TRANSACTIONS_TABLE


def get_all_transactions() -> List[Dict[str, Any]]:
    """
    Retrieves all transactions from Supabase.
    
    Returns:
        List of transaction dictionaries
    """
    try:
        start_time = time.time()
        response = supabase.table(TRANSACTIONS_TABLE)\
            .select("*")\
            .order("date", desc=True)\
            .execute()
        duration = time.time() - start_time
        print(f"DB Query: {TRANSACTIONS_TABLE} took {duration:.3f}s, rows: {len(response.data) if response.data else 0}")
        
        return response.data if response.data else []
    except Exception as e:
        print(f"Error fetching transactions: {e}")
        return []


def save_all_transactions(transactions: List[Dict[str, Any]]) -> bool:
    """
    Saves multiple transactions to Supabase.
    This will DELETE all existing transactions and insert the new list.
    This ensures that deletions are properly handled.
    
    Args:
        transactions: List of transaction dictionaries
        
    Returns:
        True if successful, False otherwise
    """
    try:
        # Step 1: Delete all existing transactions
        # Using a condition that's always true to delete all records
        supabase.table(TRANSACTIONS_TABLE).delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
        
        # Step 2: Insert new transactions if any
        if transactions:
            # Insert transactions in batches of 100
            batch_size = 100
            for i in range(0, len(transactions), batch_size):
                batch = transactions[i:i + batch_size]
                supabase.table(TRANSACTIONS_TABLE).insert(batch).execute()
        
        return True
    except Exception as e:
        print(f"Error saving transactions: {e}")
        import traceback
        traceback.print_exc()
        return False
