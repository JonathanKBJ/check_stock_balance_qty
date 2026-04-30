import oracledb
import pandas as pd
import os
import glob
from datetime import datetime

# --- ORACLE THICK MODE CONFIGURATION ---
ORACLE_CLIENT_PATH = None 

try:
    if ORACLE_CLIENT_PATH:
        oracledb.init_oracle_client(lib_dir=ORACLE_CLIENT_PATH)
    else:
        oracledb.init_oracle_client()
except Exception as e:
    pass

def get_connection_info():
    config = {}
    config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'connection.txt')
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"{config_path} not found. Please ensure it exists.")
    with open(config_path, 'r') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                config[key] = value.strip("'")
    return config

def get_shop_mapping(cursor):
    print("Fetching shop mapping...")
    cursor.execute("SELECT CODE, ID FROM SHOP")
    return {row[0]: row[1] for row in cursor.fetchall()}

def get_reference_query():
    # Combining the three transaction types to find the latest positive transaction
    return """
    SELECT * FROM (
        SELECT 
            'STOCKIN' as REF_MASTER, s.id as REF_ID, sd.product_id, sd.company_id, s.shop_id, 
            s.timestamp as DATE_IN, sd.barcode, sd.serial, sd.spec, sd.cost, sd.price, sd.vat, 
            'OK' as STATUS, sd.qty, sd.qty_yn, NULL as TRANSFER_DETAIL_ID, sd.po_cost, 
            sd.cost_type, s.timestamp as STOCKIN_DATE
        FROM STOCK_IN s
        JOIN STOCKIN_DETAIL sd ON s.id = sd.stockin_id
        WHERE sd.barcode = :barcode AND s.shop_id = :shop_id AND sd.qty > 0
        
        UNION ALL
        
        SELECT 
            'RETURN' as REF_MASTER, r.id as REF_ID, rd.product_id, rd.company_id, r.shop_id, 
            r.return_date as DATE_IN, rd.barcode, rd.serial, rd.spec, rd.cost, rd.price, rd.vat, 
            'R' as STATUS, rd.qty, rd.qty_yn, NULL as TRANSFER_DETAIL_ID, rd.po_cost, 
            'FIXED' as COST_TYPE, r.system_date as STOCKIN_DATE
        FROM RETURNX r
        JOIN RETURNX_DETAIL rd ON r.id = rd.return_id
        WHERE rd.barcode = :barcode AND r.shop_id = :shop_id AND rd.qty > 0
        
        UNION ALL
        
        SELECT 
            'TRANSFER' as REF_MASTER, t.id as REF_ID, td.product_id, td.company_id, t.to_shop_id as shop_id, 
            t.trans_date as DATE_IN, td.barcode, td.serial, td.spec, td.cost, td.price, td.vat, 
            'OK' as STATUS, td.qty, td.qty_yn, td.id as TRANSFER_DETAIL_ID, td.po_cost, 
            'FIXED' as COST_TYPE, t.receive_date as STOCKIN_DATE
        FROM TRANSFER t
        JOIN TRANSFER_DETAIL td ON t.id = td.transfer_id
        WHERE td.barcode = :barcode AND t.to_shop_id = :shop_id AND td.qty > 0
    ) 
    ORDER BY DATE_IN DESC
    """

def format_sql_value(val):
    if val is None:
        return "NULL"
    if isinstance(val, str):
        safe_val = val.replace("'", "''")
        return f"'{safe_val}'"
    if isinstance(val, datetime):
        return f"TO_DATE('{val.strftime('%Y-%m-%d %H:%M:%S')}', 'YYYY-MM-DD HH24:MI:SS')"
    return str(val)

def generate_fix_sql():
    config = get_connection_info()
    sql_commands = []
    
    # 1. Search for Excel files
    excel_search_path = os.path.join(os.path.dirname(__file__), "..", "reports", "Stock_Reconciliation*.xlsx")
    excel_files = glob.glob(excel_search_path)
    if not excel_files:
        print("No Stock_Reconciliation*.xlsx files found.")
        return

    print(f"Found {len(excel_files)} Excel files. Reading data...")
    all_mismatches = []
    for file in excel_files:
        df = pd.read_excel(file, dtype={'Barcode': str, 'Shop Code': str})
        mismatch = df[df['Status'] == 'MISMATCH']
        all_mismatches.append(mismatch)
    
    df_mismatch = pd.concat(all_mismatches)
    print(f"Total mismatch items found: {len(df_mismatch)}")

    try:
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        cursor = conn.cursor()
        
        shop_map = get_shop_mapping(cursor)
        ref_query = get_reference_query()
        
        for index, row in df_mismatch.iterrows():
            barcode = str(row['Barcode']).strip()
            # Handle cases where barcode might have been read as float (e.g. "123.0")
            if barcode.endswith('.0'):
                barcode = barcode[:-2]
            
            # If barcode is purely numeric and has 9 digits, it's likely missing a leading zero
            if barcode.isdigit() and len(barcode) == 9:
                barcode = barcode.zfill(10)
                
            shop_code = str(row['Shop Code']).strip()
            exp_qty = row['Expected Qty']
            act_qty = row['Actual Qty']
            
            shop_id = shop_map.get(shop_code)
            if not shop_id:
                print(f"Warning: Shop Code {shop_code} not found in DB. Skipping.")
                continue

            # Case 3: DELETE (Expected <= 0 but Actual > 0)
            if exp_qty <= 0 and act_qty > 0:
                sql = f"DELETE FROM \"SIAMCHAI_STOCK\".\"STOCK_SHOP\" WHERE \"BARCODE\" = '{barcode}' AND \"SHOP_ID\" = {shop_id};"
                sql_commands.append(f"-- Case 3: DELETE (Barcode: {barcode}, Shop: {shop_code})\n{sql}")
            
            # Case 1: UPDATE (Actual > 0 and Expected > 0)
            elif act_qty > 0 and exp_qty > 0:
                sql = f"UPDATE \"SIAMCHAI_STOCK\".\"STOCK_SHOP\" SET \"QTY\" = {exp_qty} WHERE \"BARCODE\" = '{barcode}' AND \"SHOP_ID\" = {shop_id};"
                sql_commands.append(f"-- Case 1: UPDATE (Barcode: {barcode}, Shop: {shop_code})\n{sql}")
            
            # Case 2: INSERT (Actual == 0 and Expected > 0)
            elif act_qty == 0 and exp_qty > 0:
                print(f"Searching reference for Barcode: {barcode}, Shop: {shop_id}...")
                cursor.execute(ref_query, barcode=barcode, shop_id=shop_id)
                ref_data = cursor.fetchone()
                
                if ref_data:
                    # Column order from query:
                    # 0:REF_MASTER, 1:REF_ID, 2:PRODUCT_ID, 3:COMPANY_ID, 4:SHOP_ID, 
                    # 5:DATE_IN, 6:BARCODE, 7:SERIAL, 8:SPEC, 9:COST, 10:PRICE, 11:VAT, 
                    # 12:STATUS, 13:QTY, 14:QTY_YN, 15:TRANSFER_DETAIL_ID, 16:PO_COST, 
                    # 17:COST_TYPE, 18:STOCKIN_DATE
                    
                    # Update QTY to expected qty
                    qty_to_insert = exp_qty
                    
                    # Construct INSERT
                    columns = [
                        "ID", "PRODUCT_ID", "COMPANY_ID", "SHOP_ID", "DATE_IN", 
                        "REF_ID", "REF_MASTER", "BARCODE", "SERIAL", "SPEC", 
                        "COST", "PRICE", "VAT", "STATUS", "QTY", "QTY_YN", 
                        "TRANSFER_DETAIL_ID", "PO_COST", "COST_TYPE", "STOCKIN_DATE",
                        "SHOW_PRODUCT", "REPAIR_REQUEST_STATUS"
                    ]
                    
                    values = [
                        "STOCKSHOP_ID.NEXTVAL", # Use user's sequence
                        format_sql_value(ref_data[2]), # PRODUCT_ID
                        format_sql_value(ref_data[3]), # COMPANY_ID
                        format_sql_value(ref_data[4]), # SHOP_ID
                        format_sql_value(ref_data[5]), # DATE_IN
                        format_sql_value(ref_data[1]), # REF_ID
                        format_sql_value(ref_data[0]), # REF_MASTER
                        format_sql_value(ref_data[6]), # BARCODE
                        format_sql_value(ref_data[7]), # SERIAL
                        format_sql_value(ref_data[8]), # SPEC
                        format_sql_value(ref_data[9]), # COST
                        format_sql_value(ref_data[10]), # PRICE
                        format_sql_value(ref_data[11]), # VAT
                        format_sql_value(ref_data[12]), # STATUS
                        format_sql_value(qty_to_insert), # QTY (Expected)
                        format_sql_value(ref_data[14]), # QTY_YN
                        format_sql_value(ref_data[15]), # TRANSFER_DETAIL_ID
                        format_sql_value(ref_data[16]), # PO_COST
                        format_sql_value(ref_data[17]), # COST_TYPE
                        format_sql_value(ref_data[18]), # STOCKIN_DATE
                        "'N'", # SHOW_PRODUCT
                        "'N'"  # REPAIR_REQUEST_STATUS
                    ]
                    
                    sql = f"INSERT INTO \"SIAMCHAI_STOCK\".\"STOCK_SHOP\" ({', '.join(['\"' + c + '\"' for c in columns])}) VALUES ({', '.join(values)});"
                    sql_commands.append(f"-- Case 2: INSERT (Barcode: {barcode}, Shop: {shop_code})\n{sql}")
                else:
                    print(f"   ! Reference transaction NOT FOUND for Barcode: {barcode}")
                    sql_commands.append(f"-- Case 2: INSERT SKIPPED - Reference not found for Barcode: {barcode}, Shop: {shop_code}")

        # 4. Save to file
        output_file = os.path.join(os.path.dirname(__file__), "..", "sql", "fix_stock_reconciliation.sql")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write("-- Generated at: " + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + "\n")
            f.write("-- SQL commands for stock reconciliation fix\n\n")
            f.write("\n\n".join(sql_commands))
            f.write("\n\nCOMMIT;\n")
            
        print(f"\nDone! Generated {len(sql_commands)} commands in {output_file}")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    generate_fix_sql()
