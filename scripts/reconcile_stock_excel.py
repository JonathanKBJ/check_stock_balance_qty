import oracledb
import pandas as pd
import os
from datetime import datetime

# --- ORACLE THICK MODE CONFIGURATION ---
# If you get DPY-3010 error, you must use Thick mode.
# 1. Download Oracle Instant Client
# 2. Provide the path to the extracted folder in lib_dir below
# 3. If it's already in your system PATH, you can leave lib_dir=None
ORACLE_CLIENT_PATH = None # Example: r"C:\instantclient_19_26"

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

def get_active_barcodes_query():
    return "SELECT DISTINCT BARCODE FROM STOCK_SHOP WHERE QTY_YN = 'Y'"

def get_transaction_query():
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

# --- RESUME CONFIGURATION ---
# Set this to the number of items ALREADY processed (e.g., if Part 3 is done, set to 15000)
START_FROM_INDEX = 0
START_PART_NUM = 1
# ----------------------------

def run_batch_reconciliation():
    config = get_connection_info()
    results = []
    chunk_size = 5000
    file_count = START_PART_NUM
    
    try:
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        cursor = conn.cursor()
        
        # 1. Get all active barcodes
        print("Fetching active barcodes...")
        cursor.execute(get_active_barcodes_query())
        barcodes = [row[0] for row in cursor.fetchall() if row[0]]
        total_barcodes = len(barcodes)
        print(f"Found {total_barcodes} active barcodes.")
        
        # SLICE the list to resume from the specified index
        if START_FROM_INDEX > 0:
            print(f"Resuming from index {START_FROM_INDEX + 1}...")
            barcodes = barcodes[START_FROM_INDEX:]
            
        for i, barcode in enumerate(barcodes):
            # Calculate actual progress index
            current_idx = i + START_FROM_INDEX + 1
            print(f"[{current_idx}/{total_barcodes}] Processing barcode: {barcode}")
            
            try:
                # 2. Fetch Transactions for this barcode
                cursor.execute(get_transaction_query(), barcode=barcode)
                transactions = cursor.fetchall()
                
                expected_stock = {} 
                total_stock_in = 0
                
                for row in transactions:
                    data_type, shop_id, shop_name, _, qty = row
                    if data_type == 'Stock in':
                        total_stock_in += qty
                    
                    if shop_id not in expected_stock:
                        expected_stock[shop_id] = {'name': shop_name, 'qty': 0}
                    expected_stock[shop_id]['qty'] += qty
                
                # 3. Fetch Actual Stock for this barcode
                cursor.execute(get_actual_stock_query(), barcode=barcode)
                actual_rows = cursor.fetchall()
                actual_stock = {row[1]: row[2] for row in actual_rows}
                shop_names = {row[1]: row[0] for row in actual_rows}
                
                # 4. Compare
                all_shop_ids = set(expected_stock.keys()) | set(actual_stock.keys())
                
                for s_id in all_shop_ids:
                    name = expected_stock.get(s_id, {}).get('name') or shop_names.get(s_id, "Unknown")
                    exp_qty = expected_stock.get(s_id, {}).get('qty', 0)
                    act_qty = actual_stock.get(s_id, 0)
                    diff = exp_qty - act_qty
                    
                    results.append({
                        'Barcode': barcode,
                        'Shop Code': name,
                        'Expected Qty': exp_qty,
                        'Actual Qty': act_qty,
                        'Difference': diff,
                        'Status': 'MATCH' if diff == 0 else 'MISMATCH',
                        'Total Stock In (System)': total_stock_in
                    })
            except Exception as e_inner:
                print(f"Error processing barcode {barcode}: {e_inner}")

            # 5. Check if it's time to save a chunk
            if (i + 1) % chunk_size == 0:
                save_to_excel(results, file_count)
                results = [] # Clear results to save RAM
                file_count += 1
        
        # 6. Save final chunk
        if results:
            save_to_excel(results, file_count)
            
    except Exception as e:
        print(f"Error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

def save_to_excel(data, part_num):
    if not data:
        return
    df = pd.DataFrame(data)
    timestamp = datetime.now().strftime('%Y%m%d')
    filename = f"Stock_Reconciliation_{timestamp}_Part_{part_num}.xlsx"
    output_path = os.path.join(os.path.dirname(__file__), '..', 'reports', filename)
    df.to_excel(output_path, index=False)
    print(f"--- Chunk saved: {output_path} (Items: {len(data)}) ---")

if __name__ == "__main__":
    run_batch_reconciliation()
