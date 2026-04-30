import oracledb
import pandas as pd
import os
import sys

# --- ORACLE THICK MODE CONFIGURATION ---
ORACLE_CLIENT_PATH = None 

try:
    if ORACLE_CLIENT_PATH:
        oracledb.init_oracle_client(lib_dir=ORACLE_CLIENT_PATH)
    else:
        oracledb.init_oracle_client()
except Exception as e:
    pass
# ---------------------------------------

def get_connection_info():
    config = {}
    config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'connection.txt')
    if not os.path.exists(config_path):
        print(f"Error: {config_path} not found.")
        sys.exit(1)
    with open(config_path, 'r') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                config[key] = value.strip("'")
    return config

def check_spares():
    excel_file = os.path.join(os.path.dirname(__file__), '..', 'data', 'check_spare_list.xlsx')
    if not os.path.exists(excel_file):
        print(f"Error: {excel_file} not found.", flush=True)
        return

    print(f"Reading barcodes from {excel_file}...", flush=True)
    try:
        df_excel = pd.read_excel(excel_file, dtype={'Barcode': str})
        barcodes = df_excel['Barcode'].dropna().unique().tolist()
        print(f"Found {len(barcodes)} unique barcodes to check.", flush=True)
    except Exception as e:
        print(f"Error reading Excel: {e}", flush=True)
        return

    config = get_connection_info()
    
    query = """
    SELECT
        t.BARCODE,
        t.STAFF_ID,
        s.FULLNAME AS STAFF_NAME,
        t.QTY,
        t.QTY_USE,
        (t.QTY - t.QTY_USE) AS BALANCE
    FROM
        TECHNICIAN_HOLD_SPARE t
    LEFT JOIN STAFF s ON t.STAFF_ID = s.ID
    WHERE 
        (t.QTY - t.QTY_USE) > 0
        AND t.BARCODE = :barcode
    """

    results = []
    try:
        print(f"Connecting to database {config['SCS_ORACLE_HOST']}...", flush=True)
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        print("Connected successfully!", flush=True)
        cursor = conn.cursor()
        
        for i, barcode in enumerate(barcodes):
            if (i + 1) % 10 == 0:
                print(f"Checking barcode {i+1}/{len(barcodes)}...", flush=True)
            # Clean barcode
            barcode = str(barcode).strip()
            if barcode.endswith('.0'):
                barcode = barcode[:-2]
            
            # Pad with leading zeros if it's 9 digits (common in this dataset)
            if barcode.isdigit() and len(barcode) == 9:
                barcode = barcode.zfill(10)

            cursor.execute(query, barcode=barcode)
            rows = cursor.fetchall()
            for row in rows:
                results.append({
                    'Barcode': row[0],
                    'Staff ID': row[1],
                    'Staff Name': row[2],
                    'QTY': row[3],
                    'QTY_USE': row[4],
                    'Balance': row[5]
                })
        
        if results:
            df_result = pd.DataFrame(results)
            output_file = os.path.join(os.path.dirname(__file__), '..', 'reports', 'technician_spare_report.xlsx')
            df_result.to_excel(output_file, index=False)
            print("-" * 60)
            print(df_result.to_string(index=False))
            print("-" * 60)
            print(f"Total found: {len(results)} records.")
            print(f"Report saved to {output_file}")
        else:
            print("No matching records found with remaining quantity.")
            
    except Exception as e:
        print(f"Database error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    check_spares()
