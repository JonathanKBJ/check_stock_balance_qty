import oracledb
import os
import re

# --- ORACLE THICK MODE CONFIGURATION ---
ORACLE_CLIENT_PATH = None 

try:
    if ORACLE_CLIENT_PATH:
        oracledb.init_oracle_client(lib_dir=ORACLE_CLIENT_PATH)
    else:
        oracledb.init_oracle_client()
    print("Oracle Client initialized in Thick mode.")
except Exception as e:
    print(f"Notice: Thick mode initialization (Optional) skipped/failed. Error: {e}")
# ---------------------------------------

def get_connection_info():
    config = {}
    config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'connection.txt')
    with open(config_path, 'r') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                config[key] = value.strip("'")
    return config

def get_transaction_query():
    # Adjusted query: 
    # 1. Removed outer WHERE data_shop
    # 2. Replaced hardcoded barcodes with :barcode parameter
    # 3. Cleaned up redundant logic
    return """
    SELECT
        data_type,
        data_shop_id,
        data_shop,
        data_barcode,
        data_qty
    FROM
        (
        SELECT
            'Stock in' data_type,
            s.shop_id data_shop_id,
            sh.code data_shop,
            sd.barcode data_barcode,
            sd.qty data_qty,
            '1' data_seq,
            s.timestamp data_date
        FROM
            stock_in s
            INNER JOIN stockin_detail sd ON sd.stockin_id = s.id
            INNER JOIN shop sh ON sh.id = s.shop_id
        WHERE
            sd.barcode = :barcode
            AND sd.qty_yn ='Y'
        UNION ALL
        SELECT
            'SellTranfer' data_type,
            t.FROM_SHOP_ID data_shop_id,
            sh1.code data_shop,
            sd.barcode data_barcode,
            sd.qty *- 1 data_qty,
            '2' data_seq,
            s.system_date data_date
        FROM
            sell s
            INNER JOIN sell_detail sd ON sd.sell_id = s.id
            INNER JOIN TRANSFER t ON t.FOR_SELL_ID = s.id
            INNER JOIN shop sh ON sh.id = s.shop_id
            INNER JOIN shop sh1 ON sh1.id = t.FROM_SHOP_ID
        WHERE
            sd.barcode = :barcode
            AND sd.qty_yn ='Y'
        UNION ALL
        SELECT
            'SellNormal' data_type,
            s.shop_id data_shop_id,
            sh.code data_shop,
            sd.barcode data_barcode,
            sd.qty *- 1 data_qty,
            '2' data_seq,
            s.system_date data_date
        FROM
            sell s
            INNER JOIN sell_detail sd ON sd.sell_id = s.id
            LEFT JOIN TRANSFER t ON t.FOR_SELL_ID = s.id
            INNER JOIN shop sh ON sh.id = s.shop_id
        WHERE
            sd.barcode = :barcode
            AND t.id is null
            AND sd.qty_yn ='Y'
        UNION ALL
        SELECT
            'Return' data_type,
            s.shop_id data_shop_id,
            sh.code data_shop,
            sd.barcode data_barcode,
            sd.qty data_qty,
            '3' data_seq,
            s.return_date data_date
        FROM
            returnx s
            INNER JOIN returnx_detail sd ON sd.return_id = s.id
            INNER JOIN shop sh ON sh.id = s.shop_id
        WHERE
            sd.barcode = :barcode
            AND sd.qty_yn ='Y'
        UNION ALL
        SELECT
            'Transfer_IN' data_type,
            s.to_shop_id data_shop_id,
            sp.code data_shop,
            sd.barcode data_barcode,
            sd.qty data_qty,
            '4' data_seq,
            s.trans_date data_date
        FROM
            transfer s
            INNER JOIN transfer_detail sd ON sd.transfer_id = s.id
            INNER JOIN shop sp ON sp.id = s.to_shop_id
        WHERE
            sd.barcode = :barcode
            AND s.FOR_SELL_ID is NULL 
            AND sd.qty_yn ='Y'
        UNION ALL
        SELECT
            'Transfer_OUT' data_type,
            s.from_shop_id data_shop_id,
            sh.code data_shop,
            sd.barcode data_barcode,
            sd.qty *-1 data_qty,
            '5' data_seq,
            s.trans_date data_date
        FROM
            transfer s
            INNER JOIN transfer_detail sd ON sd.transfer_id = s.id
            INNER JOIN shop sh ON sh.id = s.from_shop_id
        WHERE
            sd.barcode = :barcode
            AND s.FOR_SELL_ID is NULL
            AND sd.qty_yn ='Y'
        ) a 
    ORDER BY
        data_date, data_seq
    """

def get_actual_stock_query():
    return """
    SELECT
        sh.code as data_shop,
        ss.SHOP_ID,
        ss.QTY
    FROM
        STOCK_SHOP ss
        INNER JOIN shop sh ON sh.id = ss.shop_id
    WHERE 
        ss.BARCODE = :barcode
        AND ss.QTY_YN = 'Y'
    """

def reconcile(barcode):
    config = get_connection_info()
    
    try:
        # Connect to Oracle
        # Note: Depending on environment, you might need to use thick mode or simple connection
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        cursor = conn.cursor()
        
        # 1. Fetch Transactions
        cursor.execute(get_transaction_query(), barcode=barcode)
        transactions = cursor.fetchall()
        
        # Process Transactions
        expected_stock = {} # {shop_id: {'name': name, 'qty': 0}}
        total_stock_in = 0
        
        for row in transactions:
            data_type, shop_id, shop_name, _, qty = row
            
            if data_type == 'Stock in':
                total_stock_in += qty
            
            if shop_id not in expected_stock:
                expected_stock[shop_id] = {'name': shop_name, 'qty': 0}
            
            expected_stock[shop_id]['qty'] += qty
            
        # 2. Fetch Actual Stock
        cursor.execute(get_actual_stock_query(), barcode=barcode)
        actual_rows = cursor.fetchall()
        actual_stock = {row[1]: row[2] for row in actual_rows} # {shop_id: qty}
        shop_names = {row[1]: row[0] for row in actual_rows}
        
        # 3. Reconcile
        print(f"--- Reconciliation Report for Barcode: {barcode} ---")
        print(f"Total Stock In (System-wide): {total_stock_in}")
        print("-" * 60)
        print(f"{'Shop Code':<15} | {'Expected':<10} | {'Actual':<10} | {'Diff':<10}")
        print("-" * 60)
        
        # Combine all shop IDs from both expected and actual
        all_shop_ids = set(expected_stock.keys()) | set(actual_stock.keys())
        
        mismatches = 0
        for s_id in sorted(all_shop_ids):
            name = expected_stock.get(s_id, {}).get('name') or shop_names.get(s_id, "Unknown")
            exp_qty = expected_stock.get(s_id, {}).get('qty', 0)
            act_qty = actual_stock.get(s_id, 0)
            diff = exp_qty - act_qty
            
            if diff != 0:
                mismatches += 1
                status = "MISMATCH"
            else:
                status = "MATCH"
                
            print(f"{name:<15} | {exp_qty:<10.2f} | {act_qty:<10.2f} | {diff:<10.2f} {'!!' if diff != 0 else ''}")
            
        print("-" * 60)
        if mismatches == 0:
            print("All shops are reconciled correctly!")
        else:
            print(f"Found {mismatches} shops with stock discrepancies.")
            
    except Exception as e:
        print(f"Error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python reconcile_stock.py <barcode>")
    else:
        reconcile(sys.argv[1])
