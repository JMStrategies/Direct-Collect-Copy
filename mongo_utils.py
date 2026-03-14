# -----------------------------------------------------------------------------
# Purpose: This script provides helper utilities for MongoDB access. It
#          manages the encryption and decryption of data fields when necessary
#          and abstracts the complexities of interacting with and updating
#          records in MongoDB. For editing, it maintains two dataframes: one
#          for the original data and another for the updated data. A routine
#          is used to identify the fields that have been modified,
#          streamlining the presentation of edited content
#          to the user and facilitating updates to the MongoDB
#          collection for donations.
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

# Standard library imports
import calendar
import csv
import os
import re
import shutil
from datetime import datetime

# Third-party library imports
import bson
import pandas as pd
import xlsxwriter
from bson.objectid import ObjectId
from fpdf import FPDF
from openai import OpenAI
from openpyxl import load_workbook
from openpyxl.cell import MergedCell
from openpyxl.styles import Alignment
from pymongo import MongoClient
from pymongo.operations import UpdateMany, UpdateOne
from rich.console import Console
from rich.table import Table
from tabulate import tabulate

# Local application imports
from config_reader import TOMLConfig
from encryption_utils import EncryptionUtils
from mongo_new_donor_utils import MongoNewDonorDataUtil
from parish_utils import ParishData


# Class the encapsulates the access to MongoDB.
#
class MongoDBDataUtil:
    def __init__(self, oca_config):
        self.encryption_utils = EncryptionUtils(oca_config)
        self.config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
        self.mongo_db_name = self.get_monogdb_db_name()
        self.batch_collection = self.get_collection_name("batch_collection")

        # These are the fields that should be encrypted when stored online.
        self.columns_to_encrypt = [
            "first",
            "middle",
            "last",
            "amount",
            "ocr_chk_amt",
            "ocr_donation_amt",
            "ocr_chk_written_amt",
            "phone",
            "address1",
            "address2",
            "city",
            "state",
            "zip",
            "email",
            "cc_name",
            "cc_type",
            "cvv",
            "cc_num",
            "cc_exp",
            "note",
        ]

        # Define the new attribute
        self.columns_to_adjust_case = [
            "title",
            "first",
            "last",
            "city",
            "middle",
            "address1",
            "address2",
            "cc_name",
            "note",
        ]

    def adjust_case_sensitive_fields(self, df):
        for field in self.columns_to_adjust_case:
            if field in df.columns:
                df[field] = df[field].str.title()  # Adjust string to title case
        return df

    def adjust_case_of_string(self, value):
        return value.title()  # Adjust a single string to title case

    def extract_batch_number(self, input_string):
        # Define a regex pattern to match the batch number with 5 digits
        batch_number_pattern = r"batch_(\d{5})"

        # Use re.search to find the match and extract the batch number
        match = re.search(batch_number_pattern, input_string)
        if match:
            return match.group(1)
        else:
            return None

    def load_dataframe_into_mongodb(self, df):
        # Check if the DataFrame is empty
        if df.empty:
            print("The DataFrame is empty. No records to load into MongoDB.")
            return

        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            df = df.astype(str)

            # Adjust case of specified fields in the DataFrame
            df = self.adjust_case_sensitive_fields(df)

            # Encrypt sensitive fields in the DataFrame
            df = self.encrypt_sensitive_fields(df)

            # Convert DataFrame records to a list of dictionaries
            records = df.to_dict(orient="records")

            # Insert records into the MongoDB collection
            collection.insert_many(records)

            print(
                f"Loaded {len(records)} records into collection '{self.batch_collection}'"
            )

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def encrypt_sensitive_fields(self, df):
        for field in self.columns_to_encrypt:
            if field in df.columns:
                df[field] = df[field].apply(self.encryption_utils.encrypt_data)
        return df

    def get_gift_id_path(self):
        return self.config.get_value("gift_id_path")

    def get_monogdb_db_name(self):
        return self.config.get_value("database.mongo_db_name")

    def get_collection_name(self, batch_collection):
        return self.config.get_value(f"database.{batch_collection}")

    def get_mongo_access_string(self):
        return self.config.get_value("database.access")

    def count_records_in_batch_collection(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Count the number of records in the collection
            record_count = collection.count_documents({})

            return record_count

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def find_batches_matching_constituent_id(self, constituent_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Filter documents where 'Constituent Id' matches the provided value
            query = {"constid": constituent_id}
            matching_batches = collection.find(query)

            # Create a list of 'batch' column values from matching documents
            batch_list = [batch["batch"] for batch in matching_batches]

            if not batch_list:
                return [f"No batches have donor id of {constituent_id}"]

            return batch_list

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
            collection = db[self.batch_collection]

            # Clear the existing collection
            collection.delete_many({})

            print(f"Cleared collection '{self.batch_collection}'")

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def update_records_with_batch_and_deposit_date(self, batch, deposit_date):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Prepare the update data
            update_data = {"depositDate": deposit_date}

            # Update all records matching the batch
            result = collection.update_many({"batch": batch}, {"$set": update_data})

            if result.modified_count > 0:
                print(
                    f"Updated {result.modified_count} records for batch {batch} to deposit date of {deposit_date}."
                )
            else:
                print(f"No records found with batch {batch} for update.")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update records."
            )

    def update_record(self, record_id, update_fields_str):
        try:
            if isinstance(record_id, str):
                record_id = bson.ObjectId(
                    record_id
                )  # Convert the string to an ObjectId

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Split the update_fields_str into field-value pairs
            field_value_pairs = update_fields_str.split("||")

            update_data = {}
            for field_value in field_value_pairs:
                field, value = field_value.split("::")

                if field in self.columns_to_adjust_case:
                    value = self.adjust_case_of_string(value)

                # Check if the field needs encryption
                if field in self.columns_to_encrypt:
                    # Encrypt the value
                    encrypted_value = self.encryption_utils.encrypt_data(value)
                    update_data[field] = encrypted_value
                else:
                    update_data[field] = value

            result = collection.update_one({"_id": record_id}, {"$set": update_data})

            if result.modified_count > 0:
                print(f"Record with _id {record_id} updated successfully.")
                return True
            else:
                print(f"No record with _id {record_id} found for update.")
                return False

        except bson.errors.InvalidId:
            print(f"Invalid ObjectId: {record_id}")
            return False

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update record."
            )
            return False

    def update_record_with_dict(self, record_id, update_dict):
        try:
            # Convert the string to an ObjectId
            if isinstance(record_id, str):
                record_id = bson.ObjectId(record_id)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            update_data = {}

            for update_entry in update_dict:
                column = update_entry.get("column")
                value = update_entry.get("value")
                new_value = update_entry.get("new_value")

                if column is not None and new_value is not None:
                    if column in self.columns_to_encrypt:
                        # Encrypt the value
                        update_data[column] = self.encryption_utils.encrypt_data(
                            new_value
                        )
                    else:
                        print(f"Setting: '{column}' to '{new_value}'")
                        update_data[column] = new_value

                    print(
                        f"Updating column '{column}' value '{value}' to new value '{new_value}'"
                    )

                    result = collection.update_one(
                        {"_id": record_id}, {"$set": update_data}
                    )

                    if result.modified_count > 0:
                        print(f"Record with _id {record_id} updated successfully.")
                    else:
                        print(f"No record with _id {record_id} found for update.")
                else:
                    print(
                        "Invalid update dictionary entry. Please provide 'column,' 'value,' and 'new_value' with matching lengths."
                    )

        except bson.errors.InvalidId:
            print(f"Invalid ObjectId: {record_id}")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update record."
            )

    def get_collection_as_dataframe(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Retrieve all records from the collection
            cursor = collection.find()

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            df = df.astype(str)

            return df

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")

    def new_donors_get_collection_as_dataframe(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to filter records where constid starts with "NW-2025D"
            query = {"constid": {"$regex": "^NW-2025D"}}
            cursor = collection.find(query)

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            if df.empty:
                print("No records found matching NW-2025D.")
                return df  # Return an empty DataFrame if no results

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            # Convert all columns to string
            df = df.astype(str)

            return df

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")
            return pd.DataFrame()  # Return an empty DataFrame on

    def get_collection_as_encrypted_dataframe(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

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

    def get_df_by_batch(self, batch):
        try:
            # Convert the batch integer to a zfill(5) formatted string
            batch_str = str(batch).zfill(5)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find documents where 'batch' field matches batch_str
            # cursor = collection.find({"batch": batch_str})
            cursor = collection.find({"batch": batch_str}).sort([("$natural", 1)])

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            if len(df) > 0:
                # Decrypt sensitive fields if needed
                df = self.decrypt_sensitive_fields(df)

                # Provide a consistent order to the records.
                df = df.sort_values(by="formFront")

                df = df.reset_index(drop=True)

                df = df.astype(str)

            return df

        except Exception as e:
            print(f"Exception {e} occurred while fetching data by batch from MongoDB.")

    def get_df_by_batch_show_paycash(self, batch):
        try:
            # Convert the batch integer to a zfill(5) formatted string
            batch_str = str(batch).zfill(5)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find documents where 'batch' field matches batch_str
            # cursor = collection.find({"batch": batch_str})
            cursor = collection.find({"batch": batch_str}).sort([("$natural", 1)])

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            if len(df) > 0:
                # Decrypt sensitive fields if needed
                df = self.decrypt_sensitive_fields(df)

                # Provide a consistent order to the records.
                df = df.sort_values(by="formFront")

                df = df.reset_index(drop=True)

                df = df.astype(str)

                # Filter rows with 'gftype' equal to 'Pay-cash'
                pay_cash_rows = df[
                    (df["gftype"] == "Pay-cash")
                    & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
                ]

                # Duplicate and set 'gftype' to 'Pledge' for the filtered rows
                duplicates = pay_cash_rows.copy()
                duplicates["gftype"] = "Pledge"

                # Concatenate the original DataFrame and the duplicated rows
                df = pd.concat([df, duplicates], ignore_index=True)

                df = df.sort_values(by=["_id"])

                # For Pay-cash rows, set 'gftamt' to 'init_payment'
                df.loc[df["gftype"] == "Pay-cash", "gftamt"] = df["init_payment"]

                # Remove pledges with 'gftype' equal to 'Pledge' because we added paycash``
                df = df[df["gftype"] != "Pledge"]

            return df

        except Exception as e:
            print(f"Exception {e} occurred while fetching data by batch from MongoDB.")

    # Retrieves a set of unique 'batch' values from MongoDB for a given deposit_date.
    #
    def get_batches_for_deposit_date(self, deposit_date):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query MongoDB for documents matching the deposit_date
            cursor = collection.find(
                {"depositDate": deposit_date}, {"batch": 1, "_id": 0}
            )

            # Extract unique 'batch' values and return as a set
            batch_list = sorted(
                {record["batch"] for record in cursor if "batch" in record}
            )

            return batch_list

        except Exception as e:
            print(f"Exception {e} occurred while fetching batch data from MongoDB.")
            return set()

    def get_df_by_deposit_date(self, deposit_date):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find documents where 'batch' field matches batch_str
            # cursor = collection.find({"batch": batch_str})
            cursor = collection.find({"depositDate": deposit_date}).sort(
                [("$natural", 1)]
            )

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            if len(df) > 0:
                # Decrypt sensitive fields if needed
                df = self.decrypt_sensitive_fields(df)

                # Provide a consistent order to the records.
                df = df.sort_values(by="formFront")

                df = df.reset_index(drop=True)

                df = df.astype(str)

            return df

        except Exception as e:
            print(f"Exception {e} occurred while fetching data by batch from MongoDB.")

    def get_batches_with_payment_methods(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Aggregation pipeline to group documents by batch_id and collect the payment_method
            pipeline = [
                {
                    "$group": {
                        "_id": "$batch_id",
                        "payment_method": {"$first": "$payment_method"},
                    }
                },
                {"$project": {"batch_id": "$_id", "payment_method": 1, "_id": 0}},
            ]

            result = list(collection.aggregate(pipeline))

            # Prepare the batch_payment_methods list based on the aggregation result
            batch_payment_methods = [f"{doc['batch_id']}" for doc in result]

            # Sort the list alphabetically before returning
            batch_payment_methods.sort()

            if not batch_payment_methods:
                return ["No batches exist in the database."]
            else:
                return batch_payment_methods

        except Exception as e:
            print(
                f"Exception {e} occurred while fetching batch values and payment methods from MongoDB."
            )
            return []

    # List all of the unique package codes in all donations.
    #

    def get_package_codes(self):
        try:
            print("Retrieving all the package codes.")

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find all records, but only include the 'package' field
            all_records_cursor = collection.find({}, {"package": 1, "_id": 0})

            # Create a set for the 'package' field
            package_set = set()

            for record in all_records_cursor:
                package_value = record.get("package")
                if package_value and not package_value.lower().startswith("trans"):
                    package_set.add(package_value)

            # Print the set of unique package codes
            print(f"Unique package codes: {package_set}")

            return package_set

        except Exception as e:
            print(f"Exception {e} occurred while fetching package codes from MongoDB.")
            return None

    def get_pledge_batch_ids(self):
        try:
            print("Retrieving all batch IDs with gftype set to 'Pledge'.")

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find all records where 'gftype' is 'Pledge', including 'batch_id'
            pledge_records_cursor = collection.find(
                {"gftype": "Pledge"}, {"batch_id": 1, "_id": 0}
            )

            # Create a set for the 'batch_id' field
            batch_id_set = set()

            for record in pledge_records_cursor:
                batch_id_value = record.get("batch_id")
                if batch_id_value:
                    batch_id_set.add(batch_id_value)

            # Print the set of unique batch IDs
            print(f"Unique batch IDs with gftype 'Pledge': {batch_id_set}")

            return batch_id_set

        except Exception as e:
            print(f"Exception {e} occurred while fetching batch IDs from MongoDB.")
            return None

    # List all of the unique package codes in all donations.
    #

    def get_all_gift_types(self):
        try:
            print("Retrieving all the gift types.")

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find all records, but only include the 'gftype' field
            all_records_cursor = collection.find({}, {"gftype": 1, "_id": 0})

            # Create a set for the 'gftype' field
            gifts_set = set()

            for record in all_records_cursor:
                gift_value = record.get("gftype")
                if gift_value:
                    gifts_set.add(gift_value)

            # Print the set of unique package codes
            print(f"Unique gift types: {gifts_set}")

            return gifts_set

        except Exception as e:
            print(f"Exception {e} occurred while fetching gift types from MongoDB.")
            return None

    # List all of the unique package codes in all donations.
    #

    def get_all_deposit_dates(self):
        try:
            print("Retrieving all the gift types.")

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find all records, but only include the 'depositDate' field
            all_records_cursor = collection.find({}, {"depositDate": 1, "_id": 0})

            # Create a set for the 'depositDate' field
            ddate_set = set()

            for record in all_records_cursor:
                date_value = record.get("depositDate")
                if date_value:
                    ddate_set.add(date_value)

            # Print the set of unique package codes
            print(f"Unique deposit dates: {ddate_set}")

            return ddate_set

        except Exception as e:
            print(f"Exception {e} occurred while fetching deposit from MongoDB.")
            return None

    def get_batches_with_empty_who_edited(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find all batches where 'who_edited' is an empty string
            query_blank = {"who_edited": ""}

            # Find all batches matching the query for empty 'who_edited'
            empty_editor_batches_cursor = collection.find(query_blank)

            # Create a dictionary to count the occurrences of each batch_id
            batch_counts = {}
            for batch in empty_editor_batches_cursor:
                batch_id = batch.get("batch_id", "No batch_id found")
                batch_counts[batch_id] = batch_counts.get(batch_id, 0) + 1

            # Count total documents in the collection
            total_batches = collection.count_documents({})

            if not batch_counts:
                return ["All batches have been edited."]
            else:
                # Constructing the summary with each batch_id padded to 30 characters
                batch_summaries = [
                    f"{batch_id:<40} : {count} records not edited"
                    for batch_id, count in sorted(batch_counts.items())
                ]

                batch_summary_str = "\n".join(batch_summaries)
                return [f"Batches with unedited records are:\n\n{batch_summary_str}"]

        except Exception as e:
            print(f"Exception {e} occurred while fetching batch values from MongoDB.")
            return []

    def get_all_batch_values(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Use distinct to retrieve all unique values in the 'batch' column
            batch_values = collection.distinct("batch")

            if len(batch_values) == 0:
                return ["No batches exist in the database."]
            else:
                return batch_values

        except Exception as e:
            print(
                f"Exception {e} occurred while fetching all batch values from MongoDB."
            )
            return []

    def get_batches_with_empty_and_non_empty_who_edited(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Aggregation pipeline to calculate counts
            pipeline = [
                {
                    "$group": {
                        "_id": "$batch_id",
                        "total": {"$sum": 1},
                        "edited": {
                            "$sum": {"$cond": [{"$ne": ["$who_edited", ""]}, 1, 0]}
                        },
                    }
                },
                {
                    "$project": {
                        "batch_id": "$_id",
                        "_id": 0,
                        "edited": 1,
                        "not_edited": {"$subtract": ["$total", "$edited"]},
                    }
                },
                {"$sort": {"batch_id": 1}},  # Sort by batch_id in ascending order
            ]

            results = list(collection.aggregate(pipeline))
            total_not_edited = sum(result["not_edited"] for result in results)

            # Filter out batches where 0 not edited
            result_list = [
                f"Batch {result['batch_id']: <65} : {result['not_edited']: >2} not edited / {result['edited']: >2} edited"
                for result in results
                if result["not_edited"] > 0
            ] or ["Good news everything has been edited"]

            return result_list, total_not_edited

        except Exception as e:
            print(f"Exception {e} occurred while fetching batch values from MongoDB.")

    def show_batches_for_deposit_date(self, depositDate):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find unique batches for the provided depositDate
            unique_batches = collection.find({"depositDate": depositDate}).distinct(
                "batch"
            )

            if len(unique_batches) == 0:
                print(
                    f"There are no batches set for the deposit date {depositDate} in the database."
                )
            else:
                # Convert each batch to int for proper numeric sorting and filter out None or empty values
                batches_sorted = sorted(
                    [int(batch) for batch in unique_batches if batch not in (None, "")]
                )

                # Prepare data for tabulation
                table_data = [
                    [depositDate, ", ".join(str(batch) for batch in batches_sorted)]
                ]

                # Display the batches
                print(
                    tabulate(
                        table_data,
                        headers=["Deposit Date", "Batches"],
                        tablefmt="fancy_grid",
                    )
                )

            return True

        except Exception as e:
            print(
                f"Exception {e} occurred while fetching batches for the deposit date {depositDate} from MongoDB."
            )
            return False

    def show_check_batches_for_deposit_date(self, depositDate):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find unique batches for the provided depositDate
            unique_batches = collection.find({"depositDate": depositDate}).distinct(
                "batch_id"
            )

            if len(unique_batches) == 0:
                print(
                    f"There are no batches set for the deposit date {depositDate} in the database."
                )
            else:
                # Filter to only include batch_id that contains "_CHKS_" and exclude None or empty values
                batch_ids_filtered = [
                    batch_id
                    for batch_id in unique_batches
                    if "_CHKS_" in batch_id and batch_id not in (None, "")
                ]

                if len(batch_ids_filtered) > 0:
                    # Since batch_ids are not integers and we're filtering by a string pattern, we might not need to sort numerically, but we can still sort them alphabetically for consistency
                    batch_ids_sorted = sorted(batch_ids_filtered)

                    print(f"\n\nAll Check Batches for {depositDate}:")
                    print("=" * 80)
                    for a_batch in batch_ids_sorted:
                        print(a_batch)
                    print("=" * 80)

            return True

        except Exception as e:
            print(
                f"Exception {e} occurred while fetching batches for the deposit date {depositDate} from MongoDB."
            )
            return False

    # Retrieves and displays sorted deposit dates along with their unique batch values using Rich.
    #
    def list_deposit_dates(self):
        console = Console()

        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Retrieve all unique 'depositDate' values
            deposit_dates = collection.distinct("depositDate")

            # Convert to date objects for sorting, filtering out None and empty strings
            valid_dates = [
                (date, datetime.strptime(date, "%m-%d-%Y"))
                for date in deposit_dates
                if date not in (None, "")
            ]

            # Sort by actual date values
            deposit_dates_sorted = [
                date[0] for date in sorted(valid_dates, key=lambda x: x[1])
            ]

            if not deposit_dates_sorted:
                console.print(
                    "[bold red]There are no deposit dates set for anything in the database.[/bold red]"
                )
                return False

            # Create a Rich table
            table = Table(title="Deposit Date Information", show_lines=True)
            table.add_column("Deposit Date", style="cyan", justify="center")
            table.add_column("Batches", style="magenta")

            for dd in deposit_dates_sorted:
                # Retrieve unique batches for each depositDate
                unique_batches = collection.find({"depositDate": dd}).distinct("batch")

                # Format batch numbers as a comma-separated string
                batch_str = ", ".join(str(int(batch)) for batch in unique_batches)

                table.add_row(dd, batch_str)

            # Print the Rich table
            console.print(table)

            return True

        except Exception as e:
            console.print(
                f"[bold red]Exception occurred while fetching deposit dates: {e}[/bold red]"
            )
            return False

    def show_transmittal_batches(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find documents where 'batch_id' contains '-Trans_'
            filter_query = {"batch_id": {"$regex": "-Trans_"}}

            # Retrieve documents matching the filter
            documents = collection.find(filter_query, {"batch_id": 1, "depositDate": 1})

            # Dictionary to hold "digit-digit" as key and [full batch_id, depositDate] as value
            batch_info_dict = {}

            # Regular expression to match the rightmost "digit-digit" and any text to the right
            pattern = re.compile(r"(\d+)-(\d+)(_.+)?$")

            for doc in documents:
                batch_id = doc.get("batch_id", "")
                depositDate = doc.get(
                    "depositDate", "N/A"
                )  # Default to "N/A" if not present
                match = pattern.search(batch_id)
                if match:
                    # The "digit-digit" format and remaining string as key
                    key = (
                        (match.group(1)).zfill(2)
                        + "-"
                        + (match.group(2)).zfill(2)
                        + (match.group(3) if match.group(3) else "")
                    )
                    # [Full batch_id, depositDate] as value
                    batch_info_dict[key] = [batch_id, depositDate]

            # Convert the dictionary to a list of [key, full batch_id, depositDate] for table display
            table_data = [
                [key, value[0], value[1]]
                for key, value in sorted(batch_info_dict.items())
            ]

            if len(table_data) == 0:
                print("There are no transmittal batches in the database.")
            else:
                print("\nThe transmittal batches are:")
                # Print the table using tabulate
                print(
                    tabulate(
                        table_data,
                        headers=["Par-Trans Type", "Batch ID", "Deposit Date"],
                        tablefmt="fancy_grid",
                    )
                )

            return True

        except Exception as e:
            print(f"Exception {e} occurred while processing transmittal batch IDs.")
            return False

    def find_batches_user_edited(self, search_user):
        try:
            search_user = search_user.upper()

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Modify the filter to use regex for partial matching in 'who_edited'
            user_filter_query = {
                "who_edited": {
                    "$regex": f".*{search_user}.*",
                    "$options": "i",
                }  # Case-insensitive matching
            }

            # Use distinct to retrieve all unique 'batch_id' values that match the filter for the specified user
            batch_values_for_user = collection.distinct("batch_id", user_filter_query)

            result_list = []

            if batch_values_for_user:
                for batch in batch_values_for_user:
                    result_list.append(
                        f"Batch: {batch: <65} - Found user: {search_user}"
                    )
            else:
                result_list.append(f"No batches found edited by {search_user}")

            return result_list

        except Exception as e:
            print(f"Exception {e} occurred while fetching batch values from MongoDB.")

    def get_values_from_column(self, df, column_name):
        try:
            # Check if the specified column exists in the DataFrame
            if column_name not in df.columns:
                print(f"Column '{column_name}' does not exist in the DataFrame.")
                return []

            # Retrieve values from the specified column and convert them to a list
            values_list = df[column_name].astype(str).tolist()

            return values_list

        except Exception as e:
            print(f"Exception {e} occurred while retrieving values from the column.")

    def list_changed_fields(self, df1, df2):
        # Initialize a list to store changed field names
        changed_fields = []

        # Ensure both DataFrames have the same columns
        if not df1.columns.equals(df2.columns):
            raise ValueError("DataFrames must have the same column headers")

        # Iterate through rows and columns to compare values
        for index, row1 in df1.iterrows():
            row2 = df2.iloc[index]
            for column in df1.columns:
                if row1[column] != row2[column]:
                    changed_fields.append((index, column))

        return changed_fields

    def list_changed_columns(self, df1, df2):
        # Initialize a list to store changed column names and values
        changed_columns = []

        # Iterate through columns in both DataFrames
        for column in df1.columns:
            if column in df2.columns:
                # Check if the values in the column are different
                if not df1[column].equals(df2[column]):
                    # Find the indices where the values are different
                    diff_indices = df1[column] != df2[column]

                    # Create strings with column name, changed values, and new values
                    changes = {
                        "column": column,
                        "value": df1[column][diff_indices].iloc[0],
                        "new_value": df2[column][diff_indices].iloc[0],
                    }
                    changed_columns.append(changes)
            else:
                # Column exists in df1 but not in df2
                changes = {
                    "column": column,
                    "value": df1[column].iloc[0],
                    "new_value": None,
                }
                changed_columns.append(changes)

        return changed_columns

    def generate_update_list(self, changed_columns):
        update_list = []

        for change in changed_columns:
            column = change["column"]
            new_value = change["new_value"]

            if new_value is not None:
                update_value = f"{column}:{new_value}"
                update_list.append(update_value)

        return update_list

    def get_column_names_from_first_batch(self):
        df = self.get_df_by_batch(1)

        # Drop columns "_id" and "index" if they exist
        df = df.drop(columns=["_id", "index"], errors="ignore")

        # Return the column names
        return df.columns.tolist()

    def get_all_column_names(self):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Retrieve a single document from the collection
            single_document = collection.find_one()

            if single_document:
                # Get all keys (column names) from the document
                column_names = list(single_document.keys())
                column_names = [
                    col for col in column_names if col not in ["_id", "index"]
                ]

                return column_names
            else:
                print("No documents found in the collection.")
                return []

        except Exception as e:
            print(f"Exception occurred: {e}")
            return []

    def is_capital_campaign(self, batch_number):
        df = self.get_df_by_batch(batch_number)

        # Ensure the DataFrame is not empty and contains the 'batch_id' column
        if not df.empty and "batch_id" in df.columns:
            batch_id = df["batch_id"].iloc[0]

            # Check if 'CapitalCampaign' is in the batch_id (case-insensitive)
            if "capitalcampaign" in batch_id.lower():
                return True

        return False

    def get_batch_type_by_number(self, batch_number):
        # Get the DataFrame for the specified batch number
        df = self.get_df_by_batch(batch_number)

        # Check if the DataFrame is not empty
        if not df.empty and "batch" in df.columns:
            # Extract the batch value from the first row (assuming all rows have the same batch value)
            batch_value = df["batch_id"].iloc[0]

            # Extract the batch type by splitting the batch value and taking the part after the last underscore
            batch_type = batch_value.split("_")[-2]
            return batch_type
        else:
            return ""

    def is_parish_check_batch(self, batch_number):
        df = self.get_df_by_batch(batch_number)

        # Check if the DataFrame is not empty and 'batch_id' column is present
        if not df.empty and "batch_id" in df.columns:
            batch_id = df["batch_id"].iloc[0]

            # Check if the batch_id ends with '_PC'
            if not batch_id.endswith("_PC"):
                # Modify the batch_id to end with '_PC'
                df["batch_id"] = df["batch_id"].apply(lambda x: f"{x}_PC")
                # Additional logic to update the modified batch_id in your database can be added here
                return False
            return True

        return False

    def is_ss_batch(self, batch_number):
        df = self.get_df_by_batch(batch_number)

        # Check if the DataFrame is not empty and 'batch_id' column is present
        if not df.empty and "batch_id" in df.columns:
            batch_id = df["batch_id"].iloc[0]

            # Check if the batch_id ends with '_SS'
            if not batch_id.endswith("_SS"):
                df["batch_id"] = df["batch_id"].apply(lambda x: f"{x}_SS")
                return False
            return True

        return False

    # This will get the new donors as a dataframe and map the internal new donor constid
    # to the external new donor constid.
    #

    def get_new_donors_df(self, batch_ids):
        try:
            mongo_new_donor_util_obj = MongoNewDonorDataUtil(self.config)
            new_donor_df = mongo_new_donor_util_obj.get_collection_as_dataframe()
            new_donor_dict = mongo_new_donor_util_obj.get_dictionary(new_donor_df)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records where 'constid' starts with "NW-" and 'batch' is in batch_ids
            query = {"constid": {"$regex": "^NW-"}, "batch": {"$in": batch_ids}}

            # Find documents matching the query
            cursor = collection.find(query)

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            if not records:
                # print("NO RECORDS FOUND...")
                return pd.DataFrame()

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            df["org_constid"] = df["constid"]

            # Iterate through each row in the DataFrame and get the adjusted constid.
            for index, row in df.iterrows():
                # Check if the constid is in the new_donor_dict
                if row["constid"] in new_donor_dict:
                    # Update the constid in df with the value from new_donor_dict
                    df.at[index, "constid"] = new_donor_dict[row["constid"]]

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            # Define the columns to include in the specified order
            selected_columns = [
                "batch",
                "constid",
                "title",
                "first",
                "middle",
                "last",
                "suffix",
                "address1",
                "address2",
                "city",
                "state",
                "zip",
                "phone",
                "email",
                "inactive",
                "deceased",
                "divorced",
                "will",
                "parish",
                "sdeceased",
                "language",
                "note",
                "org_constid",
            ]

            if len(df) > 0:
                df = df.astype(str)

                df = df.sort_values(by=["batch", "formFront"])
                df = df.reset_index(drop=True)
                df = df[selected_columns]

            return df

        except Exception as e:
            print(f"Exception {e} occurred while exporting new donors from MongoDB.")
            return pd.DataFrame()  # Return an empty DataFrame on exception

    def export_new_donors(self, batch_ids, save_path="."):
        try:
            mongo_new_donor_util_obj = MongoNewDonorDataUtil(self.config)
            new_donor_df = mongo_new_donor_util_obj.get_collection_as_dataframe()
            # new_donor_df.to_csv("NEW_DONOR_RAW.csv", index=False, quoting=csv.QUOTE_ALL)
            new_donor_dict = mongo_new_donor_util_obj.get_dictionary(new_donor_df)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records where 'constid' starts with "NW-" and 'batch' is in batch_ids
            query = {"constid": {"$regex": "^NW-"}, "batch": {"$in": batch_ids}}

            # Find documents matching the query
            cursor = collection.find(query)

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            if not records:
                # print("NO RECORDS FOUND...")
                return pd.DataFrame()

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)
            df = df.fillna("")

            # Remove any rows where everything is blank.
            df["gender"] = ""

            # Iterate through each row in the DataFrame and get the adjusted constid.
            for index, row in df.iterrows():
                # Check if the constid is in the new_donor_dict
                if row["constid"] in new_donor_dict:
                    # Update the constid in df with the value from new_donor_dict
                    df.at[index, "constid"] = new_donor_dict[row["constid"]]
                else:
                    print(f"Not found |{row['constid']}|")

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            # Strip everything.
            for col in df.columns:
                if df[col].dtype == "object":  # Apply only to string columns
                    df[col] = df[col].map(
                        lambda x: x.strip() if isinstance(x, str) else x
                    )

            df.replace(["", " "], "", inplace=True)

            # Remove any rows where everything is blank or only contains spaces
            columns_to_check = [
                "title",
                "gender",
                "first",
                "last",
                "suffix",
                "address1",
                "address2",
                "city",
                "state",
                "zip",
                "phone",
                "email",
            ]

            # Create a boolean mask for rows where all specified columns are empty or contain only spaces
            mask = df[columns_to_check].apply(lambda x: x.str.strip() == "").all(axis=1)

            # Drop the rows that match the mask
            df = df[~mask]

            print("Determining gender based on first name.")

            # Determine gender based on name.
            df["gender"] = df["first"].apply(determine_gender)

            df["title"] = df.apply(
                lambda row: row["title"]
                if row["title"]
                and not pd.isna(
                    row["title"]
                )  # Check if title is already set and not NaN
                else "Mr."
                if (
                    str(row["gender"]).lower().startswith("male")
                    or str(row["gender"]).lower().startswith("mostly-male")
                )
                else "Ms."
                if (
                    str(row["gender"]).lower().startswith("female")
                    or str(row["gender"]).lower().startswith("mostly-female")
                )
                else ""
                if str(row["gender"]).lower()
                == "unknown"  # Sets title to '' if gender is 'unknown'
                else row[
                    "title"
                ],  # Keeps the existing title if none of the conditions are met
                axis=1,
            )

            # Reset the index after dropping rows
            df.reset_index(drop=True, inplace=True)

            # Define the columns to include in the specified order
            selected_columns = [
                "batch",
                "constid",
                "title",
                "gender",
                "first",
                "middle",
                "last",
                "suffix",
                "address1",
                "address2",
                "city",
                "state",
                "zip",
                "phone",
                "email",
                "inactive",
                "deceased",
                "divorced",
                "will",
                "parish",
                "sdeceased",
                "language",
                "note",
            ]

            if len(df) > 0:
                df = df.astype(str)

                df = df.sort_values(by=["batch", "formFront"])
                df = df.reset_index(drop=True)
                df = df[selected_columns]

                # Save the DataFrame to a CSV file with the specified format
                file_name = (
                    f"Deposit Date {pd.Timestamp.now().strftime('%Y-%m-%d')} Adds.csv"
                )
                file_path = os.path.join(save_path, file_name)
                df.to_csv(file_path, index=False, quoting=csv.QUOTE_ALL)

            return True

        except Exception as e:
            print(f"Exception {e} occurred while exporting new donors from MongoDB.")
            return False  # Return an empty DataFrame on exception

    def generate_edits(self, batch_ids, save_path="."):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records where 'batch' is in batch_ids and 'comments' is not blank and
            # we don't include NEW DONORS.
            query = {
                "batch": {"$in": batch_ids},
                "comments": {"$ne": ""},
                "constid": {"$not": {"$regex": "^NW-"}},
            }

            cursor = collection.find(query)

            # Convert the cursor to a list of dictionaries
            records = list(cursor)

            if not records:
                return False  # Return False if no records are found

            # Convert the list of dictionaries to a DataFrame
            df = pd.DataFrame(records)

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            # Define the columns to include in the specified order
            selected_columns = [
                "batch",
                "constid",
                "title",
                "first",
                "middle",
                "last",
                "suffix",
                "address1",
                "address2",
                "city",
                "state",
                "zip",
                "phone",
                "email",
                "inactive",
                "deceased",
                "divorced",
                "will",
                "parish",
                "comments",
                "sdeceased",
                "language",
                "note",
            ]

            df = df.astype(str)

            df = df.sort_values(by=["batch", "formFront"])
            df = df.reset_index(drop=True)
            df = df[selected_columns]

            # Append today's date in "mm/dd/yy" format to all 'comments' columns
            today_date = datetime.now().strftime("%m/%d/%y")
            df["comments"] = today_date + " " + df["comments"]

            # Define the file name with the specified format
            file_name = (
                f"Deposit Date {pd.Timestamp.now().strftime('%Y-%m-%d')} Edits.csv"
            )
            file_path = os.path.join(save_path, file_name)
            df.to_csv(file_path, index=False, quoting=csv.QUOTE_ALL)

            return True

        except Exception as e:
            print(f"Exception {e} occurred while generating edits from MongoDB.")
            return False  # Return False on exception

    def get_record_count(self, batch_ids):
        try:
            # Establish MongoDB connection
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records with 'batch_id' in the provided batch_ids
            query = {"batch": {"$in": batch_ids}}

            # Count documents matching the query
            count = collection.count_documents(query)

            # Close the MongoDB connection
            client.close()

            return count

        except Exception as e:
            print(f"Exception occurred: {e}")
            return -1  # Return -1 or any suitable value to indicate an error

    def any_deposit_dates_already_set(self, batch_ids):
        try:
            # Establish MongoDB connection
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records with 'batch_id' in the provided batch_ids
            # and where depositDate is set and not an empty string
            query = {"batch": {"$in": batch_ids}, "depositDate": {"$ne": ""}}

            # Find documents matching the query
            documents = collection.find(query, {"batch": 1})

            # Extract batch_ids from the documents
            batches_with_deposit_date_set = sorted(
                list(set(doc["batch"] for doc in documents))
            )

            # Check if there's at least one document matching the query
            document_exists = len(batches_with_deposit_date_set) > 0

            # Close the MongoDB connection
            client.close()

            # Return a tuple: First element is True if at least one document with depositDate set exists, False otherwise;
            # Second element is the list of batch_ids with depositDate set
            return document_exists, batches_with_deposit_date_set

        except Exception as e:
            print(f"Exception occurred: {e}")
            return (
                False,
                [],
            )  # Returning False and an empty list to indicate an error or no records found

    # Build a dictionary of parish id to appeal names.
    #
    def build_parish_id_to_appeal(self, debug=False):
        def get_key_value(campaign_name, key):
            campaign_dict = self.config.get_section_dict(campaign_name)
            return campaign_dict.get(key, "")

        cap_camp_list = self.config.get_value("capital_campaign_list")

        parish_to_appeal = {}
        parish_to_reminder = {}
        parish_to_non_cc_reminder = {}

        for cc in cap_camp_list:
            parish_id = get_key_value(cc, "Parish_Id")
            appeal_id = get_key_value(cc, "Appeal_ID")
            parish_to_appeal[parish_id] = appeal_id

        for cc in cap_camp_list:
            appeal_id = get_key_value(cc, "Appeal_ID")
            parish_id = get_key_value(cc, "Parish_Id")
            parish_to_reminder[parish_id] = get_key_value(cc, "Reminder_Day")
            parish_to_non_cc_reminder[parish_id] = get_key_value(
                cc, "Non_CC_Reminder_Day"
            )

        if debug:
            import pprint

            print("Parish to Appeal")
            pprint.pprint(parish_to_appeal)
            print("\nParish to CC Reminder Day")
            pprint.pprint(parish_to_reminder)
            print("\nParish to Non CC Reminder Day")
            pprint.pprint(parish_to_non_cc_reminder)

        return parish_to_appeal, parish_to_reminder, parish_to_non_cc_reminder

    # Used to determine if a the initial deposit needs to be noted on a donation.
    #
    def add_note_on_payment(self, the_pledge, initial_payment, number_of_payments):
        try:
            # Convert inputs to float for numerical operations
            total_pledge = float(the_pledge)
            initial_payment = float(initial_payment)
            number_of_payments = int(number_of_payments)

            print(f"Total Pledge: {total_pledge:.2f}")
            print(f"Initial Payment: {initial_payment:.2f}")
            print(f"Number of Installments: {number_of_payments}")

            if number_of_payments <= 0:  # To prevent division by zero
                print("Invalid number of installments. Must be greater than 0.\n")
                return False

            if initial_payment == 0.0:
                print(f"No initial payment {initial_payment}.\n")
                return False

            # Calculate the payment amount
            payment_amount = float(
                (total_pledge - initial_payment) / number_of_payments
            )

            print(f"Remaining payment amount: {payment_amount:.2f}")

            # Ignore the case where payment_amount is 0.0
            if payment_amount == 0.0:
                print("No remaining payments.\n")
                return False

            if initial_payment != payment_amount:
                print(
                    f"Note needs to be added and {number_of_payments} should be increased to {number_of_payments + 1}\n"
                )
                return True
            else:
                print("No note should be added\n")
                return False

        except ValueError:
            print("Error: All inputs must be valid numbers.")
            return False

    # Export credti card deposits.
    #
    def export_credit_card_deposits(self, batch_ids, scan_utils_obj, save_path="."):
        def set_month(df):
            # Apply function to extract the month name from 'start_date'
            df["month"] = df["start_date"].apply(
                lambda x: calendar.month_name[int(x[:2])]
                if pd.notnull(x) and x[:2].isdigit() and 1 <= int(x[:2]) <= 12
                else None
            )
            return df

        # Function to add 'T' to the rightmost number in 'package'
        #
        def add_T_to_rightmost_number(value):
            return (
                re.sub(r"(\d)(?!.*\d)", r"T\1", value)
                if isinstance(value, str)
                else value
            )

        # Export the dataframe to Excel.
        #
        def export_cc_excel(file_path, dataframe):
            try:
                # Use a context manager with pd.ExcelWriter
                with pd.ExcelWriter(file_path, engine="xlsxwriter") as writer:
                    # Write the DataFrame to the Excel file
                    dataframe.to_excel(writer, sheet_name="Sheet1", index=False)

                    # Get the workbook and worksheet objects
                    workbook = writer.book
                    worksheet = writer.sheets["Sheet1"]

                    # Define the format for text columns
                    text_format = workbook.add_format({"num_format": "@"})

                    # Apply the format to 'cc_num' and 'constid' columns if they exist
                    for column_name in ["cc_num", "constid"]:
                        if column_name in dataframe.columns:
                            column_index = dataframe.columns.get_loc(column_name)
                            column_letter = xlsxwriter.utility.xl_col_to_name(
                                column_index
                            )
                            # Apply format to the valid column range
                            worksheet.set_column(
                                f"{column_letter}:{column_letter}", None, text_format
                            )

                    # Adjust column widths based on content
                    for idx, col in enumerate(dataframe.columns):
                        try:
                            max_length = (
                                max(
                                    dataframe[col]
                                    .fillna("")
                                    .astype(str)
                                    .map(len)
                                    .max(),
                                    len(col),
                                )
                                + 2
                            )
                            worksheet.set_column(idx, idx, max_length)
                        except Exception as e:
                            print(f"Error in column '{col}': {e}")

                    # for idx, col in enumerate(dataframe.columns):
                    #     max_length = (
                    #         max(dataframe[col].astype(str).map(len).max(), len(col)) + 2
                    #     )
                    #     worksheet.set_column(idx, idx, max_length)

            except Exception as e:
                print(f"Exception in excel output {e} occurred.")

        # Define a function to format 'MMyy' strings to 'MM/YYYY'
        def format_cc_exp(cc_exp):
            try:
                # Ensure input is a string and clean it
                cc_exp = str(cc_exp).strip().replace("/", "")

                # Return default for empty or invalid input
                if not cc_exp or cc_exp.lower() == "nan":
                    return "09/99"

                # Validate and extract MMYY
                match = re.fullmatch(r"(\d{2})(\d{2})", cc_exp)
                if match and 1 <= int(match.group(1)) <= 12:  # Check valid month
                    return f"{match.group(1)}/20{match.group(2)}"

                return "09/99"  # Default for invalid input

            except Exception as e:
                print(f"Error processing cc_exp '{cc_exp}': {e}")
                return "09/99"

        try:
            # Build up the parish data we need to be able to set the dates for running payments.
            (
                parish_appeal_dict,
                parish_to_reminder,
                parish_to_non_cc_reminder,
            ) = self.build_parish_id_to_appeal()

            # Place for new donors.
            new_donor_constid_df = self.get_new_donors_df(batch_ids)

            # Get the data from MongoDB.
            #
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Create a query to find records where 'batch_id' contains "_CC" anywhere
            query = {"batch_id": {"$regex": "_CC"}, "batch": {"$in": batch_ids}}
            cursor = collection.find(query)
            records = list(cursor)

            # If there are no records return False.
            if not records:
                print("No credit card data found for these batches.")
                return False
            else:
                # Convert the list of dictionaries to a DataFrame, decrypt data and treat as strings.
                #
                df = pd.DataFrame(records)
                df = self.decrypt_sensitive_fields(df)
                df = df.astype(str)  # Converts all columns to string

                # df.to_csv("raw.csv", index=False)
                # input("ERIC CHECK raw.csv")

                # Handle if they happen to put a cc_num is the cc_type field.
                #
                mask = df["cc_type"].str.isdigit()
                df.loc[mask, "cc_num"] = df.loc[mask, "cc_type"]
                df.loc[mask, "cc_type"] = "XXXXXXXX"

                # Set the gift date value.
                today_date = datetime.now().strftime("%m-%d-%y")
                df["gfdate"] = today_date

                # Handle blank CC info.
                defaults = {"cc_num": "0000000000000000", "cc_exp": "09/99"}
                for col, default in defaults.items():
                    df.loc[pd.isnull(df[col]) | (df[col] == ""), col] = default

                # Define the columns to include in the specified order.
                selected_columns = [
                    "batch",
                    "batch_id",
                    "constid",
                    "impid",
                    "gftamt",
                    "fundid",
                    "gfdate",
                    "cmpgn_id",
                    "appeal",
                    "package",
                    "gftype",
                    "gfpaymeth",
                    "eft",
                    "cc_type",
                    "cc_name",
                    "cc_num",
                    "cc_exp",
                    "chk_num",
                    "chk_date",
                    "attrcat",
                    "attrdesc",
                    "remind",
                    "inst_freq",
                    "inst_num",
                    "start_date",
                    "num_day",
                    "freq_num",
                    "freq_opt",
                    "month",
                    "attrcat2",
                    "attrdesc2",
                    "comments2",
                    "will",
                    "attrcat3",
                    "attrdesc3",
                    "comments3",
                    "note",
                    "_id",
                    "init_payment",
                    "misc3",
                    "misc4",
                ]

                df["impid"] = df["misc4"]

                # Start setting values in the dataframe for various fields.
                df["eft"] = "Yes"
                df["comments3"] = df["inst_num"]
                df["num_day"] = "15"
                df["freq_num"] = "1"

                # Define the mapping for "misc3" values
                frequency_mapping = {
                    "M": "Monthly",
                    "Q": "Quarterly",
                    "S": "Semiannually",
                    "A": "Annually",
                }

                # Apply the mapping row by row, defaulting to "UNKNOWN" for unmapped values
                df["inst_freq"] = df["misc3"].apply(
                    lambda x: frequency_mapping.get(x, "")
                )

                # Convert 'start_date' to MM/DD/YYYY format, leave blank if not set
                df["start_date"] = pd.to_datetime(
                    df["start_date"], errors="coerce"
                ).apply(lambda x: x.strftime("%m/%d/%Y") if pd.notnull(x) else "")

                df["attrcat"] = "Initial Payment"
                df["attrcat2"] = "Initial Payment"
                df["attrdesc2"] = "Direct One Import"
                df["attrdesc3"] = "Direct One Import #"
                df["attrcat3"] = "Initial Payment"
                df["comments2"] = df["batch"]

                # Set the exp date column format.
                df["cc_exp"] = df["cc_exp"].apply(format_cc_exp)

                # Remove spaces from the cc_num column and add a single quote (') at the beginning
                # this will prevent CC # from transforming into scientific notation in Excel.
                df["cc_num"] = df["cc_num"].apply(lambda x: "'" + x.replace(" ", ""))

                df = df.sort_values(by=["batch", "formFront"])
                df = df.reset_index(drop=True)
                df = df[selected_columns]

                for index, row in df.iterrows():
                    if row["constid"].startswith("NW-20"):
                        # print(f"Org ID: {row['constid']} new ID: {find_constid(row['constid'], new_donor_constid_df)}")
                        df.at[index, "constid"] = find_constid(
                            row["constid"], new_donor_constid_df
                        )

                # Save the DataFrame to an Excel file with a dynamic date in the file name
                current_date = datetime.now().strftime("%Y-%m-%d")
                file_name = f"Deposit Date {current_date} Credit Cards.xlsx"
                file_path = os.path.join(save_path, file_name)

                # Adding additional fields.
                #
                # Define new columns with empty string values and values where it makes sense.
                # Define new columns with specific values
                new_columns = pd.DataFrame(
                    {
                        "GFNoteDate": df["note"].apply(
                            lambda x: today_date if x.strip() != "" else ""
                        ),
                        "GFNoteType": df["note"].apply(
                            lambda x: "DirectOne gf_note" if x.strip() != "" else ""
                        ),
                        "GFNoteDesc": df["note"].apply(
                            lambda x: x.strip() if x.strip() != "" else ""
                        ),
                        "GFNoteDate1": "",
                        "GFNoteType1": "",
                        "GFNoteDesc1": "",
                        "GFNoteDate2": today_date,
                        "GFNoteType2": "DirectOne_gf_Import_Id",
                        "GFNoteDesc2": df["_id"],
                        "SolCode": "",
                        "SolCode1": "",
                        "GFSourceCode": "",
                    },
                    index=df.index,
                )

                # Concatenate new columns to the left of df
                df = pd.concat([df, new_columns], axis=1)

                # Separate DataFrames based into campaign and non-campaign.
                #
                df_campaign = df[
                    df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)
                ].copy()

                # This code is going to make sure all the parish id's are the same in the dataframe for a
                # capital campaign.
                #
                # Create a dictionary to store parish IDs for each unique batch_id
                parish_id_map = {}

                # Iterate through each unique batch_id and extract the corresponding parish ID
                for batch_id in set(df_campaign["batch_id"]):
                    parish_id_map[batch_id] = (
                        scan_utils_obj.extract_parish_id_from_capital_campaign(batch_id)
                    )

                # Map the parish IDs to the dataframe based on batch_id
                df_campaign["fundid"] = df_campaign["batch_id"].map(parish_id_map)

                df_non_campaign = df[
                    ~df["batch_id"].str.contains(
                        "CapitalCampaign", case=False, na=False
                    )
                ].copy()

                # Process campaign data.
                #
                if df_campaign.empty:
                    print("No campaign data")
                else:
                    # Ensure gftamt and init_payment columns are numeric and round where necessary
                    df_campaign.loc[:, "gftamt"] = pd.to_numeric(
                        df_campaign["gftamt"], errors="coerce"
                    ).round(2)
                    df_campaign.loc[:, "init_payment"] = pd.to_numeric(
                        df_campaign["init_payment"], errors="coerce"
                    )

                    # Calculate rounded_result
                    valid_mask = df_campaign["init_payment"] != 0.0

                    # Calculate rounded_result only for valid rows
                    df_campaign.loc[valid_mask, "rounded_result"] = (
                        df_campaign.loc[valid_mask, "gftamt"]
                        / df_campaign.loc[valid_mask, "init_payment"]
                    ).round()

                    # Ensure inst_num is numeric if it's not already
                    df_campaign["inst_num"] = pd.to_numeric(
                        df_campaign["inst_num"], errors="coerce"
                    )

                    # Check if rounded_result is within ±1 of inst_num
                    df_campaign["within_one"] = df_campaign.apply(
                        lambda row: abs(row["rounded_result"] - row["inst_num"]) <= 1,
                        axis=1,
                    )

                    # Select specific fields for output
                    df_campaign_fields = df_campaign[
                        [
                            "gftamt",
                            "inst_num",
                            "init_payment",
                            "rounded_result",
                            "within_one",
                        ]
                    ]

                    # Print selected fields
                    if not df_campaign_fields.empty:
                        print(df_campaign_fields)
                        # df_campaign.to_csv("equal_check.csv", index=False)
                        num_false = (~df_campaign["within_one"]).sum()
                        print(f"Number of rows where within_one is False: {num_false}")

                    # Handle a seed downpayment for only capital capaigns.
                    # Filter rows where within_one is False
                    false_rows = df_campaign[df_campaign["within_one"].eq(False)]
                    for index in false_rows.index:
                        # Update GFNoteType1
                        df_campaign.loc[index, "GFNoteType1"] = (
                            "Has seed down payment"
                            + df_campaign.loc[index, "GFNoteType1"]
                            if pd.notna(df_campaign.loc[index, "GFNoteType1"])
                            else "Has seed down payment"
                        )
                        # Update GFNoteDate1
                        df_campaign.loc[index, "GFNoteDate1"] = today_date

                        # Update GFNoteDesc1
                        df_campaign.loc[index, "GFNoteDesc1"] = df_campaign.loc[
                            index, "init_payment"
                        ]

                        # Handle inst_num conversion
                        try:
                            current_inst_num = pd.to_numeric(
                                df_campaign.loc[index, "inst_num"], errors="coerce"
                            )
                            new_inst_num = (
                                int(current_inst_num + 1)
                                if pd.notna(current_inst_num)
                                else 1
                            )
                            df_campaign.at[index, "inst_num"] = (
                                new_inst_num  # Store as integer instead of string
                            )
                        except Exception as e:
                            print(
                                f"Exception occurred while handling inst_num for index {index}: {str(e)}"
                            )
                            # Keep original value
                            pass

                        # Handle comments3 conversion
                        try:
                            current_comments3 = pd.to_numeric(
                                df_campaign.loc[index, "comments3"], errors="coerce"
                            )
                            new_comments3 = (
                                int(current_comments3 + 1)
                                if pd.notna(current_comments3)
                                else 1
                            )
                            df_campaign.at[index, "comments3"] = (
                                new_comments3  # Store as integer instead of string
                            )
                        except Exception as e:
                            print(
                                f"Exception occurred while handling comments3 for index {index}: {str(e)}"
                            )
                            # Keep original value
                            pass

                    # Remove the fields that are not needed.
                    # This will cause issues on the import into RaisersEdge.
                    #
                    df_campaign = df_campaign.drop(columns=["_id"])
                    df_campaign = df_campaign.drop(columns=["init_payment"])
                    df_campaign = df_campaign.drop(columns=["misc3"])
                    df_campaign = df_campaign.drop(columns=["batch_id"])

                    # These are used to determine if there is a seed payment.
                    df_campaign = df_campaign.drop(columns=["within_one"])
                    df_campaign = df_campaign.drop(columns=["rounded_result"])

                    df_campaign.loc[:, "cmpgn_id"] = "Entity"
                    df_campaign.loc[:, "appeal"] = df_campaign["fundid"].apply(
                        lambda x: parish_appeal_dict.get(x, "")
                    )

                    # Make a few final adjusments
                    df_campaign["gftype"] = df_campaign["gftype"].replace(
                        "Pay-cash", "Pay-Cash"
                    )

                    # Set the freq_opt.
                    df_campaign["start_date"] = (
                        df_campaign["start_date"].fillna("").astype(str).str.strip()
                    )
                    df_campaign["inst_freq"] = (
                        df_campaign["inst_freq"].fillna("").astype(str).str.strip()
                    )

                    # Set the day the payments get processed by the church for both Credit cards and Non Credit cards.
                    #
                    df_campaign.loc[
                        df_campaign["gfpaymeth"] == "Credit Card", "num_day"
                    ] = df_campaign["fundid"].apply(
                        lambda x: parish_to_reminder.get(x, "")
                    )

                    df_campaign.loc[
                        ~df_campaign["gfpaymeth"].isin(["Credit Card", "Cash"]),
                        "num_day",
                    ] = df_campaign["fundid"].apply(
                        lambda x: parish_to_non_cc_reminder.get(x, "")
                    )

                    # Apply the condition: Set 'freq_opt' to "Specific Day" if both are non-blank, else set to ""
                    df_campaign["freq_opt"] = df_campaign.apply(
                        lambda row: "Specific Day"
                        if row["start_date"] != "" and row["inst_freq"] != ""
                        else "",
                        axis=1,
                    )
                    df_campaign.to_csv(
                        "df_check.csv",
                        columns=["start_date", "inst_freq", "freq_opt"],
                        index=False,
                    )

                    df_campaign = set_month(df_campaign)

                    # Put the date back in MM-DD-YY format.
                    df_campaign["start_date"] = pd.to_datetime(
                        df_campaign["start_date"], errors="coerce"
                    )

                    # Update 'start_date' day with 'num_day'
                    df_campaign["start_date"] = df_campaign.apply(
                        lambda row: row["start_date"].replace(day=int(row["num_day"]))
                        if pd.notnull(row["start_date"])
                        and pd.notnull(row["num_day"])
                        and str(row["num_day"]).isdigit()
                        else row["start_date"],
                        axis=1,
                    )

                    # Format back to 'MM/DD/YYYY', leave blank if date is missing
                    df_campaign["start_date"] = df_campaign["start_date"].apply(
                        lambda x: x.strftime("%m/%d/%Y") if pd.notnull(x) else ""
                    )

                    # Set the package code.
                    df_campaign.loc[:, "package"] = (
                        df_campaign["package"]
                        .str.replace(
                            r"(?i)\btrans\b", "Trans", regex=True
                        )  # Normalize 'TRANS' to 'Trans'
                        .str.replace(
                            r"(?i)(\D+?)0+(\d+)", r"\1\2", regex=True
                        )  # Remove leading zeros
                    )

                    # Ensure 'gftamt' is numeric, replacing non-numeric values with NaN
                    df_campaign["gftamt"] = pd.to_numeric(
                        df_campaign["gftamt"], errors="coerce"
                    )

                    # Format the numeric values to two decimal places
                    df_campaign["gftamt"] = df_campaign["gftamt"].apply(
                        lambda x: f"{x:.2f}" if pd.notna(x) else ""
                    )

                    # Convert GFNoteDesc1 to numeric for df_campaign, handling errors
                    df_campaign["GFNoteDesc1"] = pd.to_numeric(
                        df_campaign["GFNoteDesc1"], errors="coerce"
                    )
                    df_campaign["comments3"] = df_campaign["comments3"].astype(str)

                    # Format GFNoteDesc1 for df_campaign, handling NaN values
                    df_campaign["GFNoteDesc1"] = df_campaign["GFNoteDesc1"].apply(
                        lambda x: f"{x:.2f}" if pd.notna(x) else ""
                    )

                    df_campaign.loc[
                        df_campaign["inst_num"].astype(int) > 1, "remind"
                    ] = "Yes"

                    df_campaign = df_campaign.drop(columns=["misc4"])

                if df_non_campaign.empty:
                    print("No non-campaign data")
                else:
                    df_non_campaign["gftype"] = df_non_campaign["gftype"].replace(
                        "Pay-cash", "Pay-Cash"
                    )

                    df_non_campaign = df_non_campaign.drop(columns=["_id"])
                    df_non_campaign = df_non_campaign.drop(columns=["init_payment"])
                    df_non_campaign = df_non_campaign.drop(columns=["misc3"])
                    df_non_campaign = df_non_campaign.drop(columns=["batch_id"])

                    df_non_campaign.loc[
                        df_non_campaign["gfpaymeth"] == "Credit Card", "num_day"
                    ] = df_non_campaign["fundid"].apply(
                        lambda x: parish_to_reminder.get(x, "")
                    )

                    df_non_campaign.loc[
                        ~df_non_campaign["gfpaymeth"].isin(["Credit Card", "Cash"]),
                        "num_day",
                    ] = df_non_campaign["fundid"].apply(
                        lambda x: parish_to_non_cc_reminder.get(x, "")
                    )

                    df_non_campaign = set_month(df_non_campaign)

                    df_non_campaign["gftamt"] = pd.to_numeric(
                        df_non_campaign["gftamt"], errors="coerce"
                    )

                    df_non_campaign["gftamt"] = df_non_campaign["gftamt"].apply(
                        lambda x: f"{x:.2f}" if pd.notna(x) else ""
                    )

                    # Convert GFNoteDesc1 to numeric for df_non_campaign, handling errors
                    df_non_campaign["GFNoteDesc1"] = pd.to_numeric(
                        df_non_campaign["GFNoteDesc1"], errors="coerce"
                    )
                    df_non_campaign["comments3"] = df_non_campaign["comments3"].astype(
                        str
                    )

                    # Format GFNoteDesc1 for df_non_campaign, handling NaN values
                    df_non_campaign["GFNoteDesc1"] = df_non_campaign[
                        "GFNoteDesc1"
                    ].apply(lambda x: f"{x:.2f}" if pd.notna(x) else "")

                    df_non_campaign.loc[
                        df_non_campaign["inst_num"].astype(int) > 1, "remind"
                    ] = "Yes"
                    df_non_campaign = df_non_campaign.drop(columns=["misc4"])

                    # Set 'remind' column to empty strings
                    df_non_campaign["remind"] = ""

                    # Set 'freq_opt' column to "Specific Day"
                    df_non_campaign["freq_opt"] = "Specific Day"

                    # Set 'num_day' column to the value from the configuration
                    df_non_campaign["num_day"] = self.config.get_value(
                        "OCA_Reminder_Day"
                    )

                    df_non_campaign["inst_freq"] = "Monthly"

                # Save the OCA cc information.
                #
                if df_non_campaign.empty:
                    print("No data for OCA so nothing saved.")
                else:
                    export_cc_excel(file_path, df_non_campaign)
                    print(f"{len(df_non_campaign)} records written to {file_path}")

                # Save the capital campaign cc information.
                #
                if df_campaign.empty:
                    print("No data for Capital Campaigns so nothing saved.")
                else:
                    file_path = os.path.join(
                        save_path,
                        f"Deposit Date {current_date} Capital Campaign Credit Cards.xlsx",
                    )
                    export_cc_excel(file_path, df_campaign)
                    print(f"{len(df_campaign)} records written to {file_path}")

                return True

        except Exception as e:
            print(
                f"Exception {e} occurred while exporting credit card deposits from MongoDB."
            )
            return False

    # Export the pledges CSV file. This is now broken into two pieces one for
    # normal OCA donations and the other for capital campaigns.
    #
    def export_pledges(self, batch_ids, scan_utils_obj, save_path="."):
        # Function to check for whole word matches for IRA and DAF.
        #
        def get_gift_subtype(note):
            if re.search(r"\bIRA\b", note, re.IGNORECASE):
                return "IRA"
            elif re.search(r"\bDAF\b", note, re.IGNORECASE):
                return "DAF"
            return ""

        def extract_parish_and_transmittal(input_string):
            # Define a regex pattern to match the Parish and Transmittal pattern
            parish_transmittal_pattern = r"_(\d+)-(\d+)_"

            # Use re.search to find the match and extract the Parish and Transmittal
            match = re.search(parish_transmittal_pattern, input_string)
            if match:
                parish = match.group(1)
                transmittal = match.group(2)
                return parish, transmittal
            else:
                return "", ""

        def set_month(df):
            # Apply function to extract the month name from 'start_date'
            df["month"] = df["start_date"].apply(
                lambda x: calendar.month_name[int(x[:2])]
                if pd.notnull(x) and x[:2].isdigit() and 1 <= int(x[:2]) <= 12
                else None
            )
            return df

        # Function to process rows and update 'pledge' this set the package code
        # but return blank if the transmittal is 0.
        #
        def update_package(row):
            package = row["package"]
            # If package exists and ends with "0", return an empty string.
            if pd.notna(package) and package.strip().endswith("0"):
                return ""
            else:
                parish, transmittal = extract_parish_and_transmittal(row["batch_id"])
                return f"CAPCAMP {transmittal}"

        # Function to add 'T' to the rightmost number in 'package'
        def add_T_to_rightmost_number(value):
            return (
                re.sub(r"(\d)(?!.*\d)", r"T\1", value)
                if isinstance(value, str)
                else value
            )

        try:
            (
                parish_appeal_dict,
                parish_to_reminder,
                parish_to_non_cc_reminder,
            ) = self.build_parish_id_to_appeal()

            new_donor_constid_df = self.get_new_donors_df(batch_ids)

            # Establish MongoDB connection
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Make sure to not include CC batches.
            query = {
                "batch_id": {"$not": {"$regex": ".*_CC_.*"}},
                "batch": {"$in": batch_ids},
            }
            cursor = collection.find(query)
            records = list(cursor)

            if not records:
                print("No pledgge batches found.")
                return False
            else:
                # Convert the list of dictionaries to a DataFrame
                df = pd.DataFrame(records)
                df = self.decrypt_sensitive_fields(df)
                df = df.astype(str)  # Converts all columns to string

                df.to_csv("pledge_raw.csv", index=False)

                df["package"] = df["package"].str.replace("TRANS", "Trans", case=False)

                # IMPORTANT
                #
                # Filter rows with 'gftype' equal to 'Pay-cash'
                # I don't want to generate Pledges for pay-cash for Payment batches either ones
                # with or without checks.
                pay_cash_rows = df[
                    (df["gftype"] == "Pay-cash")
                    & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
                ]

                # Duplicate and set 'gftype' to 'Pledge' for the filtered rows
                duplicates = pay_cash_rows.copy()
                duplicates["gftype"] = "Pledge"

                # Concatenate the original DataFrame and the duplicated rows
                df = pd.concat([df, duplicates], ignore_index=True)

                df = df.sort_values(by=["_id"])

                # Add today's date in 'mm-dd-yy' format to 'gfdate' column
                today_date = datetime.now().strftime("%m-%d-%y")
                df["gfdate"] = today_date

                # Define the mapping for "misc3" values
                frequency_mapping = {
                    "M": "Monthly",
                    "Q": "Quarterly",
                    "S": "Semiannually",
                    "A": "Annually",
                }

                # Apply the mapping row by row, defaulting to "UNKNOWN" for unmapped values
                df["inst_freq"] = df["misc3"].apply(
                    lambda x: frequency_mapping.get(x, "")
                )

                # Set the OCA gift ID if we have it.
                df["impid"] = df["misc4"]

                # For pledges that have installments set to remind on payments.
                #
                # df.loc[(df["gftype"] == "Pledge") & (df["inst_num"].astype(int) > 1), "remind"] = "Yes"

                # Set this to the number of installments.
                df["comments3"] = df["inst_num"]

                df["attrdesc3"] = "Direct One Import #"
                df["attrcat3"] = "Initial Payment"
                df["comments2"] = df["batch"]

                df["attrdesc2"] = "Direct One Import"
                df["attrcat2"] = "Initial Payment"
                df["attrcat"] = "Initial Payment"

                df["gftype"] = df["gftype"].replace("Check", "Cash")

                df["cc_name"] = df["last"]

                # Define the columns to include in the specified order
                selected_columns = [
                    "batch",
                    "batch_id",
                    "constid",
                    "impid",
                    "gftamt",
                    "fundid",
                    "gfdate",
                    "cmpgn_id",
                    "appeal",
                    "package",
                    "gftype",
                    "gfpaymeth",
                    "eft",
                    "cc_type",
                    "cc_name",
                    "cc_num",
                    "cc_exp",
                    "chk_num",
                    "chk_date",
                    "attrcat",
                    "attrdesc",
                    "remind",
                    "inst_freq",
                    "inst_num",
                    "start_date",
                    "num_day",
                    "freq_num",
                    "freq_opt",
                    "month",
                    "attrcat2",
                    "attrdesc2",
                    "comments2",
                    "will",
                    "attrcat3",
                    "attrdesc3",
                    "comments3",
                    "note",
                    "_id",
                    "init_payment",
                    "misc3",
                    "misc4",
                ]

                # Reorder the DataFrame columns
                df = df.astype(str)

                # For paycash it will be set to the initial payment amount.
                df.loc[df["gftype"] == "Pay-cash", "gftamt"] = df.loc[
                    df["gftype"] == "Pay-cash", "init_payment"
                ]

                df = df.sort_values(by=["batch", "formFront"])
                df = df.reset_index(drop=True)
                df = df[selected_columns]

                for index, row in df.iterrows():
                    if row["constid"].startswith("NW-20"):
                        df.at[index, "constid"] = find_constid(
                            row["constid"], new_donor_constid_df
                        )

                # Save the DataFrame to a CSV file with a dynamic date in the file name
                current_date = datetime.now().strftime("%Y-%m-%d")
                file_name = f"Deposit Date {current_date} Pledges.csv"
                file_path = os.path.join(save_path, file_name)

                # This is used to datestamp the note.
                today_date = datetime.today().strftime("%m-%d-%y")

                # Adding additional fields for Capital Campaign import.
                #
                # Define new columns with empty string values and values where it makes sense.
                # Define new columns with specific values
                new_columns = pd.DataFrame(
                    {
                        "GFNoteDate": df["note"].apply(
                            lambda x: today_date if x.strip() != "" else ""
                        ),
                        "GFNoteType": df["note"].apply(
                            lambda x: "DirectOne gf_note" if x.strip() != "" else ""
                        ),
                        "GFNoteDesc": df["note"].apply(
                            lambda x: x.strip() if x.strip() != "" else ""
                        ),
                        "GFNoteDate1": "",
                        "GFNoteType1": "",
                        "GFNoteDesc1": "",
                        "GFNoteDate2": today_date,
                        "GFNoteType2": "DirectOne_gf_Import_Id",
                        "GFNoteDesc2": df["_id"],
                        "SolCode": "",
                        "SolCode1": "",
                        "GFSourceCode": "",
                    },
                    index=df.index,
                )

                # Concatenate new columns to the left of df
                df = pd.concat([df, new_columns], axis=1)

                # Apply function to create 'gift subtype' column and set it to IRA or DAF if those show up
                # in any note field.
                df["gift subtype"] = df["note"].apply(get_gift_subtype)

                # Separate DataFrames into captial campaign and non captial.
                #
                # df_campaign = df[
                #     df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)
                # ].copy()

                df_campaign = df[
                    df["batch_id"].str.contains(
                        r"CapitalCampaign", case=False, na=False
                    )
                ].copy()

                # Set Cash to Pay-Cash for initial payments but just for the payment batches.
                df_campaign.loc[
                    (df_campaign["attrcat"] == "Initial Payment")
                    & (df_campaign["gftype"] == "Cash"),
                    "gftype",
                ] = "Pay-Cash"

                # This code is going to make sure all the parish id's are the same in the dataframe for a
                # capital campaign.
                #
                # Create a dictionary to store parish IDs for each unique batch_id
                #
                parish_id_map = {}

                # Iterate through each unique batch_id and extract the corresponding parish ID
                for batch_id in set(df_campaign["batch_id"]):
                    parish_id_map[batch_id] = (
                        scan_utils_obj.extract_parish_id_from_capital_campaign(batch_id)
                    )

                # Map the parish IDs to the dataframe based on batch_id
                df_campaign["fundid"] = df_campaign["batch_id"].map(parish_id_map)

                df_non_campaign = df[
                    ~df["batch_id"].str.contains(
                        "CapitalCampaign", case=False, na=False
                    )
                ].copy()

                # Do any adjustments to Captial Campaigns.
                #
                if df_campaign.empty:
                    print("df_campaign is empty.")
                else:
                    # Check to make sure there are not emppty 'pledge' fields. If there are set them for
                    # capital campaigns.
                    df_campaign.loc[:, "package"] = df_campaign.apply(
                        update_package, axis=1
                    )

                    # Ensure gftamt and init_payment columns are numeric and round where necessary
                    df_campaign["gftamt"] = pd.to_numeric(
                        df_campaign["gftamt"], errors="coerce"
                    ).round(2)
                    df_campaign["init_payment"] = pd.to_numeric(
                        df_campaign["init_payment"], errors="coerce"
                    )

                    # Perform calculations only on rows where gftype is "Pledge"
                    # pledge_rows = df_campaign["gftype"] == "Pledge"
                    pledge_rows = (df_campaign["gftype"] == "Pledge") & (
                        df_campaign["init_payment"] > 0.0
                    )

                    # Exclude rows where init_payment is 0.0 for Pledge rows
                    df_campaign.loc[
                        pledge_rows & (df_campaign["init_payment"] != 0.0),
                        "rounded_result",
                    ] = (
                        df_campaign.loc[
                            pledge_rows & (df_campaign["init_payment"] != 0.0), "gftamt"
                        ]
                        / df_campaign.loc[
                            pledge_rows & (df_campaign["init_payment"] != 0.0),
                            "init_payment",
                        ]
                    ).round()

                    # Ensure inst_num is numeric if it's not already
                    df_campaign["inst_num"] = pd.to_numeric(
                        df_campaign["inst_num"], errors="coerce"
                    )

                    # Check if rounded_result is within ±1 of inst_num for Pledge rows
                    df_campaign.loc[pledge_rows, "within_one"] = df_campaign.apply(
                        lambda row: abs(row["rounded_result"] - row["inst_num"]) <= 1
                        if pd.notna(row["rounded_result"]) and pd.notna(row["inst_num"])
                        else False,
                        axis=1,
                    )

                    # Handle rows where within_one is False for Pledge rows
                    false_rows = df_campaign[
                        pledge_rows & (df_campaign["within_one"] == False)
                    ]
                    for index in false_rows.index:
                        # Update GFNoteType1
                        df_campaign.loc[index, "GFNoteType1"] = (
                            "Has seed down payment"
                            + df_campaign.loc[index, "GFNoteType1"]
                            if pd.notna(df_campaign.loc[index, "GFNoteType1"])
                            else "Has seed down payment"
                        )

                        # Update GFNoteDate1
                        df_campaign.loc[index, "GFNoteDate1"] = today_date

                        # Update GFNoteDesc1
                        df_campaign.loc[index, "GFNoteDesc1"] = df_campaign.loc[
                            index, "init_payment"
                        ]

                        # Handle inst_num conversion
                        try:
                            current_inst_num = pd.to_numeric(
                                df_campaign.loc[index, "inst_num"], errors="coerce"
                            )
                            new_inst_num = (
                                int(current_inst_num + 1)
                                if pd.notna(current_inst_num)
                                else 1
                            )
                            df_campaign.at[index, "inst_num"] = new_inst_num
                        except Exception as e:
                            print(
                                f"Exception occurred while handling inst_num for index {index}: {str(e)}"
                            )

                        # Handle comments3 conversion
                        try:
                            current_comments3 = pd.to_numeric(
                                df_campaign.loc[index, "comments3"], errors="coerce"
                            )
                            new_comments3 = (
                                int(current_comments3 + 1)
                                if pd.notna(current_comments3)
                                else 1
                            )
                            df_campaign.at[index, "comments3"] = new_comments3
                        except Exception as e:
                            print(
                                f"Exception occurred while handling comments3 for index {index}: {str(e)}"
                            )

                    # Set the installment number.
                    df_campaign.loc[:, "inst_num"] = pd.to_numeric(
                        df_campaign["comments3"], errors="coerce"
                    )
                    df_campaign.loc[:, "inst_num"] = df_campaign["inst_num"].fillna(0)
                    df_campaign.loc[:, "inst_num"] = df_campaign["inst_num"].astype(int)

                    # Update for "Pay-cash" and "Cash"
                    df_campaign.loc[
                        df_campaign["gftype"].isin(["Pay-cash", "Cash"]), "inst_num"
                    ] = 1
                    df_campaign.loc[
                        df_campaign["gftype"].isin(["Pay-cash", "Cash"]), "comments3"
                    ] = 1

                    df_campaign.loc[
                        df_campaign["gftype"] == "Pay-cash", "inst_freq"
                    ] = ""

                    # Convert to datetime, handling errors gracefully
                    df_campaign["start_date"] = pd.to_datetime(
                        df_campaign["start_date"], format="%m-%d-%Y", errors="coerce"
                    )

                    # Set the day to 15 for non-blank (valid) dates
                    # Update 'start_date' to have the 15th as the day if 'start_date' is not null AND 'inst_freq' is not blank
                    df_campaign.loc[
                        (df_campaign["start_date"].notna())
                        & (df_campaign["inst_freq"].notna())
                        & (df_campaign["inst_freq"] != ""),
                        "start_date",
                    ] = df_campaign.loc[
                        (df_campaign["start_date"].notna())
                        & (df_campaign["inst_freq"].notna())
                        & (df_campaign["inst_freq"] != ""),
                        "start_date",
                    ].apply(lambda x: x.replace(day=15))

                    # Format the date back to MM/DD/YYYY as a string
                    df_campaign["start_date"] = df_campaign["start_date"].dt.strftime(
                        "%m/%d/%Y"
                    )

                    df_campaign.loc[:, "cmpgn_id"] = "Entity"

                    df_campaign.loc[:, "appeal"] = df_campaign["fundid"].apply(
                        lambda x: parish_appeal_dict.get(x, "")
                    )

                    df_campaign.loc[:, "package"] = (
                        df_campaign["package"]
                        .str.replace(
                            r"(?i)\btrans\b", "Trans", regex=True
                        )  # Normalize 'TRANS' to 'Trans'
                        .str.replace(
                            r"(?i)(\D+?)0+(\d+)", r"\1\2", regex=True
                        )  # Remove leading zeros
                    )

                    # Remove the _id we don't need this any longer.
                    df_campaign = df_campaign.drop(columns=["_id"])
                    df_campaign = df_campaign.drop(columns=["batch_id"])
                    df_campaign = df_campaign.drop(columns=["init_payment"])
                    df_campaign = df_campaign.drop(columns=["misc3"])

                    # Make a few final adjusments
                    df_campaign["gftype"] = df_campaign["gftype"].replace(
                        "Pay-cash", "Pay-Cash"
                    )

                    # Apply the condition only if 'gftype' is NOT 'Credit Card', 'Pay-Cash', or 'Cash'
                    # Set the day the payments get processed by the church for both Credit cards and Non Credit cards.
                    #
                    df_campaign.loc[
                        df_campaign["gfpaymeth"] == "Credit Card", "num_day"
                    ] = df_campaign["fundid"].apply(
                        lambda x: parish_to_reminder.get(x, "")
                    )

                    df_campaign.loc[
                        ~df_campaign["gfpaymeth"].isin(["Credit Card"]), "num_day"
                    ] = df_campaign["fundid"].apply(
                        lambda x: parish_to_non_cc_reminder.get(x, "")
                    )

                    # Set the freq_opt.
                    df_campaign["start_date"] = (
                        df_campaign["start_date"].fillna("").astype(str).str.strip()
                    )
                    df_campaign["inst_freq"] = (
                        df_campaign["inst_freq"].fillna("").astype(str).str.strip()
                    )

                    # Apply the condition: Set 'freq_opt' to "Specific Day" if both are non-blank, else set to ""
                    df_campaign["freq_opt"] = df_campaign.apply(
                        lambda row: "Specific Day"
                        if row["start_date"] != "" and row["inst_freq"] != ""
                        else "",
                        axis=1,
                    )
                    df_campaign.to_csv(
                        "df_check.csv",
                        columns=["start_date", "inst_freq", "freq_opt"],
                        index=False,
                    )
                    df_campaign = set_month(df_campaign)
                    df_campaign = df_campaign.drop(columns=["misc4"])
                    df_campaign.loc[
                        df_campaign["inst_num"].astype(int) > 1, "remind"
                    ] = "Yes"

                    # Handle installment number is 1 and there is no payment schedule
                    # Ensure inst_freq is treated as a string and strip any whitespace
                    df_campaign["inst_freq"] = (
                        df_campaign["inst_freq"].astype(str).str.strip()
                    )
                    df_campaign["inst_num"] = (
                        df_campaign["inst_num"].astype(str).str.strip()
                    )
                    df_campaign.loc[
                        (df_campaign["inst_num"] == "1")
                        & (df_campaign["inst_freq"] == ""),
                        ["num_day", "freq_opt"],
                    ] = ""

                    # If inst_freq is empty, set num_day to ""
                    df_campaign.loc[
                        df_campaign["inst_freq"].fillna("") == "", "num_day"
                    ] = ""

                    # Set the freq_num to one but for Pledges only
                    df_campaign.loc[df_campaign["gftype"] == "Pledge", "freq_num"] = "1"

                # Do any adjustments to Non Captial Campaigns.
                #
                if df_non_campaign.empty:
                    print("df_non_campaign is empty.")
                else:
                    df_non_campaign = df_non_campaign.drop(columns=["_id"])
                    # df_non_campaign = df_non_campaign.drop(columns=["batch_id"])
                    df_non_campaign = df_non_campaign.drop(columns=["init_payment"])
                    df_non_campaign = df_non_campaign.drop(columns=["misc3"])

                    df_non_campaign["gftype"] = df_non_campaign["gftype"].replace(
                        "Pay-cash", "Pay-Cash"
                    )

                    # df_non_campaign.loc[
                    #     df_non_campaign["gfpaymeth"] == "Credit Card", "num_day"
                    # ] = df_non_campaign["fundid"].apply(
                    #     lambda x: parish_to_reminder.get(x, "")
                    # )

                    # df_non_campaign.loc[
                    #     ~df_non_campaign["gfpaymeth"].isin(["Credit Card"]), "num_day"
                    # ] = df_non_campaign["fundid"].apply(
                    #     lambda x: parish_to_non_cc_reminder.get(x, "")
                    # )

                    df_non_campaign = set_month(df_non_campaign)
                    # df_non_campaign.loc[(df_non_campaign['inst_num'].astype(int) > 1) & (df_non_campaign['gftype'] == "Pledge"), 'remind'] = 'Yes'
                    df_non_campaign.loc[
                        df_non_campaign["remind"] == "Yes", "freq_opt"
                    ] = "Specific Day"
                    df_non_campaign = df_non_campaign.drop(columns=["misc4"])

                    df_non_campaign.loc[
                        (df_non_campaign["inst_num"].astype(int) > 1)
                        & (df_non_campaign["gftype"] == "Pay-Cash"),
                        "inst_num",
                    ] = "1"

                    df_non_campaign.loc[
                        (df_non_campaign["gftype"] == "Pay-Cash"), "num_day"
                    ] = ""
                    df_non_campaign.loc[
                        (df_non_campaign["gftype"] == "Check"), "num_day"
                    ] = ""
                    df_non_campaign.loc[
                        (df_non_campaign["gftype"] == "Cash"), "num_day"
                    ] = ""

                    df_non_campaign.loc[
                        df_non_campaign["gftype"] == "Pledge", "freq_opt"
                    ] = "Specific Day"
                    df_non_campaign.loc[
                        df_non_campaign["gftype"] == "Pledge", "num_day"
                    ] = self.config.get_value("OCA_Non_CC_Reminder_Day")

                    df_non_campaign.loc[
                        df_non_campaign["gftype"] != "Pledge", "num_day"
                    ] = ""

                    df_non_campaign.loc[
                        df_non_campaign["gftype"] == "Pledge", "freq_num"
                    ] = "1"
                    df_non_campaign.loc[
                        df_non_campaign["gftype"] == "Pledge", "inst_freq"
                    ] = "Monthly"
                    df_non_campaign["inst_num"] = "1"

                # Save non captial campaign stuff out.
                #
                if df_non_campaign.empty:
                    print("No data for OCA so nothing saved.")
                else:
                    df_non_campaign.loc[
                        (df_non_campaign["attrcat2"] == "Initial Payment")
                        & (df_non_campaign["gftype"] == "Cash")
                        & (
                            df_non_campaign["batch_id"].str.contains(
                                "_PP|_PX", na=False
                            )
                        ),
                        "gftype",
                    ] = "Pay-Cash"

                    df_non_campaign = df_non_campaign.drop(columns=["batch_id"])

                    # Drop these fields.
                    columns_to_drop = ["rounded_result", "within_one"]

                    # Check if the columns exist in the DataFrame before attempting to drop them
                    existing_columns = [
                        col for col in columns_to_drop if col in df_non_campaign.columns
                    ]

                    if existing_columns:
                        df_non_campaign = df_non_campaign.drop(columns=existing_columns)

                    # Set the remind field to Yes
                    df_non_campaign.loc[
                        df_non_campaign["gftype"] == "Pledge", "remind"
                    ] = "Yes"

                    # Save the non-campaign DataFrame to a CSV file
                    df_non_campaign.to_csv(file_path, index=False)
                    print(f"{len(df_non_campaign)} records written to {file_path}")

                # Save captial campaign stuff out.
                #
                if df_campaign.empty:
                    print("No data for capital campaigns so nothing saved.")
                else:
                    cap_file_path = os.path.join(
                        save_path,
                        f"Deposit Date {current_date} Capital Campaign Pledges.csv",
                    )

                    # Drop these fields.
                    columns_to_drop = ["rounded_result", "within_one"]

                    # Check if the columns exist in the DataFrame before attempting to drop them
                    existing_columns = [
                        col for col in columns_to_drop if col in df_campaign.columns
                    ]

                    if existing_columns:
                        df_campaign = df_campaign.drop(columns=existing_columns)

                    df_campaign.to_csv(cap_file_path, index=False)
                    print(f"{len(df_campaign)} records written to {cap_file_path}")

                return True

        except Exception as e:
            print(f"Exception {e} occurred while exporting pledges from MongoDB.")
            return False

    def find_all_batches_with_constid(self, constituent_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query for finding all documents where 'constituent_id' matches
            query = {"constid": constituent_id}

            # Execute the query
            matching_documents = collection.find(query)

            batch_batch_id_list = [
                f"{doc.get('batch', '')} - {doc.get('batch_id', '')}"
                for doc in matching_documents
            ]

            # Filter out empty strings if necessary
            batch_batch_id_list = [
                entry for entry in batch_batch_id_list if entry.strip() != ""
            ]

            # Extract the 'batch' field from each matching document
            # batches = [doc["batch"] for doc in matching_documents if "batch" in doc]

            if not batch_batch_id_list:
                return [f"No batches found with constituent id: {constituent_id}"]

            return batch_batch_id_list

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")
            return []

    # Create a PDF report for a specified batch.
    # :param batch_id: The ID of the batch to generate a report for.
    #
    def create_batch_summary_report(self, batch_id):
        class PDF(FPDF):
            def header(self):
                self.set_font("Courier", "B", 12)
                self.cell(0, 10, f"Batch {batch_id} Summary Report", 0, 1, "C")

            def footer(self):
                self.set_y(-15)
                self.set_font("Courier", "I", 10)
                now = datetime.now()
                date_time_string = now.strftime("%m-%d-%y at %H:%M")
                self.cell(
                    0,
                    10,
                    f"Page {self.page_no()} | Report Generated on {date_time_string}",
                    0,
                    0,
                    "C",
                )

        # Step 1: Fetch Data from MongoDB
        df = self.get_df_by_batch(batch_id)
        df["attrdesc"] = df["attrdesc"].replace(
            "Gift Mailed Directly to Catholic Foundation", "Mailed Directly"
        )

        if df.empty:
            print(f"No data found for batch {batch_id}")
            return

        # Step 2: Process Data
        df["gftamt"] = df["gftamt"].astype(float)

        # Define the classification logic for Pledges and Cash
        def classify_gftype(gftype):
            if "cash" in gftype.lower():
                return "Cash"
            elif "pledge" in gftype.lower() or "credit card" in gftype.lower():
                return "Pledges"
            else:
                return "Other"

        def classify_payment_type(entry):
            # Assuming 'entry' is the value from which you determine the payment type
            if "cash" in entry.lower():
                return "Cash"
            elif (
                "pledge" in entry.lower()
                or "credit card" in entry.lower()
                or "check" in entry.lower()
            ):
                return "Checks"
            else:
                return "Other"

        df["PaymentType"] = df["attrdesc"].apply(
            classify_payment_type
        )  # Adjust column if needed

        cash_summary = (
            df[df["PaymentType"] == "Cash"]
            .groupby("attrdesc")
            .agg(Count=("attrdesc", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )

        checks_summary = (
            df[df["PaymentType"] == "Checks"]
            .groupby("attrdesc")
            .agg(Count=("attrdesc", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )

        df["Group"] = df["gftype"].apply(classify_gftype)

        # Summarize 'Pledges' and 'Cash' data
        group_summary = (
            df.groupby("Group")
            .agg(Count=("Group", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )

        # Additional summary based on 'gftype'
        gftype_summary = (
            df.groupby("gftype")
            .agg(Count=("gftype", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )

        # Step 3: Generate PDF
        pdf = PDF(format="Letter")
        pdf.add_page()
        pdf.set_font("Courier", size=12)

        column_widths = [90, 30, 50]  # Adjusted column widths

        def add_table_header(pdf):
            pdf.set_fill_color(200, 220, 255)  # Light blue fill
            pdf.cell(column_widths[0], 10, "Gift Type", 1, 0, "L", 1)
            pdf.cell(column_widths[1], 10, "Count", 1, 0, "C", 1)
            pdf.cell(column_widths[2], 10, "Total Amount", 1, 1, "R", 1)

        def add_summary_to_pdf(pdf, summary_df, title):
            pdf.set_font("Courier", "B", size=12)
            pdf.cell(0, 10, title, 0, 1)
            pdf.set_font("Courier", size=12)
            add_table_header(pdf)

            total_count = 0
            total_amount = 0.0

            for _, row in summary_df.iterrows():
                total_count += row["Count"]
                total_amount += row["Total_Amount"]
                pdf.cell(column_widths[0], 10, row["gftype"], 1)
                pdf.cell(column_widths[1], 10, str(row["Count"]), 1, 0, "C")
                pdf.cell(column_widths[2], 10, f"${row['Total_Amount']:.2f}", 1, 1, "R")

            # Print total row
            pdf.cell(column_widths[0], 10, "Total", 1)
            pdf.cell(column_widths[1], 10, str(total_count), 1, 0, "C")
            pdf.cell(column_widths[2], 10, f"${total_amount:.2f}", 1, 1, "R")
            pdf.cell(0, 10, "", 0, 1)  # Extra space

        def add_summary_to_pdf2(pdf, summary_df, title):
            pdf.set_font("Courier", "B", size=12)
            pdf.cell(0, 10, title, 0, 1)
            pdf.set_font("Courier", size=12)
            add_table_header(pdf)

            total_count = 0
            total_amount = 0.0

            for _, row in summary_df.iterrows():
                total_count += row["Count"]
                total_amount += row["Total_Amount"]
                pdf.cell(column_widths[0], 10, row["attrdesc"], 1)
                pdf.cell(column_widths[1], 10, str(row["Count"]), 1, 0, "C")
                pdf.cell(column_widths[2], 10, f"${row['Total_Amount']:.2f}", 1, 1, "R")

            # Print total row
            pdf.cell(column_widths[0], 10, "Total", 1)
            pdf.cell(column_widths[1], 10, str(total_count), 1, 0, "C")
            pdf.cell(column_widths[2], 10, f"${total_amount:.2f}", 1, 1, "R")
            pdf.cell(0, 10, "", 0, 1)  # Extra space

        # Adding Pledges and Cash summaries to PDF
        pledges_summary = (
            df[df["Group"] == "Pledges"]
            .groupby("gftype")
            .agg(Count=("gftype", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )
        add_summary_to_pdf(pdf, pledges_summary, "Pledges")

        cash_summary = (
            df[df["Group"] == "Cash"]
            .groupby("gftype")
            .agg(Count=("gftype", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )
        add_summary_to_pdf(pdf, cash_summary, "Cash")

        attrdesc_summary = (
            df.groupby("attrdesc")
            .agg(Count=("attrdesc", "count"), Total_Amount=("gftamt", "sum"))
            .reset_index()
        )
        add_summary_to_pdf2(pdf, attrdesc_summary, "XXX")

        # Adding Cash and Checks summaries to PDF
        add_summary_to_pdf(pdf, cash_summary, "Cash Summary")
        add_summary_to_pdf2(pdf, checks_summary, "Checks Summary")

        print(attrdesc_summary)
        print(checks_summary)
        print(cash_summary)

        # Save PDF
        pdf_output_path = "batch_report_summary.pdf"
        pdf.output(pdf_output_path)
        print(f"Report generated: {pdf_output_path}")

    def delete_record_by_id(self, record_id):
        try:
            # Convert the string to an ObjectId if necessary
            if isinstance(record_id, str):
                record_id = bson.ObjectId(record_id)

            # Establish a MongoDB client connection
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            # Access the specified database and collection
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Delete the record with the given ID
            result = collection.delete_one({"_id": record_id})

            # Check if the operation was successful
            if result.deleted_count > 0:
                print(f"Record with _id {record_id} deleted successfully.")
                return True
            else:
                print(f"No record found with _id {record_id} to delete.")
                return False

        except bson.errors.InvalidId:
            print(f"Invalid ObjectId: {record_id}")
            return False

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or delete the record."
            )
            return False

    # Retrieves a single record from MongoDB using an ObjectId and converts it to a DataFrame.
    # :param obj_id: The ObjectId of the document to retrieve.
    # :return: A DataFrame with the retrieved record.
    #
    def get_df_by_obj_id(self, obj_id):
        try:
            # Check if obj_id is a string and convert it to ObjectId
            if isinstance(obj_id, str):
                obj_id = bson.ObjectId(obj_id)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Retrieve the document by ObjectId
            document = collection.find_one({"_id": obj_id})

            if not document:
                print(f"No document found with ObjectId {obj_id}")
                return pd.DataFrame()

            # Convert the document to a DataFrame
            df = pd.DataFrame([document])

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            df = df.astype(str)

            return df

        except bson.errors.InvalidId:
            print(f"Invalid ObjectId :::: {obj_id}")
            return pd.DataFrame()
        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB")
            return pd.DataFrame()

    # Removes all records from the collection that match the specified batch ID.
    #
    # :param batch_id: The ID of the batch to remove.
    #
    def remove_batch_by_batch_id(self, batch_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Delete the records with the given batch ID
            result = collection.delete_many({"batch": batch_id})

            if result.deleted_count > 0:
                print(f"Removed {result.deleted_count} records for batch '{batch_id}'.")
            else:
                print(f"No records found for batch '{batch_id}' to remove.")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or remove the batch."
            )

    def update_field_by_id_and_batch(
        self, record_id, batch, field_to_update, new_value
    ):
        try:
            # Establish a connection to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Ensure the record_id is an ObjectId
            if isinstance(record_id, str):
                record_id = ObjectId(record_id)

            # Encrypt the field if it's one of the sensitive fields
            if field_to_update in self.columns_to_encrypt:
                new_value = self.encryption_utils.encrypt_data(new_value)

            # Prepare the update data
            update_data = {field_to_update: new_value}

            # Update the record
            result = collection.update_one(
                {"_id": record_id, "batch": batch}, {"$set": update_data}
            )

            # Check if the update was successful
            if result.modified_count > 0:
                print(
                    f"Updated field '{field_to_update}' in record with _id {record_id} in batch {batch}."
                )
                return True
            else:
                print(
                    f"No record found with _id {record_id} and batch {batch} for update."
                )
                return False

        except bson.errors.InvalidId:
            print(f"Invalid ObjectId: {record_id}")
            return False
        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update record."
            )
            return False

    def create_daily_balancing_report(self, deposit_date, d1_logo, save_path="."):
        class PDF(FPDF):
            def header(self):
                # Logo insertion
                logo_width = 40  # You may adjust this as per your logo's aspect ratio
                self.image(
                    d1_logo, (self.w - logo_width) / 2, 10, logo_width
                )  # Adjust the y coordinate as needed

                # Leave a gap after the logo
                self.ln(
                    20
                )  # Adjust the value to create appropriate space after the logo

                self.set_font("Courier", "B", 16)
                self.cell(
                    0,
                    10,
                    f"Daily Balancing Report for Deposit Date {deposit_date}",
                    0,
                    1,
                    "C",
                )

            def footer(self):
                self.set_y(-15)
                self.set_font("Courier", "I", 12)
                now = datetime.now()
                date_time_string = now.strftime("%m-%d-%y at %H:%M")
                self.cell(
                    0,
                    10,
                    f"Page {self.page_no()} | Report Generated on {date_time_string}",
                    0,
                    0,
                    "C",
                )

            def add_table(self, data):
                # Add a table to the PDF
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for idx, col_name in enumerate(data.columns):
                    align = (
                        "C" if col_name == "batch" else "R"
                    )  # Center align 'batch', right align others
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for row_idx, row in data.iterrows():
                    for idx, item in enumerate(row):
                        # Check if it is the last row (total row) to make it bold
                        if row_idx == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        align = (
                            "C" if idx == 0 else "R"
                        )  # Center align first column, right align others
                        if data.columns[idx] == "Total Amount":
                            item = "${:,.2f}".format(
                                item
                            )  # Format 'Total Amount' with 2 decimal places
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

            def add_table2(self, data):
                # Add a table to the PDF
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for idx, col_name in enumerate(data.columns):
                    align = (
                        "C" if col_name == "Gift Type" else "R"
                    )  # Center align 'Gift Type', right align others
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for row_idx, row in data.iterrows():
                    for idx, item in enumerate(row):
                        # Check if it is the last row (total row) to make it bold
                        if row_idx == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        align = (
                            "C" if idx == 0 else "R"
                        )  # Center align first column, right align others
                        if data.columns[idx] == "Total Amount":
                            item = "${:,.2f}".format(
                                item
                            )  # Format 'Total Amount' with 2 decimal places
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

        # Step 1: Fetch Data from MongoDB with "depositDate" filter
        df = self.get_df_by_deposit_date(
            deposit_date
        )  # Modify this to fetch data with "depositDate" filter

        if df.empty:
            print(f"No data found for deposit date {deposit_date}")
            return

        # Remove MISC batches.
        # df = df[~df["batch_id"].str.contains("_MISC_", na=False)]

        # Remove MISC batches and CapitalCampaigns.
        df = df[
            ~df["batch_id"].str.contains("_MISC_|CapitalCampaign", case=False, na=False)
        ]

        # Filter rows with 'gftype' equal to 'Pay-cash'
        pay_cash_rows = df[
            (df["gftype"] == "Pay-cash")
            & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
        ]

        # Duplicate and set 'gftype' to 'Pledge' for the filtered rows
        duplicates = pay_cash_rows.copy()
        duplicates["gftype"] = "Pledge"

        # Concatenate the original DataFrame and the duplicated rows
        df = pd.concat([df, duplicates], ignore_index=True)

        df = df.sort_values(by=["_id"])

        # For Pay-cash rows, set 'gftamt' to 'init_payment'
        df.loc[df["gftype"] == "Pay-cash", "gftamt"] = df["init_payment"]

        df.sort_values(by="batch", inplace=True)

        # Step 2: Process Data
        df["gftamt"] = df["gftamt"].astype(float).round(2)
        # df["batch"] = df["batch"].str.lstrip("0")

        # Grouping by 'batch' and 'gftype' and performing aggregations
        summary_df = (
            df.groupby(["batch", "gftype"])
            .agg(
                count=("gftype", "count"),  # Count of entries per group
                total_gftamt=("gftamt", "sum"),  # Sum of 'gftamt' per group
            )
            .reset_index()
        )

        summary_df["total_gftamt"] = summary_df["total_gftamt"].round(2)

        # Initialize PDF
        pdf = PDF(format="Letter")
        pdf.add_page()
        pdf.set_auto_page_break(auto=1, margin=15)

        summary_df.rename(
            columns={
                "gftype": "Gift Type",
                "count": "Qty",
                "total_gftamt": "Total Amount",
            },
            inplace=True,
        )

        # Calculate the total of 'Qty' and 'Total Amount'
        total_qty = summary_df["Qty"].sum()
        total_amount = summary_df["Total Amount"].sum()

        # Create a new row with the totals
        total_row = {
            "batch": "TOTAL",
            "Gift Type": "",
            "Qty": total_qty,
            "Total Amount": total_amount,
        }

        # Append the total row to the DataFrame
        summary_df = pd.concat(
            [summary_df, pd.DataFrame([total_row])], ignore_index=True
        )

        # Add table to PDF
        pdf.add_table(summary_df)

        print("Summary DF:")
        print(summary_df)

        summary_df.drop(columns=["batch"], inplace=True)
        summary_df.drop(summary_df.index[-1], inplace=True)

        # Summarizing the data by 'Gift Type' for 'Qty' and 'Total Amount'
        overall_summary_df = summary_df.groupby("Gift Type").sum()

        # Since 'TOTAL' is not a gift type, it should be excluded from the summary
        overall_summary_df = overall_summary_df.drop("TOTAL", errors="ignore")

        overall_summary_df.reset_index(inplace=True)

        qty_total = overall_summary_df["Qty"].sum()
        total_amount = overall_summary_df["Total Amount"].sum()

        # Create a new row with 'Gift Type' as 'Total' and the calculated values
        total_row = pd.DataFrame(
            {"Gift Type": ["Total"], "Qty": [qty_total], "Total Amount": [total_amount]}
        )

        overall_summary_df = pd.concat(
            [overall_summary_df, total_row], ignore_index=True
        )

        pdf.add_table2(overall_summary_df)

        print(overall_summary_df)

        # Save PDF
        pdf_output_path = f"{save_path}/{deposit_date}_Daily_Balancing_Report.pdf"
        pdf.output(pdf_output_path)
        print(f"Report generated: {pdf_output_path}")

    def create_daily_summary_report(
        self, deposit_date, d1_logo, sig_block, save_path="."
    ):
        class PDF(FPDF):
            def header(self):
                # Logo insertion
                logo_width = 40  # You may adjust this as per your logo's aspect ratio
                self.image(
                    d1_logo, (self.w - logo_width) / 2, 10, logo_width
                )  # Adjust the y coordinate as needed

                # Leave a gap after the logo
                self.ln(
                    20
                )  # Adjust the value to create appropriate space after the logo

                self.set_font("Courier", "B", 16)
                self.cell(
                    0,
                    10,
                    f"Daily Summary Report for Deposit Date {deposit_date}",
                    0,
                    1,
                    "C",
                )

            def footer(self):
                sig_block_width = 60  # Adjust the width as needed
                self.image(
                    sig_block,
                    self.w - sig_block_width - 10,
                    self.h - 50,
                    sig_block_width,
                )

                self.set_y(-15)
                self.set_font("Courier", "I", 12)
                now = datetime.now()
                date_time_string = now.strftime("%m-%d-%y at %H:%M")
                self.cell(
                    0,
                    10,
                    f"Page {self.page_no()} | Report Generated on {date_time_string}",
                    0,
                    0,
                    "C",
                )

            def add_table_summary_table(
                self,
                type1,
                count1,
                amount1,
                type2,
                count2,
                amount2,
                type3,
                count3,
                amount3,
            ):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = (
                    page_width / 3
                )  # Divide by number of columns (3 in this case)
                th = self.font_size  # Cell height

                # Column headers
                headers = ["Type", "Count", "Amount"]

                # Add header with specific alignment
                for col_name in headers:
                    align = "L" if col_name == "Type" else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add first row of data
                for item in [type1, count1, "${:,.2f}".format(amount1)]:
                    align = "L" if item == type1 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                # Add second row of data
                for item in [type2, count2, "${:,.2f}".format(amount2)]:
                    align = "L" if item == type2 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                for item in [type3, count3, "${:,.2f}".format(amount3)]:
                    align = "L" if item == type2 else "R"
                    self.set_font(
                        "Courier", "B", 14
                    )  # Set the font to Arial, Bold, with a size of 12
                    self.cell(col_width, th, str(item), border=1, align=align)
                    self.set_font("Courier", "", 14)  # Revert to the regular font style
                self.ln(th)

                self.ln(th)  # Add an extra line at the end for spacing

            def add_table_summary_table_2(
                self,
                type1,
                count1,
                amount1,
                type2,
                count2,
                amount2,
                type3,
                count3,
                amount3,
                type4,
                count4,
                amount4,
                type5,
                count5,
                amount5,
            ):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = (
                    page_width / 3
                )  # Divide by number of columns (3 in this case)
                th = self.font_size  # Cell height

                # Column headers
                headers = ["Type", "Count", "Amount"]

                # Add header with specific alignment
                for col_name in headers:
                    align = "L" if col_name == "Type" else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add first row of data
                for item in [type1, count1, "${:,.2f}".format(amount1)]:
                    align = "L" if item == type1 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                # Add second row of data
                for item in [type2, count2, "${:,.2f}".format(amount2)]:
                    align = "L" if item == type2 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                if type5 != "Cash Payments":
                    # Add 3rd row of data
                    for item in [type3, count3, "${:,.2f}".format(amount3)]:
                        align = "L" if item == type3 else "R"
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                    for item in [type4, count4, "${:,.2f}".format(amount4)]:
                        align = "L" if item == type4 else "R"
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                for item in [type5, count5, "${:,.2f}".format(amount5)]:
                    align = "L" if item == type2 else "R"
                    self.set_font(
                        "Courier", "B", 14
                    )  # Set the font to Arial, Bold, with a size of 12
                    self.cell(col_width, th, str(item), border=1, align=align)
                    self.set_font("Courier", "", 14)  # Revert to the regular font style
                self.ln(th)

                self.ln(th)  # Add an extra line at the end for spacing

            def add_table(self, data):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for col_name in data.columns:
                    align = "L" if col_name in [""] else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"
                        if data.columns[idx] == "amount":
                            item = "${:.2f}".format(
                                item
                            )  # Format 'Total Amount' with 2 decimal places

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

            def add_table2(self, table_type, data):
                data.rename(columns={"attrdesc": ""}, inplace=True)

                self.set_font("Courier", "", 14)  # Set initial font

                self.cell(0, 10, f"{table_type}", 0, 1, "L")
                self.ln(1)  # Add a line break for spacing

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for col_name in data.columns:
                    align = "L" if col_name in [""] else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"

                        # Format 'total_gftamt' with 2 decimal places
                        if data.columns[idx] == "total_gftamt":
                            item = "${:.2f}".format(item)

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

            def add_table3(self, table_type, data):
                data.rename(columns={"gftype": ""}, inplace=True)

                self.set_font("Courier", "", 14)  # Set initial font

                self.cell(0, 10, f"{table_type}", 0, 1, "L")
                self.ln(1)  # Add a line break for spacing

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add data rows without header
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"

                        # Format 'total_gftamt' with 2 decimal places
                        if data.columns[idx] == "total_gftamt":
                            item = "${:.2f}".format(item)

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

        # Step 1: Fetch Data from MongoDB with "depositDate" filter
        df = self.get_df_by_deposit_date(deposit_date)

        # Remove capital campaigns.
        df = df[~df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)]

        if df.empty:
            print(f"No data found for deposit date {deposit_date}")
            return

        # Initialize PDF
        pdf = PDF(format="Letter")
        pdf.add_page()
        pdf.set_auto_page_break(auto=1, margin=15)

        # Filter rows with 'gftype' equal to 'Pay-cash'
        pay_cash_rows = df[
            (df["gftype"] == "Pay-cash")
            & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
        ]

        # Duplicate and set 'gftype' to 'Pledge' for the filtered rows
        duplicates = pay_cash_rows.copy()
        duplicates["gftype"] = "Pledge"

        # Concatenate the original DataFrame and the duplicated rows
        df = pd.concat([df, duplicates], ignore_index=True)

        mask = (df["gfpaymeth"] == "Cash") & (df["gftype"] == "Pay-cash")
        df.loc[mask, "gftype"] = "Cash"
        df.loc[mask, "gftamt"] = df.loc[mask, "init_payment"]

        df.sort_values(by="batch", inplace=True)

        # First two rows of table 1.
        pledges_non_credit_df = df[
            (df["gftype"] == "Pledge") & (df["gfpaymeth"] != "Credit Card")
        ].copy()

        # DataFrame where 'gftype' is 'Pledge' and 'gfpaymeth' is 'Credit Card'
        pledges_credit_df = df[
            (df["gftype"] == "Pledge") & (df["gfpaymeth"] == "Credit Card")
        ].copy()

        pledges_non_credit_df["gftamt"] = pd.to_numeric(
            pledges_non_credit_df["gftamt"], errors="coerce"
        )
        pledges_non_credit_df["gftamt"] = pledges_non_credit_df["gftamt"].fillna(0)
        total_non_cc_amount = pledges_non_credit_df["gftamt"].sum()
        # total_amount_str = "${:,.2f}".format(float(total_amount))

        pledges_credit_df["gftamt"] = pd.to_numeric(
            pledges_credit_df["gftamt"], errors="coerce"
        )
        pledges_credit_df["gftamt"] = pledges_credit_df["gftamt"].fillna(0)
        total_cc_amount = pledges_credit_df["gftamt"].sum()
        # total_cc_amount_str = "${:,.2f}".format(float(total_cc_amount))

        pdf.add_table_summary_table(
            "Pledges",
            len(pledges_non_credit_df),
            total_non_cc_amount,
            "Credit Card Pledges",
            len(pledges_credit_df),
            total_cc_amount,
            "TOTAL PLEDGES",
            len(pledges_non_credit_df) + len(pledges_credit_df),
            total_non_cc_amount + total_cc_amount,
        )

        # Step 1: Fetch Data from MongoDB with "depositDate" filter
        df = self.get_df_by_deposit_date(deposit_date)

        # Remove capital campaigns.
        df = df[~df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)]

        if df.empty:
            print(f"No data found for deposit date {deposit_date}")
            return

        mask = (df["gfpaymeth"] == "Cash") & (df["gftype"] == "Pay-cash")
        df.loc[mask, "gftype"] = "Cash"
        df.loc[mask, "gftamt"] = df.loc[mask, "init_payment"]

        check_cash = df[(df["gftype"] == "Check") | (df["gftype"] == "Cash")].copy()

        pay_cash_rows = df[df["gftype"] == "Pay-cash"].copy()
        pay_cash_rows.loc[:, "gftamt"] = pay_cash_rows.loc[:, "init_payment"]

        ####

        check_cash["gftamt"] = pd.to_numeric(check_cash["gftamt"], errors="coerce")
        check_cash["gftamt"] = check_cash["gftamt"].fillna(0)
        total_cash_amount = check_cash["gftamt"].sum()

        pay_cash_rows["gftamt"] = pd.to_numeric(
            pay_cash_rows["gftamt"], errors="coerce"
        )
        pay_cash_rows["gftamt"] = pay_cash_rows["gftamt"].fillna(0)
        total_pay_cash_amount = pay_cash_rows["gftamt"].sum()

        pdf.add_table_summary_table(
            "Cash Gifts",
            len(check_cash),
            total_cash_amount,
            "Pay-Cash Gifts",
            len(pay_cash_rows),
            total_pay_cash_amount,
            "TOTAL Gifts",
            len(check_cash) + len(pay_cash_rows),
            total_cash_amount + total_pay_cash_amount,
        )

        ###

        mask = (df["gfpaymeth"] == "Cash") & (df["gftype"] == "Pay-cash")
        df.loc[mask, "gftype"] = "Cash"
        df.loc[mask, "gftamt"] = df.loc[mask, "init_payment"]

        check_payments = df[
            (df["gftype"] == "Check")
            # | (df["gftype"] == "Cash")
            | (df["gftype"] == "Pay-cash")
        ].copy()
        check_payments.loc[check_payments["gftype"] == "Pay-cash", "gftamt"] = (
            check_payments["init_payment"]
        )

        gtc_df = check_payments[
            check_payments["attrdesc"] == "Given thru Church"
        ].copy()
        gtc_df["gftamt"] = pd.to_numeric(gtc_df["gftamt"], errors="coerce").fillna(0)
        gtc_amount = gtc_df["gftamt"].sum()

        mailed_df = check_payments[
            check_payments["attrdesc"] == "Gift Mailed Directly to Catholic Foundation"
        ].copy()
        mailed_df["gftamt"] = pd.to_numeric(
            mailed_df["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        mailed_df["gftamt"] = mailed_df["gftamt"].fillna(0)
        mailed_amount = mailed_df["gftamt"].sum()
        # print(f"Mailed Amount: {mailed_amount}")

        ss_df = check_payments[
            check_payments["attrdesc"] == "Parish Check through Shared Services"
        ].copy()
        ss_df["gftamt"] = pd.to_numeric(ss_df["gftamt"], errors="coerce").fillna(0)
        ss_df["gftamt"] = ss_df["gftamt"].fillna(0)
        ss_amount = ss_df["gftamt"].sum()
        # print(f"SS Amount: {ss_amount}")

        pc_df = check_payments[
            check_payments["attrdesc"] == "Payment received on a parish check"
        ].copy()
        pc_df["gftamt"] = pd.to_numeric(pc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        pc_df["gftamt"] = pc_df["gftamt"].fillna(0)
        pc_amount = pc_df["gftamt"].sum()
        # print(f"PC Amount: {pc_amount}")

        pdf.add_table_summary_table_2(
            "Given thru Church",
            len(gtc_df),
            gtc_amount,
            "Mailed Directly",
            len(mailed_df),
            mailed_amount,
            "Parish Checks SS",
            len(ss_df),
            ss_amount,
            "Parish Check",
            len(pc_df),
            pc_amount,
            "Check Payments",
            len(gtc_df) + len(mailed_df) + len(ss_df) + len(pc_df),
            gtc_amount + mailed_amount + ss_amount + pc_amount,
        )

        ###
        only_cash_payments = df[(df["gftype"] == "Cash")].copy()

        gtc_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Given thru Church"
        ].copy()
        gtc_df["gftamt"] = pd.to_numeric(gtc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        gtc_df["gftamt"] = gtc_df["gftamt"].fillna(0)
        gtc_amount = gtc_df["gftamt"].sum()

        mailed_df = only_cash_payments[
            only_cash_payments["attrdesc"]
            == "Gift Mailed Directly to Catholic Foundation"
        ].copy()
        mailed_df["gftamt"] = pd.to_numeric(
            mailed_df["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        mailed_df["gftamt"] = mailed_df["gftamt"].fillna(0)
        mailed_amount = mailed_df["gftamt"].sum()

        ss_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Parish Check through Shared Services"
        ].copy()
        ss_df["gftamt"] = pd.to_numeric(ss_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        ss_df["gftamt"] = ss_df["gftamt"].fillna(0)
        ss_amount = ss_df["gftamt"].sum()

        pc_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Payment received on a parish check"
        ].copy()
        pc_df["gftamt"] = pd.to_numeric(pc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        pc_df["gftamt"] = pc_df["gftamt"].fillna(0)
        pc_amount = pc_df["gftamt"].sum()

        pdf.add_table_summary_table_2(
            "Given thru Church",
            len(gtc_df),
            gtc_amount,
            "Mailed Directly",
            len(mailed_df),
            mailed_amount,
            "Parish Checks SS",
            len(ss_df),
            ss_amount,
            "Parish Check",
            len(pc_df),
            pc_amount,
            "Cash Payments",
            len(gtc_df) + len(mailed_df),
            gtc_amount + mailed_amount,
        )

        ###

        final_cash_payments = df[
            (df["gftype"] == "Cash")
            & (~df["attrdesc"].str.contains("Parish|parish", case=False))
        ].copy()

        final_cash_payments["gftamt"] = pd.to_numeric(
            final_cash_payments["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        final_cash_payments["gftamt"] = final_cash_payments["gftamt"].fillna(0)
        final_cash_payments_amount = final_cash_payments["gftamt"].sum()

        # Existing conditions for selecting records
        conditions = (df["gftype"] == "Check") | (df["gftype"] == "Pay-cash")

        # New conditions for records to be excluded
        exclude_conditions = (
            df["attrdesc"].str.contains("Parish|parish", case=False, na=False)
            & (df["gfpaymeth"] == "Business Check")
            & (df["gftype"] == "Check")
        )

        # Combine conditions to exclude specific records
        final_checks_payments = df[conditions & ~exclude_conditions].copy()

        # final_checks_payments = df[
        #     (df["gftype"] == "Check") | (df["gftype"] == "Pay-cash")
        # ].copy()
        final_checks_payments.loc[
            final_checks_payments["gftype"] == "Pay-cash", "gftamt"
        ] = final_checks_payments["init_payment"]

        final_checks_payments["gftamt"] = pd.to_numeric(
            final_checks_payments["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        final_checks_payments["gftamt"] = final_checks_payments["gftamt"].fillna(0)
        final_checks_payments = final_checks_payments[
            ~final_checks_payments["batch_id"].str.endswith(("_PC", "_SS"))
        ]
        final_checks_payments_amount = final_checks_payments["gftamt"].sum()

        pdf.add_table_summary_table(
            "Deposited Checks",
            len(final_checks_payments),
            final_checks_payments_amount,
            "Deposited Cash",
            len(final_cash_payments),
            final_cash_payments_amount,
            "TOTAL DEPOSIT",
            len(final_checks_payments) + len(final_cash_payments),
            final_checks_payments_amount + final_cash_payments_amount,
        )

        # Save PDF
        pdf_output_path = f"{save_path}/{deposit_date}_Daily_Summary_Report.pdf"
        pdf.output(pdf_output_path)
        print(f"Report generated: {pdf_output_path}")

    ####

    def create_daily_summary_report_for_batch(
        self, the_batch, d1_logo, sig_block, save_path="."
    ):
        class PDF(FPDF):
            def header(self):
                # Logo insertion
                logo_width = 40  # You may adjust this as per your logo's aspect ratio
                self.image(
                    d1_logo, (self.w - logo_width) / 2, 10, logo_width
                )  # Adjust the y coordinate as needed

                # Leave a gap after the logo
                self.ln(
                    20
                )  # Adjust the value to create appropriate space after the logo

                self.set_font("Courier", "B", 16)
                self.cell(
                    0,
                    10,
                    f"Daily Summary Report for Deposit Batch {the_batch}",
                    0,
                    1,
                    "C",
                )

            def footer(self):
                sig_block_width = 60  # Adjust the width as needed
                self.image(
                    sig_block,
                    self.w - sig_block_width - 10,
                    self.h - 50,
                    sig_block_width,
                )

                self.set_y(-15)
                self.set_font("Courier", "I", 12)
                now = datetime.now()
                date_time_string = now.strftime("%m-%d-%y at %H:%M")
                self.cell(
                    0,
                    10,
                    f"Page {self.page_no()} | Report Generated on {date_time_string}",
                    0,
                    0,
                    "C",
                )

            def add_table_summary_table(
                self,
                type1,
                count1,
                amount1,
                type2,
                count2,
                amount2,
                type3,
                count3,
                amount3,
            ):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = (
                    page_width / 3
                )  # Divide by number of columns (3 in this case)
                th = self.font_size  # Cell height

                # Column headers
                headers = ["Type", "Count", "Amount"]

                # Add header with specific alignment
                for col_name in headers:
                    align = "L" if col_name == "Type" else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add first row of data
                for item in [type1, count1, "${:,.2f}".format(amount1)]:
                    align = "L" if item == type1 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                # Add second row of data
                for item in [type2, count2, "${:,.2f}".format(amount2)]:
                    align = "L" if item == type2 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                for item in [type3, count3, "${:,.2f}".format(amount3)]:
                    align = "L" if item == type2 else "R"
                    self.set_font(
                        "Courier", "B", 14
                    )  # Set the font to Arial, Bold, with a size of 12
                    self.cell(col_width, th, str(item), border=1, align=align)
                    self.set_font("Courier", "", 14)  # Revert to the regular font style
                self.ln(th)

                self.ln(th)  # Add an extra line at the end for spacing

            def add_table_summary_table_2(
                self,
                type1,
                count1,
                amount1,
                type2,
                count2,
                amount2,
                type3,
                count3,
                amount3,
                type4,
                count4,
                amount4,
                type5,
                count5,
                amount5,
            ):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = (
                    page_width / 3
                )  # Divide by number of columns (3 in this case)
                th = self.font_size  # Cell height

                # Column headers
                headers = ["Type", "Count", "Amount"]

                # Add header with specific alignment
                for col_name in headers:
                    align = "L" if col_name == "Type" else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add first row of data
                for item in [type1, count1, "${:,.2f}".format(amount1)]:
                    align = "L" if item == type1 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                # Add second row of data
                for item in [type2, count2, "${:,.2f}".format(amount2)]:
                    align = "L" if item == type2 else "R"
                    self.cell(col_width, th, str(item), border=1, align=align)
                self.ln(th)

                if type5 != "Cash Payments":
                    # Add 3rd row of data
                    for item in [type3, count3, "${:,.2f}".format(amount3)]:
                        align = "L" if item == type3 else "R"
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                    for item in [type4, count4, "${:,.2f}".format(amount4)]:
                        align = "L" if item == type4 else "R"
                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                for item in [type5, count5, "${:,.2f}".format(amount5)]:
                    align = "L" if item == type2 else "R"
                    self.set_font(
                        "Courier", "B", 14
                    )  # Set the font to Arial, Bold, with a size of 12
                    self.cell(col_width, th, str(item), border=1, align=align)
                    self.set_font("Courier", "", 14)  # Revert to the regular font style
                self.ln(th)

                self.ln(th)  # Add an extra line at the end for spacing

            def add_table(self, data):
                self.set_font("Courier", "", 14)  # Set initial font

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for col_name in data.columns:
                    align = "L" if col_name in [""] else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"
                        if data.columns[idx] == "amount":
                            item = "${:.2f}".format(
                                item
                            )  # Format 'Total Amount' with 2 decimal places

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

            def add_table2(self, table_type, data):
                data.rename(columns={"attrdesc": ""}, inplace=True)

                self.set_font("Courier", "", 14)  # Set initial font

                self.cell(0, 10, f"{table_type}", 0, 1, "L")
                self.ln(1)  # Add a line break for spacing

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add header with specific alignment
                for col_name in data.columns:
                    align = "L" if col_name in [""] else "R"
                    self.cell(col_width, th, col_name, border=1, align=align)
                self.ln(th)

                # Add data rows
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"

                        # Format 'total_gftamt' with 2 decimal places
                        if data.columns[idx] == "total_gftamt":
                            item = "${:.2f}".format(item)

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

            def add_table3(self, table_type, data):
                data.rename(columns={"gftype": ""}, inplace=True)

                self.set_font("Courier", "", 14)  # Set initial font

                self.cell(0, 10, f"{table_type}", 0, 1, "L")
                self.ln(1)  # Add a line break for spacing

                # Calculate the effective page width
                page_width = self.w - 2 * self.l_margin
                col_width = page_width / len(
                    data.columns
                )  # Divide by number of columns
                th = self.font_size  # Cell height

                # Add data rows without header
                for _, row in data.iterrows():
                    for idx, item in enumerate(row):
                        align = "L" if data.columns[idx] in [""] else "R"

                        # Format 'total_gftamt' with 2 decimal places
                        if data.columns[idx] == "total_gftamt":
                            item = "${:.2f}".format(item)

                        # Check if it is the last row (total row) to make it bold
                        if _ == data.index[-1]:
                            self.set_font("Courier", "B", 14)
                        else:
                            self.set_font("Courier", "", 14)

                        self.cell(col_width, th, str(item), border=1, align=align)
                    self.ln(th)

                self.ln(th)

        # Step 1: Fetch Data from MongoDB by batch.
        df = self.get_df_by_batch(the_batch)

        # Remove capial campaigns.
        df = df[~df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)]

        if df.empty:
            print(f"No data found for batch {the_batch}")
            return

        # Initialize PDF
        pdf = PDF(format="Letter")
        pdf.add_page()
        pdf.set_auto_page_break(auto=1, margin=15)

        # Filter rows with 'gftype' equal to 'Pay-cash'
        pay_cash_rows = df[
            (df["gftype"] == "Pay-cash")
            & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
        ]

        # Duplicate and set 'gftype' to 'Pledge' for the filtered rows
        duplicates = pay_cash_rows.copy()
        duplicates["gftype"] = "Pledge"

        # Concatenate the original DataFrame and the duplicated rows
        df = pd.concat([df, duplicates], ignore_index=True)

        ############ TABLE 1 BEGIN

        # Assuming df is your DataFrame
        # Modify 'gftype' to 'Cash' and 'gftamt' to the value in 'init_payment'
        # only if 'gfpaymeth' is 'Cash' and 'gftype' is 'Pay-cash'
        mask = (df["gfpaymeth"] == "Cash") & (df["gftype"] == "Pay-cash")
        df.loc[mask, "gftype"] = "Cash"
        df.loc[mask, "gftamt"] = df.loc[mask, "init_payment"]

        df.sort_values(by="batch", inplace=True)

        # Get Pledge that are not-credit card payments.
        pledges_non_credit_df = df[
            (df["gftype"] == "Pledge") & (df["gfpaymeth"] != "Credit Card")
        ].copy()

        # Get Pledge that are credit card payments.
        pledges_credit_df = df[
            (df["gftype"] == "Pledge") & (df["gfpaymeth"] == "Credit Card")
        ].copy()

        # Convert the gift amount to numeric so we can sum.
        pledges_non_credit_df["gftamt"] = pd.to_numeric(
            pledges_non_credit_df["gftamt"], errors="coerce"
        )
        pledges_non_credit_df["gftamt"].fillna(0, inplace=True)
        total_non_cc_amount = pledges_non_credit_df["gftamt"].sum()

        pledges_credit_df["gftamt"] = pd.to_numeric(
            pledges_credit_df["gftamt"], errors="coerce"
        )
        pledges_credit_df["gftamt"].fillna(0, inplace=True)
        total_cc_amount = pledges_credit_df["gftamt"].sum()

        pdf.add_table_summary_table(
            "Pledges",
            len(pledges_non_credit_df),
            total_non_cc_amount,
            "Credit Card Pledges",
            len(pledges_credit_df),
            total_cc_amount,
            "TOTAL PLEDGES",
            len(pledges_non_credit_df) + len(pledges_credit_df),
            total_non_cc_amount + total_cc_amount,
        )

        ############ TABLE 1 END

        ############ TABLE 2 BEGIN

        # Step 1: Fetch Data from MongoDB with batch filter
        df = self.get_df_by_batch(the_batch)

        # Remove capial campaigns.
        df = df[~df["batch_id"].str.contains("CapitalCampaign", case=False, na=False)]

        if df.empty:
            print(f"No data found for Batch {the_batch}")
            return

        mask = (df["gfpaymeth"] == "Cash") & (df["gftype"] == "Pay-cash")
        df.loc[mask, "gftype"] = "Cash"
        df.loc[mask, "gftamt"] = df.loc[mask, "init_payment"]

        check_cash = df[(df["gftype"] == "Check") | (df["gftype"] == "Cash")]

        pay_cash_rows = df[df["gftype"] == "Pay-cash"].copy()
        pay_cash_rows.loc[:, "gftamt"] = pay_cash_rows.loc[:, "init_payment"]

        check_cash["gftamt"] = pd.to_numeric(check_cash["gftamt"], errors="coerce")
        check_cash["gftamt"].fillna(0, inplace=True)
        total_cash_amount = check_cash["gftamt"].sum()

        pay_cash_rows["gftamt"] = pd.to_numeric(
            pay_cash_rows["gftamt"], errors="coerce"
        )
        pay_cash_rows["gftamt"].fillna(0, inplace=True)
        total_pay_cash_amount = pay_cash_rows["gftamt"].sum()

        pdf.add_table_summary_table(
            "Cash Gifts",
            len(check_cash),
            total_cash_amount,
            "Pay-Cash Gifts",
            len(pay_cash_rows),
            total_pay_cash_amount,
            "TOTAL Gifts",
            len(check_cash) + len(pay_cash_rows),
            total_cash_amount + total_pay_cash_amount,
        )

        ############ TABLE 2 END

        ############ TABLE 3

        check_payments = df[
            (df["gftype"] == "Check")
            # | (df["gftype"] == "Cash")
            | (df["gftype"] == "Pay-cash")
        ].copy()
        check_payments.loc[check_payments["gftype"] == "Pay-cash", "gftamt"] = (
            check_payments["init_payment"]
        )

        gtc_df = check_payments[
            check_payments["attrdesc"] == "Given thru Church"
        ].copy()
        gtc_df["gftamt"] = pd.to_numeric(gtc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        gtc_df["gftamt"].fillna(0, inplace=True)
        gtc_amount = gtc_df["gftamt"].sum()
        # print(f"GTC Amount: {gtc_amount}")

        mailed_df = check_payments[
            check_payments["attrdesc"] == "Gift Mailed Directly to Catholic Foundation"
        ].copy()
        mailed_df["gftamt"] = pd.to_numeric(
            mailed_df["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        mailed_df["gftamt"].fillna(0, inplace=True)
        mailed_amount = mailed_df["gftamt"].sum()
        # print(f"Mailed Amount: {mailed_amount}")

        ss_df = check_payments[
            check_payments["attrdesc"] == "Parish Check through Shared Services"
        ].copy()
        ss_df["gftamt"] = pd.to_numeric(ss_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        ss_df["gftamt"].fillna(0, inplace=True)
        ss_amount = ss_df["gftamt"].sum()
        # print(f"SS Amount: {ss_amount}")

        pc_df = check_payments[
            check_payments["attrdesc"] == "Payment received on a parish check"
        ].copy()
        pc_df["gftamt"] = pd.to_numeric(pc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        pc_df["gftamt"].fillna(0, inplace=True)
        pc_amount = pc_df["gftamt"].sum()
        # print(f"PC Amount: {pc_amount}")

        pdf.add_table_summary_table_2(
            "Given thru Church",
            len(gtc_df),
            gtc_amount,
            "Mailed Directly",
            len(mailed_df),
            mailed_amount,
            "Parish Checks SS",
            len(ss_df),
            ss_amount,
            "Parish Check",
            len(pc_df),
            pc_amount,
            "Check Payments",
            len(gtc_df) + len(mailed_df) + len(ss_df) + len(pc_df),
            gtc_amount + mailed_amount + ss_amount + pc_amount,
        )

        ############ TABLE 3 END

        ###
        only_cash_payments = df[(df["gftype"] == "Cash")]

        gtc_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Given thru Church"
        ].copy()
        gtc_df["gftamt"] = pd.to_numeric(gtc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        gtc_df["gftamt"].fillna(0, inplace=True)
        gtc_amount = gtc_df["gftamt"].sum()

        mailed_df = only_cash_payments[
            only_cash_payments["attrdesc"]
            == "Gift Mailed Directly to Catholic Foundation"
        ].copy()
        mailed_df["gftamt"] = pd.to_numeric(
            mailed_df["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        mailed_df["gftamt"].fillna(0, inplace=True)
        mailed_amount = mailed_df["gftamt"].sum()

        ss_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Parish Check through Shared Services"
        ].copy()
        ss_df["gftamt"] = pd.to_numeric(ss_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        ss_df["gftamt"].fillna(0, inplace=True)
        ss_amount = ss_df["gftamt"].sum()

        pc_df = only_cash_payments[
            only_cash_payments["attrdesc"] == "Payment received on a parish check"
        ].copy()
        pc_df["gftamt"] = pd.to_numeric(pc_df["gftamt"], errors="coerce").fillna(
            0
        )  # Convert to numeric and fill NaNs with 0
        pc_df["gftamt"].fillna(0, inplace=True)
        pc_amount = pc_df["gftamt"].sum()

        pdf.add_table_summary_table_2(
            "Given thru Church",
            len(gtc_df),
            gtc_amount,
            "Mailed Directly",
            len(mailed_df),
            mailed_amount,
            "Parish Checks SS",
            len(ss_df),
            ss_amount,
            "Parish Check",
            len(pc_df),
            pc_amount,
            "Cash Payments",
            len(gtc_df) + len(mailed_df),
            gtc_amount + mailed_amount,
        )

        final_cash_payments = df[
            (df["gftype"] == "Cash")
            & (~df["attrdesc"].str.contains("Parish|parish", case=False))
        ].copy()

        final_cash_payments["gftamt"] = pd.to_numeric(
            final_cash_payments["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        final_cash_payments["gftamt"].fillna(0, inplace=True)
        final_cash_payments_amount = final_cash_payments["gftamt"].sum()

        # Existing conditions for selecting records
        conditions = (df["gftype"] == "Check") | (df["gftype"] == "Pay-cash")

        # New conditions for records to be excluded
        exclude_conditions = (
            df["attrdesc"].str.contains("Parish|parish", case=False, na=False)
            & (df["gfpaymeth"] == "Business Check")
            & (df["gftype"] == "Check")
        )

        # Combine conditions to exclude specific records
        final_checks_payments = df[conditions & ~exclude_conditions].copy()

        # final_checks_payments = df[
        #     (df["gftype"] == "Check") | (df["gftype"] == "Pay-cash")
        # ]
        final_checks_payments.loc[
            final_checks_payments["gftype"] == "Pay-cash", "gftamt"
        ] = final_checks_payments["init_payment"]

        final_checks_payments["gftamt"] = pd.to_numeric(
            final_checks_payments["gftamt"], errors="coerce"
        ).fillna(0)  # Convert to numeric and fill NaNs with 0
        final_checks_payments["gftamt"].fillna(0, inplace=True)
        final_checks_payments = final_checks_payments[
            ~final_checks_payments["batch_id"].str.endswith(("_PC", "_SS"))
        ]
        final_checks_payments_amount = final_checks_payments["gftamt"].sum()

        pdf.add_table_summary_table(
            "Deposited Checks",
            len(final_checks_payments),
            final_checks_payments_amount,
            "Deposited Cash",
            len(final_cash_payments),
            final_cash_payments_amount,
            "TOTAL DEPOSIT",
            len(final_checks_payments) + len(final_cash_payments),
            final_checks_payments_amount + final_cash_payments_amount,
        )

        # Save PDF
        pdf_output_path = f"{save_path}/Batch_{the_batch}_Daily_Summary_Report.pdf"
        pdf.output(pdf_output_path)
        print(f"Report generated: {pdf_output_path}")

    ####

    def update_all_records_in_batch(self, batch, field, new_value):
        try:
            # Convert batch to a string and format it with zfill(5)
            if isinstance(batch, int) or (isinstance(batch, str) and batch.isdigit()):
                batch = str(batch).zfill(5)
            else:
                raise ValueError("Batch must be an integer or a string of digits.")

            # Establish a connection to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            if field in self.self.columns_to_adjust_case:
                new_value = self.adjust_case_of_string(new_value)

            # Encrypt the new value if the field is in the columns_to_encrypt list
            if field in self.columns_to_encrypt:
                new_value = self.encryption_utils.encrypt_data(new_value)

            # Prepare the update data
            update_data = {field: new_value}

            # Build the query to include "-Trans_" and match on batch.
            query = {"batch": batch, "batch_id": {"$regex": "-Trans_"}}

            # Update all records in the specified batch
            result = collection.update_many(query, {"$set": update_data})

            print(
                f"Updated {result.modified_count} records where 'batch_id' contains '-Trans_' and ends with batch '{batch}'."
            )

        except Exception as e:
            print(f"Exception occurred: {e}")

    def is_trans_batch(self, batch):
        try:
            # Convert batch to a string and format it with zfill(5)
            if isinstance(batch, int) or (isinstance(batch, str) and batch.isdigit()):
                batch = str(batch).zfill(5)
            else:
                raise ValueError("Batch must be an integer or a string of digits.")

            # Establish a connection to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Build the query to check if 'batch_id' contains '-Trans_' and match the 'batch'
            query = {"batch": batch, "batch_id": {"$regex": "-Trans_"}}

            # Check if there are any records that match the query
            record_exists = collection.count_documents(query) > 0

            return record_exists

        except Exception as e:
            print(f"Exception occurred: {e}")
            return False

    def get_list_of_trans_batches(self, mode="all", parish_id=""):
        try:
            # Establish a connection to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Base query for transmittal batches
            query = {"batch_id": {"$regex": "-Trans_"}}

            # Adjust the query based on mode
            if mode == "not completed":
                query["date_complete"] = {"$eq": ""}
            elif mode == "completed":
                query["date_complete"] = {"$ne": ""}

            # Retrieve all matching batches
            unique_batches = collection.distinct("batch_id", query)

            # Function to extract numeric batch ID for sorting
            def extract_batch_number(batch_id):
                match = re.search(
                    r"batch_(\d+)_", batch_id
                )  # Extracts number after 'batch_'
                return (
                    int(match.group(1)) if match else float("inf")
                )  # Default to highest if no match

            # Sort based on extracted batch number
            unique_batches = sorted(unique_batches, key=extract_batch_number)

            # If filtering by parish, apply regex matching after querying MongoDB
            if mode == "by_parish" and parish_id:
                if not parish_id.isdigit():
                    raise ValueError("Parish ID must be numeric.")

                parish_regex = re.compile(rf"_{parish_id}-\d+_", re.IGNORECASE)
                unique_batches = [
                    batch for batch in unique_batches if parish_regex.search(batch)
                ]
                unique_batches = sorted(unique_batches, key=extract_batch_number)

            return unique_batches

        except Exception as e:
            print(f"Exception occurred: {e}")
            return []

    def organize_batches(self, batch_list):
        batch_dict = {}
        for batch in batch_list:
            # Extract the key (two numbers separated by a hyphen, before the last underscore)
            key = batch.split("_")[-3]
            # Add to dictionary with key as the two numbers and value as the full string
            batch_dict[key] = batch

        # Sort the dictionary by keys
        sorted_batch_dict = dict(sorted(batch_dict.items()))
        return sorted_batch_dict

    def return_transmittal_data(self, batch):
        try:
            # Convert batch to string and apply zfill(5)
            formatted_batch = str(batch).zfill(5)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query using the formatted batch
            query = {"batch": formatted_batch}
            batch_data = collection.find_one(query)

            if batch_data and "-Trans_" in batch_data.get("batch_id", ""):
                # Fetch all records from the batch
                records = collection.find(query)

                # Convert to DataFrame
                df = pd.DataFrame(list(records))

                # Select unique values for specified fields and rename columns
                result_df = df[
                    ["misc1", "dateReceived", "comments2", "date_complete", "misc2"]
                ].drop_duplicates()
                result_df.rename(
                    columns={
                        "misc1": "reportDate",
                        "misc2": "dateResolved",
                        "date_complete": "dataComplete",
                    },
                    inplace=True,
                )

                return result_df
            else:
                return (
                    pd.DataFrame()
                )  # Return empty DataFrame if batch_id doesn't contain '-Trans_'

        except Exception as e:
            print(f"Exception occurred: {e}")
            return pd.DataFrame()  # Return empty DataFrame in case of exception

    def return_transmittal_data_by_batch_ids(self, batch_ids, parish_data):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Ensure batch_ids is a list
            if not isinstance(batch_ids, list):
                raise ValueError("batch_ids must be a list.")

            # Query to find records with given batch_ids containing '-Trans_'
            query = {"batch_id": {"$in": batch_ids, "$regex": "-Trans_"}}

            # Fetch all matching records
            records = collection.find(query)

            # Convert to DataFrame
            df = pd.DataFrame(list(records))

            df["Parish-Trans #"] = df["batch_id"].str.extract(r"_(\d+-\d+)_")

            # Update 'Parish Name' by getting parish name using get_parish_by_id method
            # Extract the first digit from the 'Parish-Trans #' for the parish_id
            df["Parish Name"] = (
                df["Parish-Trans #"]
                .str.extract(r"^(\d+)")
                .iloc[:, 0]  # Extract the first column from the result of str.extract
                .map(
                    lambda x: parish_data.get_parish_by_id(x)
                    if pd.notna(x)
                    else "Unknown"
                )
            )

            # Select and rename columns
            result_df = df[
                [
                    "Parish-Trans #",
                    "Parish Name",
                    "batch",
                    "batch_id",
                    "misc1",
                    "dateReceived",
                    "comments2",
                    "misc2",
                    "date_complete",
                ]
            ].drop_duplicates()
            result_df.rename(
                columns={
                    "batch": "Batch",
                    "dateReceived": "Date Received",
                    "misc1": "Report Date",
                    "misc2": "Date Resolved",
                    "date_complete": "Date Matched",
                    "comments2": "Comments",
                },
                inplace=True,
            )

            # Sort the DataFrame by 'Parish-Trans #'
            result_df.sort_values(by="Parish-Trans #", inplace=True)

            return result_df

        except Exception as e:
            print(f"Exception occurred: {e}")
            return pd.DataFrame()  # Return empty DataFrame in case of exception

    def return_transmittal_data_by_batch_ids_screen(
        self, batch_ids, parish_data, sort_them=True
    ):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Ensure batch_ids is a list
            if not isinstance(batch_ids, list):
                raise ValueError("batch_ids must be a list.")

            # Query to find records with given batch_ids containing '-Trans_'
            query = {"batch_id": {"$in": batch_ids, "$regex": "-Trans_"}}

            # Fetch all matching records
            records = collection.find(query)

            # Convert to DataFrame
            df = pd.DataFrame(list(records))

            df["Parish-Trans #"] = df["batch_id"].str.extract(r"_(\d+-\d+)_")

            # Update 'Parish Name' by getting parish name using get_parish_by_id method
            # Extract the first digit from the 'Parish-Trans #' for the parish_id

            df["Parish Name"] = (
                df["Parish-Trans #"]
                .str.extract(r"^(\d+)")[
                    0
                ]  # Extracts the first matched group (column 0)
                .map(
                    lambda x: parish_data.get_parish_by_id(x)
                    if pd.notna(x)
                    else "Unknown"
                )
            )

            # Select and rename columns
            result_df = df[
                [
                    "Parish-Trans #",
                    "Parish Name",
                    "batch",
                    "misc1",
                    "dateReceived",
                    "comments2",
                    "misc2",
                    "date_complete",
                ]
            ].drop_duplicates()
            result_df.rename(
                columns={
                    "batch": "Batch",
                    "dateReceived": "Date Received",
                    "misc1": "Report Date",
                    "misc2": "Date Resolved",
                    "date_complete": "Data Matched",
                    "comments2": "Comments",
                },
                inplace=True,
            )

            if sort_them:
                # Sort the DataFrame by 'Parish-Trans #'
                result_df.sort_values(by="Parish-Trans #", inplace=True)

            return result_df

        except Exception as e:
            print(f"Exception occurred: {e}")
            return pd.DataFrame()  # Return empty DataFrame in case of exception

    def update_trans_batch_record_single_field(self, batch, field_name, field_value):
        try:
            # Convert batch to a string and apply zfill(5)
            formatted_batch = str(batch).zfill(5)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Get the current date in the format MM-DD-YYYY
            current_date = datetime.now().strftime("%m-%d-%Y")

            # Prepare the update
            update_data = {}

            # We need to append the field_value to the comments2 field if it already exists.
            # RESET from the user will remove all comments.
            if field_name == "comments2":
                if field_value == "RESET":
                    # Reset comments2 to an empty string
                    result = collection.find(
                        {"batch": formatted_batch, "batch_id": {"$regex": "-Trans_"}}
                    )
                    for record in result:
                        collection.update_one(
                            {"_id": record["_id"]}, {"$set": {field_name: ""}}
                        )
                    return f"Cleared comments for batch '{formatted_batch}' with '-Trans_' in batch_id."
                else:
                    # Retrieve current value of comments2 and append field_value
                    result = collection.find(
                        {"batch": formatted_batch, "batch_id": {"$regex": "-Trans_"}}
                    )
                    if not result:
                        return f"Error no records were updated for {batch}. Either the batch doesn't exists or is not a transmittal batch."

                    for record in result:
                        current_comment = record.get(field_name, "")
                        new_comment = (
                            current_comment + f"{current_date} {field_value}\n"
                        )
                        collection.update_one(
                            {"_id": record["_id"]}, {"$set": {field_name: new_comment}}
                        )
                    return f"Updated records for batch '{formatted_batch}' with '-Trans_' in batch_id."
            else:
                query = {"batch": formatted_batch, "batch_id": {"$regex": "-Trans_"}}
                result = collection.update_many(
                    query, {"$set": {field_name: field_value}}
                )

                if result.modified_count == 0:
                    return f"Error no records were updated for {batch}. Either the batch doesn't exists or is not a transmittal batch."
                else:
                    return f"Updated {result.modified_count} records for batch '{formatted_batch}' with '-Trans_' in batch_id."

        except Exception as e:
            print(f"Exception occurred: {e}")
            return "An error occurred while updating records."

    def update_trans_batch_records(
        self, batch, misc1, dateReceived, comments2, date_complete, misc2
    ):
        try:
            # Convert batch to a string and apply zfill(5)
            formatted_batch = str(batch).zfill(5)

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Get the current date in the format MM-DD-YYYY
            current_date = datetime.now().strftime("%m-%d-%Y")

            # Prepare the update pipeline
            update_pipeline = [
                {
                    "$set": {
                        "misc1": misc1,
                        "dateReceived": dateReceived,
                        "date_complete": date_complete,
                        "misc2": misc2,
                    }
                }
            ]

            # Conditionally set the comments2 field
            if comments2.strip():
                # Append the updated comment to the existing value
                updated_comment = f"{current_date} : {comments2}\n"
                update_pipeline[0]["$set"]["comments2"] = {
                    "$concat": [{"$ifNull": ["$comments2", ""]}, "", updated_comment]
                }
            else:
                # Reset comments2 to an empty string
                update_pipeline[0]["$set"]["comments2"] = ""

            # Build the query to include "-Trans_" in 'batch_id' and match the 'batch'
            query = {"batch": formatted_batch, "batch_id": {"$regex": "-Trans_"}}

            # Update all records matching the query using the update pipeline
            result = collection.update_many(query, update_pipeline)

            return f"Updated {result.modified_count} records for batch '{formatted_batch}' with '-Trans_' in batch_id."

        except Exception as e:
            print(f"Exception occurred: {e}")
            return "An error occurred while updating records."

    def output_transmittals_table(
        self, parish_data, save_to_excel=False, mode="all", search_parish=""
    ):
        console = Console()
        list_of_transmittals = self.get_list_of_trans_batches(mode, search_parish)

        if save_to_excel:
            lt_df = self.return_transmittal_data_by_batch_ids(
                list_of_transmittals, parish_data
            )
        else:
            if mode == "by_parish":
                lt_df = self.return_transmittal_data_by_batch_ids_screen(
                    list_of_transmittals, parish_data, False
                )
            else:
                lt_df = self.return_transmittal_data_by_batch_ids_screen(
                    list_of_transmittals, parish_data
                )

        lt_df.reset_index(drop=True, inplace=True)

        if not lt_df.empty:
            if save_to_excel:
                self.write_df_to_excel(lt_df, "Transmittal_Log.xlsx")
                print("Excel file generated successfully.\n")
            else:
                table = Table(show_header=True, header_style="bold cyan")
                for col in lt_df.columns:
                    table.add_column(str(col))

                for _, row in lt_df.iterrows():
                    table.add_row(*[str(cell) for cell in row])

                console.print(table)
        else:
            console.print("[bold red]No data found.[/bold red]")

    # def output_transmittals_table(self, parish_data, save_to_excel=False, mode="all"):
    #     # Assuming mongo_util_obj is an instance of a class that contains the required methods
    #     list_of_transmittals = self.get_list_of_trans_batches(mode)

    #     # print(list_of_transmittals)

    #     if save_to_excel:
    #         lt_df = self.return_transmittal_data_by_batch_ids(
    #             list_of_transmittals, parish_data
    #         )
    #     else:
    #         lt_df = self.return_transmittal_data_by_batch_ids_screen(
    #             list_of_transmittals, parish_data
    #         )

    #     lt_df.reset_index(drop=True, inplace=True)

    #     # Check if the DataFrame is not empty
    #     if not lt_df.empty:
    #         if not save_to_excel:
    #             # Print the DataFrame using tabulate
    #             print(
    #                 tabulate(
    #                     lt_df, headers="keys", tablefmt="fancy_grid", showindex=False
    #                 )
    #             )
    #         else:
    #             self.write_df_to_excel(lt_df, "Transmittal_Log.xlsx")
    #             print("Excel file generated successfully.\n")
    #     else:
    #         print("No data found.")

    def write_df_to_excel(self, df, file_name):
        # Create a Pandas Excel writer using XlsxWriter as the engine
        writer = pd.ExcelWriter(file_name, engine="xlsxwriter")
        df.to_excel(writer, sheet_name="Sheet1", index=False)

        # Get the xlsxwriter workbook and worksheet objects
        workbook = writer.book
        worksheet = writer.sheets["Sheet1"]

        # Define a format with word wrap enabled
        cell_format = workbook.add_format({"text_wrap": True, "valign": "top"})

        # Set the column width based on the length of the longest item in each column
        for column in df:
            # Find the maximum length of data in the column
            # Account for the length of the column header
            max_length = max(df[column].astype(str).map(len).max(), len(column))

            # Add 2 to the max length for a little extra margin
            output_width = max_length + 2

            # Get the index of the column
            col_idx = df.columns.get_loc(column)

            # Set the column width
            worksheet.set_column(col_idx, col_idx, output_width, cell_format)

        # Close the Pandas Excel writer and output the Excel file
        writer.save()

    def get_deposit_date_by_batch_id(self, batch_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Find a record with the provided batch_id to get the depositDate
            record = collection.find_one({"batch_id": batch_id}, {"depositDate": 1})

            if record is None:
                # print(f"No records found for batch ID {batch_id} in the database.")
                return None
            else:
                deposit_date = record.get("depositDate")
                # print(f"Deposit date for batch ID {batch_id}: {deposit_date}")
                return deposit_date

        except Exception as e:
            print(
                f"Exception {e} occurred while fetching the deposit date for batch ID {batch_id} from MongoDB."
            )
            return None

    # This method will add a new field to a collection and set the values.
    #
    def add_field(self, field_name, default_value=""):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Add the new field with the specified default value to all documents in the collection
            result = collection.update_many({}, {"$set": {field_name: default_value}})

            print(
                f"Added field '{field_name}' with default value '{default_value}' to {result.modified_count} documents."
            )

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB or add field.")

    # This will create the capital campaign report.
    #
    def create_cap_campaign_report(self, parish_data, the_date="", save_path="."):
        debug = False

        deposit_date_dfs = self.get_df_by_deposit_date(the_date)
        deposit_date_dfs = deposit_date_dfs.sort_values(by=["batch", "constid"])

        if debug:
            # Write to CSV with selected columns
            deposit_date_dfs.to_csv(
                "deposit_info.csv",
                columns=[
                    "constid",
                    "batch",
                    "batch_id",
                    "chk_date",
                    "chk_num",
                    "gfpaymeth",
                    "gftamt",
                    "gftype",
                    "inst_num",
                    "payment_method",
                    "init_payment",
                ],
                index=False,
            )

        # List the batches for the deposit date.
        self.show_batches_for_deposit_date(the_date)

        # See if we have something to create.
        #
        if len(deposit_date_dfs) > 0:
            file_name = f"{the_date}_capital_campaign_report.xlsx"
            file_path = os.path.join(save_path, file_name)

            # This will create a summary by the capital campaign.
            output_df = self.create_summary_dataframe(deposit_date_dfs, parish_data)

            if not output_df.empty:
                export_capital_campaign_report_excel_file(
                    output_df, the_date, file_path
                )
                return True
            else:
                print(f"No Capital Campaigns were found for deposit date {the_date}.")
                return False
        else:
            print(f"Nothing generated for deposit date: {the_date}")
            return False

    # This will create the summary by dataframe.
    #
    def create_summary_dataframe(self, input_df, parish_data):
        debug = False

        # Function to extract the transmittal number
        def extract_transmittal_number(batch_id):
            # Use regex to find the last number after a dash
            match = re.search(r"-(\d+)_", batch_id)
            return match.group(1) if match else None

        def get_key_value(campaign_name, key):
            campaign_dict = self.config.get_section_dict(campaign_name)
            return campaign_dict.get(key, "") if campaign_dict else ""

        # Define the column headers for the summary DataFrame
        columns = [
            "Parish Name",
            "Fund ID",
            "Campaign ID",
            "Banking Account #",
            "Credit Card Amt.",
            "Credit Card Donor Count",
            "Pledge Amt. (One-time gift, pledge with DP, pledge w/o DP)",
            "Pledge Donor Count",
            "Pledge Total (Credit Card + Pledge Amt.)",
            "Deposited Check Amt.",
            "Deposited Cash Amt.",
            "Deposit Total",
        ]

        cap_camp_list = self.config.get_value("capital_campaign_list")

        # Create an empty DataFrame with the specified columns
        summary_df = pd.DataFrame(columns=columns)

        print(f"\nCapital campaign list: {cap_camp_list}\n")

        for cc in cap_camp_list:
            # Filter these by each capital campaign.
            filtered_df = input_df[
                input_df["batch_id"].str.contains(cc, case=False, na=False)
            ].copy()

            # Generate a set of transmittal numbers that are in this filtered dataframe.
            transmittal_numbers = sorted(
                {
                    extract_transmittal_number(batch_id)
                    for batch_id in filtered_df["batch_id"]
                    if extract_transmittal_number(batch_id) is not None
                },
                key=int,
            )

            # Convert the set of transmittal numbers to a string
            transmittal_numbers_str = ", ".join(transmittal_numbers)
            filtered_df["Transmittals"] = transmittal_numbers_str

            # Write this out so we can look it over.
            if debug:
                print(f"Transmittal Numbers: {transmittal_numbers}")
                filtered_df.to_csv(
                    "filtered.csv",
                    columns=[
                        "constid",
                        "batch",
                        "batch_id",
                        "chk_date",
                        "chk_num",
                        "gfpaymeth",
                        "gftamt",
                        "gftype",
                        "inst_num",
                        "payment_method",
                        "init_payment",
                    ],
                    index=False,
                )

            # Make sure we have something for this capital campaign to process.
            #
            if len(filtered_df) > 0:
                if debug:
                    print(input_df.head(5))
                    print(filtered_df.head(5))

                gl_num = get_key_value(cc, "GL")

                # Get the credit card information
                credit_card_df = filtered_df[
                    filtered_df["gfpaymeth"] == "Credit Card"
                ].copy()

                # Get others that are not credit cards.
                non_credit_card_df = filtered_df[
                    filtered_df["gfpaymeth"] != "Credit Card"
                ].copy()

                # Write each of these out so we can look them over.
                if debug:
                    credit_card_df.to_csv(
                        "cc_filtered.csv",
                        columns=[
                            "constid",
                            "batch",
                            "batch_id",
                            "chk_date",
                            "chk_num",
                            "gfpaymeth",
                            "gftamt",
                            "gftype",
                            "inst_num",
                            "payment_method",
                            "init_payment",
                        ],
                        index=False,
                    )

                    non_credit_card_df.to_csv(
                        "non_cc_filtered.csv",
                        columns=[
                            "constid",
                            "batch",
                            "batch_id",
                            "chk_date",
                            "chk_num",
                            "gfpaymeth",
                            "gftamt",
                            "gftype",
                            "inst_num",
                            "payment_method",
                            "init_payment",
                        ],
                        index=False,
                    )

                # Create a row with the calculated values
                #
                row_data = {
                    "Parish Name": parish_data.get_parish_by_id(
                        get_key_value(cc, "Parish_Id")
                    ),
                    "Fund ID": get_key_value(cc, "Parish_Id"),
                    "Campaign ID": get_key_value(cc, "Appeal_ID"),
                    "Banking Account #": get_key_value(cc, "Bank_Acct"),
                    "Credit Card Amt.": "${:,.2f}".format(
                        credit_card_df["gftamt"].astype(float).sum()
                    ),
                    "Credit Card Donor Count": len(credit_card_df),
                    "Pledge Amt. (One-time gift, pledge with DP, pledge w/o DP)": "${:,.2f}".format(
                        non_credit_card_df["gftamt"].astype(float).sum()
                    ),
                    "Pledge Donor Count": len(non_credit_card_df),
                    "Pledge Total (Credit Card + Pledge Amt.)": "${:,.2f}".format(
                        credit_card_df["gftamt"].astype(float).sum()
                        + non_credit_card_df["gftamt"].astype(float).sum()
                    ),
                    "Deposited Check Amt.": "${:,.2f}".format(
                        non_credit_card_df.loc[
                            non_credit_card_df["gftype"] != "Cash", "init_payment"
                        ]
                        .astype(float)
                        .sum()
                    ),
                    "Deposited Cash Amt.": "${:,.2f}".format(
                        non_credit_card_df.loc[
                            non_credit_card_df["gftype"] == "Cash", "init_payment"
                        ]
                        .astype(float)
                        .sum()
                    ),
                    "Deposit Total": "${:,.2f}".format(
                        non_credit_card_df.loc[
                            non_credit_card_df["gftype"] == "Cash", "init_payment"
                        ]
                        .astype(float)
                        .sum()
                        + non_credit_card_df.loc[
                            non_credit_card_df["gftype"] != "Cash", "init_payment"
                        ]
                        .astype(float)
                        .sum()
                    ),
                    "Transmittals": transmittal_numbers_str,
                }

                # Append this capital campaign to the summary dataframe.
                #
                if summary_df.empty:
                    summary_df = pd.DataFrame([row_data])  # Initialize directly
                else:
                    summary_df = pd.concat(
                        [summary_df, pd.DataFrame([row_data])], ignore_index=True
                    )

                if debug:
                    input("WAIT...")

        # Write the summary dataframe out.
        if debug:
            summary_df.to_csv("summary_df.csv", index=False)

        # Return the summary DataFrame
        return summary_df

    # Make sure we have records for everything we are updating the OCA gift ID.
    #
    def validate_ids(self, dataframe):
        try:
            print("*" * 100)
            print("Gift ID CSV file is being validated.")
            print("*" * 100)

            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Lists to track found and not found IDs
            found_ids = []
            not_found_ids = []

            # Iterate through the DataFrame rows
            for _, row in dataframe.iterrows():
                try:
                    direct_one_id = ObjectId(row["DirectOne_gf_Import_Id Description"])

                    # Check if the ID exists and has 'gftype' set to 'Pledge'
                    record = collection.find_one({"_id": direct_one_id})
                    # print(f"{row['DirectOne_gf_Import_Id Description']} {record['gftype']} {record['batch']} {record['constid']}")
                    if record:
                        found_ids.append(str(direct_one_id))
                    else:
                        not_found_ids.append(str(direct_one_id))
                except Exception as e:
                    print(
                        f"Error processing ID {row['DirectOne_gf_Import_Id Description']}: {e}"
                    )
                    not_found_ids.append(
                        row["DirectOne_gf_Import_Id Description"]
                    )  # Add as-is if conversion fails

            # Print summary of validation
            print(
                f"Validation completed. {len(found_ids)} IDs found with 'gftype' as 'Pledge', {len(not_found_ids)} IDs not found."
            )
            if not_found_ids:
                print(
                    "The following IDs were not found or did not have 'gftype' as 'Pledge':"
                )
                print("*" * 100)
                for not_found_id in not_found_ids:
                    print(not_found_id)
                return False
            else:
                print("All IDs were found in the database.")
                print("*" * 100)
                return True

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or validate records."
            )

    # Find an direct one if and print it out.
    #
    def find_and_print_gift_id(self, direct_one_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Convert direct_one_id to ObjectId
            object_id = ObjectId(direct_one_id)

            # Find all records matching the ObjectId
            results = collection.find({"_id": object_id})

            records_found = False
            for record in results:
                # Extract and print the specific fields
                constid = record.get("constid", "")
                deposit_date = record.get("depositDate", "")
                gftamt = record.get("gftamt", "")
                gftype = record.get("gftype", "")
                misc4 = record.get("misc4", "")
                batch = record.get("batch", "")

                print(f"\n{'Field':<15} {'Value':<30}")
                print(f"{'-' * 45}")
                print(f"{'constid':<15} {constid:<30}")
                print(f"{'batch':<15} {batch:<30}")
                print(f"{'depositDate':<15} {deposit_date:<30}")
                print(f"{'gftamt':<15} {gftamt:<30}")
                print(f"{'gftype':<15} {gftype:<30}")
                print(f"{'misc4':<15} {misc4:<30}")
                records_found = True

                # pprint(record)
                records_found = True

            if not records_found:
                print(f"No records found with _id {direct_one_id}.")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or retrieve records."
            )

    # Find information about a gift id.
    #
    def find_gift_id(self, gift_id):
        gift_id = str(gift_id)
        console = Console()
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]
            query = {"misc4": gift_id}
            projection = {
                "constid": 1,
                "batch": 1,
                "batch_id": 1,
                "misc4": 1,
                "gftamt": 1,
                "gftype": 1,
                "depositDate": 1,
                "appeal": 1,
                "fundid": 1,
                "package": 1,
                "_id": 0,
            }
            results = collection.find(query, projection)
            if collection.count_documents(query) == 0:
                console.print("[bold red]No records found.[/bold red]")
                return []
            table = Table(show_header=True, header_style="bold cyan")
            table.add_column("Const ID")
            table.add_column("Batch")
            table.add_column("Batch ID")
            table.add_column("Misc4")
            table.add_column("Gift Amount")
            table.add_column("Gift Type")
            table.add_column("Deposit Date")
            table.add_column("Appeal")
            table.add_column("Fund ID")
            table.add_column("Package")
            formatted_results = []
            for record in results:
                constid = str(record.get("constid", ""))
                batch = str(record.get("batch", ""))
                batch_id = str(record.get("batch_id", ""))
                misc4 = str(record.get("misc4", ""))
                gftamt = str(record.get("gftamt", ""))
                gftype = str(record.get("gftype", ""))
                deposit_date = str(record.get("depositDate", ""))
                appeal = str(record.get("appeal", ""))
                fundid = str(record.get("fundid", ""))
                package = str(record.get("package", ""))
                table.add_row(
                    constid,
                    batch,
                    batch_id,
                    misc4,
                    gftamt,
                    gftype,
                    deposit_date,
                    appeal,
                    fundid,
                    package,
                )
                formatted_results.append(
                    f"{constid}::{batch}::{batch_id}::{misc4}::{gftamt}::{gftype}::{deposit_date}::{appeal}::{fundid}::{package}"
                )
            console.print(table)
            return formatted_results
        except Exception as e:
            console.print(f"[bold red]Exception occurred:[/bold red] {e}")
            return []

    # Find all OCA gift ids for a donor.
    #
    def find_all_gift_ids_for_donor(self, donor_id):
        donor_id = str(donor_id)  # Ensure donor_id is a string

        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query to find records with matching constid and non-empty misc4
            query = {"constid": donor_id, "misc4": {"$ne": ""}}
            results = collection.find(query)

            # Collect the formatted results
            formatted_results = []
            for record in results:
                constid = record.get("constid", "")
                batch = record.get("batch", "")
                batch_id = record.get("batch_id", "")
                misc4 = record.get("misc4", "")
                gftamt = record.get("gftamt", "")
                gftype = record.get("gftype", "")
                deposit_date = record.get("depositDate", "")
                appeal = record.get("appeal", "")
                fundid = record.get("fundid", "")
                package = record.get("package", "")

                # Format the result string
                formatted_results.append(
                    f"{constid}::{batch}::{batch_id}::{misc4}::{gftamt}::{gftype}::{deposit_date}::{appeal}::{fundid}::{package}"
                )

            return formatted_results

        except Exception as e:
            print(f"Exception occurred: {e}")
            return []

    # Retrieves all unique gift IDs (from the 'misc4' field) for a given donor.
    #
    # Args:
    #     donor_id (str or int): The donor's identifier.
    #
    # Returns:
    #     set: A set of unique gift IDs extracted from the 'misc4' field.
    #
    def function_get_all_gift_ids_for_donor(self, donor_id):
        donor_id = str(donor_id)

        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query: matching donor_id and non-empty 'misc4'
            query = {"constid": donor_id, "misc4": {"$ne": ""}}
            results = collection.find(query)

            # Create a set to collect unique gift IDs from 'misc4'
            gift_ids = set()
            for record in results:
                misc4 = record.get("misc4", "")
                if misc4:  # Only add non-empty values
                    gift_ids.add(misc4)

            return gift_ids

        except Exception as e:
            print(f"Exception occurred: {e}")
            return set()

    def new_function_get_all_gift_ids_for_donor(self, donor_id):
        donor_id = str(donor_id)

        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            query = {"constid": donor_id, "misc4": {"$ne": ""}}
            projection = {"misc4": 1, "batch_id": 1, "_id": 0}
            results = collection.find(query, projection)

            oca_donations = set()
            cc_donations = set()

            for record in results:
                misc4 = (record.get("misc4") or "").strip()
                batch_id = (record.get("batch_id") or "").strip()
                if not misc4:
                    continue

                if "capitalcampaign" in batch_id.lower():
                    m = re.search(
                        r"capitalcampaign-[\w-]+_(\d+)-", batch_id, flags=re.I
                    )
                    parish_id = m.group(1) if m else ""
                    cc_donations.add(f"{misc4}")
                else:
                    oca_donations.add(f"{misc4}")

            return oca_donations, cc_donations

        except Exception as e:
            print(f"Exception occurred: {e}")
            return set(), set()

    # Check to see if a gift id exists for a donor.
    #
    def check_for_gift_id_for_donor(self, obj_id, donor_id):
        console = Console()  # Define console before try block

        try:
            # Convert obj_id to ObjectId if it is a string
            if isinstance(obj_id, str):
                try:
                    obj_id = ObjectId(obj_id)
                except Exception:
                    console.print(
                        f"[bold red]Invalid ObjectId format:[/bold red] {obj_id}"
                    )
                    return False

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Query: Exclude records where _id matches obj_id, match donor_id with constid, and misc4 is not blank
            query = {"_id": {"$ne": obj_id}, "constid": donor_id, "misc4": {"$ne": ""}}

            results = list(collection.find(query))

            # Convert results to DataFrame
            df = pd.DataFrame(results)

            # Return True if the DataFrame has any rows, otherwise return False
            return not df.empty

        except Exception as e:
            console.print(f"[bold red]Exception occurred:[/bold red] {e}")
            return False

    # Show all donation that have the OCA gift id set.
    #
    def show_all_gift_ids(self):
        console = Console()
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            query = {"misc4": {"$ne": ""}}
            projection = {
                "constid": 1,
                "batch": 1,
                "batch_id": 1,
                "misc4": 1,
                "gftamt": 1,
                "gftype": 1,
                "depositDate": 1,
                "_id": 0,
            }
            results = collection.find(query, projection)

            table = Table(title="Donation Records with OCA Gift Id Set")
            table.add_column(
                "Constituent ID", justify="right", style="cyan", no_wrap=True
            )
            table.add_column("Batch", style="magenta")
            table.add_column("Batch ID", style="magenta")
            table.add_column("OCA Gift Id", style="yellow")
            table.add_column("Gift Amount", justify="right", style="green")
            table.add_column("Gift Type", style="blue")
            table.add_column("Deposit Date", style="white")

            record_found = False
            for r in results:
                record_found = True
                amt = r.get("gftamt", "")
                if isinstance(amt, (int, float)):
                    amt = f"{amt:,.2f}"
                table.add_row(
                    str(r.get("constid", "")),
                    str(r.get("batch", "")),
                    str(r.get("batch_id", "")),
                    str(r.get("misc4", "")),
                    str(amt),
                    str(r.get("gftype", "")),
                    str(r.get("depositDate", "")),
                )

            if record_found:
                console.print()
                console.print(table)
            else:
                console.print(
                    "[bold red]No records found with non-empty misc4.[/bold red]"
                )

            return True
        except Exception as e:
            console.print(f"[bold red]Exception occurred:[/bold red] {e}")
            return False

    def did_max_givers_give_24(self, csv_file_path):
        try:
            # Read the CSV and extract unique ConsIDs
            df = pd.read_csv(csv_file_path, dtype=str)
            if "ConsID" not in df.columns:
                print("CSV file must contain a 'ConsID' column.")
                return False

            cons_ids = df["ConsID"].dropna().unique().tolist()

            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Filter for gifts from 2024 only (based on 'appeal' text)
            query = {
                "constid": {"$in": cons_ids},
                "appeal": {"$regex": "2024", "$options": "i"},
            }

            results = list(collection.find(query))

            console = Console()
            table = Table(title="Max Givers Who Gave in 2024 (Jan-Apr Only)")

            table.add_column("Constituent ID", style="cyan")
            table.add_column("Batch", style="magenta")
            table.add_column("Gift Amount", justify="right", style="green")
            table.add_column("Gift Type", style="blue")
            table.add_column("Deposit Date", style="white")

            if not results:
                console.print(
                    "[bold yellow]No max givers found with donations in 2024.[/bold yellow]"
                )
                return True

            # Create DataFrame from results
            result_df = pd.DataFrame(results)

            # Drop rows where depositDate doesn't start with 01, 02, 03, or 04
            result_df = result_df[
                result_df["depositDate"].astype(str).str.startswith(("01", "02", "03"))
            ]

            if result_df.empty:
                console.print(
                    "[bold yellow]No records with deposit dates from Jan to Apr.[/bold yellow]"
                )
                return True

            # Display in table
            for _, row in result_df.iterrows():
                table.add_row(
                    str(row.get("constid", "")),
                    str(row.get("batch", "")),
                    str(row.get("gftamt", "")),
                    str(row.get("gftype", "")),
                    str(row.get("depositDate", "")),
                )

            console.print()
            console.print(table)

            # Calculate and print total gift amount
            if "gftamt" in result_df.columns:
                result_df["gftamt"] = pd.to_numeric(
                    result_df["gftamt"], errors="coerce"
                )
                total = result_df["gftamt"].sum()
                console.print(
                    f"[bold green]Total Gift Amount from Max Givers in 2024 (Jan-Apr): ${total:,.2f}[/bold green]"
                )
                console.print(
                    f"[bold green]Total donors: {len(result_df)}[/bold green]"
                )
            else:
                console.print(
                    "[bold red]'gftamt' field not found in records.[/bold red]"
                )

            return True

        except Exception as e:
            console = Console()
            console.print(f"[bold red]Exception occurred:[/bold red] {e}")
            return False

    def did_max_givers_give(self, csv_file_path):
        try:
            # Read the CSV and extract unique ConsIDs
            df = pd.read_csv(csv_file_path, dtype=str)
            if "ConsID" not in df.columns:
                print("CSV file must contain a 'ConsID' column.")
                return False

            cons_ids = df["ConsID"].dropna().unique().tolist()

            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Filter for gifts from 2025 only (based on 'appeal' text)
            query = {
                "constid": {"$in": cons_ids},
                "appeal": {"$regex": "2024", "$options": "i"},
            }

            results = list(collection.find(query))

            console = Console()
            table = Table(title="Max Givers Who Gave in 2024")

            table.add_column("Constituent ID", style="cyan")
            table.add_column("Batch", style="magenta")
            table.add_column("Gift Amount", justify="right", style="green")
            table.add_column("Gift Type", style="blue")
            table.add_column("Deposit Date", style="white")

            if not results:
                console.print(
                    "[bold yellow]No max givers found with donations in 2025.[/bold yellow]"
                )
                return True

            # Create DataFrame from results
            result_df = pd.DataFrame(results)

            for record in results:
                table.add_row(
                    str(record.get("constid", "")),
                    str(record.get("batch", "")),
                    str(record.get("gftamt", "")),
                    str(record.get("gftype", "")),
                    str(record.get("depositDate", "")),
                )

            # Print the table
            console.print()
            console.print(table)

            # Calculate and print total gift amount
            if "gftamt" in result_df.columns:
                result_df["gftamt"] = pd.to_numeric(
                    result_df["gftamt"], errors="coerce"
                )
                total = result_df["gftamt"].sum()
                console.print(
                    f"[bold green]Total Gift Amount from Max Givers in 2024: ${total:,.2f}[/bold green]"
                )
                console.print(
                    f"[bold green]Total donors: {len(result_df)}[/bold green]"
                )
            else:
                console.print(
                    "[bold red]'gftamt' field not found in records.[/bold red]"
                )

            return True

        except Exception as e:
            console = Console()
            console.print(f"[bold red]Exception occurred:[/bold red] {e}")
            return False

    # This will updat the direct one recrod with the gift id from the OCA.
    #
    def update_gift_id(self, direct_one_id, oca_id):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Prepare the update data
            update_data = {"misc4": oca_id}

            # Update a single record matching the direct_one_id
            result = collection.update_one(
                {"_id": direct_one_id}, {"$set": update_data}
            )

            if result.modified_count > 0:
                print(
                    f"Successfully updated record with _id {direct_one_id} to set misc4 to {oca_id}."
                )
            elif result.matched_count > 0:
                print(
                    f"Record with _id {direct_one_id} was already up to date (no changes made)."
                )
            else:
                print(f"No record found with _id {direct_one_id} for update.")

        except Exception as e:
            print(
                f"Exception {e} occurred: could not connect to MongoDB or update the record."
            )

    # Bulk update multiple records with OCA gift Ids from a DataFrame using MongoDB's update_many.
    def bulk_update_gift_ids(self, df, field_mappings):
        """
        Bulk update MongoDB documents with gift IDs and optional fields.
        Also identifies rows where the Constituent ID in the CSV differs from
        what is currently stored in MongoDB — those are candidates for updating
        all related Payment records.

        Args:
            df: DataFrame containing the data
            field_mappings: Dict mapping CSV column names to MongoDB field names

        Returns:
            tuple: (success_bool, changed_constid_rows_df)
                - success_bool: True if bulk update succeeded
                - changed_constid_rows_df: DataFrame of rows where Constituent ID
                  in the CSV differs from what was in MongoDB (empty if none changed)
        """
        try:
            with MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            ) as client:
                db = client[self.mongo_db_name]
                collection = db[self.batch_collection]

                total_rows = len(df)
                print(f"\n  Processing {total_rows} rows...")

                # ── Step 1: Collect all valid ObjectIds from the CSV ──
                valid_oids = []
                for _, row in df.iterrows():
                    direct_one_id = row["DirectOne_gf_Import_Id Description"]
                    if ObjectId.is_valid(direct_one_id):
                        valid_oids.append(ObjectId(direct_one_id))

                print(
                    f"  Found {len(valid_oids)} valid ObjectIds out of {total_rows} rows."
                )

                # ── Step 2: Bulk fetch existing constid values from MongoDB ──
                mongo_constid_map = {}
                if "Constituent ID" in df.columns and valid_oids:
                    print(
                        f"  Fetching existing Constituent IDs from MongoDB for comparison..."
                    )
                    existing_docs = collection.find(
                        {"_id": {"$in": valid_oids}},
                        {"_id": 1, "constid": 1},
                    )
                    for doc in existing_docs:
                        mongo_constid_map[str(doc["_id"])] = str(
                            doc.get("constid", "")
                        ).strip()
                    print(
                        f"  Retrieved {len(mongo_constid_map)} existing records from MongoDB."
                    )

                # ── Step 3: Build update operations and detect constid changes ──
                bulk_operations = []
                changed_constid_indices = []
                skipped_invalid = 0
                skipped_empty = 0

                for count, (idx, row) in enumerate(df.iterrows(), start=1):
                    # Show progress every 25 rows or on the last row
                    if count % 25 == 0 or count == total_rows:
                        print(
                            f"  Progress: {count}/{total_rows} rows processed "
                            f"({count * 100 // total_rows}%)",
                            end="\r",
                        )

                    direct_one_id = row["DirectOne_gf_Import_Id Description"]

                    # Skip invalid ObjectIds
                    if not ObjectId.is_valid(direct_one_id):
                        skipped_invalid += 1
                        continue

                    # Build the update document with all available fields
                    update_fields = {}
                    for csv_col, mongo_field in field_mappings.items():
                        value = row.get(csv_col, "")
                        if pd.notna(value) and str(value).strip() != "":
                            update_fields[mongo_field] = str(value).strip()

                    if not update_fields:
                        skipped_empty += 1
                        continue

                    # Check if the Constituent ID in the CSV differs from MongoDB
                    # using the in-memory lookup instead of querying for each row
                    if "Constituent ID" in df.columns:
                        csv_constid = str(row.get("Constituent ID", "")).strip()
                        if csv_constid:
                            mongo_constid = mongo_constid_map.get(direct_one_id, "")
                            if csv_constid != mongo_constid:
                                changed_constid_indices.append(idx)
                                print(
                                    f"\n  Constituent ID change detected: "
                                    f"'{mongo_constid}' -> '{csv_constid}' "
                                    f"(record {direct_one_id})"
                                )

                    bulk_operations.append(
                        UpdateOne(
                            {"_id": ObjectId(direct_one_id)}, {"$set": update_fields}
                        )
                    )

                # Print final progress on its own line
                print(f"  Progress: {total_rows}/{total_rows} rows processed (100%)")

                # Print processing summary
                print(f"\n  Processing Summary:")
                print(f"    Total rows in CSV:        {total_rows}")
                print(f"    Valid operations built:    {len(bulk_operations)}")
                print(f"    Skipped (invalid ID):     {skipped_invalid}")
                print(f"    Skipped (no update data): {skipped_empty}")
                print(f"    Constituent ID changes:   {len(changed_constid_indices)}")

                # Build the DataFrame of rows where Constituent ID actually changed
                if changed_constid_indices:
                    changed_constid_rows = df.loc[changed_constid_indices].copy()
                    print(
                        f"\n  {len(changed_constid_rows)} row(s) have a different "
                        f"Constituent ID than what is in MongoDB."
                    )
                else:
                    changed_constid_rows = pd.DataFrame()

                if bulk_operations:
                    print(
                        f"\n  Executing bulk write of {len(bulk_operations)} operations..."
                    )
                    result = collection.bulk_write(bulk_operations, ordered=False)
                    print(
                        f"  Matched: {result.matched_count}, Modified: {result.modified_count}"
                    )
                    success = result.modified_count > 0 or result.matched_count > 0
                    return success, changed_constid_rows
                else:
                    print("  No valid operations to perform.")
                    return False, changed_constid_rows

        except Exception as e:
            print(f"Error during bulk update: {e}")
            return False, pd.DataFrame()

    # Reads two CSV files containing gift data, ensures required columns exist,
    # cleans the data by removing duplicate headers and standardizing empty values,
    # then returns a DataFrame containing only gift records that don't appear in both files.
    #
    # Required columns:
    # - DirectOne_gf_Import_Id Description: Unique identifier for the gift
    # - Gift Type: Type of gift received
    # - Gift Amount: Monetary value of the gift
    # - Gift Import ID: Import tracking identifier
    #
    # Args:
    #     file1: Path to the first CSV file
    #     file2: Path to the second CSV file
    #
    # Returns:
    #     DataFrame containing only new gift records (those not present in both files)
    def determine_new_gift_ids(self, df1, df2):
        gift_id_col = "DirectOne_gf_Import_Id Description"
        required_cols = [gift_id_col, "Gift Type", "Gift Amount", "Gift Import ID"]

        # Read both CSVs with all columns as strings, preventing NA/NaN conversion
        # df1 = pd.read_csv(file1, dtype=str, keep_default_na=False)
        # df2 = pd.read_csv(file2, dtype=str, keep_default_na=False)

        # Process each DataFrame to ensure data consistency
        for df in [df1, df2]:
            # Add any missing required columns
            for col in required_cols:
                if col not in df.columns:
                    df[col] = ""

            # Remove rows that are duplicate headers
            df.drop(df[df[gift_id_col] == gift_id_col].index, inplace=True)

            # Replace variations of NA/NaN with empty string and fill any remaining nulls
            df.replace(
                to_replace=r"(?i)^\s*(nan|na)\s*$", value="", regex=True, inplace=True
            )
            df.fillna("", inplace=True)

        # Find and remove gift records that appear in both files
        common_gifts = set(df1[gift_id_col]) & set(df2[gift_id_col])
        df1 = df1[~df1[gift_id_col].isin(common_gifts)]
        df2 = df2[~df2[gift_id_col].isin(common_gifts)]

        # Combine the unique records from both files
        return pd.concat([df1, df2], ignore_index=True)

    def process_csv_files_and_update_gift_ids(self):
        # Mapping of CSV columns to MongoDB fields
        FIELD_MAPPINGS = {
            "Gift Import ID": "misc4",
            "Appeal ID": "appeal",
            "Constituent ID": "constid",
            "Parish ID": "fundid",
            "Package ID": "package",
        }

        def read_csv_with_encoding(file_path):
            """Try multiple encodings to read the CSV file, convert NaN/None to empty strings,
            and warn/drop rows where 'Gift Amount' is zero."""
            encodings = ["utf-8", "latin-1", "iso-8859-1", "cp1252", "utf-16"]
            df = None

            for encoding in encodings:
                try:
                    print(f"Trying encoding: {encoding}")
                    df = pd.read_csv(file_path, encoding=encoding)
                    print(f"✓ Successfully read with {encoding} encoding")
                    break
                except UnicodeDecodeError:
                    continue
                except Exception as e:
                    print(f"Error with {encoding}: {e}")
                    continue

            if df is None:
                try:
                    print("Trying with error replacement...")
                    df = pd.read_csv(
                        file_path, encoding="utf-8", encoding_errors="replace"
                    )
                    print("✓ Read with UTF-8 and replaced invalid characters")
                except Exception as e:
                    raise Exception(f"Failed to read file with any encoding: {e}")

            # Check for zero Gift Amount values and drop those rows
            if "Gift Amount" in df.columns:
                # Convert to numeric, coercing errors to NaN
                gift_amounts = pd.to_numeric(df["Gift Amount"], errors="coerce")
                zero_mask = gift_amounts == 0
                zero_count = zero_mask.sum()

                if zero_count > 0:
                    print(
                        f"⚠ Warning: Found {zero_count} row(s) with zero 'Gift Amount'. Dropping these rows."
                    )
                    df = df[~zero_mask]
                    print(f"✓ Dropped {zero_count} row(s). Remaining rows: {len(df)}\n")
                    input(
                        "Please contact the Orlando Diocese and let them know.\nYou can continue processing they have been removed.\n\nPress Enter to continue:"
                    )
            else:
                print("⚠ Warning: 'Gift Amount' column not found in the file.")
                input(
                    "Please contact the Orlando Diocese and let them know.\nYou cannot continue processing.\n\nPress Enter to continue:"
                )
                exit(1)

            df = df.fillna("")
            return df

        def precheck_ids_exist(df):
            """
            Check if the _id values from the CSV exist in MongoDB.
            Returns a tuple of (existing_ids, missing_ids)
            """
            # Extract and validate ObjectIds from the dataframe
            ids_to_check = []
            invalid_ids = []

            for direct_one_id in (
                df["DirectOne_gf_Import_Id Description"].dropna().unique()
            ):
                if ObjectId.is_valid(direct_one_id):
                    ids_to_check.append(ObjectId(direct_one_id))
                else:
                    invalid_ids.append(direct_one_id)

            if invalid_ids:
                print(
                    f"⚠️  Found {len(invalid_ids)} invalid ObjectIds (will be skipped):"
                )
                for inv_id in invalid_ids[:5]:
                    print(f"  - {inv_id}")
                if len(invalid_ids) > 5:
                    print(f"  ... and {len(invalid_ids) - 5} more")

            if not ids_to_check:
                print("No valid IDs found to check.")
                return [], [], invalid_ids

            print(f"Checking {len(ids_to_check)} unique valid IDs against MongoDB...")

            try:
                with MongoClient(
                    self.get_mongo_access_string(),
                    tls=True,
                    tlsAllowInvalidCertificates=True,
                    authSource="admin",
                ) as client:
                    db = client[self.mongo_db_name]
                    collection = db[self.batch_collection]

                    # Find all documents where _id is in our list
                    existing_docs = collection.find(
                        {"_id": {"$in": ids_to_check}},
                        {"_id": 1},  # Only return the _id field
                    )

                    existing_ids = set(doc["_id"] for doc in existing_docs)
                    all_ids = set(ids_to_check)
                    missing_ids = all_ids - existing_ids

                    return list(existing_ids), list(missing_ids), invalid_ids

            except Exception as e:
                print(f"Error connecting to MongoDB for precheck: {e}")
                raise

        def get_available_field_mappings(df):
            """
            Check which optional fields exist in the CSV and return the mapping.
            """
            available_mappings = {}
            for csv_col, mongo_field in FIELD_MAPPINGS.items():
                if csv_col in df.columns:
                    available_mappings[csv_col] = mongo_field
                    print(
                        f"  ✓ Found optional field: '{csv_col}' -> MongoDB field '{mongo_field}'"
                    )
                else:
                    print(f"  - Optional field not found: '{csv_col}'")
            return available_mappings

        def bulk_update_payment_records_by_misc4(df, changed_constid_rows):
            """Update Payment records in MongoDB where misc4 matches the Gift Import ID.
            Only updates records where the Constituent ID changed during the initial update."""
            try:
                with MongoClient(
                    self.get_mongo_access_string(),
                    tls=True,
                    tlsAllowInvalidCertificates=True,
                    authSource="admin",
                ) as client:
                    db = client[self.mongo_db_name]
                    collection = db[self.batch_collection]

                    operations = []
                    preview_data = []

                    for _, row in changed_constid_rows.iterrows():
                        gift_import_id = str(row.get("Gift Import ID", "")).strip()
                        if not gift_import_id:
                            continue

                        update_fields = {}
                        for csv_col, mongo_field in FIELD_MAPPINGS.items():
                            if csv_col in changed_constid_rows.columns:
                                value = str(row.get(csv_col, "")).strip()
                                if value:
                                    update_fields[mongo_field] = value

                        if update_fields:
                            # Count how many records will be affected
                            match_count = collection.count_documents(
                                {"misc4": gift_import_id}
                            )

                            if match_count > 0:
                                preview_data.append(
                                    {
                                        "misc4": gift_import_id,
                                        "matching_records": match_count,
                                        "fields_to_update": update_fields,
                                    }
                                )

                            operations.append(
                                UpdateMany(
                                    {"misc4": gift_import_id},
                                    {"$set": update_fields},
                                )
                            )

                    # Show preview before executing
                    if preview_data:
                        print("\n" + "=" * 80)
                        print(
                            "PREVIEW: Payment records that will be updated (Constituent ID changed)"
                        )
                        print("=" * 80)
                        for i, item in enumerate(preview_data, 1):
                            print(
                                f"\n  [{i}] misc4: {item['misc4']}  ({item['matching_records']} record(s) will be updated)"
                            )
                            for field, value in item["fields_to_update"].items():
                                print(f"      {field} -> {value}")
                        print(f"\n  Total operations: {len(operations)}")
                        print(
                            f"  Total records affected: {sum(p['matching_records'] for p in preview_data)}"
                        )
                        print("=" * 80)

                        response = (
                            input("\nProceed with these updates? (yes/no): ")
                            .strip()
                            .lower()
                        )
                        if response != "yes":
                            print("  Payment record update cancelled by user.")
                            return False
                    else:
                        print(
                            "  No payment records need updating (no Constituent ID changes detected)."
                        )
                        return True

                    if operations:
                        result = collection.bulk_write(operations)
                        print(
                            f"  Payment records - Matched: {result.matched_count}, Modified: {result.modified_count}"
                        )
                        return True
                    else:
                        print("  No payment record operations to perform.")
                        return True

            except Exception as e:
                print(f"Error during payment record bulk update: {e}")
                return False

        try:
            path = self.get_gift_id_path()

            if not os.path.exists(path):
                os.makedirs(path)
                print(f"Directory created at: {path}")

            archive_path = os.path.join(path, "Archive")
            if not os.path.exists(archive_path):
                os.makedirs(archive_path)

            csv_files = sorted(
                [f for f in os.listdir(path) if f.lower().endswith(".csv")],
                key=lambda f: os.path.getmtime(os.path.join(path, f)),
            )

            if not csv_files:
                print(f"No CSV files found in the directory: {path}")
                return False

            print("*" * 100)
            print(f"Gift ID CSV files that will be processed (in order):\n{csv_files}")
            print("*" * 100)
            print()

            for csv_file in csv_files:
                print(f"Processing: {csv_file}")

                file_path = os.path.join(path, csv_file)
                df = read_csv_with_encoding(file_path)

                print(df.head(10))

                required_cols = ["DirectOne_gf_Import_Id Description", "Gift Import ID"]
                if not all(col in df.columns for col in required_cols):
                    print(f"Skipping {csv_file}: Missing required columns.")
                    print(f"Columns available: {df.columns}")
                    print(
                        "Required fields: 'DirectOne_gf_Import_Id Description', 'Gift Import ID'"
                    )
                    continue

                if df.empty:
                    print(f"No records found in {csv_file}. Skipping.")
                    continue

                # ========== CHECK FOR OPTIONAL FIELDS ==========
                print("\n" + "=" * 60)
                print("Checking for optional fields in CSV...")
                print("=" * 60)
                available_mappings = get_available_field_mappings(df)
                print(f"Total fields to update: {len(available_mappings)}")
                print("=" * 60 + "\n")

                # ========== PRECHECK: Verify IDs exist in MongoDB ==========
                print("\n" + "=" * 60)
                print("PRECHECK: Verifying IDs exist in MongoDB...")
                print("=" * 60)

                existing_ids, missing_ids, invalid_ids = precheck_ids_exist(df)

                print(f"\n✓ Found {len(existing_ids)} existing IDs in MongoDB")
                print(f"✗ Found {len(missing_ids)} MISSING IDs in MongoDB")
                print(f"⚠️  Found {len(invalid_ids)} invalid ObjectIds")

                if missing_ids:
                    print("\n" + "-" * 60)
                    print("⚠️  WARNING: The following IDs do NOT exist in MongoDB:")
                    print("-" * 60)
                    for missing_id in sorted(str(mid) for mid in missing_ids)[:50]:
                        print(f"  - {missing_id}")
                    if len(missing_ids) > 50:
                        print(f"  ... and {len(missing_ids) - 50} more")
                    print("-" * 60)

                    response = (
                        input("\nDo you want to continue with the update? (yes/no): ")
                        .strip()
                        .lower()
                    )
                    if response != "yes":
                        print(f"Skipping {csv_file} due to missing IDs.")
                        continue
                else:
                    print(
                        "\n✓ All valid IDs exist in MongoDB. Proceeding with update..."
                    )

                print("=" * 60 + "\n")
                # ========== END PRECHECK ==========

                print(f"Updating records with {len(df)} gift IDs from {csv_file}...")
                print(f"Fields being updated: {list(available_mappings.values())}")
                print(df.head(15))

                # Pass the available mappings to the bulk update function
                good_update, changed_constid_rows = self.bulk_update_gift_ids(
                    df, available_mappings
                )

                if not good_update:
                    print(f"{csv_file} didn't update MongoDB.")
                else:
                    print(f"{csv_file} gift IDs successfully added to MongoDB.\n")

                    # ========== UPDATE PAYMENT RECORDS BY misc4 ==========
                    print("=" * 60)
                    print(
                        "Checking for Constituent ID changes to update Payment records..."
                    )
                    print("=" * 60)

                    if not changed_constid_rows.empty:
                        print(
                            f"  Found {len(changed_constid_rows)} row(s) where Constituent ID differs from MongoDB."
                        )
                        print(
                            f"  Fields being updated: {list(FIELD_MAPPINGS.values())}"
                        )

                        input("WAIT BEFORE CONTINUING")

                        good_payment_update = bulk_update_payment_records_by_misc4(
                            df, changed_constid_rows
                        )

                        if not good_payment_update:
                            print(
                                f"⚠ Warning: Payment record update for {csv_file} had issues."
                            )
                        else:
                            print(f"✓ Payment records also updated from {csv_file}.\n")
                    else:
                        print(
                            "  No Constituent ID changes detected. Skipping payment record updates."
                        )
                        good_payment_update = True

                    print("=" * 60 + "\n")

                print(f"Completed processing {csv_file}. Archiving...")

                shutil.move(file_path, os.path.join(archive_path, csv_file))
                print(f"Archived {csv_file}")

            print(f"These files were processed: {csv_files}.")
            input("Press <ENTER> to continue.")

            return True

        except Exception as e:
            print(f"Exception {e} occurred during processing of CSV files.")
            return False

    # List all gift ids found for a donor in a table form.
    #
    def display_gift_data(self, records):
        console = Console()

        # If no records found, display message and wait for Enter
        if not records:
            console.print("[yellow]No gift IDs were found.[/yellow]")
            input("Press Enter to continue...")
            return ""

        # Create a table with column headers
        table = Table(title="Gift Data", show_header=True, header_style="bold cyan")
        table.add_column("#", justify="right", style="bold cyan")  # Index column
        table.add_column("Constid", justify="left", style="bold white")
        table.add_column("Batch", justify="left", style="green")
        table.add_column("Batch ID", style="magenta")
        table.add_column("OCA Gift Id", justify="left", style="yellow")
        table.add_column("Gift Amount", justify="right", style="green")
        table.add_column("Gift Type", justify="left", style="magenta")
        table.add_column("Deposit Date", justify="left", style="blue")
        table.add_column("Appeal", justify="left", style="cyan")
        table.add_column("Fund ID", justify="left", style="white")
        table.add_column("Package", justify="left", style="yellow")

        # Create console instance
        indexed_records = []  # Store indexed records for selection

        # Process and add rows to the table
        for index, record in enumerate(records, start=1):
            try:
                (
                    constid,
                    batch,
                    batch_id,
                    oca_gift_id,
                    gift_amount,
                    gift_type,
                    deposit_date,
                    appeal,
                    fundid,
                    package,
                ) = record.split("::")
                table.add_row(
                    str(index),
                    constid,
                    batch,
                    batch_id,
                    oca_gift_id,
                    gift_amount,
                    gift_type,
                    deposit_date,
                    appeal,
                    fundid,
                    package,
                )
                indexed_records.append(oca_gift_id)  # Store the OCA Gift Id by index
            except ValueError:
                console.print(f"[red]Skipping invalid record:[/red] {record}")

        # Print the table
        console.print(table)

        # Ask user to select an index
        while True:
            selection = input(
                "Select the OCD Gift Id to use or press Enter to skip: "
            ).strip()
            if selection == "":  # Allow skipping selection
                return ""
            if selection.isdigit():
                index = int(selection)
                if 1 <= index <= len(indexed_records):
                    print(f"Returning {indexed_records[index - 1]}")
                    return indexed_records[index - 1]  # Return the selected OCA Gift Id
                else:
                    console.print(
                        "[red]Invalid selection. Please choose a valid row number.[/red]"
                    )
            else:
                console.print(
                    "[red]Invalid input. Please enter a number or press Enter to skip.[/red]"
                )

    # Get every record that has a depositDate in the given month and year.
    #
    # Assumes the depositDate field is stored as a string in the "YYYY-MM-DD" format.
    # If depositDate is stored as a datetime object, consider using a date-range query.
    #
    # Parameters:
    #     month (int): The month (1-12).
    #     year (int): The four-digit year.
    #
    # Returns:
    #     pandas.DataFrame: A DataFrame containing the matching records.
    #
    def get_records_by_deposit_month_and_year(self, month, year, save_path="."):
        # These are the columns to include in the report.
        #
        selected_columns = [
            "record charge",
            "constid",
            "batch_id",
            "depositDate",
            "gfpaymeth",
            "gftamt",
            "gftype",
            "init_payment",
            "_id",
        ]

        # Internal subroutine to write to Excel with auto-fit columns
        #
        def write_to_excel(df, filename="deposit_date.xlsx"):
            df = df[selected_columns]

            with pd.ExcelWriter(filename, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Deposit Data")

                # Auto-fit column widths
                workbook = writer.book
                worksheet = workbook.active

                for col in worksheet.columns:
                    max_length = 0
                    col_letter = col[0].column_letter  # Get column letter
                    for cell in col:
                        try:
                            if cell.value:
                                max_length = max(max_length, len(str(cell.value)))
                        except:
                            pass
                    adjusted_width = max_length + 2  # Add a little padding
                    worksheet.column_dimensions[col_letter].width = adjusted_width

                workbook.save(filename)

                print(f"\nSucccessfully generated: {filename}\n")

        try:
            print(f"\nPreparing monthly billing report for {month:02d}-{year}\n")

            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Build a regex pattern to match depositDate in the form "MM-DD-YYYY"
            # For example, if month=2 and year=2025, the pattern becomes "^02-\d{2}-2025$"
            regex_pattern = f"^{month:02d}-\\d{{2}}-{year}$"
            query = {"depositDate": {"$regex": regex_pattern}}

            # Execute the query
            records_cursor = collection.find(query)
            records = list(records_cursor)

            # Convert to a DataFrame and return
            df = pd.DataFrame(records)

            # Decrypt sensitive fields if needed
            df = self.decrypt_sensitive_fields(df)

            df = df.astype(str)

            df["gftype"] = df["gftype"].replace("Check", "Cash")

            # Add the Pledges only for non payment batches.
            df = pd.concat(
                [
                    df,
                    df.loc[
                        (df["gftype"] == "Pay-cash")
                        & (~df["batch_id"].str.contains(r"(?:_PP|_PX)", na=False))
                    ].assign(gftype="Pledge"),
                ],
                ignore_index=True,
            )

            # Rename Pay-cash
            df.loc[df["gftype"] == "Pay-cash", "gftype"] = "Pay-Cash"

            # Sort the dataframe.
            df = df.sort_values(by=["batch", "constid", "gftype", "_id"])

            # Add the new column so we know what to charge.
            df["record charge"] = ""

            # Cash records are full price.
            df.loc[df["gftype"] == "Cash", "record charge"] = "Full Price Pledges"

            # For rows with gftype "Pledge" to 'Full'
            df.loc[df["gftype"] == "Pledge", "record charge"] = "Full Price Pledges"

            # Create a boolean Series for each row indicating whether any record in the same _id group has gftype "Pledge"
            has_pledge = df.groupby("_id")["gftype"].transform(
                lambda x: x.eq("Pledge").any()
            )

            df.loc[
                df["batch_id"].str.contains(r"_PP_|_PX_", na=False, regex=True),
                "record charge",
            ] = "Reduced Price Payments"

            # # For rows with gftype "Pay-Cash" and no Pledge in that _id group, set "record charge" to "Reduced"
            # df.loc[
            #     (df["gftype"] == "Pay-Cash") & (~has_pledge), "record charge"
            # ] = "Reduced Price Payments"

            # Create a boolean Series that is True for rows in a group that has at least one "Pledge" record.
            has_pledge = df.groupby("_id")["gftype"].transform(
                lambda x: x.eq("Pledge").any()
            )

            # For rows where gftype is "Pay-Cash" and the group (same _id) contains a "Pledge" record, set "record charge" to "Full"
            df.loc[(df["gftype"] == "Pay-Cash") & (has_pledge), "record charge"] = ""

            print(f"Donation records: {len(df)}")

            # Write to an Excel file.
            write_to_excel(
                df,
                os.path.join(
                    save_path, f"{year}_{month:02d}_All_Fee_Record_Details.xlsx"
                ),
            )

            return df

        except Exception as e:
            print(f"Exception occurred: {e}")
            return pd.DataFrame()

    # Build a summary of the DataFrame on the 'batch_id' column by counting the records for each batch.
    #
    # Parameters:
    #     df (pandas.DataFrame): The input DataFrame which must contain a 'batch_id' column.
    #
    # Returns:
    #     pandas.DataFrame: A DataFrame with two columns:
    #         - 'batch_id': The unique batch identifiers.
    #         - 'record_count': The number of records for each batch.
    #
    def summarize_monthly_batches(self, df, month, year, save_path="."):
        def write_to_excel(df, filename):
            # Write to Excel with auto-fit columns
            with pd.ExcelWriter(filename, engine="openpyxl") as writer:
                summary_df.to_excel(writer, index=False, sheet_name="Summary")

                # Auto-fit columns
                workbook = writer.book
                worksheet = workbook.active

                for col in worksheet.columns:
                    max_length = 0
                    col_letter = col[0].column_letter  # Get column letter
                    for cell in col:
                        try:
                            if cell.value:
                                max_length = max(max_length, len(str(cell.value)))
                        except:
                            pass
                    adjusted_width = max_length + 2  # Add some padding
                    worksheet.column_dimensions[col_letter].width = adjusted_width

                workbook.save(filename)

                print(f"\nSucccessfully generated: {filename}\n")

        if "record charge" not in df.columns:
            raise ValueError("The DataFrame does not have a 'record charge' column.")

        summary_df = (
            df["record charge"]
            .value_counts()
            .reindex(["Full Price Pledges", "Reduced Price Payments"], fill_value=0)
            .reset_index(name="record_count")
        )

        summary_df.rename(columns={"index": "record charge"}, inplace=True)

        summary_df["date"] = f"{month:02d}-{year}"

        # Add a total row
        total_count = summary_df["record_count"].sum()
        summary_df.loc[len(summary_df)] = ["Total", total_count, ""]

        write_to_excel(
            summary_df,
            os.path.join(
                save_path, f"{year}_{month:02d}_Monthly_Batch_Fee_Summary.xlsx"
            ),
        )

        return summary_df

    # Fetches and displays batch IDs from MongoDB that match the given regex pattern.
    #
    # Parameters:
    #     filter_pattern (str): A regex pattern to filter 'batch_id' values.
    #
    def get_filtered_batches(self, filter_pattern: str):
        try:
            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            print("\nFetching batch IDs from MongoDB...")

            # Use the provided regex filter
            query = {"batch_id": {"$regex": filter_pattern}}

            # Execute query to retrieve only batch_id field
            records_cursor = collection.find(query, {"batch_id": 1, "_id": 0})
            records = list(records_cursor)

            if not records:
                print("No batch records found.")
                return

            # Extract batch_id values and convert to a set
            batch_ids = {
                record["batch_id"] for record in records if "batch_id" in record
            }

            # Display the results
            if batch_ids:
                print(f"\nFiltered Batch IDs (Matching '{filter_pattern}'):")
                for batch in sorted(batch_ids):
                    print(batch)

                print(f"\nTotal batches found: {len(batch_ids)}")
            else:
                print(f"\nNo batch IDs matching '{filter_pattern}' were found.")

        except Exception as e:
            print(f"Exception occurred: {e}")

    def get_records_by_batch_ids(self, batch_id_list: list):
        try:
            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Apply zfill(5) to each batch ID in the list
            padded_batch_ids = [str(batch_id).zfill(5) for batch_id in batch_id_list]

            print(
                f"\nFetching records for {len(padded_batch_ids)} batch IDs from MongoDB..."
            )
            print(f"Padded batch IDs: {padded_batch_ids}")

            # Create query to match on the batch field and 2024 Appeal
            query = {"batch": {"$in": padded_batch_ids}, "appeal": "2024 Appeal"}
            # Execute query to retrieve all matched records
            records_cursor = collection.find(query)
            records = list(records_cursor)

            if not records:
                print("No records found matching the batch IDs and appeal criteria.")
                return []

            # Sort records by batch
            sorted_records = sorted(records, key=lambda x: x.get("batch", ""))

            # Display the results
            print(
                f"\nFound {len(sorted_records)} records matching the specified batch IDs and '2024 Appeal':"
            )
            for record in sorted_records:
                print(
                    f"Batch: {record.get('batch')}, ID: {record.get('_id')} Appeal: {record.get('appeal')}"
                )
            print(f"\nTotal records found: {len(sorted_records)}")

            # Update all records to set appeal to '2025 Appeal'
            update_count = 0
            for record in sorted_records:
                result = collection.update_one(
                    {"_id": record["_id"]}, {"$set": {"appeal": "2025 Appeal"}}
                )
                if result.modified_count > 0:
                    update_count += 1

            print(
                f"\nUpdated {update_count} records from '2024 Appeal' to '2025 Appeal'"
            )

            return sorted_records
        except Exception as e:
            print(f"Exception occurred: {e}")
            return []

    # Retrieves all 'constid' values from MongoDB, extracts unique characters used,
    # and prints the unique character set, longest, and shortest 'constid' values.
    #
    def analyze_constid_characters(self):
        try:
            # Connect to MongoDB
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )
            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            print("\nFetching constid values from MongoDB...")

            # Execute query to retrieve only constid field
            records_cursor = collection.find({}, {"constid": 1, "_id": 0})
            records = list(records_cursor)

            if not records:
                print("No constid records found.")
                return

            # Extract constid values and convert to a set
            constid_set = {
                str(record["constid"]) for record in records if "constid" in record
            }

            # Get all unique characters in constid values
            unique_characters = sorted(set("".join(constid_set)))

            # Determine the longest and shortest constid
            longest_constid = max(constid_set, key=len, default="")
            shortest_constid = min(constid_set, key=len, default="")

            # Find constid values containing '/' or '`'
            special_char_constids = [
                cid for cid in constid_set if "/" in cid or "`" in cid or '"' in cid
            ]

            # Display results
            print("\nUnique Characters in constid:")
            print("".join(unique_characters))  # Print as a continuous string
            print(
                f"\nLongest constid ({len(longest_constid)} characters): {longest_constid}"
            )
            print(
                f"Shortest constid ({len(shortest_constid)} characters): {shortest_constid}"
            )

            # Display constid values containing '/' or '`'
            if special_char_constids:
                print("\nConstid values containing '/' or '`':")
                for cid in special_char_constids:
                    print(cid)
            else:
                print("\nNo constid values contain '/' or '`'.")

        except Exception as e:
            print(f"Exception occurred: {e}")

    # Adds a new field to all documents in the MongoDB collection with a specified default value.
    # This method performs a bulk update operation to ensure all existing records have the new field.
    #
    # Parameters:
    #     field_name (str): The name of the new field to add to all documents
    #     default_value (str): The initial value to set for the new field (defaults to empty string)
    #
    # Returns:
    #     None: Prints success/failure message with count of modified documents
    #
    def add_field(self, field_name, default_value=""):
        try:
            client = MongoClient(
                self.get_mongo_access_string(),
                tls=True,
                tlsAllowInvalidCertificates=True,
                authSource="admin",
            )

            db = client[self.mongo_db_name]
            collection = db[self.batch_collection]

            # Add the new field with the specified default value to all documents in the collection
            result = collection.update_many({}, {"$set": {field_name: default_value}})

            print(
                f"Added field '{field_name}' with default value '{default_value}' to {result.modified_count} documents."
            )

        except Exception as e:
            print(f"Exception {e} occurred: could not connect to MongoDB or add field.")


#################################### HELPER ############################################


# Validates a given constid string against allowed characters and max length.
#
# Parameters:
#     constid (str): The input string to validate.
#     max_length (int): The maximum allowed length (default: 18).
#
# Returns:
#     bool: True if valid, False otherwise.
#
def validate_constid(constid, max_length=18):
    # Allowed characters
    allowed_chars = set("-./0123456789ACDKMNOPUW`abcdefhilnorsuy")

    # Check length constraint
    if len(constid) > max_length:
        return False

    # Check if all characters are in the allowed set
    return all(char in allowed_chars for char in constid)


def get_batch_string(prompt, default_value=""):
    if default_value:
        user_input = input(f"default (Press Enter for {default_value}): {prompt}")
        if user_input == "":
            if default_value == "":
                return None
            else:
                user_input = default_value
    else:
        user_input = input(f"{prompt}")

    if user_input.isdigit():
        return user_input.zfill(5)
    else:
        return user_input


# def manipulate_batch_info():
#     while True:
#         batch_to_edit = get_batch_string(
#             "Enter batch number to see summary (or 'end' to quit): "
#         )

#         if batch_to_edit.lower() == "end":
#             break

#         try:
#             batch_to_edit = int(batch_to_edit)
#         except ValueError:
#             print("Please enter a valid batch number.")
#             continue

#         batch_to_edit_df = mongo_util_obj.get_df_by_batch(batch_to_edit)

#         if len(batch_to_edit_df) > 0:
#             show_batch_summary(batch_to_edit_df)
#         else:
#             print(f"Batch {batch_to_edit} does not exist.")

#         input("\nPress Enter to continue: ")


def days_between_dates(date_str1, date_str2):
    # Define the date format
    date_format = "%m-%d-%Y"

    # Convert the string dates to datetime objects
    date1 = datetime.strptime(date_str1, date_format)
    date2 = datetime.strptime(date_str2, date_format)

    # Calculate the difference between the two dates
    delta = date2 - date1

    # Return the number of days between the two dates
    return abs(delta.days)


def find_constid(const_id, dataframe):
    # Filter the dataframe for the row where 'org_constid' matches 'const_id'
    matched_row = dataframe[dataframe["org_constid"] == const_id]

    # Check if there is at least one match
    if not matched_row.empty:
        # Return the 'constid' value of the first matched row
        return matched_row["constid"].iloc[0]
    else:
        # Return None if no match is found
        return None


def get_date_from_batch(the_batch_string):
    pattern = r"(\d{2})-(\d{2})-(\d{4})"

    match = re.search(pattern, the_batch_string)
    if match:
        mm, dd, yyyy = match.groups()
        return f"{mm}-{dd}-{yyyy}"


def calculate_days_between_scan_and_deposit(mongo_util_obj):
    all_batches = mongo_util_obj.get_batches_with_payment_methods()

    # Initialize variables for tracking the longest days and total days for average calculation
    longest_days = 0
    total_days = 0
    count = 0  # Counter for the number of date pairs

    if all_batches:
        for a_batch in all_batches:
            the_deposit_date = mongo_util_obj.get_deposit_date_by_batch_id(a_batch)

            if the_deposit_date != "":
                scan_date = get_date_from_batch(a_batch)
                days_between = days_between_dates(scan_date, the_deposit_date)

                # Update longest_days if the current pair has more days between them
                if days_between > longest_days:
                    longest_days = days_between

                # Accumulate total days and increment count
                total_days += days_between
                count += 1

                # Printing batch details and days between
                print(
                    f"{a_batch}\nScan Date: {scan_date}\nDeposit Date: {the_deposit_date}"
                )
                print(days_between)
                print("-" * 25)
                print()

        # Calculate and print the average days between scan and deposit dates
        if count > 0:  # Ensure division by zero is not possible
            average_days = total_days / count
            print(f"Longest Days Between Scan and Deposit: {longest_days}")
            print(f"Average Days Between Scan and Deposit: {average_days:.2f}")
        else:
            print("No valid date pairs found for calculation.")
    else:
        print("No batches with payment methods found.")


def determine_gender(name):
    # Trim whitespace
    name = name.strip()

    # Return a default gender if the name is empty
    if not name:
        return "Unknown"

    # Extract name from parentheses or quotes if present
    match = re.search(r"\((.*?)\)|\"(.*?)\"|\'(.*?)\'", name)
    if match:
        name = match.group(1) or match.group(2) or match.group(3)

    # Split the name if it contains '&' or 'and' and keep the left part
    if "&" in name:
        name = name.split("&")[0].strip()
    elif " and " in name:
        name = name.split(" and ")[0].strip()

    _config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
    client = OpenAI(api_key=_config.get_value("api_key"))
    MODEL = "gpt-4o"

    # Call the OpenAI API to determine gender
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "You are a helpful assistant that determines the gender typically associated with a name.",
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"Return just the gender typically associated with this name '{name}', but if it is clearly a business or organization, return 'Organization'. If it is a person's name, choose from one of the following: (male, female, mostly_male, mostly_female, unknown).",
                    }
                ],
            },
        ],
        temperature=0.1,
    )

    # print(response)
    gender = response.choices[0].message.content.strip().capitalize()

    return gender


#########


def get_valid_date(prompt="Enter date (mmddyy) : "):
    while True:
        temp_date = input(prompt)

        if temp_date == "":
            return ""

        # if not temp_date:
        #     # Return today's date if the user presses Enter without input
        #     today_date = datetime.datetime.now().date()
        #     return today_date.strftime("%m-%d-%Y")

        try:
            date_obj = datetime.strptime(temp_date, "%m%d%y")
            return date_obj.strftime("%m-%d-%Y")
        except ValueError:
            print(f"Invalid date format: {temp_date}. Please use mmddyy format.")


# Export the capital campaign excel report.
#


def export_capital_campaign_report_excel_file(df, deposit_date, filename="output.xlsx"):
    print(f"Preparing {filename}")

    # Write the DataFrame to an Excel file
    df.to_excel(filename, index=False, engine="openpyxl")

    # Load the workbook and the active sheet
    wb = load_workbook(filename)
    ws = wb.active

    # Insert two new rows at the top
    ws.insert_rows(1, 2)

    # Add "Capital Campaign Deposit Report" to the first new row and center it
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ws.max_column)
    ws.cell(
        row=1, column=1, value="Capital Campaign Deposit Report"
    ).alignment = Alignment(horizontal="center")

    # Add "Deposit Date" with the appended deposit date to the second new row and center it
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ws.max_column)
    ws.cell(
        row=2, column=1, value=f"Deposit Date: {deposit_date}"
    ).alignment = Alignment(horizontal="center")

    # Auto-adjust the width of each column
    for col in ws.columns:
        max_length = 0
        column = None
        for cell in col:
            # Skip merged cells
            if isinstance(cell, MergedCell):
                continue
            if column is None:
                column = cell.column_letter  # Get the column name

            # Determine the max length in that column
            try:
                max_length = max(max_length, len(str(cell.value)))
            except Exception as e:
                print(f"Exception {e} occurred. Skipping")
                pass

        if column:
            # Set the column width to the max length plus a little extra space
            adjusted_width = max_length + 2
            ws.column_dimensions[column].width = adjusted_width

    # Save the adjusted workbook
    wb.save(filename)
    print(f"{filename} saved.\n")


##################################### MAIN #############################################

if __name__ == "__main__":
    # Load the TOML configuration file.
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    mongo_util_obj = MongoDBDataUtil(oca_config)

    # Add the gift_id_parish field with empty string as default value
    # mongo_util_obj.add_field("gift_id_parish", "")
    # exit(1)

    oca_gifts, cc_gifts = mongo_util_obj.new_function_get_all_gift_ids_for_donor(
        "2-90-000214"
    )
    print(f"OCA Gifts: {oca_gifts}")
    print(f"CC Gifts: {cc_gifts}")

    exit(1)

    mongo_util_obj.did_max_givers_give_24("max_donations.csv")

    mongo_util_obj.get_records_by_batch_ids(
        ["3437", "3438", "3439", "3440", "3441", "3442", "3444", "3445"]
    )

    mongo_util_obj.check_for_gift_id_for_donor(
        "67acef024e27db1f5ed9e932", "2-79-000487"
    )

    # month_year_df = mongo_util_obj.get_records_by_deposit_month_and_year(1, 2025)
    # summary_of_batches_df = mongo_util_obj.summarize_monthly_batches(
    #     month_year_df, 1, 2025
    # )
    # print(summary_of_batches_df)

    # print(mongo_util_obj.function_get_all_gift_ids_for_donor("2-79-000487"))
    # print(mongo_util_obj.function_get_all_gift_ids_for_donor("2-79-007023"))

    # mongo_util_obj.get_filtered_batches("CapitalCampaign")
    # mongo_util_obj.get_filtered_batches("_PP|_PX")
    # mongo_util_obj.get_filtered_batches("Trans")

    # mongo_util_obj.analyze_constid_characters()
    # print(validate_constid('2-79-000487'))
    # print(validate_constid('2-79-000487?'))
    # print(validate_constid('NW-2024D-8f56d179'))
    # print(validate_constid('NW-2024D-8f56d179ABC'))

    exit(0)

    # Retrieve DataFrame from MongoDB
    # Retrieve DataFrame from MongoDB
    df = mongo_util_obj.new_donors_get_collection_as_dataframe()

    for index, row in df.iterrows():
        print(f"|{row['constid']}|")

    print(f"Total: {len(df)}")

    df.to_csv("new_2025_donors.csv", index=False)

    exit(1)

    # Define the list of constid values to check
    constid_list = [
        "NW-2025D-dc53e9f8",
        "NW-2025D-ab0e79c7",
        "NW-2025D-6e1acefb",
        "NW-2025D-856e5d46",
        "NW-2025D-1a4e0793",
        "NW-2025D-c07a1a4d",
        "NW-2025D-83976931",
        "NW-2025D-248e40f7",
        "NW-2025D-fa977026",
        "NW-2025D-f9b90993",
        "NW-2025D-67c50ee2",
    ]

    # Check which constid values exist in the DataFrame
    existing_constids = set(df["constid"])  # Convert to set for fast lookup

    # Print results in a simple list format
    for constid in constid_list:
        status = "FOUND" if constid in existing_constids else "NOT FOUND"
        print(f"{constid}: {status}")

    exit(1)

    mongo_util_obj.show_all_gift_ids()
    input("WAIT...")

    the_oca_gift_selected = mongo_util_obj.display_gift_data(
        mongo_util_obj.find_all_gift_ids_for_donor("3-77-000189")
    )

    print(f"OCA Gift Id: {the_oca_gift_selected}")

    input("WAIT...")

    mongo_util_obj.process_csv_files_and_update_gift_ids()

    print("Nothing is happening in main.\nExiting.")

    exit(0)

    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )
