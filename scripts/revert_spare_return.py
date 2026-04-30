import oracledb
import pandas as pd
import os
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

def process_revert():
    header_file = os.path.join(os.path.dirname(__file__), '..', 'PICK_SPARE_RETURN.xlsx')
    detail_file = os.path.join(os.path.dirname(__file__), '..', 'PICK_SPARE_RETURN_DETAIL.xlsx')
    
    if not os.path.exists(header_file) or not os.path.exists(detail_file):
        print("Error: Missing PICK_SPARE_RETURN.xlsx or PICK_SPARE_RETURN_DETAIL.xlsx in project root.")
        return

    config = get_connection_info()
    
    # Read Excel files
    print("Reading Excel files...")
    df_header = pd.read_excel(header_file)
    df_detail = pd.read_excel(detail_file, dtype={'BARCODE': str})
    
    # Merge data
    df_merged = df_detail.merge(df_header[['ID', 'REQUEST_STAFF_ID', 'SHOP_ID', 'CODE']], 
                               left_on='PICK_SPARE_RETURN_ID', right_on='ID', 
                               suffixes=('', '_header'))

    print(f"Total items to revert: {len(df_merged)}")

    try:
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        cursor = conn.cursor()

        # Group by Header ID to process in transactions
        grouped = df_merged.groupby('PICK_SPARE_RETURN_ID')

        for header_id_raw, items in grouped:
            header_id = int(header_id_raw)
            return_code = items.iloc[0]['CODE']
            staff_id = int(items.iloc[0]['REQUEST_STAFF_ID'])
            shop_id = int(items.iloc[0]['SHOP_ID'])
            
            print(f"\nReverting Return Code: {return_code} (Header ID: {header_id})")
            
            try:
                for index, row in items.iterrows():
                    barcode = str(row['BARCODE']).strip()
                    qty = float(row['QTY'])
                    detail_id = int(row['ID'])
                    
                    print(f"  - Returning Barcode {barcode}: adding {qty} to Technician {staff_id} stock")
                    
                    # 1. Update Technician Stock (Add QTY back)
                    update_sql = """
                    UPDATE TECHNICIAN_HOLD_SPARE
                    SET QTY = QTY + :qty,
                        UPDATE_DATE = SYSDATE
                    WHERE BARCODE = :barcode AND STAFF_ID = :staff_id AND SHOP_ID = :shop_id
                    """
                    cursor.execute(update_sql, {
                        'qty': qty,
                        'barcode': barcode,
                        'staff_id': staff_id,
                        'shop_id': shop_id
                    })
                    
                    if cursor.rowcount == 0:
                        print(f"    WARNING: Barcode {barcode} not found in TECHNICIAN_HOLD_SPARE for this technician/shop. Reverting attempt failed for this row.")
                        raise Exception(f"Stock record not found for barcode {barcode}")

                    # 2. Delete Detail record
                    cursor.execute("DELETE FROM PICK_SPARE_RETURN_DETAIL WHERE ID = :id", id=detail_id)

                # 3. Delete Header record
                cursor.execute("DELETE FROM PICK_SPARE_RETURN WHERE ID = :id", id=header_id)

                conn.commit()
                print(f"SUCCESS: Reverted {return_code} and restored stock.")

            except Exception as e:
                conn.rollback()
                print(f"FAILED: Could not revert {return_code}: {e}")
                print(f"Rollback performed for this return document.")

    except Exception as e:
        print(f"Global Error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    process_revert()
