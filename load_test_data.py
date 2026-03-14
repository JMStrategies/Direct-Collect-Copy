# -----------------------------------------------------------------------------
#  Purpose: This script will load test data into OCA donor collection.
# -----------------------------------------------------------------------------
#  Copyright (C) 2024 Light Castle, LLC. All Rights Reserved.
# -----------------------------------------------------------------------------
#  Permission to use, copy, modify, and distribute this software and its
#  documentation for use by Light Castle customers, without fee and without
#  a signed licensing agreement, is hereby granted, provided that the above
#  copyright notice, this paragraph appear in all copies, modifications,
#  and distributions.
#
#  Contact Light Castle, LLC, located in Orlando, FL, for
#  other commercial licensing opportunities.
# -----------------------------------------------------------------------------

import os

import pandas as pd

from config_reader import TOMLConfig
from mongo_utils import MongoDBDataUtil

# ########################### MAIN LOOP ############################

if __name__ == "__main__":
    test_data_file = "./TestData/2023-11-24_Test_Data.csv"

    # Load the TOML configuration file.
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    mongo_util_obj = MongoDBDataUtil(oca_config)

    print(f"Preparing to load {test_data_file} into MongoDB.")
    input(
        "Press ENTER to continue...NOTE: Collection will be cleared before loading data."
    )

    mongo_util_obj.clear_collection()

    print("Only collection being cleared nothing loaded.")
    exit(1)

    # Read in the test data.
    test_df = pd.read_csv(test_data_file, dtype=str)
    test_df.fillna("", inplace=True)

    # Load the dataframe into MongoDB.
    mongo_util_obj.load_dataframe_into_mongodb(test_df)

    print(f"{mongo_util_obj.count_records_in_batch_collection()} records loaded.")
