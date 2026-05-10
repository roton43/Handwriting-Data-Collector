import pandas as pd

# Load files
csv_file = pd.read_csv("/home/maverick/Desktop/Data_29/Data/Merged_Data_29_V2/master_feature_index.csv")      
excel_file = pd.read_excel("/home/maverick/Desktop/Data_29/Data/Handwriting.xlsx")  

# Make sure column names match exactly
# (Remove extra spaces if needed)
csv_file.columns = csv_file.columns.str.strip()
excel_file.columns = excel_file.columns.str.strip()

# Merge based on 'participant'
merged_df = csv_file.merge(
    excel_file[['participant', 'age', 'gender', 'handedness']],
    on='participant',
    how='left'  
)

# Sort by participant (ascending)
merged_df = merged_df.sort_values(by='participant', ascending=True)

# Save new CSV
merged_df.to_csv("/home/maverick/Desktop/Data_29/Data/updated_master_feature_index.csv", index=False)

print("Done! File saved as updated_master_feature_index.csv")