import pandas as pd
try:
    df = pd.read_excel('check_spare_list.xlsx')
    print("Columns:", df.columns.tolist())
    print("First 5 barcodes:", df.iloc[:, 0].head().tolist())
except Exception as e:
    print(e)
