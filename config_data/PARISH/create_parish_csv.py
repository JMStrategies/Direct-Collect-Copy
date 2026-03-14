import pandas as pd

# Function to process lines and create a dataframe
def process_lines(lines):
    data = []
    for i in range(0, len(lines), 3):
        deanery = str(lines[i].strip())
        id_str = str(lines[i + 1].strip().zfill(2))
        parish = str(lines[i + 2].strip())
        data.append([deanery, id_str, parish])

    df = pd.DataFrame(data, columns=['Deanery', 'ID', 'Parish'])
    return df

# Input and output file paths
input_file = 'input.txt'  # Replace with the path to your input file
output_file = 'master_parish.csv'  # Replace with the desired output CSV file path

# Read lines from the input file
with open(input_file, 'r') as file:
    lines = file.readlines()

# Process lines and create a dataframe
df = process_lines(lines)

# Write the dataframe to a CSV file
df.to_csv(output_file, index=False, quoting=1)  # Set quoting to 1 to wrap fields in double quotes

print(f'Data written to {output_file}')

