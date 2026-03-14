from pathlib import Path

# 1. Get folder name from the user
folder_name = input("Enter the new folder name: ")
base_path = Path("From Client")
sub_folders = ["PR Files", "FS Files"]
full_path = "gFour Marketing, LLC" / "Onboarded Clients" / Path(folder_name) / "Digital" / "From Client" / "PR Files" and "FS Files"


# 3. Create the directory
try:
    # parents=True means any missing parent directories are also created
    # exist_ok=True prevents an error if the directory already exists
    full_path.mkdir(parents=True, exist_ok=True)
    print(f"Directory '{full_path}' created successfully.")
except Exception as e:
    print(f"An error occurred: {e}")