# -----------------------------------------------------------------------------
# Purpose: This script provides helper utilities for MongoDB access. It
#          manages the encryption and decryption of data fields when necessary
#          and abstracts the complexities of interacting with and updating
#          records in MongoDB for new donors.
# -----------------------------------------------------------------------------
#  Copyright (C) 2024 Light Castle, LLC. All Rights Reserved.
# -----------------------------------------------------------------------------
#  Permission to use, copy, modify, and distribute this software and its
#  documentation for use by Light Castle customers, without fee and without
#  a signed licensing agreement, is hereby granted, provided that the above
#  copyright notice, this paragraph appear in all copies, modifications,
#  and distributions.
#
#  Contact Light Castle, LLC, located in Orlando, FL, (407) 925-7076, for
#  other commercial licensing opportunities.
# -----------------------------------------------------------------------------

import os
import re

import bson
import pandas as pd
from pymongo import MongoClient

from config_reader import TOMLConfig
from encryption_utils import DataFrameEncryptor, EncryptionUtils


class MongoNewDonorDataUtil:
    def __init__(self, oca_config, collection_name="new_donors"):
        self.encryption_utils = EncryptionUtils(oca_config)
        self.config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
        self.mongo_db_name = self.get_monogdb_db_name()
        self.collection_name = collection_name  # Use the provided collection name

        # These are the fields that should be encrypted when stored online.
        self.columns_to_encrypt = [
            "first",
            "last",
            "address1",
            "email",
            "phone",
            "middle",
            "city",
            "state",
            "zip",
            "note",
            "First Name",
            "Last Name",
            "Address Line 1",
            "Address Line 2",
            "Email",
            "Phone Number",
            "Spouse First Name",
            "Spouse Last Name",
            "2025 OCA Total",
            "2024 OCA Total",
            "2023 OCA Total",
            "2022 OCA Total",
            "2021 OCA Total",
            "2020 OCA Total",
            "2019 OCA Total",
            "2018 OCA Total",
            "2017 OCA Total",
            "2016 OCA Total",
            "Last Gift Fund ID",
            "Last Gift Fund Description",
            "Middle Name",
            "Addressee",
            "Salutation",
            "Nickname",
            "Maiden Name",
            "Inactive",
            "Deceased",
            "Marital Status",
            "Spouse Title 1",
            "Spouse Title 2",
            "Spouse Middle Name",
            "Spouse Suffix 1",
            "Spouse Suffix 2",
            "Spouse Nickname",
            "Spouse Maiden Name",
            "Spouse Inactive",
            "Spouse Deceased",
            "Address Line 3",
            "City",
            "State",
            "Zip",
            "Address Date To",
            "Phone Type",
            "Phone Number_1",
            "Phone Type_1",
            "Phone Number_2",
            "Phone Type_2",
            "Phone Number_3",
            "Phone Type_3",
            "Phone Number_4",
            "Phone Type_4",
            "Phone Number_5",
            "Phone Type_5",
            "Email Type",
            "Email_1",
            "Email Type_1",
            "Last Gift Fund ID_1",
            "Last Gift Fund Description_1",
            "Last Gift Fund ID_2",
            "Last Gift Fund Description_2",
            "Parish Membership",
            "Member Date From",
            "Member Date To",
            "Parish Membership_1",
            "Member Date From_1",
            "Member Date To_1",
            "Parish Membership_2",
            "Member Date From_2",
            "Member Date To_2",
            "Parish Membership_3",
            "Member Date From_3",
            "Member Date To_3",
            "Parish Membership_4",
            "Member Date From_4",
            "Member Date To_4",
            "Parish Membership_5",
            "Member Date From_5",
            "Member Date To_5",
            "Parish Membership_6",
            "Member Date From_6",
            "Member Date To_6",
            "Merged Constituent ID",
            "Merged Constituent ID Date",
            "Merged Constituent ID_1",
            "Merged Constituent ID Date_1",
            "ID2 Merged",
            "ID2 Merged Date",
            "ID2 Merged_1",
            "ID2 Merged Date_1",
            "ID2 Merged_2",
            "ID2 Merged Date_2",
            "ID2 Merged_3",
            "ID2 Merged Date_3",
            "Language",
        ]

    def load_dataframe_into_mongodb(self, df):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            self.clear_collection()

            df = df.astype(str)

            # Encrypt sensitive fields in the DataFrame
            df = self.encrypt_sensitive_fields(df)

            # Convert DataFrame records to a list of dictionaries
            records = df.to_dict(orient="records")

            # Insert records into the MongoDB collection
            collection.insert_many(records)

            print(
                f"Loaded {len(records)} records into collection '{self.collection_name}'"
            )

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def encrypt_sensitive_fields(self, df):
        for field in self.columns_to_encrypt:
            if field in df.columns:
                df[field] = df[field].apply(self.encryption_utils.encrypt_data)
        return df

    def get_monogdb_db_name(self):
        return self.config.get_value("database.mongo_db_name")

    def get_collection_name(self, collection_name):
        return self.config.get_value(f"database.{collection_name}")

    def get_mongo_access_string(self):
        return self.config.get_value("database.access")

    def count_records_in_collection_name(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Count the number of records in the collection
            record_count = collection.count_documents({})

            return record_count

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def clear_collection(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Clear the existing collection
            collection.delete_many({})

            print(f"Cleared collection '{self.collection_name}'")

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def update_record(self, record_id, update_fields_str):
        try:
            # if isinstance(record_id, str):
            #     record_id = bson.ObjectId(
            #         record_id
            #     )  # Convert the string to an ObjectId

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Split the update_fields_str into field-value pairs
            field_value_pairs = update_fields_str.split("||")

            update_data = {}
            for field_value in field_value_pairs:
                field, value = field_value.split("::")

                # Check if the field needs encryption
                if field in self.columns_to_encrypt:
                    # Encrypt the value
                    encrypted_value = self.encryption_utils.encrypt_data(value)
                    update_data[field] = encrypted_value
                else:
                    update_data[field] = value

            print(update_data)

            result = collection.update_one(
                {"constid": record_id}, {"$set": update_data}
            )

            if result.modified_count > 0:
                print(f"Record with constid {record_id} updated successfully.")
            else:
                print(f"No record with constid {record_id} found for update.")

        except bson.errors.InvalidId as e:
            print(f"Invalid ObjectId: {record_id}")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update record."
            )

    def add_record(self, new_fields_dict, col_name_list):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Check if a record with the same constid already exists.
            if 'constid' in new_fields_dict and collection.count_documents({'constid': new_fields_dict['constid']}) > 0:
                print(f"Record with constid {new_fields_dict['constid']} already exists.")
                return

            # Create an empty DataFrame from the column name list
            df = pd.DataFrame(columns=col_name_list)
            if "_id" in df.columns:
                df.drop("_id", axis=1, inplace=True)

            # Initialize a dictionary to store the new data
            new_data = {col: "" for col in col_name_list if col != "_id"}

            # Populate the new_data dictionary with values from new_fields_dict
            for field, value in new_fields_dict.items():
                if field in new_data:
                    new_data[field] = value.strip()  # Assuming values are strings

            # Encrypt fields that haven't been encrypted yet
            for field in col_name_list:
                if field in self.columns_to_encrypt and field in new_data:
                    encrypted_value = self.encryption_utils.encrypt_data(new_data[field])
                    new_data[field] = encrypted_value

            # Add the new data to the DataFrame
            df = pd.concat([df, pd.DataFrame([new_data])], ignore_index=True)

            # df = pd.concat([df, new_data], ignore_index=True)

            # Insert records into the MongoDB collection
            records = df.to_dict(orient="records")
            result = collection.insert_many(records)

            if result.inserted_ids:
                print(f"New records added successfully with _id {result.inserted_ids}.")
            else:
                print("Failed to add new record.")

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB or add new record.")

    def get_dictionary(self, df):
        # Check if 'constid' is a column in the DataFrame
        if 'constid' not in df.columns:
            print("Error: 'constid' column not found in the DataFrame.")
            return {}

        # Initialize dictionary and counters for each year dynamically
        constid_dict = {}
        year_counters = {}

        # Regex pattern to extract year from 'constid' (expects format like NW-2024D-xxxx)
        year_pattern = re.compile(r'(\b20\d{2})D-')  # Looks for '20XXD-' pattern anywhere in string

        # Iterate over each row in the DataFrame
        for _, row in df.iterrows():
            constid = row['constid']

            # Extract the year from constid using regex
            match = year_pattern.search(constid)
            if match:
                year = match.group(1)  # Extracted year (e.g., "2024", "2025", etc.)
            else:
                print(f"Warning: Unable to extract year from constid '{constid}', skipping.")
                continue  # Skip if year format is incorrect

            # Initialize the counter for the year if not present
            if year not in year_counters:
                year_counters[year] = 1

            # Generate unique key and store in dictionary
            constid_dict.setdefault(constid, f"{year}D{year_counters[year]}")
            year_counters[year] += 1  # Increment the counter for this year

        return constid_dict

    def get_collection_as_dataframe(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Retrieve all records from the collection
            cursor = collection.find()

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            df['2023 OCA Total'] = df['2022 OCA Total']

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            df = df.sort_values(by='_id')

            df = df.astype(str)

            return df

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def get_collection_as_encrypted_dataframe(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.collection_name]

            # Retrieve all records from the collection
            cursor = collection.find()

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            return df

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def decrypt_sensitive_fields(self, df):
        try:
            for field in self.columns_to_encrypt:
                if field in df.columns:
                    df[field] = df[field].apply(self.encryption_utils.decrypt_data)
            return df

        except Exception as e:
            print(f"Exception {e} occurred while decrypting sensitive fields.")

##################################### MAIN #############################################

if __name__ == "__main__":
    #test_data_file = "./config_data/master_donor_additions.csv"

    # Load the TOML configuration file.
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    mongo_new_donor_util_obj = MongoNewDonorDataUtil(oca_config)

    tmp_df = mongo_new_donor_util_obj.get_collection_as_dataframe()
    tmp_df.to_csv("new_donors.csv", index=False)

    exit(0)
    tmp_dict = mongo_new_donor_util_obj.get_dictionary(tmp_df)

    print(tmp_dict)
    #tmp_df.to_csv("remove_new_donor_info.csv", index=False,)

    exit(0)

    # print(f"Preparing to load {test_data_file} into MongoDB.")
    # input(
    #     "Press ENTER to continue...NOTE: Collection will be cleared before loading data."
    # )

    # # Read in the test data.
    # test_df = pd.read_csv(test_data_file, dtype=str)
    # test_df.fillna("", inplace=True)

    # print(test_df)

    # # Load the dataframe into MongoDB.
    # mongo_new_donor_util_obj.load_dataframe_into_mongodb(test_df)

    # print(
    #     f"{mongo_new_donor_util_obj.count_records_in_collection_name()} records loaded."
    # )

    # good_df = mongo_new_donor_util_obj.get_collection_as_encrypted_dataframe()
    # print(good_df)
