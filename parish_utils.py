# -----------------------------------------------------------------------------
#  Purpose: This script propdes services to read and find parish information.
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

import os

import pandas as pd
from thefuzz import fuzz, process

from config_reader import TOMLConfig


class ParishData:
    def __init__(self, csv_file):
        self.data = pd.read_csv(csv_file, dtype=str)
        self.data = self.data.fillna("")

        num_records = len(self.data)
        print(f"Number of parish records read: {num_records}")

    def get_parish_by_id(self, id_str):
        try:
            row = self.data[self.data["ID"] == str(id_str)]

            if not row.empty:
                return row.iloc[0]["Parish"]
            else:
                return ""
        except Exception as e:
            return ""

    def get_all_columns(self):
        try:
            deanery_column = self.data["Deanery"].tolist()
            id_column = self.data["ID"].tolist()
            parish_column = self.data["Parish"].tolist()
            return deanery_column, id_column, parish_column
        except KeyError:
            return None, None, None

    def show_all(self):
        try:
            # Define the maximum width for each column
            pd.set_option("display.max_colwidth", 20)
            # Print the DataFrame
            print(self.data.to_string(index=False))

        except KeyError:
            print("Invalid CSV format")

    def show_limited(self):
        try:
            limited_data = self.data[["ID", "Parish"]]

            # Define the maximum width for each column
            pd.set_option("display.max_colwidth", 20)

            # Print the selected columns
            print(limited_data.to_string(index=False))

        except KeyError:
            print("Invalid CSV format")

    def find_parish_by_string(self, search_string, include_name=False, threshold=80):
        try:
            parish_names = self.data["Parish"].tolist()
            parish_ids = self.data["ID"].tolist()

            search_string = search_string.replace("Catholic Church", "")

            matching_parishes = []
            for parish_name, parish_id in zip(parish_names, parish_ids):
                parish_name = parish_name.replace("Catholic Church", "")

                # Split the parish name into parts
                parts = parish_name.split(" ")

                # Check each part of the parish name against the search string
                for part in parts:
                    # print(f"Checking {part.lower()} against {search_string.lower()}")
                    ratio = fuzz.token_set_ratio(
                        search_string.strip().lower(), part.strip().lower()
                    )
                    # print(f"Ratio: {ratio}")
                    if ratio >= threshold:
                        if include_name:
                            matching_parishes.append(
                                f"{parish_id.zfill(2)} : {parish_name}"
                            )
                            continue  # Stop checking other parts if a match is found within the threshold
                        else:
                            # Appends the parish name and ID in the format "Parish Name - ID"
                            matching_parishes.append(f"{parish_id}")
                            continue  # Stop checking other parts if a match is found within the threshold

            if matching_parishes:
                final_list = list(set(matching_parishes))
                final_list.sort()
                return final_list
            else:
                return ["No matching Parish found"]

        except KeyError:
            return ["Invalid CSV format"]

    def find_parish_by_partial_string(self, search_string, threshold=80):
        """
        Find parishes by partial string matching using token-based fuzzy matching.

        Args:
            search_string: The parish name to search for
            threshold: Minimum similarity score to consider a match (0-100)

        Returns:
            List of matching parish IDs or an error message
        """
        try:
            # Clean the search string
            search_string = search_string.lower().strip()
            search_string = search_string.replace("catholic church", "").strip()

            parish_names = self.data["Parish"].tolist()
            parish_ids = self.data["ID"].tolist()

            matching_parishes = []

            # Store best match score for each parish
            best_matches = {}

            for parish_id, parish_name in zip(parish_ids, parish_names):
                # Clean the parish name
                clean_parish = parish_name.lower().strip()
                clean_parish = clean_parish.replace("catholic church", "").strip()

                # Try different fuzzy matching algorithms and take the best score
                token_sort_ratio = fuzz.token_sort_ratio(search_string, clean_parish)
                token_set_ratio = fuzz.token_set_ratio(search_string, clean_parish)
                partial_ratio = fuzz.partial_ratio(search_string, clean_parish)

                # Take the highest score from the different algorithms
                best_score = max(token_sort_ratio, token_set_ratio, partial_ratio)

                if best_score >= threshold:
                    best_matches[parish_id] = best_score

            # Sort matches by score (highest first)
            sorted_matches = sorted(best_matches.items(), key=lambda x: x[1], reverse=True)

            # Extract just the parish IDs
            matching_parishes = [parish_id for parish_id, _ in sorted_matches]

            if matching_parishes:
                return matching_parishes
            else:
                return ["No matching Parish found"]

        except KeyError:
            return ["Invalid CSV format"]
        except Exception as e:
            return [f"Error during parish matching: {str(e)}"]

################################## MAIN ####################################

if __name__ == "__main__":
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )

    id_str = "98"  # Replace with the ID you want to retrieve
    parish = parish_data.get_parish_by_id(id_str)
    print(f"Parish for ID {id_str}: {parish}")

    exit(1)

    # deanery_column, id_column, parish_column = parish_data.get_all_columns()
    # print('Deanery Column:', deanery_column)
    # print('ID Column:', id_column)
    # print('Parish Column:', parish_column)

    print("Showing all data:")
    parish_data.show_limited()

    search_string = "Altamonte Spgs"
    search_string = "Timothy"
    print(f"Matching Parish names for '{search_string}':")
    matches = parish_data.find_parish_by_partial_string(search_string)
    if isinstance(matches, list):
        for match in matches:
            print(match)
    else:
        print(matches)
