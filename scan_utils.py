# -----------------------------------------------------------------------------
#  Purpose: This script provides services to deal with the scan directories.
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
import re
import shutil
import zipfile

import py7zr
from PIL import Image

from config_reader import TOMLConfig
from parish_utils import ParishData


class ScanUtil:
    def __init__(self, parish_data):
        self.config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
        self.scan_directory = self.config.get_value("scan_directory")
        self.scan_upload = self._join_with_scan_directory("scan_upload")
        self.scan_archive = self._join_with_scan_directory("scan_archive")
        self.starting_batch_number_for_season = self.config.get_value(
            "starting_batch_number_for_season"
        )
        self.parish_data = parish_data

    # Helper method to construct a path with the scan_directory.
    #
    def _join_with_scan_directory(self, config_key):
        return os.path.join(self.scan_directory, self.config.get_value(config_key))

    def get_scan_directory(self):
        return self.scan_directory

    def get_archive_directory(self):
        return self.scan_archive

    def find_batches_without_images(self):
        batches_without_images = []

        # Function to check for image files in a directory
        def check_directory_for_images(directory):
            image_extensions = (".bmp", ".png")
            for file in os.listdir(directory):
                if file.lower().endswith(image_extensions):
                    return True
            return False

        # Define directory names to ignore in search
        ignore_directory_name = os.path.basename(self.scan_upload)

        # Check in scan_directory
        for item in os.listdir(self.scan_directory):
            if item == ignore_directory_name:  # Skip scan_upload
                continue

            full_path = os.path.join(self.scan_directory, item)
            if os.path.isdir(full_path) and not check_directory_for_images(full_path):
                if self.config.get_value("scan_archive") not in item:
                    batches_without_images.append(f"Scan: {item}")
                    print(item)

        # Check in scan_archive, excluding the archive directory itself
        for item in os.listdir(self.scan_archive):
            full_path = os.path.join(self.scan_archive, item)
            if (
                item != os.path.basename(self.scan_archive)
                and os.path.isdir(full_path)
                and not check_directory_for_images(full_path)
            ):
                batches_without_images.append(f"Archive: {item}")

        return batches_without_images

    def get_all_batch_directories(self, show_processed_state=False):
        try:
            # List directories in the scan directory
            scan_directories = [
                (d + " - Unprocessed" if show_processed_state else d)
                for d in os.listdir(self.scan_directory)
                if os.path.isdir(os.path.join(self.scan_directory, d))
                and d != self.config.get_value("scan_archive")
                and d != self.config.get_value("scan_upload")
            ]

            # List directories in the archive directory
            archive_directories = [
                (d + " - Processed" if show_processed_state else d)
                for d in os.listdir(self.scan_archive)
                if os.path.isdir(os.path.join(self.scan_archive, d))
            ]

            # Combine both lists and return sorted
            all_directories = scan_directories + archive_directories
            return sorted(all_directories)

        except OSError as e:
            print(f"Failed to list directories: {str(e)}")
            return []

    def list_batch_directories(self):
        all_directories = self.get_all_batch_directories(True)
        if all_directories:
            print("\n")
            print("=" * 80)
            print("\n".join(all_directories))
            print("=" * 80)
            print(f"\nTotal number of batches: {len(all_directories)}")

    def extract_batch_number(self, input_string):
        # Define a regex pattern to match the batch number with 5 digits
        batch_number_pattern = r"batch_(\d{5})"

        # Use re.search to find the match and extract the batch number
        match = re.search(batch_number_pattern, input_string)
        if match:
            return match.group(1)
        else:
            return None

    def find_first_available_batch_number(self):
        existing_batch_numbers = set()

        # Iterate through all directories and add existing batch numbers to the set
        for directory in self.get_all_batch_directories():
            batch_number = self.extract_batch_number(directory)
            if batch_number:
                existing_batch_numbers.add(batch_number)

        # Iterate through the range 1 to 99999
        for number in range(self.starting_batch_number_for_season, 100000):
            formatted_number = str(number).zfill(5)
            if formatted_number not in existing_batch_numbers:
                return formatted_number

        # If all numbers are taken, return an indication
        return "No available batch number. Batches should be deleted from the archive if needed."

    def find_directory_by_batch_number(self, batch_number_to_find):
        # Convert the batch number to a string and pad with leading zeros if necessary
        if isinstance(batch_number_to_find, int):
            target_batch_number = str(batch_number_to_find).zfill(5)
        elif isinstance(batch_number_to_find, str):
            target_batch_number = batch_number_to_find.zfill(5)
        else:
            raise ValueError("batch_number_to_find must be an integer or a string")

        # Iterate over each item in the scan_directory
        for item in os.listdir(self.scan_directory):
            # Construct the full path
            full_path = os.path.join(self.scan_directory, item)

            # Check if the item is a directory
            if os.path.isdir(full_path):
                # Extract batch number from the directory name
                batch_number = self.extract_batch_number(item)
                # Check if the extracted batch number matches the target
                if batch_number == target_batch_number:
                    return full_path

        # Return None if no matching directory is found
        return None

    def find_directories_with_batch_number(self):
        matching_directories = []

        # Iterate over each item in the directory
        for item in os.listdir(self.scan_directory):
            # Construct the full path
            full_path = os.path.join(self.scan_directory, item)

            # Check if the item is a directory and has a batch number
            if os.path.isdir(full_path):
                batch_number = self.extract_batch_number(item)
                if batch_number:
                    matching_directories.append(full_path)

        return matching_directories

    def batch_number_exists(self, batch_number_to_find):
        # Convert the batch number to a string and pad with leading zeros if necessary
        if isinstance(batch_number_to_find, int):
            target_batch_number = str(batch_number_to_find).zfill(5)
        elif isinstance(batch_number_to_find, str):
            target_batch_number = batch_number_to_find.zfill(5)
        else:
            raise ValueError("batch_number_to_find must be an integer or a string")

        # Function to check batch number in a given directory
        def check_directory(directory):
            for item in os.listdir(directory):
                full_path = os.path.join(directory, item)
                if os.path.isdir(full_path):
                    batch_number = self.extract_batch_number(item)
                    if batch_number == target_batch_number:
                        return True
            return False

        # Check in the scan directory
        if check_directory(self.scan_directory):
            return True

        # Check in the archive directory
        if check_directory(self.scan_archive):
            return True

        # Return False if no matching directory is found in both directories
        return False

    def extract_scan_date(self, input_string):
        # Define a regex pattern to match the date in MM-DD-YYYY format
        date_pattern = r"batch_\d{5}_(\d{2}-\d{2}-\d{4})"

        # Use re.search to find the match and extract the date
        match = re.search(date_pattern, input_string)
        if match:
            return match.group(1)
        else:
            return None

    def extract_parish_and_transmittal(self, input_string):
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

    def extract_batch_type(self, input_string):
        # Split the string by underscores and get the last part
        # which is the batch type.
        parts = input_string.split("_")
        batch_type = parts[-2]

        return batch_type

    def validate_batch_info(self, batch_name):
        print(f"Validating batch name: {batch_name}")

        # Regular expression pattern to extract batch information
        # This pattern is designed to match the structure: batch_00002_12-07-2023-anything_CC
        pattern = r"batch_(\d{5})_(\d{2}-\d{2}-\d{4})-.*_(CC|CHKS|CASH|MISC|PL|PP|PX)"

        # Use re.search to find a match and extract information
        match = re.search(pattern, batch_name)
        if match:
            batch_number = match.group(1)
            batch_date = match.group(2)
            batch_type = match.group(3)

            print("Batch is valid.\n")

            return True, batch_number, batch_date, batch_type
        else:
            print("Batch is invalid.\n")
            return False, None, None, None

    def _contains(self, batch_id, suffix):
        return suffix.lower() in batch_id.lower()

    def is_pledge(self, batch_id):
        return self._contains(batch_id, "_pl")

    def is_check(self, batch_id):
        return self._contains(batch_id, "_chks")

    def is_campaign(self, batch_id):
        return self._contains(batch_id, "-CapitalCampaign-")

    def is_cash(self, batch_id):
        return self._contains(batch_id, "_cash")

    def is_credit(self, batch_id):
        return self._contains(batch_id, "_cc")

    def is_payment(self, batch_id):
        return self._contains(batch_id, "_pp")

    def is_payment_no_check(self, batch_id):
        return self._contains(batch_id, "_px")

    def is_misc(self, batch_id):
        return self._contains(batch_id, "_misc")

    # This will get the parish ID from a capital campaign.
    #
    def extract_parish_id_from_capital_campaign(self, batch_string):
        # Modify regex to ensure digits are followed by a dash
        match = re.search(r'CapitalCampaign-[\w-]+_(\d+)-', batch_string)
        if match:
            return match.group(1)  # Return the digits (e.g., 77)
        return None

    def create_batch_directory(self, batch_id, scan_date):
        batch_type_options = {"M": "Mail", "T": "Transmittal", "C": "CapitalCampaign"}

        payment_type_options = {
            "CC": "CC",
            "K": "CHKS",
            "$": "CASH",
            "M": "MISC",
            "P": "PL",
            "Y": "PP",
            "X": "PX",
        }

        giving_type_options = {
            "T": "Given thru Church",
            "C": "Gift Mailed Directly to Catholic Foundation",
            "SS": "Parish Check through Shared Services",
            "PC": "Payment received on a parish check",
        }

        def get_user_input(prompt, options=None):
            while True:
                value = input(prompt).upper()
                if value == "":
                    return None
                if options is None or value in options:
                    return value
                print(
                    f"Invalid input. Please enter one of {', '.join(options.keys())}."
                )

        batch_type = get_user_input(
            "Enter batch type M-Mail, T-Transmittal or C-Capital Campaign: ", batch_type_options
        )
        if batch_type is None:
            return None

        parish_id, transmittal_number, campaign_id = None, None, None
        if batch_type == "T":
            while True:
                parish_id = get_user_input("Enter Parish ID (leave blank to exit): ")
                if parish_id is None:
                    return None  # Exit if user enters an empty parish_id

                if self.parish_data.get_parish_by_id(parish_id):
                    break
                else:
                    self.parish_data.show_all()
                    print(
                        "\nUnknown Parish ID. Please see above for list of Parish IDs or enter a blank ID to exit."
                    )

            transmittal_number = get_user_input("Enter transmittal number (press Enter to skip or enter 0 for no transmittal number): ")

            if transmittal_number is None:
                return None

            if not transmittal_number.isdigit():
                print("Transmittal number must only contain digits. Please try again.")
                return None

        # Handle a Capital Campaign.
        if batch_type == "C":
            while True:
                campaign_id = select_capital_campaigns(self.config)
                if campaign_id is None:
                    print("Campaign Id must be an integer. Please try again.")
                    return None

                parish_id = self.config.get_section_value(campaign_id, 'Parish_Id')
                print(f"TOML for {campaign_id} Parish Id is: {parish_id}")

                if self.parish_data.get_parish_by_id(parish_id):
                    break
                else:
                    self.parish_data.show_all()
                    print(
                        "\nUnknown Parish ID. Please see above for list of Parish IDs or enter a blank ID to exit."
                    )

            transmittal_number = get_user_input("Enter transmittal number (press Enter to skip or enter 0 for no transmittal number): ")

            print(transmittal_number)
            if transmittal_number is None:
                return None

            if not transmittal_number.isdigit():
                print("Transmittal number must only contain digits. Please try again.")
                return None

        giving_type_code = get_user_input(
            "Enter Giving Type (T-Given thru Church|C-Gift Mailed Directly to Catholic Foundation|"
            "SS-Parish Check through Shared Services|PC-Payment received on a parish check): ",
            giving_type_options,
        )
        if giving_type_code is None:
            return None

        payment_type = get_user_input(
            "Enter Payment Type (CC-credit card|K-check|$-cash|M-misc|P-pledge|Y-payment|X-payment no chks): ",
            payment_type_options,
        )
        if payment_type is None:
            return None

        # All batch types start the same.
        directory_suffix = (
            f"batch_{batch_id}_{scan_date}-{batch_type_options[batch_type]}"
        )

        if batch_type == "M":
            directory_suffix += f"_{payment_type_options[payment_type]}_{giving_type_code}"
        elif batch_type == "T":
            directory_suffix += f"-Trans_{parish_id}-{transmittal_number}"
            directory_suffix += f"_{payment_type_options[payment_type]}_{giving_type_code}"
        elif batch_type == "C":
            directory_suffix += f"-{campaign_id}_{parish_id}-{transmittal_number}"
            directory_suffix += f"_{payment_type_options[payment_type]}_{giving_type_code}"

        # Set the name of the directory.
        directory_name = os.path.join(self.scan_directory, directory_suffix)

        try:
            os.makedirs(directory_name, exist_ok=True)
            print(f"Directory '{directory_name}' created successfully.")
        except OSError:
            print(f"Failed to create directory '{directory_name}'.")
            return None

        return directory_name

    def remove_batch_directory(self, batch_id):
        # Convert the batch_id to a string and pad with leading zeros if necessary
        if isinstance(batch_id, int):
            target_batch_id = str(batch_id).zfill(5)
        elif isinstance(batch_id, str):
            target_batch_id = batch_id.zfill(5)
        else:
            raise ValueError("batch_id must be an integer or a string")

        # Function to find and remove the directory in a given path
        def find_and_remove_directory(path):
            for item in os.listdir(path):
                full_path = os.path.join(path, item)
                if os.path.isdir(full_path):
                    batch_number = self.extract_batch_number(item)
                    if batch_number == target_batch_id:
                        self.remove_directory(full_path)
                        return True
            return False

        # Check and remove in the scan directory
        if find_and_remove_directory(self.scan_directory):
            return

        # Check and remove in the archive directory
        if find_and_remove_directory(self.scan_archive):
            return

        print(f"No directory found for batch ID '{target_batch_id}'.")

    def remove_directory(self, directory_path):
        try:
            if os.listdir(directory_path):
                confirm = input(
                    f"Directory '{directory_path}' is not empty. Do you want to remove it? (Y/N): "
                )
                if confirm.lower() == "y":
                    shutil.rmtree(directory_path)
                    print(f"Directory '{directory_path}' removed successfully.")
            else:
                shutil.rmtree(directory_path)
                print(f"Directory '{directory_path}' removed successfully.")
        except OSError as e:
            print(f"Failed to remove directory '{directory_path}': {str(e)}")

    # Converts BMP files to PNG format, skipping files that already have PNG versions.
    # Resizes images to a standard width while maintaining aspect ratio.
    #
    def convert_bmp_to_png(self, directory_path):
        try:
            basewidth = 2542  # Set the desired width
            final_path = os.path.join(self.scan_directory, directory_path)
            bmp_files_to_remove = []
            converted_count = 0
            skipped_count = 0

            for filename in sorted(os.listdir(final_path)):
                if filename.lower().endswith(".bmp"):
                    # Construct the full path of the BMP image
                    bmp_path = os.path.join(final_path, filename)

                    # Check if PNG version already exists
                    png_path = os.path.splitext(bmp_path)[0] + ".png"
                    if os.path.exists(png_path):
                        # Skip conversion if PNG already exists
                        skipped_count += 1
                        continue

                    # Create a PIL Image object
                    image = Image.open(bmp_path)

                    # Calculate the height while maintaining aspect ratio
                    wpercent = basewidth / float(image.size[0])
                    hsize = int((float(image.size[1]) * float(wpercent)))

                    # Resize the image with the specified resolution using the LANCZOS filter
                    image = image.resize((basewidth, hsize), Image.LANCZOS)

                    # Save it as PNG
                    image.save(png_path, "PNG")

                    # Add the BMP file to the list for removal
                    bmp_files_to_remove.append(bmp_path)
                    converted_count += 1

            # Remove the BMP files after successful conversion
            if False:  # This is disabled as per the original code
                for bmp_file in bmp_files_to_remove:
                    os.remove(bmp_file)

            print(f"Conversion completed: {converted_count} files converted, {skipped_count} files skipped (PNG already exists).")
        except Exception as e:
            print(f"Failed to convert BMP to PNG: {str(e)}")

    def move_batch_to_archive(self, batch_number):
        # Convert the batch number to a string and pad with leading zeros if necessary
        if isinstance(batch_number, int):
            target_batch_number = str(batch_number).zfill(5)
        elif isinstance(batch_number, str):
            target_batch_number = batch_number.zfill(5)
        else:
            raise ValueError("batch_number must be an integer or a string")

        # Search for the directory in the scan directory
        for item in os.listdir(self.scan_directory):
            if item.startswith(f"batch_{target_batch_number}"):
                full_path = os.path.join(self.scan_directory, item)
                archive_path = os.path.join(self.scan_archive, item)

                # Move the directory to the archive
                try:
                    shutil.move(full_path, archive_path)
                    print(f"Moved '{full_path}' to '{archive_path}'")
                    return
                except Exception as e:
                    print(f"Failed to move directory: {str(e)}")
                    return

        print(f"No directory found for batch number '{target_batch_number}'")

    def compress_image_directory(self, image_directory):
        # Combine the base scan directory with the provided image directory
        full_image_directory = os.path.join(self.scan_directory, image_directory)

        # Check if the combined directory exists
        if not os.path.exists(full_image_directory):
            print(f"Error: Directory '{full_image_directory}' does not exist.")
            return None

        password = self.config.get_value("zip_password")
        archive_file_name = f"{image_directory}.7z"
        archive_file_path = os.path.join(self.scan_directory, archive_file_name)
        batch_base_name = os.path.basename(full_image_directory)

        print(f"\tCompressing {full_image_directory} to {archive_file_path}")

        with py7zr.SevenZipFile(archive_file_path, "w", password=password) as archive:
            archive.writeall(full_image_directory, batch_base_name)

        print(f"\tSuccessfully created {archive_file_path}")

        # Copy the .7z file to the scan_upload directory
        scan_upload_path = os.path.join(self.scan_upload, archive_file_name)
        shutil.copy(archive_file_path, scan_upload_path)
        print(f"\tCopied {archive_file_path} to {scan_upload_path}\n")

        archive_path = os.path.join(self.scan_archive, archive_file_name)
        shutil.copy(archive_file_path, archive_path)
        print(f"Copied {archive_file_path} to {archive_path}\n")

        return scan_upload_path

    def get_batches_ready_to_process(self):
        ready_batches = []

        # Function to check for .bmp files in a directory
        def has_bmp_or_png_files(directory):
            valid_extensions = (".bmp", ".png")
            return any(
                file.lower().endswith(valid_extensions)
                for file in os.listdir(directory)
            )

        # Iterate through each item in the scan directory
        for item in os.listdir(self.scan_directory):
            full_path = os.path.join(self.scan_directory, item)

            # Check if the item is a directory and if it has .bmp files
            if os.path.isdir(full_path) and has_bmp_or_png_files(full_path):
                # Add additional checks here if needed to confirm it's a batch directory
                ready_batches.append(item)

        return sorted(ready_batches)


    # Finds all PNG files in a batch directory that end with '_A.png'
    #
    def find_A_form_png_files_in_batch(self, batch_name):
        png_files = []

        # Construct the path for the batch in the scan directory
        batch_directory_scan = os.path.join(self.scan_directory, batch_name)

        # Function to search for PNG files in a directory
        def search_for_png_files(directory):
            if os.path.isdir(directory):
                for item in os.listdir(directory):
                    full_path = os.path.join(directory, item)
                    if os.path.isdir(full_path):
                        # Recursively search subdirectories
                        search_for_png_files(full_path)
                    elif item.lower().endswith('_a.png') and not item.lower().endswith('01_a.png'):
                        # Case-insensitive match for "_A.png"
                        png_files.append(full_path)

        # Search in the scan directory
        if os.path.exists(batch_directory_scan):
            search_for_png_files(batch_directory_scan)
        else:
            print(f"Warning: Batch directory not found: {batch_directory_scan}")

        return sorted(png_files)

    def find_png_files_in_batch(self, batch_name):
        print(f"Getting the list of PNG files in {batch_name}...")
        png_files = []

        # Construct the path for the batch in the scan directory
        batch_directory_scan = os.path.join(self.scan_directory, batch_name)

        # Function to search for PNG files in a directory
        def search_for_png_files(directory):
            if os.path.isdir(directory):
                for item in os.listdir(directory):
                    full_path = os.path.join(directory, item)
                    if os.path.isdir(full_path):
                        search_for_png_files(full_path)
                    elif item.lower().endswith(".png"):
                        png_files.append(full_path)

        # Search in the scan directory
        search_for_png_files(batch_directory_scan)

        return sorted(png_files)

    # Archives a batch from the scan directory to the archive directory.
    # If a batch with the same name already exists in the archive, it's deleted first.
    #
    def archive_batch(self, batch_name):
        # Validate the batch_name
        if not isinstance(batch_name, str) or not batch_name:
            raise ValueError("batch_name must be a non-empty string")

        # Construct the paths
        batch_path_in_scan = os.path.join(self.scan_directory, batch_name)
        batch_path_in_archive = os.path.join(self.scan_archive, batch_name)

        # Check if the batch exists in the scan directory
        if not os.path.exists(batch_path_in_scan):
            print(f"No directory found for batch '{batch_name}' in scan directory.")
            return

        # Check and delete the batch in the archive directory if it exists
        if os.path.exists(batch_path_in_archive):
            try:
                shutil.rmtree(batch_path_in_archive)
                print(
                    f"Existing directory '{batch_path_in_archive}' removed from archive."
                )
            except OSError as e:
                print(
                    f"Failed to remove existing archive directory '{batch_path_in_archive}': {str(e)}"
                )
                return

        # Move the batch from the scan directory to the archive directory
        try:
            shutil.move(batch_path_in_scan, batch_path_in_archive)
            print(
                f"Moved '{batch_path_in_scan}' to archive directory '{batch_path_in_archive}'"
            )
        except Exception as e:
            print(f"Failed to move batch to archive: {str(e)}")

    # Checks if a batch is in the archive directory, copies it to the scan_upload directory,
    # removes all .BMP files, and then zips it up.
    #
    def zip_batch(self, batch_name):
        # Validate the batch_name
        if not isinstance(batch_name, str) or not batch_name:
            raise ValueError("batch_name must be a non-empty string")

        # Construct the paths
        batch_path_in_archive = os.path.join(self.scan_archive, batch_name)
        batch_path_in_upload = os.path.join(self.scan_upload, batch_name)

        # Check if the batch exists in the archive directory
        if not os.path.exists(batch_path_in_archive):
            print(f"No directory found for batch '{batch_name}' in archive directory.")
            return

        # Check if the batch directory already exists in the upload directory
        if os.path.exists(batch_path_in_upload):
            print(f"Deleting existing batch directory '{batch_path_in_upload}'.")
            shutil.rmtree(batch_path_in_upload)

        # Copy the batch to the scan_upload directory
        try:
            shutil.copytree(batch_path_in_archive, batch_path_in_upload)
        except OSError as e:
            print(f"Failed to copy directory: {str(e)}")
            return

        # Remove .BMP files from the copied directory in the upload directory
        for root, dirs, files in os.walk(batch_path_in_upload):
            for file in files:
                if file.lower().endswith(".bmp"):
                    os.remove(os.path.join(root, file))

        # Create a zip file in the scan_upload directory
        zip_file_path_in_upload = batch_path_in_upload + ".zip"
        with zipfile.ZipFile(
            zip_file_path_in_upload, "w", zipfile.ZIP_DEFLATED
        ) as zipf:
            for root, dirs, files in os.walk(batch_path_in_upload):
                for file in files:
                    file_path = os.path.join(root, file)
                    zipf.write(
                        file_path, os.path.relpath(file_path, batch_path_in_upload)
                    )

        print(
            f"Batch '{batch_name}' zipped successfully to '{zip_file_path_in_upload}'."
        )

        # Optionally, remove the unzipped copy in scan_upload after zipping
        shutil.rmtree(batch_path_in_upload)

    def remove_image_from_batch(
        self, checkFront, checkBack, formFront, formBack, batch_name
    ):
        print("In Remove images...")

        # List of image names to remove, excluding blank fields
        png_image_names = [
            name
            for name in [checkFront, checkBack, formFront, formBack]
            if name.strip()
        ]
        image_names = (
            png_image_names
            + [name.replace(".png", ".BMP") for name in png_image_names]
            + [name.replace(".png", ".bmp") for name in png_image_names]
        )

        print(f"Image names to remove: {image_names}")

        # Directory path for the batch
        batch_path = os.path.join(self.scan_archive, batch_name)
        print(f"Batch directory path: {batch_path}")

        # Check if the batch directory exists
        if os.path.exists(batch_path) and os.path.isdir(batch_path):
            # Iterate over files in the batch directory
            for file_name in os.listdir(batch_path):
                print(f"Found file: {file_name}")

                # Prepare possible file names with different extensions
                possible_file_names = image_names

                print(f"Possible file names: {possible_file_names}")

                # Remove file if it matches any of the specified image names with any extension
                if file_name in possible_file_names:
                    file_path = os.path.join(batch_path, file_name)
                    try:
                        os.remove(file_path)
                        print(f"Removed file: {file_path}")
                    except Exception as e:
                        print(f"Error removing file {file_path}: {e}")
        else:
            print(f"Batch directory {batch_path} does not exist.")

    # Removes a batch directory from the scan_archive directory based on the given batch_id.
    #
    # :param batch_id: The ID of the batch to remove.
    #
    def remove_batch_from_archive(self, batch_id):
        # Convert the batch_id to a string and pad with leading zeros if necessary
        if isinstance(batch_id, int):
            target_batch_id = str(batch_id).zfill(5)
        elif isinstance(batch_id, str):
            target_batch_id = batch_id.zfill(5)
        else:
            raise ValueError("batch_id must be an integer or a string")

        # Iterate over each item in the scan_archive directory
        for item in os.listdir(self.scan_archive):
            # Construct the full path
            full_path = os.path.join(self.scan_archive, item)

            # Check if the item is a directory and matches the batch_id
            if (
                os.path.isdir(full_path)
                and self.extract_batch_number(item) == target_batch_id
            ):
                try:
                    # Remove the directory and its contents
                    shutil.rmtree(full_path)
                    print(f"Removed batch '{target_batch_id}' from archive.")
                    return
                except Exception as e:
                    print(
                        f"Failed to remove batch '{target_batch_id}' from archive: {str(e)}"
                    )
                    return

        print(f"No batch found in archive with ID '{target_batch_id}'.")

    # Return a specific string representing the gift type based on the file name ending.
    #

    def get_gift_type(self, file_name):
        try:
            gift_type_mapping = {
                "_T": "Given thru Church",
                "_C": "Gift Mailed Directly to Catholic Foundation",
                "_SS": "Parish Check through Shared Services",
                "_PC": "Payment received on a parish check",
            }

            gift_type = gift_type_mapping.get(file_name[-2:], "")

            return gift_type

        except Exception as e:
            print(f"Failed to get gift type: {str(e)}")
            return ""

# Allow the user to select the Capital Campaign for a batch.
#

def select_capital_campaigns(oca_config):

    def display_campaign_details(oca_config, campaign_name):
        campaign_dict = oca_config.get_section_dict(campaign_name)

        print(f"\nDetails for campaign: {campaign_name}")
        if campaign_dict:
            for key, value in campaign_dict.items():
                print(f"  {key}: {value}")
        else:
            print("  No details found for this campaign.")

    cap_camp_list = oca_config.get_value("capital_campaign_list")

    print("Capital Campaign List:")
    if cap_camp_list and isinstance(cap_camp_list, list):
        for index, campaign_name in enumerate(cap_camp_list, 1):
            print(f"{index}. {campaign_name}")

        while True:
            try:
                selection = int(input("\nEnter the number of the campaign you want to view (0 to exit): "))
                if selection == 0:
                    print("Exiting campaign view.")
                    return None  # No selection made, exit the function
                elif 1 <= selection <= len(cap_camp_list):
                    selected_campaign = cap_camp_list[selection - 1]
                    #display_campaign_details(oca_config, selected_campaign)
                    return selected_campaign  # Return the selected campaign name
                else:
                    print("Invalid selection. Please try again.")
            except ValueError:
                print("Invalid input. Please enter a number.")
    else:
        print("No capital campaigns found or invalid format.")
        return None  # No campaign list or invalid format

################################## MAIN ####################################

if __name__ == "__main__":
    print("READING TOML...")
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    # Load the parish data.
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )
    scan_utils_obj = ScanUtil(parish_data)

    while True:
        next_available_batch_number = scan_utils_obj.find_first_available_batch_number()
        scan_utils_obj.create_batch_directory(next_available_batch_number, "09-11-2024")
    # print(select_capital_campaigns(oca_config))

    exit(1)

    # Load the parish data.
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )

    scan_utils_obj = ScanUtil(parish_data)

    print(scan_utils_obj.find_directory_by_batch_number(1))

    print(scan_utils_obj.find_directory_by_batch_number("256"))

    scan_utils_obj.zip_batch("batch_00001_12-07-2023-Trans_55-12_CHKS")

    exit(1)
    print(scan_utils_obj.batch_number_exists("256"))
    print(scan_utils_obj.batch_number_exists("257"))

    the_7z_file = scan_utils_obj.compress_image_directory(
        "batch_00123_12-05-2023-Trans_3-98_CC"
    )

    print(f"{the_7z_file} was created successfully.")

    scan_utils_obj.remove_batch_directory(12)
    scan_utils_obj.remove_batch_directory(256)
    scan_utils_obj.remove_batch_directory(257)

    scan_directories = scan_utils_obj.list_batch_directories()

    print(scan_utils_obj.find_first_available_batch_number())
    exit(1)

    scan_utils_obj.convert_bmp_to_png("batch_00123_2023-12-05-Trans_3-98_CC")

    scan_directories = scan_utils_obj.list_batch_directories()

    # Example usage
    the_dir = scan_utils_obj.create_batch_directory("123".zfill(5), "12-05-2023")

    # Example usage:
    date = scan_utils_obj.extract_scan_date(the_dir)
    parish, transmittal = scan_utils_obj.extract_parish_and_transmittal(the_dir)
    batch_type = scan_utils_obj.extract_batch_type(the_dir)

    print(f"Scan Date: {date}")
    print(f"Parish: {parish}")
    print(f"Transmittal: {transmittal}")
    print(f"Batch Type: {batch_type}")
    print(f"Batch ID: {scan_utils_obj.extract_batch_number(the_dir)}")
