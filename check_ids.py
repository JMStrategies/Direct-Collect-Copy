import pandas as pd

# Load the data from the CSV files
deposit_date_df = pd.read_csv("./pledge_only.csv")
all_checks_df = pd.read_csv("./report.csv")

# Assuming '_id' is the column that contains the IDs in both dataframes
# Find IDs in deposit_date_df not in all_checks_df
ids_in_deposit_not_in_checks = set(deposit_date_df['_id']) - set(all_checks_df['_id'])

# Find IDs in all_checks_df not in deposit_date_df
ids_in_checks_not_in_deposit = set(all_checks_df['_id']) - set(deposit_date_df['_id'])

# Combine both sets to get all unique IDs not present in both dataframes
unique_ids_not_in_both = ids_in_deposit_not_in_checks.union(ids_in_checks_not_in_deposit)

# Output the result
print("Unique IDs not present in both dataframes:", unique_ids_not_in_both)

