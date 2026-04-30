import oracledb
import pandas as pd
import os
import argparse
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

def generate_return_code(cursor):
    prefix = f"SPR{datetime.now().strftime('%Y%m')}/"
    query = f"SELECT MAX(CODE) FROM PICK_SPARE_RETURN WHERE CODE LIKE '{prefix}%'"
    cursor.execute(query)
    row = cursor.fetchone()
    
    if row and row[0]:
        try:
            last_seq = int(row[0].split('/')[-1])
            new_seq = last_seq + 1
        except:
            new_seq = 1
    else:
        new_seq = 1
        
    return f"{prefix}{new_seq:05d}"

def process_return():
    parser = argparse.ArgumentParser(description='Process Spare Part Return from Excel to Oracle.')
    parser.add_argument('--file', type=str, default='data/technician_spare_report.xlsx', help='Path to Excel file')
    args = parser.parse_args()

    config = get_connection_info()
    
    # Resolve path: if not absolute and not found in CWD, try relative to project root
    file_path = args.file
    if not os.path.isabs(file_path) and not os.path.exists(file_path):
        root_dir = os.path.join(os.path.dirname(__file__), '..')
        potential_path = os.path.join(root_dir, file_path)
        if os.path.exists(potential_path):
            file_path = potential_path

    if not os.path.exists(file_path):
        print(f"Error: File not found: {args.file}")
        return

    # Read Excel - only Barcode and Staff ID are strictly needed now
    df = pd.read_excel(file_path, dtype={'Barcode': str})
    
    # Normalize column names to check for existence
    cols = [c.strip() for c in df.columns]
    if 'Barcode' not in df.columns or 'Staff ID' not in df.columns:
        print(f"Error: Excel file must contain columns: ['Barcode', 'Staff ID']")
        print(f"Found columns: {df.columns.tolist()}")
        return

    try:
        conn = oracledb.connect(
            user=config['SCS_ORACLE_USER'],
            password=config['SCS_ORACLE_PASSWORD'],
            dsn=config['SCS_ORACLE_CONNECTION_STRING']
        )
        cursor = conn.cursor()

        # 1. Get System Staff Info (MYSQLVIEWSTAFFID = 1 and SHOP_ID = 2533)
        cursor.execute("SELECT ID FROM STAFF WHERE MYSQLVIEWSTAFFID = 1 AND SHOP_ID = 2533")
        sys_staff_row = cursor.fetchone()
        if not sys_staff_row:
            print("Error: Could not find system staff with MYSQLVIEWSTAFFID = 1 and SHOP_ID = 2533")
            return
        
        sys_staff_id = int(sys_staff_row[0])
        
        print(f"System Staff ID: {sys_staff_id}")
        print(f"Querying database for available balances based on Excel list...")

        processed_data = []
        errors = []

        # 2. Find SHOP_ID and calculate available balance (QTY - QTY_USE) from DB
        for index, row in df.iterrows():
            barcode = str(row['Barcode']).strip()
            staff_id = int(row['Staff ID'])
            
            # Query for current balance and Shop ID
            cursor.execute("""
                SELECT SHOP_ID, QTY, QTY_USE 
                FROM TECHNICIAN_HOLD_SPARE 
                WHERE BARCODE = :barcode AND STAFF_ID = :staff_id AND (QTY - QTY_USE) > 0
            """, barcode=barcode, staff_id=staff_id)
            
            hold_rows = cursor.fetchall()
            if not hold_rows:
                # Log that no balance was found for this item
                errors.append(f"Row {index+2}: No available balance found for Barcode {barcode} and Staff {staff_id}")
                continue
            
            # If multiple records exist (unlikely but possible), process all or pick the first
            # Here we pick all to ensure everything is returned
            for h_row in hold_rows:
                target_shop_id = int(h_row[0])
                available_qty = float(h_row[1] - h_row[2])
                
                processed_data.append({
                    'barcode': barcode,
                    'staff_id': staff_id,
                    'qty': available_qty,
                    'shop_id': target_shop_id
                })
                print(f"  + Row {index+2}: Found {available_qty} at Shop {target_shop_id} for Staff {staff_id}")

        if not processed_data:
            print("\nNo items with available balance found to process.")
            if errors:
                print(f"Found {len(errors)} items with no balance or not found in DB.")
            return

        final_df = pd.DataFrame(processed_data)
        print(f"\nTotal items to return: {len(processed_data)}")
        
        # 3. Group by (staff_id, shop_id)
        grouped_keys = final_df.groupby(['staff_id', 'shop_id']).groups.keys()
        print(f"Grouped into {len(grouped_keys)} transactions (by Technician and Shop).")
        
        remark = "รันคืนอะไหล่เนื่องจากมีการปรับปรุงจำนวนสินค้าในสต็อค"

        for staff_id_raw, shop_id_raw in grouped_keys:
            staff_id = int(staff_id_raw)
            shop_id = int(shop_id_raw)
            items = final_df[(final_df['staff_id'] == staff_id_raw) & (final_df['shop_id'] == shop_id_raw)]
            
            print(f"\n--- Processing: Technician {staff_id} at Shop {shop_id} ---")
            
            try:
                # Generate Return Code
                return_code = generate_return_code(cursor)
                
                # Get Header ID from sequence
                cursor.execute("SELECT PICK_SPARE_RETURN_ID.NEXTVAL FROM DUAL")
                header_id = int(cursor.fetchone()[0])
                
                # Insert Header
                header_sql = """
                INSERT INTO PICK_SPARE_RETURN (
                    ID, CODE, RETURN_STAFF_ID, REQUEST_STAFF_ID, SHOP_ID, 
                    RETURN_DATE, SYSTEM_DATE, REMARK
                ) VALUES (
                    :id, :code, :return_staff, :request_staff, :shop_id, 
                    SYSDATE, SYSDATE, :remark
                )
                """
                cursor.execute(header_sql, {
                    'id': header_id,
                    'code': return_code,
                    'return_staff': sys_staff_id,
                    'request_staff': staff_id,
                    'shop_id': shop_id,
                    'remark': remark
                })
                
                print(f"Created Return Header: {return_code} (ID: {header_id})")

                # Process each item in group
                for _, i_row in items.iterrows():
                    barcode = str(i_row['barcode'])
                    qty = float(i_row['qty'])
                    
                    # 1. Insert Detail
                    cursor.execute("SELECT PICK_SPARE_RETURN_DETAIL_ID.NEXTVAL FROM DUAL")
                    detail_id = int(cursor.fetchone()[0])
                    
                    detail_sql = """
                    INSERT INTO PICK_SPARE_RETURN_DETAIL (
                        ID, PICK_SPARE_RETURN_ID, BARCODE, QTY
                    ) VALUES (
                        :id, :header_id, :barcode, :qty
                    )
                    """
                    cursor.execute(detail_sql, {
                        'id': detail_id,
                        'header_id': header_id,
                        'barcode': barcode,
                        'qty': qty
                    })
                    
                    # 2. Update Technician Stock
                    update_sql = """
                    UPDATE TECHNICIAN_HOLD_SPARE
                    SET QTY = QTY - :qty,
                        UPDATE_DATE = SYSDATE,
                        UPDATE_STAFF = :sys_staff_id
                    WHERE BARCODE = :barcode AND STAFF_ID = :staff_id AND SHOP_ID = :shop_id
                    """
                    cursor.execute(update_sql, {
                        'qty': qty,
                        'sys_staff_id': sys_staff_id,
                        'barcode': barcode,
                        'staff_id': staff_id,
                        'shop_id': shop_id
                    })
                    
                    print(f"    - Success: {barcode} (Return Qty: {qty})")

                # Commit transaction for this (technician, shop) group
                conn.commit()
                print(f"SUCCESS: Committed transaction for Technician {staff_id} at Shop {shop_id}")

            except Exception as e:
                conn.rollback()
                print(f"FAILED: Error processing Technician {staff_id} at Shop {shop_id}: {e}")
                print(f"Rollback performed for this group.")

    except Exception as e:
        print(f"Global Error: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    process_return()
