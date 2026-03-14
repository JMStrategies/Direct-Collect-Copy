# -----------------------------------------------------------------------------
#  Purpose: This script provides services to read and find donor information.
#           As new donors are added to the database there is an additional file
#           that is created that will be the additional donors. This will need
#           to be cleared if there is a new donor file where additions have
#           been made by the OCA.
# -----------------------------------------------------------------------------
#  Copyright (C) 2024 Light Castle, LLC. All Rights Reserved.
# -----------------------------------------------------------------------------
#  Permission to use, copy, modify, and distribute this software and its
#  documentation for use by Light Castle customers, without fee and without
#  a signed licensing agreement, is hereby granted, provided that the above
#  copyright notice, this paragraph appear in all copies, modifications,
#  and distributions.
#
#  Contact Light Castle, LLC, located in Orlando, FL, (407) 443-2744, for
#  other commercial licensing opportunities.
# -----------------------------------------------------------------------------

# Standard library imports
import datetime
import os
import random
import re
import uuid

# Third-party library imports
import pandas as pd
import pyarrow.csv as csv
from thefuzz import fuzz

# Local application imports
from config_reader import TOMLConfig
from mongo_new_donor_utils import MongoNewDonorDataUtil


# Class the encapsulates the donor data.
#
class DonorData:
    def __init__(
        self, donor_csv, addition_donor_csv, oca_config, efficient_format="parquet"
    ):
        self.efficient_path = f"{donor_csv}.{efficient_format}"

        print(donor_csv)
        print(addition_donor_csv)

        # If parquet exists but CSV is newer, delete the stale parquet
        if os.path.exists(self.efficient_path) and os.path.exists(donor_csv):
            csv_mtime = os.path.getmtime(donor_csv)
            parquet_mtime = os.path.getmtime(self.efficient_path)
            if csv_mtime > parquet_mtime:
                print(f"CSV is newer than {efficient_format} — rebuilding.")
                os.remove(self.efficient_path)

        if os.path.exists(self.efficient_path):
            print(f"Reading in 🙏 {self.efficient_path} 🙏")
            donor_data = pd.read_parquet(self.efficient_path).astype(str)
            donor_data.fillna("", inplace=True)
        else:
            print(f"Reading CSV file and then creating {efficient_format} version.")

            # Create a CSV read options object
            # Read the first CSV file into a Table using pyarrow
            read_options = csv.ReadOptions(use_threads=True)
            donor_table = csv.read_csv(donor_csv, read_options=read_options)
            donor_data = donor_table.to_pandas()

            # Convert to string column-by-column, handling non-UTF-8 bytes
            for col in donor_data.columns:
                donor_data[col] = donor_data[col].apply(
                    lambda x: x.decode("latin-1")
                    if isinstance(x, bytes)
                    else str(x)
                    if not pd.isna(x)
                    else ""
                )

            donor_data.fillna("", inplace=True)

            # Write to efficient format
            donor_data.to_parquet(self.efficient_path, index=False)

            print("DONE")

        # Rename columns as needed to normalize from OCA naming to Cascades.
        donor_data.rename(
            columns={
                "Constituent ID": "constid",
                "Title 1": "title",
                "First Name": "first",
                "Last Name": "last",
                "Middle Name": "middle",
                "Suffix 1": "suffix",
                "Address Line 1": "address1",
                "Address Line 2": "address2",
                "City": "city",
                "State": "state",
                "Zip": "zip",
                "Phone Number": "phone",
                "Phone Number_1": "phone 1",
                "Phone Number_2": "phone 2",
                "Phone Number_3": "phone 3",
                "Phone Number_4": "phone 4",
                "Phone Number_5": "phone 5",
                # This was added to handle the new donor data. The OCA changed the
                # phone number fields.
                "PhoneNum": "phone",
                "PhoneNum_1": "phone 1",
                "PhoneNum_2": "phone 2",
                "PhoneNum_3": "phone 3",
                "PhoneNum_4": "phone 4",
                "PhoneNum_5": "phone 5",
                "Email": "email",
                "Inactive": "inactive",
                "Deceased": "deceased",
                "Language": "language",
                "Spouse Deceased": "sdeceased",
                "Last Gift Fund ID": "fundid",
                # "Spouse First Name": "sfirst",
                # "Spouse Last Name": "slast",
                # Add more column renaming as necessary
            },
            inplace=True,
        )

        donor_data["fundid"] = donor_data["fundid"].apply(
            lambda x: str(int(float(x)))
            if not pd.isna(x) and (x.isdigit() or x.replace(".", "", 1).isdigit())
            else str(x).split(".")[0].lstrip("0")
        )

        self.mongo_new_donor_util_obj = MongoNewDonorDataUtil(oca_config)

        # Read the additional donors from MongoDB.
        addition_donor_data = (
            self.mongo_new_donor_util_obj.get_collection_as_dataframe()
        )

        # Concatenate both DataFrames
        self.data = pd.concat([donor_data, addition_donor_data], ignore_index=True)

        # This will replace None with "" in all columns
        self.data = self.data.fillna("")

        # Print the number of donor records read
        num_records = len(self.data)
        print(
            f"Number of donor records read: {len(donor_data)} donors + {len(addition_donor_data)} additional donors added by D1."
        )

        # Keep track of duplicate constituent IDs
        self.duplicate_ids = []
        self.duplicate_rows = []

        self.find_duplicate_rows("constid")

    def get_records_by_index(self, start_index, num_records):
        try:
            return self.data.iloc[start_index : start_index + num_records]

        except KeyError:
            return ""

    def set_seed_value(self, seed):
        try:
            random.seed(seed)

        except TypeError:
            print(f"Invalid seed value: {seed}")

    def get_random_id(self):
        try:
            random_index = random.randint(0, len(self.data) - 1)
            random_record = self.data.iloc[random_index : random_index + 1]

            return random_record["constid"].values[0]

        except KeyError:
            return ""

    def get_random_record(self, seed=None):
        try:
            if seed is not None:
                random.seed(seed)

            random_index = random.randint(0, len(self.data) - 1)
            random_record = self.data.iloc[random_index : random_index + 1]

            return (
                random_record["constid"].values[0],
                random_record["first"].values[0],
                random_record["middle"].values[0],
                random_record["last"].values[0],
                random_record["address1"].values[0],
                random_record["city"].values[0],
                random_record["state"].values[0],
                random_record["zip"].values[0],
                random_record["phone"].values[0],
            )

        except KeyError:
            return ""

    def find_duplicate_rows(self, column_name):
        try:
            # Check for duplicates in the specified column
            duplicates = self.data[self.data.duplicated(subset=column_name, keep=False)]

            # Create a list of duplicates as dictionaries
            for _, row in duplicates.iterrows():
                duplicate_dict = {}
                for col in self.data.columns:
                    duplicate_dict[col] = row[col]
                self.duplicate_rows.append(duplicate_dict)

            # Extract and store duplicate IDs
            duplicate_ids = set(duplicates[column_name].tolist())
            self.duplicate_ids.extend(duplicate_ids)

            if duplicate_ids:
                print("\nDuplicate CONST IDs found:")
                print(duplicate_ids)
                print("\n\n")

            return duplicates

        except KeyError:
            return ""

    def get_donor_by_id(self, id_str):
        try:
            if not id_str:
                return []

            if id_str in self.duplicate_ids:
                print(f"Warning: {id_str} is a duplicate...")

            rows = self.data[self.data["constid"] == id_str]
            if not rows.empty:
                donors = [
                    f"{row['constid']} : {row['First Name']} {row['last']} {row['address1']} {row['city']} {row['state']}"
                    for _, row in rows.iterrows()
                ]
                if not donors:
                    return [""]
                else:
                    return donors
            else:
                return ["constid not found"]

        except KeyError:
            return []

    # Search all the phone numbers for a given donor.
    def get_donor_by_phone(self, s_phone):
        try:
            if not s_phone:
                return []

            # Remove everything except numbers from s_phone
            s_phone_clean = re.sub("[^0-9]", "", s_phone)

            # Define the phone fields to search in
            phone_fields = [
                "phone",
                "phone 1",
                "phone 2",
                "phone 3",
                "phone 4",
                "phone 5",
            ]

            for field in phone_fields:
                # Apply the same cleaning process to the phone numbers in each field
                cleaned_phone_numbers = self.data[field].apply(
                    lambda x: re.sub("[^0-9]", "", str(x))
                )

                row = self.data[cleaned_phone_numbers == s_phone_clean]
                if not row.empty:
                    return [
                        row.iloc[0]["constid"]
                        + " : "
                        + row.iloc[0]["last"]
                        + " "
                        + row.iloc[0]["first"]
                        + " "
                        + row.iloc[0][field]
                    ]

            # If no matching record is found in any of the fields
            return [f"constid not found for {s_phone}"]

        except KeyError:
            return []

    def show_all(self):
        try:
            # Define the maximum width for each column
            pd.set_option("display.max_colwidth", 10)
            # Print the DataFrame
            print(self.data.to_string(index=False))

        except KeyError:
            print("Invalid CSV format")

    def show_limited(self):
        try:
            limited_data = self.data[["constid", "first", "last"]]

            # Define the maximum width for each column
            pd.set_option("display.max_colwidth", 20)

            # Print the selected columns
            print(limited_data.to_string(index=False))

        except KeyError:
            print("Invalid CSV format")

    def find_id_by_last_name(self, s_last, threshold=80, return_count=100):
        try:
            if not s_last:
                return []

            last_names = self.data["last"].tolist()
            first_names = self.data["first"].tolist()
            const_ids = self.data["constid"].tolist()
            addresses = self.data["address1"].tolist()
            cities = self.data["city"].tolist()
            states = self.data["state"].tolist()

            matching_info = []

            for i, (last, first, const_id, address, city, state) in enumerate(
                zip(last_names, first_names, const_ids, addresses, cities, states)
            ):
                ratio = fuzz.ratio(last.lower(), s_last.lower())

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, last, first, address, city, state)
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=True)

            # Return the last 'return_count' items from the sorted list
            return matching_info[-return_count:] if matching_info else []

        except KeyError:
            return []

    def find_id_by_partial_string(self, search_string, threshold=80, return_count=100):
        try:
            if not search_string:
                return []

            last_names = self.data["last"].tolist()
            first_names = self.data["first"].tolist()
            constituent_ids = self.data["constid"].tolist()

            matching_info = []

            for i, last_name in enumerate(last_names):
                ratio = fuzz.ratio(search_string.strip(), last_name.strip())
                if ratio >= threshold:
                    matching_info.append(
                        (ratio, constituent_ids[i], first_names[i], last_names[i])
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=True)

            # Return the last 'return_count' items from the sorted list
            return (
                matching_info[-return_count:]
                if matching_info
                else [f"No matches found for : {search_string}"]
            )

        except KeyError:
            return []

    def find_close_address(
        self, s_address1, s_city, s_state, threshold=80, return_count=100
    ):
        try:
            if not s_address1:
                return []

            addresses = self.data["address1"].tolist()
            cities = self.data["city"].tolist()
            states = self.data["state"].tolist()
            const_ids = self.data["constid"].tolist()
            first_names = self.data["first"].tolist()
            last_names = self.data["last"].tolist()

            matching_info = []

            for i, (addr, city, state, const_id, first, last) in enumerate(
                zip(addresses, cities, states, const_ids, first_names, last_names)
            ):
                ratio = fuzz.ratio(
                    addr.lower() + city.lower() + state.lower(),
                    s_address1.lower() + s_city.lower() + s_state.lower(),
                )

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, first, last, addr, city, state)
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=True)

            # Return the last 'return_count' items from the sorted list
            if matching_info:
                return (
                    matching_info[:return_count],
                    True,
                )  # Return top matches based on the threshold
            else:
                # Return a list with a message indicating no close matches were found
                return [
                    f"No close matches found: {s_address1} {s_city} {s_state}"
                ], False

        except KeyError:
            return []

    def new_find_close_address(
        self, s_address1, s_city, s_state, threshold=80, return_count=100
    ):
        try:
            if not s_address1:
                return [], {}, False

            addresses = self.data["address1"].tolist()
            cities = self.data["city"].tolist()
            states = self.data["state"].tolist()
            const_ids = self.data["constid"].tolist()
            first_names = self.data["first"].tolist()
            last_names = self.data["last"].tolist()

            matching_info = []
            constid_index_mapping = {}

            for i, (addr, city, state, const_id, first, last) in enumerate(
                zip(addresses, cities, states, const_ids, first_names, last_names)
            ):
                ratio = fuzz.ratio(
                    f"{addr.lower()}{city.lower()}{state.lower()}",
                    f"{s_address1.lower()}{s_city.lower()}{s_state.lower()}",
                )

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, first, last, addr, city, state)
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=True)

            # Update each element in the list to include its index
            indexed_matching_info = [
                f"{index + 1} - {item}"
                for index, item in enumerate(matching_info[:return_count])
            ]

            # Create a mapping of list indices to const_ids
            for index, item in enumerate(matching_info[:return_count]):
                constid_index_mapping[index + 1] = item[1]

            # Return the data based on whether matches were found
            if matching_info:
                return (
                    indexed_matching_info,
                    True,
                    constid_index_mapping,
                )  # Return indexed matches and the mapping
            else:
                return (
                    [f"No close matches found: {s_address1} {s_city} {s_state}"],
                    False,
                    {},
                )

        except KeyError:
            return [], False, {}

    def find_best_donor_for_name_address_match(self, search_string, threshold=80):
        """
        Find the const_id of the donor record that best matches the search string.

        Args:
            search_string (str): The string to search for
            threshold (int): Minimum fuzzy match ratio (0-100)

        Returns:
            str: const_id of the best match, or empty string if no match found
        """
        try:
            from fuzzywuzzy import fuzz

            # Guard against empty search string
            if not search_string:
                return ""

            # Ensure data exists and has required columns
            if self.data is None or self.data.empty:
                return ""

            # Check required columns
            required_columns = [
                "last",
                "first",
                "address1",
                "city",
                "state",
                "zip",
                "constid",
            ]
            for col in required_columns:
                if col not in self.data.columns:
                    return ""

            # Get data from DataFrame
            last_names = self.data["last"].fillna("").astype(str).tolist()
            first_names = self.data["first"].fillna("").astype(str).tolist()
            addresses = self.data["address1"].fillna("").astype(str).tolist()
            cities = self.data["city"].fillna("").astype(str).tolist()
            states = self.data["state"].fillna("").astype(str).tolist()
            zips = self.data["zip"].fillna("").astype(str).tolist()
            const_ids = self.data["constid"].fillna("").astype(str).tolist()

            best_match = None
            best_ratio = 0

            # Compare each record to find the best match
            for i, (last, first, addr, city, state, zip_code, const_id) in enumerate(
                zip(last_names, first_names, addresses, cities, states, zips, const_ids)
            ):
                try:
                    # Combine fields (no spaces to match original function)
                    combined_string = (
                        last.lower()
                        + first.lower()
                        + addr.lower()
                        + city.lower()
                        + state.lower()
                        + zip_code.lower()
                    )

                    # Calculate match ratio
                    ratio = fuzz.ratio(combined_string, search_string.lower())

                    # Update best match if this one is better
                    if ratio >= threshold and ratio > best_ratio:
                        best_ratio = ratio
                        best_match = const_id
                except Exception:
                    # Skip this record if there's an error
                    continue

            # Return the best match's const_id or empty string if none found
            return best_match if best_match is not None else ""

        except Exception:
            # Return empty string on any error
            return ""

    def find_close_name_address(self, search_string, threshold=80, return_count=100):
        try:
            if not search_string:
                return []

            last_names = self.data["last"].tolist()
            first_names = self.data["first"].tolist()
            addresses = self.data["address1"].tolist()
            cities = self.data["city"].tolist()
            states = self.data["state"].tolist()
            zips = self.data["zip"].tolist()
            const_ids = self.data["constid"].tolist()

            matching_info = []

            for i, (last, first, addr, city, state, zip_code, const_id) in enumerate(
                zip(last_names, first_names, addresses, cities, states, zips, const_ids)
            ):
                combined_string = (
                    last.lower()
                    + first.lower()
                    + addr.lower()
                    + city.lower()
                    + state.lower()
                    + zip_code.lower()
                )
                ratio = fuzz.ratio(combined_string, search_string.lower())

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, last, first, addr, city, state, zip_code)
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=True)

            # Return the top 'return_count' items from the sorted list
            return matching_info[:return_count] if matching_info else []

        except KeyError:
            return []

    def find_close_first_last(self, s_first, s_last, threshold=80, return_count=100):
        try:
            if s_first == "" and s_last == "":
                return []

            last_names = self.data["last"].tolist()
            first_names = self.data["first"].tolist()
            const_ids = self.data["constid"].tolist()
            addresses = self.data["address1"].tolist()
            cities = self.data["city"].tolist()
            states = self.data["state"].tolist()

            matching_info = []

            for i, (last, first, const_id, address, city, state) in enumerate(
                zip(last_names, first_names, const_ids, addresses, cities, states)
            ):
                ratio = fuzz.ratio(
                    last.lower() + first.lower(),
                    s_last.lower() + s_first.lower(),
                )

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, last, first, address, city, state)
                    )

            # Sort by matching ratio in descending order
            matching_info.sort(key=lambda x: x[0], reverse=False)

            # Return the last 'return_count' items from the sorted list
            return matching_info[-return_count:] if matching_info else []

        except KeyError:
            return []

    def find_close_email(self, s_email, threshold=80):
        try:
            if s_email == "":
                return []

            emails = self.data["email"].tolist()
            const_ids = self.data["constid"].tolist()

            matching_info = []

            for i, (email, const_id) in enumerate(zip(emails, const_ids)):
                ratio = fuzz.ratio(
                    email.lower(),
                    s_email.lower(),
                )

                if ratio >= threshold:
                    matching_info.append((ratio, const_id, email))

            matching_info.sort(key=lambda x: x[0], reverse=False)

            if matching_info:
                return matching_info
            else:
                return []

        except KeyError:
            return []

    def find_best_email_match(self, s_email, threshold=100):
        try:
            if s_email.strip() == "":
                return (0, "", "")

            emails = self.data["email"].tolist()
            const_ids = self.data["constid"].tolist()

            best_match = None
            highest_ratio = 0

            # Iterate through the emails and const_ids
            for email, const_id in zip(emails, const_ids):
                # Calculate the match ratio between the input email and the current email
                ratio = fuzz.ratio(email.lower(), s_email.lower())

                # Check if the ratio exceeds the threshold and is the highest found so far
                if ratio >= threshold and ratio > highest_ratio:
                    highest_ratio = ratio
                    best_match = (ratio, const_id.strip(), email)

            # Return the best match if found, otherwise return an empty result
            if best_match:
                return best_match
            else:
                return (0, "", "")

        except KeyError:
            return (0, "", "")

    def get_df_by_constid(self, constid):
        try:
            rows = self.data[self.data["constid"] == constid]
            if not rows.empty:
                return True, rows.iloc[0:1]  # Return only the first matching record
            else:
                print(f"No matching record found for constid : {constid}")
                return False, self._empty_donor_info()

        except KeyError:
            return False, self._empty_donor_info()

    def get_df_for_visitor(self, address_start="Visitor"):
        try:
            # Filter rows where 'Addressee' starts with the specified string
            rows = self.data[
                self.data["Addressee"].str.startswith(address_start)
                | self.data["Addressee"].str.startswith("Diocese of Orlando")
            ]

            if not rows.empty:
                # Selecting only 'constid' and 'Addressee' columns
                selected_data = rows[["constid", "Addressee"]]
                print(selected_data.to_string(index=False))  # Print without the index
                return True, selected_data
            else:
                print(
                    f"No matching records found for addresses starting with: {address_start}"
                )
                return False, pd.DataFrame(columns=["constid", "Addressee"])

        except KeyError:
            print("The 'Addressee' column is not found in the data.")
            return False, pd.DataFrame(columns=["constid", "Addressee"])

    def get_visitor_parish_constid(self, parish_id):
        try:
            # Filter rows where 'Addressee' starts with 'Visitor' or 'Diocese of Orlando'
            rows = self.data[
                self.data["Addressee"].str.startswith("Visitor")
                | self.data["Addressee"].str.startswith("Diocese of Orlando")
            ]

            if not rows.empty:
                # Apply additional filtering based on parish_id
                if parish_id.upper() == "D":
                    filtered_rows = rows[rows["constid"] == "2002-3391"]
                else:
                    pattern = f"-{parish_id}-100101$"
                    filtered_rows = rows[
                        rows["constid"].str.contains(pattern, regex=True)
                    ]

                if not filtered_rows.empty:
                    # Selecting only 'constid' and 'Addressee' columns
                    selected_data = filtered_rows[["constid", "Addressee"]]
                    print(
                        selected_data.to_string(index=False)
                    )  # Print without the index
                    return True, selected_data
                else:
                    print(f"No matching records found for parish_id: {parish_id}")
                    return False, pd.DataFrame(columns=["constid", "Addressee"])
            else:
                print(
                    "No matching records found for addresses starting with 'Visitor' or 'Diocese of Orlando'"
                )
                return False, pd.DataFrame(columns=["constid", "Addressee"])

        except KeyError:
            print("The 'Addressee' column is not found in the data.")
            return False, pd.DataFrame(columns=["constid", "Addressee"])

    def save_new_constituents(self, additional_file_path):
        # Use a regular expression to match any 'constid' that starts with a year followed by "D"
        year_d_pattern = r"^20(2[3-9]|[3-9]\d)D-"
        d_year_constituents = self.data[self.data["constid"].str.match(year_d_pattern)]

        # Check if the file already exists to determine if the header should be written
        write_header = not os.path.exists(additional_file_path)

        # Append the filtered data to a CSV file
        d_year_constituents.to_csv(
            additional_file_path, index=False, header=write_header
        )
        print(f"Saved {len(d_year_constituents)} records to {additional_file_path}")

    def remove_current_year_records(self):
        # Get the current year
        current_year = datetime.datetime.now().year

        # Create a regex pattern for matching 'constid' starting with the current year followed by "D-"
        current_year_d_pattern = rf"^NW-{current_year}D-"

        # Filter out records that match the pattern
        self.data = self.data[~self.data["constid"].str.match(current_year_d_pattern)]

        print(f"Removed records with 'constid' starting with NW-{current_year}D-")

    # Method to create a new 'constid'
    def create_new_constituent_id(self, length=8):
        try:
            if length < 1:
                raise ValueError("Length must be at least 1")

            current_year = datetime.datetime.now().year

            uuid_hex = uuid.uuid4().hex
            unique_id = f"NW-{current_year}D-{uuid_hex[:length]}"
            print(f"|{unique_id}|")
            return unique_id

        except Exception as e:
            print(f"Excetion {e} occurred.")

    # Method to get columns from donor_data
    def get_columns(self):
        return self.data.columns.tolist()

    def add_donor_new(self, donor_info_str):
        try:
            print("1st")
            # Initialize a dictionary with keys from get_columns and empty string values
            donor_info_dict = {}  # field: "" for field in self.get_columns()}

            # Split the string into "field::value" pairs
            field_value_pairs = donor_info_str.split("||")

            # Process each "field::value" pair
            for pair in field_value_pairs:
                # Only process non-empty pairs
                if "::" in pair:
                    # Split the pair into field and value
                    field, value = pair.split("::", 1)
                    # Update the dictionary with trimmed field and value
                    donor_info_dict[field.strip()] = value.strip()

            print("2nd")

            # Check if the donor with this 'constid' already exists
            if (
                "constid" in donor_info_dict
                and donor_info_dict["constid"] in self.data["constid"].values
            ):
                # Notify that this donor already exists and exit the method
                print(
                    f"\nconstid {donor_info_dict['constid']} already exists so not being added.\n"
                )
                return

            # Add the new donor record to MongoDB
            self.mongo_new_donor_util_obj.add_record(
                donor_info_dict, self.get_columns()
            )

            # Retrieve the updated list of donors from MongoDB
            updated_new_donors_df = (
                self.mongo_new_donor_util_obj.get_collection_as_dataframe()
            )

            # Remove current year records and append the new list
            self.remove_current_year_records()
            self.data = pd.concat([self.data, updated_new_donors_df], ignore_index=True)

        except Exception as e:
            print(f"Error: {e} occurred tying to add new donor {donor_info_str}")

    def update_donor_info(self, donor_id, donor_info_str):
        self.mongo_new_donor_util_obj.update_record(donor_id, donor_info_str)

    def _empty_donor_info(self):
        # Define the empty data as a dictionary
        data = {
            "constid": [""],
            "first": [""],
            "middle": [""],
            "last": [""],
            "address1": [""],
            "city": [""],
            "state": [""],
            "zip": [""],
            "phone": [""],
            "email": [""],
            "title": [""],
            "deceased": [""],
            "inactive": [""],
            "sdeceased": [""],
            "language": [""],
            "suffix": [""],
            "fundid": [""],
            "comments": [""],
            "note": [""],
            "attrdesc": [""],
            # "sfirst": [""],
            # "slast": [""],
        }

        # Create and return a DataFrame from the dictionary
        # The keys of the dictionary become column headers
        return pd.DataFrame(data, index=[0])

    def donor_exists(self, donor_id):
        try:
            print(f"Looking for donor : |{donor_id}|")
            # Search for the row with the specified donor_id
            row = self.data[self.data["constid"] == donor_id]

            # Return True if the donor exists (row is not empty), else False
            return not row.empty

        except Exception as e:
            # Log the exception for debugging
            print(f"An error occurred: {str(e)}")
            return False

    # Retrieve donor information by donor ID.
    #
    # Parameters:
    # donor_id (str): The ID of the donor to retrieve information for.
    #
    # Returns:
    # dict: A dictionary containing the donor's details or an error message.
    def get_donor_info(self, donor_id):
        try:
            # Search for the row with the specified donor_id
            row = self.data[self.data["constid"] == donor_id]

            # Check if any row was found
            if not row.empty:
                # Extract the required information
                donor_info = {
                    # "constid": row["constid"].values[0],
                    "first": row["first"].values[0],
                    "middle": row["middle"].values[0],
                    "last": row["last"].values[0],
                    "address1": row["address1"].values[0],
                    "city": row["city"].values[0],
                    "state": row["state"].values[0],
                    "zip": row["zip"].values[0],
                    "phone": row["phone"].values[0],
                    "email": row["email"].values[0],
                    "title": row["title"].values[0],
                    "deceased": row["deceased"].values[0],
                    "inactive": row["inactive"].values[0],
                    "sdeceased": row["sdeceased"].values[0],
                    "language": row["language"].values[0],
                    # "sfirst": row["sfirst"].values[0],
                    # "slast": row["slast"].values[0],
                    "suffix": row["suffix"].values[0],
                    "fundid": ""
                    if pd.isna(row["fundid"].values[0])
                    or row["fundid"].values[0] == "nan"
                    else row["fundid"].values[0],
                    "comments": row["comments"].values[0],
                    "note": row["note"].values[0],
                    "attrdesc": row["attrdesc"].values[0],
                }
                return True, donor_info

            print(f"No record found with constid {donor_id}")

            return False, self._empty_donor_info()

        except Exception as e:
            # Log the exception for debugging
            print(f"An error occurred: {str(e)}")
            return False, self._empty_donor_info()

    def get_the_best_donors_from_search_results(self, data_list):
        if not data_list:
            return "", []

        processed_results = []
        top_scores = []

        # Collect all items with a score of 100 from the end of the list
        for item in reversed(data_list):
            if item[0] == 100:
                top_scores.append(item)
            if len(top_scores) == 3:  # Keep only the top three
                break

        # If there are top scoring items, return the last item in the list with the value of the first item
        if top_scores:
            last_top_score_item = top_scores[-1]
            for item in top_scores[-3:]:
                processed_results.append(
                    f"{item[1]} - ({item[0]}) - {item[3]} {item[2]}"
                )
            return last_top_score_item[1], processed_results
        else:
            # If there are no items with a score of 100, format the last three items of the list in the same style
            for item in data_list[-3:]:
                processed_results.append(
                    f"{item[1]} - ({item[0]}) - {item[3]} {item[2]}"
                )

        return "", processed_results

    def get_parish_membership_by_constid(self, constid):
        try:
            # Find the row with the matching 'constid'
            row = self.data[self.data["constid"] == constid]

            # Check if any row was found
            if not row.empty:
                # Return the 'Parish Membership'
                return str(row["Parish Membership"].values[0])
            else:
                # Return an empty string if the 'constid' is not found
                return ""

        except KeyError:
            # If the 'Parish Membership' column does not exist or other KeyErrors occur
            return ""

    # See if a phone number is present in any of the phone fields for the donor.
    #

    def is_phone_number_present_for_constid(self, s_phone, constid):
        try:
            if not s_phone or constid not in self.data["constid"].values:
                return False

            # Clean the input phone number by removing all non-numeric characters and leading 1
            s_phone_clean = re.sub("[^0-9]", "", s_phone).lstrip("1")

            # Filter the data for the specified constid
            donor_data = self.data[self.data["constid"] == constid]

            # Defining phone number fields to search in
            phone_fields = [
                "phone",
                "phone 1",
                "phone 2",
                "phone 3",
                "phone 4",
                "phone 5",
            ]

            # Iterate through the phone fields and check if the cleaned phone number exists
            for field in phone_fields:
                if field in donor_data.columns:
                    # Clean the phone number in the current field by removing non-numeric characters and leading 1
                    cleaned_phone = re.sub(
                        "[^0-9]", "", str(donor_data[field].values[0])
                    ).lstrip("1")

                    # Check if the cleaned phone matches the cleaned input phone number
                    if s_phone_clean == cleaned_phone:
                        return True

            # If no matching phone number is found
            return False

        except KeyError:
            return False

    def get_all_phone_numbers(self, constid):
        if constid not in self.data["constid"].values:
            return ""

        # Filtering the data for the specified constid
        donor_data = self.data[self.data["constid"] == constid]

        # Defining phone number and phone type columns
        phone_number_cols = [
            "phone",
            "phone 1",
            "phone 2",
            "phone 3",
            "phone 4",
            "phone 5",
        ]
        phone_type_cols = [
            "Phone Type",
            "Phone Type_1",
            "Phone Type_2",
            "Phone Type_3",
            "Phone Type_4",
            "Phone Type_5",
        ]

        phone_details = []

        # Iterating through the columns and collecting details
        for phone_col, type_col in zip(phone_number_cols, phone_type_cols):
            if phone_col in donor_data.columns and type_col in donor_data.columns:
                phone_number = (donor_data[phone_col].values[0]).strip()
                phone_type = (donor_data[type_col].values[0]).strip()

                if phone_number and phone_type:
                    phone_details.append(f"{phone_number} : {phone_type}")

        return "|".join(phone_details)

    def get_last_gift_id(self, constid):
        try:
            # Check if the constid is in the data
            if constid not in self.data["constid"].values:
                return ""

            # Retrieve the row corresponding to the constid
            row = self.data[self.data["constid"] == constid]

            # Check if 'Last Gift Fund ID' column exists and return its value
            if "fundid" in row.columns:
                return str(int(row["fundid"].values[0]))
            else:
                return ""

        except Exception as e:
            return ""

    def improved_find_close_name_address(
        self, search_string, threshold=70, return_count=100
    ):
        """
        Find donor records that closely match the given search string.
        """
        import re

        from fuzzywuzzy import fuzz

        def remove_websites_and_phone_numbers(text):
            # Define regex pattern for phone numbers
            phone_number_pattern = r"\b(?:\+\d{1,2}\s*)?(?:\d{3}[\s-]?\d{3}[\s-]?\d{4}|\(\d{3}\)\s*\d{3}[\s-]?\d{4}|\d{3}[\s-]?\d{4})\b"

            # Remove phone numbers
            text = re.sub(phone_number_pattern, "", text)

            # Define regex pattern for websites
            website_pattern = r"\b(?:https?://|www\.)\S+\b"

            # Remove websites
            text = re.sub(website_pattern, "", text, flags=re.IGNORECASE)

            return text

        # Guard against empty or None search string
        if not search_string:
            return []

        print(f"|{search_string}|")

        # Make sure search_string is a string before processing
        search_string = str(search_string)
        search_string = remove_websites_and_phone_numbers(search_string)
        search_string = search_string.replace(",", "")
        search_string = search_string.replace(".", "")
        print(f"Searching for : |{search_string}|")

        # Ensure self.data exists and has the required columns
        if self.data is None or self.data.empty:
            print("Error: No data available")
            return []

        # Check if required columns exist
        required_columns = [
            "last",
            "first",
            "address1",
            "city",
            "state",
            "zip",
            "constid",
        ]
        for col in required_columns:
            if col not in self.data.columns:
                print(f"Error: Missing required column '{col}'")
                return []

        # Get data from DataFrame
        last_names = self.data["last"].fillna("").astype(str).tolist()
        first_names = self.data["first"].fillna("").astype(str).tolist()
        addresses = self.data["address1"].fillna("").astype(str).tolist()
        cities = self.data["city"].fillna("").astype(str).tolist()
        states = self.data["state"].fillna("").astype(str).tolist()
        zips = self.data["zip"].fillna("").astype(str).tolist()
        const_ids = self.data["constid"].fillna("").astype(str).tolist()

        matching_info = []

        for i, (first, last, addr, city, state, zip_code, const_id) in enumerate(
            zip(first_names, last_names, addresses, cities, states, zips, const_ids)
        ):
            combined_string = (
                last.lower()
                + " "
                + first.lower()
                + " "
                + addr.lower()
                + " "
                + city.lower()
                + " "
                + state.lower()
                + " "
                + zip_code.lower()
            )
            combined_string = combined_string.replace(",", "")
            combined_string = combined_string.replace(".", "")

            try:
                ratio = fuzz.ratio(combined_string, search_string.lower())

                if ratio >= threshold:
                    matching_info.append(
                        (ratio, const_id, last, first, addr, city, state, zip_code)
                    )
            except Exception as e:
                print(f"Error calculating match ratio for row {i}: {e}")
                continue

        # Sort by matching ratio in descending order
        matching_info.sort(key=lambda x: x[0], reverse=True)

        # Return the top 'return_count' items from the sorted list
        return matching_info[:return_count] if matching_info else []

    def find_donor_id_with_name_and_address(
        self, name_address_string, threshold=70, return_count=100
    ):
        """
        Find best matching donor ID based on name and address.
        Returns empty string if no match found.
        """
        try:
            print(f"{name_address_string} {threshold} {return_count}")

            # Make sure name_address_string is valid
            if not name_address_string or not isinstance(name_address_string, str):
                return ""

            # Find what is the closest match
            close_info = self.improved_find_close_name_address(
                name_address_string, threshold, return_count
            )

            if close_info and len(close_info) > 0:
                print(f"Best DonorID: {close_info[0][1]}")
                return close_info[0][1]
            else:
                return ""

        except Exception as e:
            print(f"Something happened: {e}")
            return ""

    def search_for_donor_by_phone(self, s_phone):
        """
        Find donor by phone number across multiple phone fields.
        Returns tuple of (constid, name with phone field) or ("", "") if not found.
        """
        try:
            if not s_phone or not isinstance(s_phone, str) or not s_phone.strip():
                return "", ""

            # Ensure data is available
            if self.data is None or self.data.empty:
                return "", ""

            import re

            # Clean the input phone number by removing all non-numeric characters and leading 1
            s_phone_clean = re.sub("[^0-9]", "", s_phone).lstrip("1")

            # Exit early if phone is too short after cleaning
            if len(s_phone_clean) < 7:
                return "", ""

            # Define the phone fields to search in
            phone_fields = [
                "phone",
                "phone 1",
                "phone 2",
                "phone 3",
                "phone 4",
                "phone 5",
            ]

            for field in phone_fields:
                # Skip if field doesn't exist in the data
                if field not in self.data.columns:
                    continue

                # Convert values to string and clean them
                try:
                    # Clean the phone numbers in the dataset and remove leading 1
                    cleaned_phone_numbers = (
                        self.data[field]
                        .fillna("")
                        .astype(str)
                        .apply(lambda x: re.sub("[^0-9]", "", str(x)).lstrip("1"))
                    )

                    # Search for matching phone numbers
                    matches = cleaned_phone_numbers == s_phone_clean
                    if matches.any():
                        row = self.data.loc[matches].iloc[0]
                        return (
                            str(row["constid"]),
                            f"{row['last']} {row['first']} {field}",
                        )
                except Exception as e:
                    print(f"Error processing phone field '{field}': {e}")
                    continue

            # If no matching record is found in any of the fields
            return "", ""

        except Exception as e:
            print(f"Error in search_for_donor_by_phone: {e}")
            return "", ""

    def get_donor_by_phone(self, s_phone):
        try:
            if not s_phone.strip():
                return ""

            # Clean the input phone number by removing all non-numeric characters and leading 1
            s_phone_clean = re.sub("[^0-9]", "", s_phone).lstrip("1")

            # Define the phone fields to search in
            phone_fields = [
                "phone",
                "phone 1",
                "phone 2",
                "phone 3",
                "phone 4",
                "phone 5",
            ]

            for field in phone_fields:
                # Clean the phone numbers in the dataset and remove leading 1
                cleaned_phone_numbers = self.data[field].apply(
                    lambda x: re.sub("[^0-9]", "", str(x)).lstrip("1")
                )

                # Search for matching phone numbers
                row = self.data[cleaned_phone_numbers == s_phone_clean]
                if not row.empty:
                    return row.iloc[0]["constid"]

            # If no matching record is found in any of the fields
            return ""

        except KeyError:
            return ""


########################################################################################################

if __name__ == "__main__":
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
    master_data = DonorData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("donor_master")
        ),
        os.path.join(
            oca_config.get_value("config_path"),
            oca_config.get_value("additional_donors"),
        ),
        oca_config,
    )

    df = pd.read_csv("nobc_returns_output.csv")
    df["Match Percentage"] = ""
    df["Donor ID"] = ""
    df["Street Match"] = ""

    def get_first_number(s):
        m = re.search(r"\b(\d+)\b", str(s))
        return m.group(1) if m else None

    for idx, row in df.iterrows():
        val = str(row.get("Name and Address", "")).strip()
        if not val or val.lower() == "nan":
            continue

        res = master_data.improved_find_close_name_address(val, 70, 3)
        print(f"Row {idx} search: {val}")
        print(f"Returned matches: {res}")

        mp, did, street_match = "", "", ""
        if isinstance(res, list) and res:
            first = res[0]
            if isinstance(first, (tuple, list)) and len(first) >= 8:
                mp = first[0]
                did = first[1]
                street_match = f"{first[3]} {first[2]}, {first[4]}, {first[5]}, {first[6]} {first[7]}"
            elif isinstance(first, (tuple, list)) and len(first) >= 2:
                mp = first[0]
                did = first[1]
                street_match = " ".join(map(str, first[2:]))

        df.at[idx, "Match Percentage"] = mp
        df.at[idx, "Donor ID"] = did
        df.at[idx, "Street Match"] = street_match

    for idx, row in df.iterrows():
        val = str(row.get("Name and Address", "")).strip()
        street_match = str(row.get("Street Match", "")).strip()

        if not val:
            df.at[idx, "Street Match"] = ""
            df.at[idx, "Donor ID"] = ""
            df.at[idx, "Match Percentage"] = ""
            print(f"Row {idx}: Name/Addr is blank → clearing fields.")
            continue

        num_name_addr = get_first_number(val)
        num_street_match = get_first_number(street_match)

        print(f"Row {idx}:")
        print(f"  Name/Addr: {val}  (First #: |{num_name_addr}|)")
        print(f"  StreetMatch: {street_match}  (First #: |{num_street_match}|)")

        if num_name_addr != num_street_match:
            df.at[idx, "Street Match"] = ""
            df.at[idx, "Donor ID"] = ""
            df.at[idx, "Match Percentage"] = ""

    df.to_csv("no_bc_update.csv", index=False)

    exit(1)

    print(master_data.find_close_first_last("Jaekee", "Gray", 90, 2))

    the_search = "Jaekee Gray 600 Barefoot Blvd Sebastian FL 32976"
    print(master_data.improved_find_close_name_address(the_search, 80, 3))
    exit(1)

    # Try out the new search capability.
    #
    new_row = {}

    # while True:
    #     email_to_find = input("Enter the email: ")
    #     print(master_data.find_best_email_match(email_to_find))

    # while True:
    #     phone_to_find = input("Enter the phone number: ")
    #     print(master_data.search_for_donor_by_phone(phone_to_find))

    while True:
        name_address_string = input("Enter name and address to find: ")
        print(master_data.find_donor_id_with_name_and_address(name_address_string))
        input("WAIT...")
        close_info = master_data.improved_find_close_name_address(name_address_string)

        if close_info:
            # Flatten the list of tuples and join all elements into a single string
            comments3 = ", ".join(f"({', '.join(map(str, tpl))})" for tpl in close_info)
            print(comments3)

            print(close_info[0])
            print(close_info[0][1])
            print(close_info[0][3].lower())
        else:
            print("Nothing found...")
            continue

        # Lets see if the best match has the first name in the original address string.
        if close_info and close_info[0][3].lower() in name_address_string.lower():
            print(f"Close: {close_info}")
            new_row["constid"] = close_info[0][1]
            new_row["first"] = close_info[0][3]
            new_row["last"] = close_info[0][2]
            new_row["address"] = close_info[0][4]

            match = re.search(r"\d+ ", new_row["address"])
            street_number = match.group(0) if match else ""

            if street_number in name_address_string:
                new_row["city_st_zip"] = (
                    close_info[0][5] + " " + close_info[0][6] + " " + close_info[0][7]
                )

            print(new_row)
        else:
            # If the main name and address fails lets try what is likely
            # the name.
            the_first_last_name = get_first_last_name(name_address_string)

            # Lets see if we can find them from just some of the name.
            close_info = master_data.find_close_first_and_last(the_first_last_name)

            if close_info:
                # Flatten the list of tuples and join all elements into a single string
                new_row["comments3"] = ", ".join(
                    f"({', '.join(map(str, tpl))})" for tpl in close_info
                )
                print(new_row["comments3"])

            print(the_first_last_name)
            print(close_info)

            input("WAIT 1...")
            if close_info and close_info[0][3].lower() in name_address_string.lower():
                print(f"Close: {close_info}")
                new_row["constid"] = close_info[0][1]
                new_row["first"] = close_info[0][2]
                new_row["last"] = close_info[0][3]
                new_row["address"] = close_info[0][4]
                new_row["city_st_zip"] = (
                    close_info[0][5] + " " + close_info[0][6] + " " + close_info[0][7]
                )
                new_row["notes"] = (
                    "Double check constid one selected but address is different."
                )
            else:
                new_row["constid"] = ""
                new_row["first"] = ""
                new_row["last"] = ""
                new_row["address"] = ""
                new_row["city_st_zip"] = ""
                print("Nothing found for main string or name part.")

    exit(1)

    # print(master_data.get_donor_by_id("2009-72989"))

    # print(master_data.get_parish_membership_by_constid("1-44-906217"))
    print(master_data.get_all_phone_numbers("2009-61922"))
    # print(master_data.get_last_gift_id("1-44-906217"))
    # print(master_data.get_donor_info("2014-10179"))
    the_list, found_one, the_dict = master_data.new_find_close_address(
        "Marsh Fern Drive", "Orlando", "FL"
    )

    for i in the_list:
        print(i)

    print(the_dict)
    print(found_one)

    exit(1)

    constid_found, data_returned = master_data.get_visitor_parish_constid("11")
    constid_found, data_returned = master_data.get_visitor_parish_constid("D")
    constid_found, data_returned = master_data.get_visitor_parish_constid("94")

    print(master_data.get_donor_by_phone("(407) 227-3506"))
    print(master_data.get_donor_by_phone("555-555-1234"))

    search_string = "Altamonte Spgs"
    search_string = "Pintoje Gonzalez"
    print(f"Matching names for '{search_string}':")
    matches = master_data.find_id_by_partial_string(search_string)
    if isinstance(matches, list):
        for match in matches:
            print(match)
    else:
        print(matches)

    print("-" * 80)

    email_matches = master_data.find_close_email("charlesroot@hotmail.com")
    if isinstance(email_matches, list):
        for match in email_matches:
            print(match)
    else:
        print(email_matches)

    print("-" * 80)

    name_matches = master_data.find_close_first_last("james", "root")
    if isinstance(name_matches, list):
        for match in name_matches:
            print(match)
    else:
        print(name_matches)

    print("-" * 80)

    address_matches = master_data.find_close_address("Marsh Fern Dr", "Orlando", "FL")
    if isinstance(address_matches, list):
        for match in address_matches:
            print(match)
    else:
        print(address_matches)

    print("-" * 80)

    print(master_data.get_donor_info("2-62-005052"))

    master_data.save_new_constituents("new_d120_donors.csv")

    exit(1)

    # print(master_data.find_duplicate_rows("constid"))

    print(master_data.get_donor_by_id("2-62-004846"))

    print(master_data.get_donor_by_id("2024D-1"))

    new_id = master_data.create_new_constituent_id()
    print(f"New constid: {new_id}")

    print(master_data.get_columns())
    master_data.add_donor(
        [
            f"constid||{new_id}",
            "Key Indicator||D1",
            "First Name||John",
            "last||Wayne",
            "address1||123 Main St",
            "city||Anytown",
            "state||CA",
            "zip||12345",
            "phone||555-555-1234",
        ]
    )
    master_data.add_donor(
        [
            f"constid||{new_id}",
            "Key Indicator||D1",
            "First Name||John",
            "last||Wayne",
            "address1||123 Main St",
            "city||Anytown",
            "state||CA",
            "zip||12345",
            "phone||555-555-1234",
        ]
    )

    name_matches = master_data.find_close_first_last("Johnn", "Waynne")
    if isinstance(name_matches, list):
        for match in name_matches:
            print(match)
    else:
        print(name_matches)

    print("-" * 80)
