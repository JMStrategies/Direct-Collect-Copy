# -----------------------------------------------------------------------------
#  Purpose: This script is process OCA batches. There are four types of
#           batch directories. Credit card, checks, cash and misc batches.
# -----------------------------------------------------------------------------
#  Copyright (C) 2025 Light Castle, LLC. All Rights Reserved.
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
import base64
import csv
import difflib
import ntpath
import os
import os.path
import pprint
import random
import re
import requests
import smtplib
import time
import tomli
import uuid
from datetime import date, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from io import BytesIO
from multiprocessing import Process
from typing import Dict

# Third-party library imports
import cv2
import pandas as pd
from azure.ai.vision.imageanalysis import ImageAnalysisClient
from azure.ai.vision.imageanalysis.models import VisualFeatures
from azure.core.credentials import AzureKeyCredential
from dateutil import parser
from openai import OpenAI
from PIL import Image, ImageEnhance
from pyzbar.pyzbar import decode
from rapidfuzz import process

# Local application imports
from config_reader import TOMLConfig
from donor_utils import DonorData
from mongo_utils import MongoDBDataUtil
from parish_utils import ParishData
from scan_utils import ScanUtil

# These are the image types. Original scan type is how the images
# come off the scanner. The final scan type is what will be uploaded into
# Cascades.
#
original_scan_type = ".bmp"
final_scan_type = ".png"

# Information for scans that will be uploaded to MongoDB.
#
output_columns = [
    "constid",
    "address1",
    "address2",
    "amount",
    "appeal",
    "attrcat",
    "attrcat2",
    "attrcat3",
    "attrdesc",
    "attrdesc2",
    "attrdesc3",
    "batch",
    "batch_id",
    "cc_exp",
    "cc_name",
    "cc_num",
    "cc_type",
    "cc_zip",
    "checkBack",
    "checkFront",
    "chk_date"
    "chk_num",
    "city",
    "cmpgn_id",
    "comments",
    "comments2",
    "comments3",
    "cvv",
    "date_complete",
    "dateReceived",
    "deceased",
    "depositDate",
    "divorced",
    "donor_adds",
    "donor_updated",
    "eft",
    "email",
    "first",
    "formBack",
    "formFront",
    "freq_num",
    "freq_opt",
    "fundid",
    "gfdate",
    "gfpaymeth",
    "gftamt",
    "gftype",
    "impid",
    "in_church",
    "inactive",
    "init_payment",
    "inst_freq",
    "inst_num",
    "language",
    "last",
    "mailingCode",
    "middle",
    "misc1",
    "misc2",
    "misc3",
    "misc4",
    "misc5",
    "month",
    "note",
    "num_day",
    "numberPayments",
    "ocr_chk_amt",
    "ocr_donation_amt",
    "ocr_chk_written_amt",
    "package",
    "parish",
    "payment_method",
    "phone",
    "recordTransNum",
    "remind",
    "review",
    "reviewed",
    "scanDate",
    "sdeceased",
    "start_date",
    "state",
    "suffix",
    "title",
    "transmital",
    "who_edited",
    "will",
    "zip",
]

# Dictionary of U.S. state names mapped to their abbreviations
US_STATES = {
    "Alabama": "AL",
    "Alaska": "AK",
    "Arizona": "AZ",
    "Arkansas": "AR",
    "California": "CA",
    "Colorado": "CO",
    "Connecticut": "CT",
    "Delaware": "DE",
    "Florida": "FL",
    "Georgia": "GA",
    "Hawaii": "HI",
    "Idaho": "ID",
    "Illinois": "IL",
    "Indiana": "IN",
    "Iowa": "IA",
    "Kansas": "KS",
    "Kentucky": "KY",
    "Louisiana": "LA",
    "Maine": "ME",
    "Maryland": "MD",
    "Massachusetts": "MA",
    "Michigan": "MI",
    "Minnesota": "MN",
    "Mississippi": "MS",
    "Missouri": "MO",
    "Montana": "MT",
    "Nebraska": "NE",
    "Nevada": "NV",
    "New Hampshire": "NH",
    "New Jersey": "NJ",
    "New Mexico": "NM",
    "New York": "NY",
    "North Carolina": "NC",
    "North Dakota": "ND",
    "Ohio": "OH",
    "Oklahoma": "OK",
    "Oregon": "OR",
    "Pennsylvania": "PA",
    "Rhode Island": "RI",
    "South Carolina": "SC",
    "South Dakota": "SD",
    "Tennessee": "TN",
    "Texas": "TX",
    "Utah": "UT",
    "Vermont": "VT",
    "Virginia": "VA",
    "Washington": "WA",
    "West Virginia": "WV",
    "Wisconsin": "WI",
    "Wyoming": "WY",
}


def normalize_state(state_name):
    """
    Normalize a U.S. state name to its official abbreviation using fuzzy matching.

    :param state_name: str - The input state name.
    :return: str - The state abbreviation (e.g., "CA") or an empty string if no match is found.
    """
    if not state_name or not isinstance(state_name, str):
        return ""

    # Try exact match first
    state_name = state_name.strip().title()  # Normalize capitalization
    if state_name in US_STATES:
        return US_STATES[state_name]

    # Use fuzzy matching to find the best match
    best_match, score, _ = process.extractOne(state_name, US_STATES.keys())

    return (
        US_STATES[best_match] if score > 80 else ""
    )  # Only accept matches above 80% confidence


# Send exception that occurred.
#
def email_exception(the_exception, the_procedure, the_email_password):
    email_to = "eroot@lclsystems.com"
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = the_email_password

    try:
        email_subject = "process_SOME_batch Exception Notification"

        msg = MIMEMultipart()
        message = "There was an exception in the script " + __file__ + "\n\n"

        # Build email message.
        #
        msg["From"] = email_from
        msg["To"] = email_to
        msg["Cc"] = email_cc
        msg["Subject"] = email_subject

        message = message + "\t" + str(the_exception) + " in " + the_procedure + "\n\n"
        msg.attach(MIMEText(message, "plain"))

        # Connect to the server, send login credentials and send email.
        server = smtplib.SMTP("smtp.gmail.com: 587")
        server.starttls()
        server.login(msg["From"], email_password)
        server.sendmail(
            msg["From"],
            msg["To"].split(",") + msg["Cc"].split(","),
            msg.as_string(),
        )
        server.quit()
        print("Successfully sent email to %s" % (msg["To"]))
        print("Successfully sent email Cc %s" % (msg["Cc"]))
        print()

        return True

    except Exception as e:
        print(e)
        print("Exception in sending email.")
        return False


# Add the batch to Trello.
#


def email_trello(batch_id, number_of_donation_records, scan_utils, the_email_password):
    def extract_info(input_string):
        pattern = r"batch_(\d+)_\d{2}-\d{2}-\d{4}-(.*)"
        match = re.match(pattern, input_string)
        if match:
            return f"{match.group(1)}_{match.group(2)}"
        else:
            return None

    def extract_pc_or_ss(input_string):
        try:
            parts = input_string.split("_")
            batch_type = parts[-1]

            if batch_type == "SS":
                return "#Payment_Request"
            elif batch_type == "PC":
                return "#Parish_Check"
            else:
                return ""

        except Exception as e:
            print(f"Exception {e} occurred.")
            return ""

    email_to = "eroot+fhr2v49w3iewgvlmrol7@boards.trello.com"
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = the_email_password

    try:
        batch_id = extract_info(batch_id)

        if not batch_id:
            return False

        batch_type = scan_utils.extract_batch_type(batch_id)
        tag_2 = extract_pc_or_ss(batch_id)

        if batch_type == "CHKS":
            tag_1 = "#Checks"
        elif batch_type == "PL":
            tag_1 = "#Pledge"
        elif batch_type == "CC":
            tag_1 = "#Credit_Card"
        elif batch_type == "CASH":
            tag_1 = "#Cash"
        else:
            tag_1 = ""

        email_subject = f"{batch_id} - {number_of_donation_records} don {tag_1} {tag_2}"

        msg = MIMEMultipart()

        # Check if the number of donation records is 0
        if number_of_donation_records == 0:
            # Only include a warning message
            message = f"Warning: No donation records were uploaded for batch {batch_id}.\nPlease verify the images are named correctly start with zzz for example and there are images in the scan directory."
        else:
            # Standard message for non-zero records
            message = f"OCA batch {batch_id} has been uploaded with {number_of_donation_records} records to Cascades.\n"
            if batch_id:
                message += f"\nBatch uploaded to Cascades is: \n\n\t{batch_id}\n"

        # Build email message.
        msg["From"] = email_from
        msg["To"] = email_to
        msg["Cc"] = email_cc
        msg["Subject"] = email_subject
        message += "\n"
        msg.attach(MIMEText(message, "plain"))

        # Connect to the server, send login credentials and send email.
        server = smtplib.SMTP("smtp.gmail.com: 587")
        server.starttls()
        server.login(msg["From"], email_password)
        server.sendmail(
            msg["From"],
            msg["To"].split(",") + msg["Cc"].split(","),
            msg.as_string(),
        )
        server.quit()
        print(f"{batch_id} successfully added to Trello board.")

        return True

    except Exception as e:
        print("Exception in sending email.")
        email_exception(e, "def email_trello", the_email_password)
        return False


# Notify by email what has been downloaded.
#


def email_message(batch_id, number_of_donation_records, the_email_password):
    email_to = (
        "eroot@lclsystems.com, ebroennle@directoneinc.com, jeisenberg@directoneinc.com"
    )
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = the_email_password

    try:
        email_subject = "OCA Batch Upload Notification"

        msg = MIMEMultipart()

        # Check if the number of donation records is 0
        if number_of_donation_records == 0:
            # Only include a warning message
            message = f"Warning: No donation records were uploaded for batch {batch_id}.\nPlease verify the images are named correctly start with zzz for example and there are images in the scan directory."
        else:
            # Standard message for non-zero records
            message = f"OCA batch {batch_id} has been uploaded with {number_of_donation_records} records to Cascades.\n"
            if batch_id:
                message += f"\nBatch uploaded to Cascades is: \n\n\t{batch_id}\n"

        # Build email message.
        msg["From"] = email_from
        msg["To"] = email_to
        msg["Cc"] = email_cc
        msg["Subject"] = email_subject
        message += "\n"
        msg.attach(MIMEText(message, "plain"))

        # Connect to the server, send login credentials and send email.
        server = smtplib.SMTP("smtp.gmail.com: 587")
        server.starttls()
        server.login(msg["From"], email_password)
        server.sendmail(
            msg["From"],
            msg["To"].split(",") + msg["Cc"].split(","),
            msg.as_string(),
        )
        server.quit()
        print("Successfully sent email to %s" % (msg["To"]))
        print("Successfully sent email Cc %s" % (msg["Cc"]))
        print()

        return True

    except Exception as e:
        print("Exception in sending email.")
        email_exception(e, "def email_message", the_email_password)
        return False


# Convert an image to a simple B&W format to allow barcode to be read.
#


def convert_to_bw_for_bar_code(
    image_file, threshold_val=49, max_val=255, thresh_type=cv2.THRESH_BINARY
):
    # Load the image from file
    image = cv2.imread(image_file, cv2.IMREAD_GRAYSCALE)

    # Check if the image was successfully loaded
    if image is None:
        print(f"Failed to load image at {image_file}")
        return None

    # Convert the image to binary
    _, thresholded_image = cv2.threshold(image, threshold_val, max_val, thresh_type)

    # Encode the binary image to a base64 string
    _, buffer = cv2.imencode(".png", thresholded_image)
    base64_str = base64.b64encode(buffer).decode("utf-8")

    return base64_str


# Read the bar code from a file.
#
# This function has been modified to allow for the barcode to be read
# from a special .png file that is created to make the forms black and white.
# To revert this back to the original function which will read the barcode
# from the unaltered image just change the if True to False
#
def read_bar_code(image_file, use_new_way=True):
    try:
        if use_new_way:
            # Get the base64 string of the B&W image
            bar_code_base64 = convert_to_bw_for_bar_code(image_file)
            if not bar_code_base64:
                return ""

            # Decode the base64 string back to an image
            bar_code_data = base64.b64decode(bar_code_base64)
            bar_code_image = Image.open(BytesIO(bar_code_data))
        else:
            bar_code_image = Image.open(image_file)

        # Decode the barcode
        result = decode(bar_code_image)

        bar_code = ""
        for r in result:
            bar_code_type = str(r.type)

            # Only want CODE39 barcode skip QR and other barcode types.
            if bar_code_type == "CODE39" and bar_code == "":
                bar_code = r.data.decode("utf-8")

        return bar_code

    except Exception as e:
        print(f"Exception {e} occurred when reading the bar code.")
        return ""


# Allow to a seperator to describe what phase of processing we are in.
#
def print_phase_separator(phase):
    print()
    print("=" * 80)
    print(f"{phase}")
    print("=" * 80)
    print("")


# Get the date we are processing.
#
def get_todays_date():
    today = date.today()
    new_format = today.strftime("%m-%d-%Y")
    return new_format


# See if an image number is even.
#
def is_even(image_number):
    try:
        return (image_number % 2) == 0

    except Exception as e:
        print(e)
        return False


def is_odd(image_number):
    try:
        return (image_number % 2) != 0

    except Exception as e:
        print(e)
        return False


# Get the image number from the scanned file name.
#
def get_image_number(the_image):
    try:
        base_image_name = ntpath.basename(the_image)
        base_image_name = base_image_name.replace("zzz", "")
        base_image_name = base_image_name.replace("_A", "")
        base_image_name = base_image_name.replace("_B", "")
        base_image_name = base_image_name.replace(final_scan_type, "")

        # Make sure we only have numbers left.
        #
        if base_image_name.isdecimal():
            return int(base_image_name)
        else:
            print(f"Image name not in correct format {the_image}")
            return -1

    except Exception as e:
        print(
            f"A problem has occurred from trying to get the image number from {the_image}!: {e}"
        )
        exit(1)


# Get the next scan names based on an image number.
#
def get_next_images_names(image_number):
    try:
        next_image_number = str(image_number + 1)
        next_image_name_front = (
            "zzz" + next_image_number.zfill(4) + "_A" + final_scan_type
        )
        next_image_name_back = (
            "zzz" + next_image_number.zfill(4) + "_B" + final_scan_type
        )
        return (next_image_name_front, next_image_name_back)

    except Exception as e:
        print(f"A problem has occurred generating next image names!: {e}")
        return ("", "")


# Return the check number from the dictionary if there is one. Return
# an empty string if there isn't a check number.
#
def get_check_number(form_dictionary, key):
    try:
        return form_dictionary[key]
    except KeyError:
        return ""


# See if the package code is valid.
#
def is_valid_package_code(package_code, valid_package_codes):
    # Determine if the second parameter is a dictionary or a list
    if isinstance(valid_package_codes, dict):
        valid_values = valid_package_codes.get("valid", [])
    elif isinstance(valid_package_codes, list):
        valid_values = valid_package_codes
    else:
        raise ValueError("valid_package_codes must be a dictionary or a list.")

    # Check if the package code is valid
    if package_code in valid_values or "CAP" in package_code:
        return True
    else:
        print(f"Invalid package code |{package_code}|")
        return False


# This routine will read in a file that is generated by the check scanner.
# This file contains the check number from the Magnetic ink character recognition (MICR) at the bottom of the check.
#
# This file has the following Format:
#
# "date and time of the scan", "image file", "check number information"
#
# For example:
# "12/6/2021 10:50:45 AM","P:\SOME Processing\Scan\batch_0080_12-06-2021_chks\zzz0002_A.bmp","@@@@@@@@@@@@@@@@@@0009@0000660@09@0@0004"
# "12/6/2021 10:50:45 AM","P:\SOME Processing\Scan\batch_0080_12-06-2021_chks\zzz0002_B.bmp","@@@@@@@@@@@@@@@@@@0009@0000660@09@0@0004"
# "12/6/2021 10:50:45 AM","P:\SOME Processing\Scan\batch_0080_12-06-2021_chks\zzz0003_A.bmp",":051400549:5111100151<01125"
# "12/6/2021 10:50:45 AM","P:\SOME Processing\Scan\batch_0080_12-06-2021_chks\zzz0003_B.bmp",":051400549:5111100151<01125"
#
# In this routine we adjust from Scan to Process and from .bmp to .png.
#
# The MICR code will be extracted when the check is scanned.
#
# If there was no MICR found the string will look like:
#
# "@@@@@@@@@@@@@@@@@@0009@0000660@09@0@0004"
#
# If one was found it will look like:
#
# ":999999999:9999999999<01125"  <- Check at end after <
# ":999999999:0616=9999999999<001" <- Check between : and =
# "<00003640<:999999999:9999999999<" <- Check at beginning between first two < <
#
def read_check_numbers(batch: str) -> Dict[str, str]:
    chk_file = os.path.join(batch, "MICR Log.csv")
    check_number_dict = {}

    # Extract check number from MICR string and store in dictionary.
    #
    def get_check_number(chk_info: str, image_name: str) -> bool:
        try:
            # Skip invalid input
            if not chk_info or chk_info.startswith("@"):
                return False

            # Handle different MICR string formats
            if chk_info.startswith(":") and chk_info.endswith("<"):
                segments = chk_info.split("<")
                results = [
                    seg.split(":")[-1] for seg in segments if seg.startswith(":")
                ]
                if results:
                    check_number_dict[image_name] = results[0]
                    return True

            if "=" in chk_info:
                chk_num_parts = chk_info.split(":")
                if len(chk_num_parts) >= 3:
                    final_chk_num_parts = chk_num_parts[2].split("=")
                    check_number_dict[image_name] = final_chk_num_parts[0]
                    return True

            if chk_info.startswith(":"):
                less_count = chk_info.count("<")
                if less_count == 1:
                    chk_num_parts = chk_info.split("<")
                    if len(chk_num_parts) > 1:
                        check_number_dict[image_name] = chk_num_parts[1]
                        return True
                elif less_count in (2, 3):
                    chk_num_parts = chk_info.split("<")
                    if len(chk_num_parts) > 2:
                        check_number_dict[image_name] = chk_num_parts[2]
                        return True

            if chk_info.startswith("<"):
                chk_num_parts = chk_info.split("<")
                if len(chk_num_parts) > 1:
                    check_number_dict[image_name] = chk_num_parts[1]
                    return True

            return False

        except Exception as e:
            print(f"Error parsing check info: {e}")
            print(f"Image: {image_name} | Check Info: {chk_info}")
            return False

    # Clean and standardize a line from the MICR log.
    #
    def clean_line(line: str) -> str:
        return (
            line.strip()
            .replace('"', "")
            .replace("Scan", "Process")
            .replace(".bmp", ".png")
        )

    # Main processing of MICR log.
    #
    try:
        if not os.path.exists(chk_file):
            print(f"MICR log file not found: {chk_file}")
            return {}

        with open(chk_file, newline="") as f:
            reader = csv.reader(f)
            for row in reader:
                if not row:
                    continue

                line = clean_line(",".join(row))
                if "_A." not in line:
                    continue

                parts = line.split(",")
                if len(parts) >= 3:
                    image_name = os.path.basename(parts[1])
                    get_check_number(parts[2], image_name)

    except Exception as e:
        print(f"Error reading MICR log: {e}")
        return {}

    if check_number_dict:
        print(f"Extracted {len(check_number_dict)} check numbers")
        # print(f"Check numbers: {check_number_dict}")

    return check_number_dict


# Create an empty record for the dataframe.
#
def initialize_row(
    batch_name,
    batch_number,
    scan_date,
    current_appeal,
    batch_parish,
    batch_transmittal,
    parish_name,
    type_of_gift,
):
    # Set a few of the values we can set now that will be needed for
    # each batch.
    return {
        "constid": "",
        "address1": "",
        "address2": "",
        "amount": "0.0",
        "appeal": current_appeal,
        "attrcat": "",
        "attrcat2": "",
        "attrcat3": "",
        "attrdesc": type_of_gift,
        "attrdesc2": "",
        "attrdesc3": "",
        "batch": batch_number,
        "batch_id": batch_name,
        "cc_exp": "",
        "cc_name": "",
        "cc_num": "",
        "cc_type": "",
        "cc_zip": "",
        "checkBack": "",
        "checkFront": "",
        "chk_date": "",
        "chk_num": "",
        "city": "",
        "cmpgn_id": "Annual Campaign",
        "comments": "",
        "comments2": "",
        "comments3": "",
        "cvv": "",
        "date_complete": "",
        "dateReceived": "",
        "deceased": "",
        "depositDate": "",
        "divorced": "",
        "donor_adds": "",
        "donor_updated": "",
        "eft": "",
        "email": "",
        "first": "",
        "formBack": "",
        "formFront": "",
        "freq_num": "",
        "freq_opt": "",
        "fundid": "",
        "gfdate": "",
        "gfpaymeth": "",
        "gftamt": "0.0",
        "gftype": f"{type_of_gift}",
        "impid": "",
        "in_church": "",
        "inactive": "",
        "init_payment": "",
        "inst_freq": "",
        "inst_num": "1",
        "language": "",
        "last": "",
        "mailingCode": "",
        "middle": "",
        "misc1": "",
        "misc2": "",
        "misc3": "",
        "misc4": "",
        "misc5": "",
        "month": "",
        "note": "",
        "num_day": "",
        "numberPayments": "",
        "ocr_chk_amt": "",
        "ocr_donation_amt": "",
        "ocr_chk_written_amt": "",
        "package": "",
        "parish": "",
        "payment_method": "",
        "phone": "",
        "recordTransNum": "",
        "remind": "",
        "review": "",
        "reviewed": "false",
        "scanDate": scan_date,
        "sdeceased": "",
        "start_date": "",
        "state": "",
        "suffix": "",
        "title": "",
        "transmital": batch_transmittal,
        "who_edited": "",
        "will": "",
        "zip": "",
        "gift_id_parish": "",
    }


#######

# Helper function to check ids to see if we found someone.
#
def best_donor_id_match(
    check_id, phone_id, email_id, name_address_on_check, master_donor_data_obj
):
    check_id = check_id.strip()
    phone_id = phone_id.strip()
    email_id = email_id.strip()

    if check_id == "" and phone_id == "" and email_id == "":
        return "UNKNOWN", "No donor id was matched for check, phone, or email"

    donor_cache = {}

    def get_donor_info_cached(donor_id):
        if donor_id not in donor_cache:
            donor_cache[donor_id] = master_donor_data_obj.get_donor_info(donor_id)
        return donor_cache[donor_id]

    if check_id == phone_id == email_id:
        donor_found, donor_info = get_donor_info_cached(check_id)
        if not donor_found:
            return (
                "UNKNOWN",
                "No donor id was matched for check, phone, or email",
            )

        if donor_info["last"].lower() not in name_address_on_check.lower():
            return (
                check_id,
                f"Check, phone, and email ids match but last name {donor_info['last']} is NOT on check",
            )
        return (
            check_id,
            f"Check, phone, and email match and last name {donor_info['last']} is ON the check",
        )

    if check_id:
        if check_id == phone_id or check_id == email_id:
            donor_found, donor_info = get_donor_info_cached(check_id)
            if (
                donor_found
                and donor_info["last"].lower() in name_address_on_check.lower()
            ):
                matched_type = "phone" if check_id == phone_id else "email"
                return (
                    check_id,
                    f"Check and {matched_type} ids found and last name {donor_info['last']} is ON the check",
                )
        else:
            donor_found, donor_info = get_donor_info_cached(check_id)
            if donor_found:
                # Handle the case where phone_id matches but check_id name isn't on the check
                if donor_info["last"].lower() not in name_address_on_check.lower():
                    if phone_id:
                        (
                            donor_found_phone,
                            donor_info_phone,
                        ) = get_donor_info_cached(phone_id)
                        if (
                            donor_found_phone
                            and donor_info_phone["last"].lower()
                            in name_address_on_check.lower()
                        ):
                            return (
                                phone_id,
                                f"Phone id matched and last name {donor_info_phone['last']} is ON the check",
                            )
                    # Handle the case where email_id matches but check_id name isn't on the check
                    if email_id:
                        (
                            donor_found_email,
                            donor_info_email,
                        ) = get_donor_info_cached(email_id)
                        if (
                            donor_found_email
                            and donor_info_email["last"].lower()
                            in name_address_on_check.lower()
                        ):
                            return (
                                email_id,
                                f"Email id matched and last name {donor_info_email['last']} is ON the check",
                            )
                # return ("UNKNOWN", f"Check id found but last name {donor_info['last']} is NOT on the check")

    if phone_id and phone_id == email_id:
        donor_found, donor_info = get_donor_info_cached(phone_id)
        if donor_found and donor_info["last"].lower() in name_address_on_check.lower():
            return (
                phone_id,
                f"Phone and email ids found and last name {donor_info['last']} is ON the check",
            )

    for donor_id, id_type in [
        (check_id, "Check"),
        (email_id, "Email"),
        (phone_id, "Phone"),
    ]:
        if donor_id:
            donor_found, donor_info = get_donor_info_cached(donor_id)
            if donor_found:
                if donor_info["last"].lower() in name_address_on_check.lower():
                    return (
                        donor_id,
                        f"{id_type} id found and last name {donor_info['last']} is ON the check",
                    )
                else:
                    return (
                        "UNKNOWN",
                        f"{id_type} id found but last name {donor_info['last']} is NOT on the check",
                    )

    return "UNKNOWN", "No donor id matched"


# Get the package code from a string.
#
def get_package_code(input_string):
    try:
        if not input_string:
            return ""

        # Remove everything to the right of the leftmost '-'
        if "-" in input_string:
            input_string = input_string.split("-")[0]

        # Strip spaces and return the result
        return input_string.strip().upper()

    except Exception as e:
        print(f"Exception during get_package_code: {e}")
        return ""

# Get the gift id and parish id from the string in the form 00001-XXX-XXXXXXXXXXYY.
#

def extract_gift_id_and_parish(input_string):
    """
    Extracts:
      - gift_id (format: 00001-XXX-XXXXXXXXXX)
      - gift_id_parish (exactly 2 digits immediately after gift_id)

    Returns (gift_id, gift_id_parish).
    If not found, returns ("", "").
    """
    pattern = r"(00001-\d{3}-\d{10})(\d{2})?"

    match = re.search(pattern, input_string)
    if match:
        gift_id = match.group(1)
        gift_id_parish = match.group(2) if match.group(2) else ""
        return gift_id, gift_id_parish
    return "", ""

# Get the gift id from the string in the form 00001-XXX-XXXXXXXXXX.
#


def old_extract_gift_id(input_string):
    # Define the regex pattern to match 00001-XXX-XXXXXXXXXX (where XXX is any 3-digit number)
    pattern = r"(00001-\d{3}-\d{10})"

    # Search for the pattern
    match = re.search(pattern, input_string)

    # Return the matched string or an empty string if no match is found
    return match.group(1) if match else ""


def get_all_prompts(toml_path: str) -> Dict[str, str]:
    """
    Reads a TOML file and returns all prompt templates as a dictionary.

    Args:
        toml_path: Path to the TOML file containing the prompts

    Returns:
        Dictionary with prompt names as keys and prompt text as values

    Raises:
        FileNotFoundError: If the TOML file does not exist
        KeyError: If the TOML file does not contain a 'prompts' section
    """
    if not os.path.exists(toml_path):
        raise FileNotFoundError(f"TOML file not found at {toml_path}")

    with open(toml_path, "rb") as f:
        data = tomli.load(f)

    if "prompts" not in data:
        raise KeyError("The TOML file does not contain a 'prompts' section")

    return data["prompts"]


# Pulls results into a dictionary.
#
def retrieve_data(extraction_results):
    result_dict = {}

    for line in extraction_results.splitlines():
        line = line.strip()
        if not line or "::" not in line:
            continue

        key, value = line.split("::", 1)  # Split on first occurrence only
        result_dict[key.strip().lower()] = value.strip()

    return result_dict


def encode_image_to_base64(image_path):
    """Encode an image file to base64."""
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode("utf-8")


# Use Cleaude AI to extract data from image.
#


def extract_data_from_image(
    image_path=None,
    base64_image=None,
    prompt=None,
    api_key=None,
    max_retries=7,
    initial_backoff=2,
    max_backoff=64,
):
    # Validate input parameters
    if image_path is None and base64_image is None:
        raise ValueError("Either image_path or base64_image must be provided")

    if image_path is not None and base64_image is not None:
        raise ValueError("Provide either image_path or base64_image, not both")

    if prompt is None:
        raise ValueError("Prompt cannot be None")

    if api_key is None:
        raise ValueError("API key cannot be None")

    # Get the base64 image data
    if image_path is not None:
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image file not found: {image_path}")
        base64_data = encode_image_to_base64(image_path)
    else:
        # Handle data URL format if present
        if base64_image.startswith("data:image"):
            base64_data = (
                base64_image.split(",")[1] if "," in base64_image else base64_image
            )
        else:
            base64_data = base64_image

    # Prepare the API request
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    ai_model = "claude-3-7-sonnet-20250219"

    # Construct the message with the image
    data = {
        "model": ai_model,
        "max_tokens": 1024,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": base64_data,
                        },
                    },
                ],
            }
        ],
    }

    # Retry logic with exponential backoff
    retry_count = 0
    backoff = initial_backoff

    # Default empty result in case of persistent failure
    empty_result = {}

    while retry_count < max_retries:
        try:
            # Make the API request
            response = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=data,
                timeout=90,  # Increased timeout from 60 to 90 seconds
            )

            # Process the response
            if response.status_code == 200:
                response_data = response.json()
                extracted_data = retrieve_data(response_data["content"][0]["text"])
                print(f"Successfully extracted data on attempt {retry_count + 1}")
                return extracted_data

            # Handle overloaded error (529) with specific strategy
            elif response.status_code == 529:
                retry_count += 1

                error_details = {}
                try:
                    error_details = response.json()
                except:
                    pass

                # Check if we should retry
                if retry_count < max_retries:
                    # More aggressive backoff for overloaded errors
                    # Use a higher multiplier (3x instead of 2x)
                    overload_multiplier = 3
                    jitter = random.uniform(0.9, 1.3)  # More jitter
                    sleep_time = backoff * jitter * overload_multiplier

                    print(
                        f"Server overloaded (529) on attempt {retry_count}. "
                        f"Error details: {error_details}. "
                        f"Waiting {sleep_time:.2f} seconds before retry..."
                    )

                    time.sleep(sleep_time)

                    # Increase backoff for next attempt
                    backoff = min(backoff * overload_multiplier, max_backoff)
                else:
                    print(
                        f"All {max_retries} retry attempts failed with overloaded error (529). "
                        f"Error details: {error_details}"
                    )
                    return empty_result

            # Handle rate limiting (429) or server errors (5xx)
            elif response.status_code in [429, 500, 502, 503, 504]:
                retry_count += 1

                if retry_count < max_retries:
                    # Calculate backoff time with jitter
                    jitter = random.uniform(0.8, 1.2)
                    sleep_time = backoff * jitter

                    print(
                        f"Attempt {retry_count} failed with status {response.status_code}. "
                        f"Retrying in {sleep_time:.2f} seconds..."
                    )

                    time.sleep(sleep_time)

                    # Increase backoff for next attempt (exponential backoff)
                    backoff = min(backoff * 2, max_backoff)
                else:
                    print(
                        f"All {max_retries} retry attempts failed with status {response.status_code}"
                    )
                    print(f"Error details: {response.text}")
                    return empty_result

            # Handle other errors (non-retryable)
            else:
                print(f"Error: {response.status_code}, {response.text}")
                return empty_result

        except requests.exceptions.RequestException as e:
            # Handle network errors
            retry_count += 1

            if retry_count < max_retries:
                # Calculate backoff time with jitter
                jitter = random.uniform(0.8, 1.2)
                sleep_time = backoff * jitter

                print(
                    f"Attempt {retry_count} failed with exception: {str(e)}. "
                    f"Retrying in {sleep_time:.2f} seconds..."
                )

                time.sleep(sleep_time)

                # Increase backoff for next attempt
                backoff = min(backoff * 2, max_backoff)
            else:
                print(
                    f"All {max_retries} retry attempts failed with exception: {str(e)}"
                )
                return empty_result

    # This should not be reached but as a fallback
    return empty_result


def map_frequency(code):
    frequency_mapping = {
        "M": "Monthly",
        "Q": "Quarterly",
        "S": "Semiannually",
        "A": "Annually",
    }
    return frequency_mapping.get(code, "")


def normalize_phone(phone):
    # Remove all non-numeric characters
    digits = re.sub(r"\D", "", phone)

    # Ensure it has exactly 10 digits (valid US phone number)
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"

    return ""


def normalize_zip(zip_str):
    """
    Normalize a string to a valid 5-digit or 9-digit zip code.
    Returns an empty string if the input doesn't match these formats.
    Preserves the hyphen in 12345-1234 format for 9-digit zips.
    Uses zfill to preserve leading zeros.

    Args:
        zip_str (str): Input string containing a potential zip code

    Returns:
        str: Normalized 5-digit or 9-digit zip code, or empty string if invalid
    """
    # Handle None or empty input
    if not zip_str:
        return ""

    # Convert to string and remove whitespace
    zip_str = str(zip_str).strip()

    # Check for ZIP+4 format with hyphen (12345-1234)
    if "-" in zip_str:
        parts = zip_str.split("-")
        if len(parts) == 2:
            prefix = "".join(c for c in parts[0] if c.isdigit())
            suffix = "".join(c for c in parts[1] if c.isdigit())

            # Use zfill to ensure 5 and 4 digits with leading zeros
            if (
                len(prefix) <= 5
                and len(suffix) <= 4
                and len(prefix) > 0
                and len(suffix) > 0
            ):
                return f"{prefix.zfill(5)}-{suffix.zfill(4)}"

    # Extract all digits
    digits = "".join(c for c in zip_str if c.isdigit())

    # Return empty if no digits found
    if not digits:
        return ""

    # Check for valid 5-digit zip
    if len(digits) <= 5:
        return digits.zfill(5)

    # Check for valid 9-digit zip (ZIP+4) and format with hyphen
    elif len(digits) <= 9:
        # If we have 6-8 digits, pad to 9 digits then format
        padded = digits.zfill(9)
        return f"{padded[:5]}-{padded[5:]}"

    # Handle case where we have extra digits
    else:
        # Use the first 9 digits and format as ZIP+4
        return f"{digits[:5]}-{digits[5:9]}"


def normalize_email(email):
    email = email.strip().lower()  # Trim spaces and convert to lowercase

    # Email validation regex pattern
    email_pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"

    # Check if it's a valid email format
    if re.match(email_pattern, email):
        return email

    return ""


# This will update the new row from the donor data, but will keep new data we
# have extracted from the forms.
#
def update_new_row(new_row, donor_info, master_donor_data_obj):
    print(f"\n|{donor_info}|\n")

    # Update fields from master_donor_data_obj
    new_row["fundid"] = master_donor_data_obj.get_last_gift_id(new_row["constid"])
    new_row["parish"] = master_donor_data_obj.get_parish_membership_by_constid(
        new_row["constid"]
    )

    # Direct field assignments
    new_row["first"] = donor_info["first"]
    new_row["middle"] = donor_info["middle"]
    new_row["last"] = donor_info["last"]
    new_row["title"] = donor_info["title"]
    new_row["deceased"] = donor_info["deceased"]
    new_row["inactive"] = donor_info["inactive"]
    new_row["sdeceased"] = donor_info["sdeceased"]
    new_row["suffix"] = donor_info["suffix"]
    new_row["email"] = donor_info["email"]
    new_row["phone"] = donor_info["phone"]

    # Only update if the field is blank
    for field in ["address1", "city", "state", "zip", "language"]:
        if not new_row.get(field, "").strip():
            new_row[field] = donor_info[field]

    return new_row


def create_form_dict():
    return {
        "form_donor_id": "",
        "form_email": "",
        "form_phone": "",
        "form_new_address": "",
        "form_new_city": "",
        "form_new_state": "",
        "form_new_zip": "",
        "form_total_pledge": "",
        "form_first_payment": "",
        "form_balance_due": "",
        "form_language": "",
        "form_num_payments": "",
        "form_check_number": "",
        "chk_date": "",
        "form_check_amount": "",
        "form_check_name_address_info": "",
        "form_package_code": "",
        "form_name_address": "",
        "form_parish": "",
        "form_first": "",
        "form_last": "",
        "frequency": "",
        "gift_id": "",
        "duration": "",
        "parish_name": "",
        "cc_num": "",
        "exp_date": "",
        "cc_type": "",
        "title": "",
    }


def normalize_dollar_amount(amount_str):
    if not amount_str:
        return "0.0"

    # Keep only digits and decimal points
    normalized = "".join(c for c in str(amount_str) if c.isdigit() or c == ".")

    # Handle case with multiple decimal points
    parts = normalized.split(".")
    if len(parts) > 2:
        normalized = parts[0] + "." + "".join(parts[1:])

    try:
        return str(float(normalized))
    except (ValueError, TypeError):
        return "0.0"


# Based on what is on the form this will determine the pledge, initial payment and
# number of payments based on what was extracted.
#
def determine_payment_info(data_dict):
    """
    Process a dictionary containing payment information to determine:
    - total pledge amount
    - first payment amount
    - number of payments

    This function handles missing values and calculates missing information
    based on what's available. The number of payments represents the REMAINING
    number of payments, not the total.

    Args:
        data_dict (dict): Dictionary containing payment information

    Returns:
        tuple: (total_pledge, first_payment, num_payments) as strings formatted with 2 decimal places
    """

    pprint.pprint(data_dict)

    def normalize_amount(amount_str):
        if not amount_str:
            return None

        # Keep only digits and decimal points
        normalized = "".join(c for c in str(amount_str) if c.isdigit() or c == ".")

        # Handle case with multiple decimal points
        parts = normalized.split(".")
        if len(parts) > 2:
            normalized = parts[0] + "." + "".join(parts[1:])

        try:
            return float(normalized)
        except (ValueError, TypeError):
            return None

    # Initialize values to 0.0
    total_pledge = 0.0
    first_payment = 0.0
    remaining_payments = 0  # This represents REMAINING payments, not total

    # Track if form_num_payments was explicitly set in the input
    num_payments_explicitly_set = False

    # Step 1: Extract available values from the dictionary

    # Get the total pledge if available
    if "form_total_pledge" in data_dict and data_dict["form_total_pledge"]:
        normalized = normalize_amount(data_dict["form_total_pledge"])
        if normalized is not None:
            total_pledge = normalized

    # Extract both check amount and first payment
    amount = 0.0
    if "form_check_amount" in data_dict and data_dict["form_check_amount"]:
        normalized = normalize_amount(data_dict["form_check_amount"])
        if normalized is not None:
            amount = normalized
            first_payment = amount  # Initially use amount as first payment

    first_payment_value = 0.0
    if "form_first_payment" in data_dict and data_dict["form_first_payment"]:
        normalized = normalize_amount(data_dict["form_first_payment"])
        if normalized is not None:
            first_payment_value = normalized
            # Only use first_payment if amount is not available
            if first_payment == 0.0:
                first_payment = first_payment_value

    # Get REMAINING number of payments if available
    if "form_num_payments" in data_dict and data_dict["form_num_payments"]:
        try:
            # For num_payments, extract only digits and convert to int
            normalized = "".join(
                c for c in str(data_dict["form_num_payments"]) if c.isdigit()
            )
            if normalized:
                remaining_payments = int(normalized)
                num_payments_explicitly_set = (
                    True  # Mark that this value was explicitly set
                )
        except (ValueError, TypeError):
            pass

    # Get balance due if available
    balance_due = 0.0
    if "form_balance_due" in data_dict and data_dict["form_balance_due"]:
        normalized = normalize_amount(data_dict["form_balance_due"])
        if normalized is not None:
            balance_due = normalized

    # Step 2: Try different approaches to calculate missing values

    # Store potential solutions to pick the most reasonable one
    potential_solutions = []

    # Approach 1: Using balance due and first payment
    # Since num_payments is remaining payments, balance_due = remaining_payments * payment_amount
    if balance_due > 0.0:
        if first_payment > 0.0 or amount > 0.0:
            payment_amount = first_payment if first_payment > 0.0 else amount

            # Calculate remaining payments from balance due
            est_remaining = round(balance_due / payment_amount)

            # Total pledge = first payment + balance due
            calc_total = payment_amount + balance_due

            potential_solutions.append(
                {
                    "total_pledge": calc_total,
                    "first_payment": payment_amount,
                    "remaining_payments": est_remaining
                    if not num_payments_explicitly_set
                    else remaining_payments,
                    "confidence": 1.0
                    if abs(balance_due - (est_remaining * payment_amount)) < 0.01
                    else 0.9,
                }
            )

    # Approach 2: If we have remaining payments and balance due
    if remaining_payments > 0 and balance_due > 0.0:
        # Calculate payment amount from balance due and remaining payments
        payment_amount = balance_due / remaining_payments

        # Calculate total pledge using this payment amount plus the first payment
        if first_payment > 0.0 or amount > 0.0:
            used_payment = first_payment if first_payment > 0.0 else amount
            calc_total = used_payment + balance_due

            potential_solutions.append(
                {
                    "total_pledge": calc_total,
                    "first_payment": used_payment,
                    "remaining_payments": remaining_payments,  # Already using explicitly set value
                    "confidence": 0.95,
                }
            )
        else:
            # If we don't have first payment, assume payment_amount is the same for all payments
            calc_total = payment_amount * (
                remaining_payments + 1
            )  # +1 for the first payment

            potential_solutions.append(
                {
                    "total_pledge": calc_total,
                    "first_payment": payment_amount,
                    "remaining_payments": remaining_payments,  # Already using explicitly set value
                    "confidence": 0.85,
                }
            )

    # Approach 3: If we have total pledge, first payment, and no remaining payments or balance
    if (
        total_pledge > 0.0
        and (first_payment > 0.0 or amount > 0.0)
        and remaining_payments == 0
        and balance_due == 0.0
    ):
        payment_amount = first_payment if first_payment > 0.0 else amount

        # If total pledge = first payment, it's just 1 payment total
        if abs(total_pledge - payment_amount) < 0.01:
            potential_solutions.append(
                {
                    "total_pledge": payment_amount,
                    "first_payment": payment_amount,
                    "remaining_payments": 1,  # Return 1 as the number of payments
                    "confidence": 1.0,
                }
            )
        else:
            # Calculate remaining payments assuming equal payment amounts
            est_remaining = round((total_pledge - payment_amount) / payment_amount)

            potential_solutions.append(
                {
                    "total_pledge": total_pledge,
                    "first_payment": payment_amount,
                    "remaining_payments": est_remaining
                    if not num_payments_explicitly_set
                    else remaining_payments,
                    "confidence": 0.8 if est_remaining > 0 else 0.5,
                }
            )

    # Approach 4: Using check amount with total pledge
    if amount > 0.0 and total_pledge > 0.0:
        # If total pledge equals check amount, it's a single payment (return 1)
        if abs(total_pledge - amount) < 0.01:
            potential_solutions.append(
                {
                    "total_pledge": amount,
                    "first_payment": amount,
                    "remaining_payments": 1,  # Return 1 as the number of payments
                    "confidence": 0.9,
                }
            )
        else:
            # Calculate total number of payments
            total_payments = round(total_pledge / amount)

            # Remaining payments is total - 1 (first payment)
            est_remaining = total_payments - 1

            if est_remaining >= 0:
                potential_solutions.append(
                    {
                        "total_pledge": amount
                        * total_payments,  # Recalculated for consistency
                        "first_payment": amount,
                        "remaining_payments": est_remaining
                        if not num_payments_explicitly_set
                        else remaining_payments,
                        "confidence": 0.7,
                    }
                )

    # Step 3: Choose the best solution based on confidence
    if potential_solutions:
        # Sort by confidence (highest first)
        potential_solutions.sort(key=lambda x: x["confidence"], reverse=True)
        best_solution = potential_solutions[0]

        # Apply the best solution
        total_pledge = best_solution["total_pledge"]
        first_payment = best_solution["first_payment"]
        remaining_payments = best_solution["remaining_payments"]
    else:
        # Fallback: Direct calculation if no solutions were found
        if total_pledge > 0.0 and first_payment > 0.0:
            # Calculate total number of payments
            total_payments = round(total_pledge / first_payment)
            # Remaining is total - 1 (first payment)
            if not num_payments_explicitly_set:
                remaining_payments = max(0, total_payments - 1)
        elif balance_due > 0.0 and first_payment > 0.0:
            # If we have balance and first payment, calculate remaining
            if not num_payments_explicitly_set:
                remaining_payments = round(balance_due / first_payment)
            # Update total pledge
            total_pledge = first_payment + balance_due

    # Add a final check at the end - if total_pledge equals first_payment,
    # it's a single payment case (return 1 payment total)
    if abs(total_pledge - first_payment) < 0.01:
        # If total equals first payment, this is a single payment scenario
        total_pledge = first_payment  # Ensure exact match
        remaining_payments = 1  # Return 1 as the number of payments

    # Check that the pledge can't be less than the first payment
    if total_pledge < first_payment:
        total_pledge = first_payment
        remaining_payments = 1  # If total equals first payment, it's a single payment

    # If num_payments wasn't explicitly set and we have valid total pledge and first payment,
    # calculate remaining payments as total / first_payment - 1
    if not num_payments_explicitly_set and total_pledge > 0.0 and first_payment > 0.0:
        # Only recalculate if the pledge is meaningfully larger than first payment
        if (
            total_pledge > first_payment * 1.01
        ):  # 1% threshold to avoid floating point issues
            total_payments = round(total_pledge / first_payment)
            remaining_payments = max(0, total_payments - 1)

    formatted_total = f"{total_pledge:.2f}"
    formatted_first = f"{first_payment:.2f}"
    formatted_remaining = str(remaining_payments)

    return formatted_total, formatted_first, formatted_remaining


# Only change a value if it is not set.
def set_if_empty(var1, var2):
    return var1 if var1 else (var2 if var2 else "")


def are_emails_different(email1, email2, max_differences=3):
    """
    Compares two email addresses and determines if they differ by more than
    the specified number of character differences.

    Args:
        email1: The first email address (string)
        email2: The second email address (string)
        max_differences: Maximum allowed character differences

    Returns:
        tuple: (bool, int) where:
            - bool: True if emails differ by more than max_differences, False otherwise
            - int: The number of character differences found
    """
    print(f"Checking:\n{email1}\n{email2}")
    # Define Levenshtein distance function first
    def levenshtein_distance(s1, s2):
        """Calculate the Levenshtein distance between two strings."""
        if len(s1) < len(s2):
            return levenshtein_distance(s2, s1)

        # len(s1) >= len(s2)
        if len(s2) == 0:
            return len(s1)

        previous_row = range(len(s2) + 1)
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row

        return previous_row[-1]

    # Handle empty or None values
    if not email1 or not email2:
        return True, -1  # -1 indicates invalid comparison

    # Normalize emails (lowercase and strip)
    email1 = str(email1).lower().strip()
    email2 = str(email2).lower().strip()

    # If emails are identical, they're not different
    if email1 == email2:
        return False, 0  # 0 differences

    # Split emails into username and domain parts
    try:
        username1, domain1 = email1.split("@", 1)
        username2, domain2 = email2.split("@", 1)
    except ValueError:
        # If either isn't a valid email format, treat as different
        return True, -1  # -1 indicates invalid comparison

    # If domains are different, emails are different
    if domain1 != domain2:
        # Calculate domain difference
        domain_diff = levenshtein_distance(domain1, domain2)
        return True, domain_diff

    # Calculate the number of character differences
    num_differences = levenshtein_distance(username1, username2)

    # Return tuple of (is_different, number_of_differences)
    return num_differences > max_differences, num_differences


def compare_and_update_dictionaries(dict1, dict2, similarity_threshold=0.8):
    """
    Compare specific fields between two dictionaries using fuzzy matching.
    Only updates dict1 values if they are empty or very different from dict2.
    Will not replace with empty values.
    For first and last names, only update if they are blank in dict1.
    For zip codes, only update if the first 5 characters are different.

    Args:
        dict1: The first dictionary (target to be updated)
        dict2: The second dictionary (source of new values)
        similarity_threshold: Threshold for considering strings similar (0.0 to 1.0)

    Returns:
        dict1 with updated values where needed
    """
    # Field pairs to compare (original_field, check_field)
    field_pairs = [
        ("address1", "form_new_address"),
        ("city", "form_new_city"),
        ("state", "form_new_state"),
        ("zip", "form_new_zip"),
        ("first", "form_first"),
        ("last", "form_last"),
        ("phone", "form_phone"),
        ("chk_date", "chk_date"),
        ("chk_num", "form_check_number"),
    ]
    # Fields that need adjusted similarity threshold due to short length
    short_fields = ["state", "zip", "first"]
    # Name fields that should only be updated if blank
    name_fields = ["first", "last"]
    # Make a copy of dict1 to modify
    result_dict = dict1.copy()

    for original_field, check_field in field_pairs:
        # Skip if either field is missing in the dictionaries
        if original_field not in dict1 or check_field not in dict2:
            continue

        original_value = dict1[original_field]
        check_value = dict2[check_field]

        # Skip if check_value is empty
        if not check_value or check_value == "":
            continue

        # Special handling for name fields - only update if blank in dict1
        if original_field in name_fields:
            if not original_value or original_value == "":
                result_dict[original_field] = check_value
            # Skip further processing for name fields that already have a value
            continue

        # Special handling for zip codes - only update if first 5 characters are different
        if original_field == "zip":
            # If original value is empty, update it without further checks
            if not original_value or original_value == "":
                result_dict[original_field] = check_value
                continue

            # Get first 5 characters of both zip codes (or full string if shorter)
            original_zip5 = str(original_value)[:5].lower().strip()
            check_zip5 = str(check_value)[:5].lower().strip()

            # Only update if the first 5 characters differ
            if original_zip5 != check_zip5:
                result_dict[original_field] = f"🌟{check_value}🌟"  # check_value

            # Skip further processing for zip codes
            continue

        # If original value is empty, update it without similarity check
        if not original_value or original_value == "":
            result_dict[original_field] = check_value
            continue

        # Skip if both are None or empty
        if not original_value and not check_value:
            continue

        # Convert values to strings for comparison
        original_str = str(original_value).lower().strip()
        check_str = str(check_value).lower().strip()

        # Adjust similarity threshold for short fields
        current_threshold = similarity_threshold
        if original_field in short_fields:
            # Higher threshold for short fields like state codes, zip, first name
            field_length = max(len(original_str), len(check_str))
            if field_length <= 2:  # Very short fields like state codes
                current_threshold = 1.0  # Exact match required
            elif field_length <= 5:  # Short fields like zip or first name
                current_threshold = 0.85  # Higher threshold

        # Calculate similarity
        similarity = difflib.SequenceMatcher(None, original_str, check_str).ratio()

        # Only update if values are very different (below threshold)
        if similarity < current_threshold:
            result_dict[original_field] = f"🌟{check_value}🌟"  # check_value

    return result_dict


# See if we can find a donor based on what we have.
#
def find_a_donor(form_dictionary, master_donor_data_obj):
    """
    Searches for a donor using multiple criteria and returns a donor_id if at least
    two search methods return the same donor_id. Favors the name and address from the check.
    Args:
        form_dictionary: Dictionary containing search criteria
        master_donor_data_obj: Object with donor search methods
    Returns:
        tuple: (donor_id, bool) where:
            - donor_id: The matching donor ID or empty string if no match
            - bool: True if at least two search methods matched, False otherwise
    """
    # Initialize collection to store donor_ids from different search methods
    search_results = []

    # Check name and address info and search if not blank - PRIORITIZED
    name_address_donor_id = ""
    if (
        form_dictionary.get("form_check_name_address_info")
        and form_dictionary["form_check_name_address_info"].strip()
    ):
        # Look with the best information which is probably the check name and address.
        name_address_donor_id = (
            master_donor_data_obj.find_donor_id_with_name_and_address(
                form_dictionary["form_check_name_address_info"]
            )
        )
        if name_address_donor_id:  # Only add non-empty results
            search_results.append(name_address_donor_id)
            # Add it twice to give higher weight to check name and address
            search_results.append(name_address_donor_id)
        print(f"Results for name and address from check: {name_address_donor_id}")
    else:
        print("No name and address from check provided for search")

    # Check email and search if not blank
    email_donor_id = ""
    if form_dictionary.get("form_email") and form_dictionary["form_email"].strip():
        print(f"\nResults from email {form_dictionary.get('form_email')}")
        email_result = master_donor_data_obj.find_best_email_match(
            form_dictionary["form_email"]
        )
        email_donor_id = email_result[1]
        if email_donor_id:  # Only add non-empty results
            search_results.append(email_donor_id)
        print(email_donor_id)
    else:
        print("\nNo email provided for search")

    # Check phone number and search if not blank
    phone_donor_id = ""
    if form_dictionary.get("form_phone") and form_dictionary["form_phone"].strip():
        print(f"\nResults from phone number: {form_dictionary['form_phone']}")
        phone_result = master_donor_data_obj.get_donor_by_phone(
            form_dictionary["form_phone"]
        )
        if isinstance(phone_result, tuple) and len(phone_result) > 0:
            phone_donor_id = phone_result[0]
            if phone_donor_id:  # Only add non-empty results
                search_results.append(phone_donor_id)
        print(phone_result)
        print("-" * 15)
    else:
        print("\nNo phone number provided for search")

    # Check donor form name and address and search if not blank
    form_donor_id = ""
    if (
        form_dictionary.get("form_name_address")
        and form_dictionary["form_name_address"].strip()
    ):
        form_donor_id = master_donor_data_obj.find_donor_id_with_name_and_address(
            form_dictionary["form_name_address"]
        )
        if form_donor_id:  # Only add non-empty results
            search_results.append(form_donor_id)
        print(f"\nResults from name and address on donor form: {form_donor_id}")
    else:
        print("\nNo name and address from donor form provided for search")

    # Check separate form fields and combine them for a name/address search
    combined_fields_donor_id = ""
    # Check if the necessary fields exist and are not empty
    has_first = (
        form_dictionary.get("form_first") and form_dictionary["form_first"].strip()
    )
    has_last = form_dictionary.get("form_last") and form_dictionary["form_last"].strip()
    has_city = (
        form_dictionary.get("form_new_city")
        and form_dictionary["form_new_city"].strip()
    )
    has_state = (
        form_dictionary.get("form_new_state")
        and form_dictionary["form_new_state"].strip()
    )
    has_zip = (
        form_dictionary.get("form_new_zip") and form_dictionary["form_new_zip"].strip()
    )

    if has_first or has_last or has_city or has_state or has_zip:
        # Combine the fields with spaces between each, handling missing fields
        combined_fields = " ".join(
            [
                form_dictionary.get("form_last", "").strip(),
                form_dictionary.get("form_first", "").strip(),
                form_dictionary.get("form_new_address", "").strip(),
                form_dictionary.get("form_new_city", "").strip(),
                form_dictionary.get("form_new_state", "").strip(),
                form_dictionary.get("form_new_zip", "").strip(),
            ]
        )
        # Strip to remove any leading, trailing, or multiple spaces
        combined_fields = " ".join(combined_fields.split())

        if combined_fields:
            # Store the result in combined_fields_donor_id so it can be used later
            combined_fields_donor_id = (
                master_donor_data_obj.find_best_donor_for_name_address_match(
                    combined_fields, 84
                )
            )
            if combined_fields_donor_id:  # Only add non-empty results
                print(
                    f"Combined fields search found donor ID: {combined_fields_donor_id}"
                )
                search_results.append(combined_fields_donor_id)
                print(f"\nBest donor {combined_fields_donor_id} for: {combined_fields}")
    else:
        print("\nNo usable separate form fields provided for search")

    print("All search results:", search_results)

    # Count occurrences of each donor_id
    id_counts = {}
    for donor_id in search_results:
        if donor_id in id_counts:
            id_counts[donor_id] += 1
        else:
            id_counts[donor_id] = 1

    print("ID counts:", id_counts)

    # Find donor_id with at least 2 matches
    for donor_id, count in id_counts.items():
        if count >= 2:
            return donor_id, True

    # If no donor_id appears at least twice, prioritize returning the check name/address ID first
    if name_address_donor_id:
        return name_address_donor_id, False

    # Otherwise, return first non-empty ID (if any) with False
    for donor_id in [
        email_donor_id,
        phone_donor_id,
        form_donor_id,
        combined_fields_donor_id,
    ]:
        if donor_id:
            return donor_id, False

    # If no matches found at all
    return "", False


# Latest version of the code that processes and batch for the donation processing.
#
def v4_process_a_batch(
    batch,
    scan_utils_obj,
    master_donor_data_obj,
    mongo_util_obj,
    current_appeal,
    parish_data,
    open_ai_api_key,
    azure_api_key,
    claude_ai_api_key,
    valid_package_codes,
    email_password,
    testing=True,
    reviewing=True,
):
    print_phase_separator("Version 4 Process Scans Running.")

    # Get all the prompts we will be using.
    print_phase_separator("Getting all prompts that will be used.")
    the_prompts = get_prompts()

    # Create the bounding boxes so that information can be redacted from the scans.
    print_phase_separator("Establishing bounding boxes.")
    bounding_boxes = create_bounding_boxes()

    # List all the bounding boxes.
    print(list(bounding_boxes.keys()))

    cap_exp_bb = get_bounding_box(bounding_boxes, "cap_exp")
    cap_cc_num_bb = get_bounding_box(bounding_boxes, "cap_cc_num")
    chk_num_date_amt_bb = get_bounding_box(bounding_boxes, "chk_num_date_amt")
    chk_name_address_bb = get_bounding_box(bounding_boxes, "check_name_address")
    cc_num_bb = get_bounding_box(bounding_boxes, "cc_num_f1")
    exp_date_bb = get_bounding_box(bounding_boxes, "exp_date_f1")
    # total_pledge_bb = get_bounding_box(bounding_boxes, "total_pledge_f1")
    cap_donor_name_bb = get_bounding_box(bounding_boxes, "cap_donor_name")
    package_f1_bb = get_bounding_box(bounding_boxes, "package_f1")
    pew_cc_bb = get_bounding_box(bounding_boxes, "pew_cc_num")
    pew_exp_bb = get_bounding_box(bounding_boxes, "pew_exp")
    pew_amount_bb = get_bounding_box(bounding_boxes, "pew_amount")
    amount_cc_bb = get_bounding_box(bounding_boxes, "amount_cc")
    cap_amount_bb = get_bounding_box(bounding_boxes, "cap_amount")
    gift_id_bb = get_bounding_box(bounding_boxes, "gift_id")
    # gift_payment_amount_bb = get_bounding_box(bounding_boxes, "gift_payment_amount")
    donor_info_bb_payment = get_bounding_box(bounding_boxes, "donor_id_bb_payment")
    upper_check_bb = get_bounding_box(bounding_boxes, "upper_check_bb")
    cc_upper_bb = get_bounding_box(bounding_boxes, "cc_upper_bb")
    cc_lower_bb = get_bounding_box(bounding_boxes, "cc_lower_bb")

    print(f"\nStarting to process {batch}\n")

    mongo_dataframe = pd.DataFrame(columns=output_columns)

    # Drop all the path information.
    #
    base_batch_name = ntpath.basename(batch)

    # Make sure nothing about the naming of the batch is wrong. If everything
    # is good we will have the received date, batch number,
    # and batch type (check, cc, etc).
    (
        good_batch,
        batch_number,
        received_date,
        batch_type,
    ) = scan_utils_obj.validate_batch_info(base_batch_name)

    print(
        f"\nBatch Name: {base_batch_name}\nReceived date: {received_date}\nBatch number: {batch_number}\nBatch type: {batch_type}\n"
    )

    # If something is wrong with the naming skip this batch.
    #
    if not good_batch:

        print(f"Bad batch name {base_batch_name}")

    else:

        print_phase_separator("Reading any check numbers from the MICR file.")

        # Get the check numbers the have been extracted from the MICR.
        #
        chk_dict = read_check_numbers(
            os.path.join(scan_utils_obj.get_scan_directory(), batch)
        )

        # If there were some extracted show the check numbers.
        #
        if chk_dict:
            print("Check numbers extracted: ")
            pprint.pprint(chk_dict)

        # Get the parish and transmittal from the batch name.
        #
        (
            batch_parish,
            batch_transmittal,
        ) = scan_utils_obj.extract_parish_and_transmittal(batch)

        print_phase_separator(
            f"Converting images for {batch} from {original_scan_type} to {final_scan_type}."
        )

        # Convert the images from BMP to PNG format.
        #
        scan_utils_obj.convert_bmp_to_png(batch)

        # Set the scan date from the batch name.
        scan_date = get_todays_date()

        print(f"Beginning processing of batch - {batch} for {scan_date}")

        # Get a list of all the A images in the batch.
        full_A_image_list = scan_utils_obj.find_A_form_png_files_in_batch(
            base_batch_name
        )

        clear_df = True

        # Process each of the images. As the images are processed we build up the
        # data that will be pushed into MongoDB.
        #
        for image in full_A_image_list:

            # If the data needs to be cleared get a new row set up.
            # Data needs to be cleared when we save the data to MongoDB.
            if clear_df:
                bar_code_data = ""
                clear_df = False
                new_row = initialize_row(
                    base_batch_name,
                    batch_number,
                    scan_date,
                    current_appeal,
                    batch_parish,
                    batch_transmittal,
                    parish_data.get_parish_by_id(batch_parish),
                    scan_utils_obj.get_gift_type(base_batch_name),
                )
                form_data = create_form_dict()

            # Get the base image name and image number.
            base_image_name = ntpath.basename(image)
            image_number = get_image_number(image)

            # This will handle when we have images in pairs.
            #
            if scan_utils_obj.is_check(batch) or scan_utils_obj.is_payment(batch):

                extracted_data = {}

                b_image = image.replace("_A", "_B")

                # Set things we know.
                new_row["payment_method"] = "Personal Check"
                new_row["gfpaymeth"] = "Personal Check"
                new_row["gftype"] = "Check"

                print(f"\nExtracting check data from: {image}\n")

                # This is the form which will contain the barcode that needs to be
                # read and will contain the donor id or OCA gift id.
                #
                if "_A" in image and is_even(image_number):

                    print("=" * 80 + "\n")

                    a_image = image

                    new_row["formFront"] = base_image_name
                    new_row["formBack"] = base_image_name.replace("_A", "_B")

                    # Now get the check front and back image names and set them.
                    (
                        new_row["checkFront"],
                        new_row["checkBack"],
                    ) = get_next_images_names(image_number)

                    # See if there is a bar code.
                    bar_code_data = read_bar_code(image, False)
                    print(f"Bar code data found: |{bar_code_data}|")

                    if bar_code_data:
                        form_data["form_donor_id"] = bar_code_data
                    else:
                        # Take the bar code data if we have one. Otherwise try to get it from the
                        # donation form.
                        form_data["form_donor_id"] = set_if_empty(
                            form_data["form_donor_id"],
                            extracted_data.get("donor_id", "UNKNOWN"),
                        )

                    # Get the data off the form.
                    #
                    if scan_utils_obj.is_campaign(batch):
                        extracted_data = extract_data_from_image(
                            image_path=image,
                            base64_image=None,
                            prompt=the_prompts["capital_a_side_prompt"],
                            api_key=claude_ai_api_key,
                        )
                    else:
                        extracted_data = extract_data_from_image(
                            image_path=image,
                            base64_image=None,
                            prompt=the_prompts["oca_a_side_donation_prompt"],
                            api_key=claude_ai_api_key,
                        )

                        number_of_payments = extracted_data.get(
                            "total_number_payments", "1"
                        )
                        total_pledge = extracted_data.get("total_pledge", "0.0")
                        initial_payment = extracted_data.get("initial_payment", "0.0")

                        form_data["form_total_pledge"] = total_pledge
                        form_data["form_first_payment"] = initial_payment
                        form_data["form_num_payments"] = number_of_payments

                        print(total_pledge)
                        print(initial_payment)
                        print(number_of_payments)
                        pprint.pprint(extracted_data)

                        # Capture everything extracted for this form about the check donation.
                        #

                        form_data["form_language"] = set_if_empty(
                            form_data["form_language"],
                            extracted_data.get("preferred_language", ""),
                        )
                        form_data["form_num_payments"] = set_if_empty(
                            form_data["form_num_payments"],
                            extracted_data.get("total_number_payments", ""),
                        )
                        form_data["form_email"] = set_if_empty(
                            form_data["form_email"], extracted_data.get("email", "")
                        )
                        form_data["form_phone"] = set_if_empty(
                            form_data["form_phone"], extracted_data.get("phone", "")
                        )
                        form_data["form_package_code"] = set_if_empty(
                            form_data["form_package_code"],
                            extracted_data.get("package_code", ""),
                        )
                        form_data["form_balance_due"] = set_if_empty(
                            form_data["form_balance_due"],
                            extracted_data.get("balance_due", ""),
                        )
                        form_data["form_new_address"] = set_if_empty(
                            form_data["form_new_address"],
                            extracted_data.get("new_address", ""),
                        )
                        form_data["form_new_city"] = set_if_empty(
                            form_data["form_new_city"],
                            extracted_data.get("new_city", ""),
                        )
                        form_data["form_new_state"] = set_if_empty(
                            form_data["form_new_state"],
                            extracted_data.get("new_state", ""),
                        )
                        form_data["form_new_zip"] = set_if_empty(
                            form_data["form_new_zip"], extracted_data.get("new_zip", "")
                        )
                        form_data["form_name_address"] = set_if_empty(
                            form_data["form_name_address"],
                            extracted_data.get("donor_name_and_address", ""),
                        )
                        form_data["form_parish"] = set_if_empty(
                            form_data["form_parish"],
                            extracted_data.get("parish_name", ""),
                        )

                        form_data["form_first"] = set_if_empty(
                            form_data["form_first"],
                            extracted_data.get("first_name", ""),
                        )
                        form_data["form_last"] = set_if_empty(
                            form_data["form_last"],
                            extracted_data.get("last_name", ""),
                        )

                    # Fill in non capital campaign data.
                    #
                    if not scan_utils_obj.is_campaign(batch):
                        # Check the package code.
                        if is_valid_package_code(
                            extracted_data["package_code"], valid_package_codes
                        ):
                            new_row["package"] = extracted_data["package_code"]
                        else:
                            new_row["package"] = ""

                        # Set the gift amount and installments
                        new_row["gftamt"] = remove_non_digits(
                            extracted_data.get("total_pledge", "0.0")
                        )
                        new_row["inst_num"] = int_remove_non_digits(
                            extracted_data.get("total_number_payments", "1")
                        )

                        # Convert inst_num to integer and ensure it's at least 1
                        inst_num = (
                            int(new_row["inst_num"])
                            if new_row["inst_num"].isdigit()
                            and int(new_row["inst_num"]) > 0
                            else 1
                        )

                        # Set init_payment based on inst_num
                        if inst_num == 1:
                            new_row["init_payment"] = new_row["gftamt"]
                        else:
                            new_row["init_payment"] = "{:.2f}".format(
                                float(new_row["gftamt"]) / inst_num
                            )

                        # Update anything that was extracted.
                        #
                        if extracted_data.get("phone"):
                            new_row["phone"] = normalize_phone(extracted_data["phone"])

                        if extracted_data.get("email"):
                            new_row["email"] = normalize_email(extracted_data["email"])

                        if extracted_data.get("preferred_language"):
                            new_row["language"] = extracted_data["preferred_language"]

                        if extracted_data.get("new_address"):
                            new_row["address1"] = extracted_data["new_address"]

                        if extracted_data.get("new_city"):
                            new_row["city"] = extracted_data["new_city"]

                        if extracted_data.get("new_state"):
                            new_row["state"] = normalize_state(
                                extracted_data["new_state"]
                            )

                        if extracted_data.get("new_zip"):
                            new_row["zip"] = normalize_zip(extracted_data["new_zip"])

                        # See if there is a possible new parish. If so find which one it might be.
                        #
                        if extracted_data.get("new_parish", "") != "":
                            possible_parish = parish_data.find_parish_by_partial_string(
                                extracted_data.get("new_parish", ""), 80
                            )

                            # If we have a match check the best match. If it is different take it otherwise don't.
                            if possible_parish:
                                print(
                                    f"Possible new parsih found is {possible_parish[0]}"
                                )
                                if possible_parish[0] != new_row["fundid"]:
                                    new_row["fundid"] = possible_parish[0]
                                    new_row["parish"] = parish_data.get_parish_by_id(
                                        new_row["fundid"]
                                    )
                                else:
                                    print(f"Already set to parish {possible_parish[0]}")

                        pprint.pprint(extracted_data)
                        print()
                        print(new_row)
                        print()

                    else:

                        # Set all the values for data that came off of the capital campaign
                        # form.
                        pprint.pprint(extracted_data)

                        new_row["gftamt"] = remove_non_digits(
                            extracted_data.get("total_gift", "0.0")
                        )
                        new_row["inst_num"] = "1"

                        new_row["inst_freq"] = map_frequency(
                            extracted_data.get("frequency", "")
                        )

                        # Now set the initial payment.
                        new_row["init_payment"] = remove_non_digits(
                            extracted_data.get("initial_payment", "0.0")
                        )

                        # Update anything that was extracted.
                        #
                        if extracted_data.get("email"):
                            new_row["email"] = normalize_email(extracted_data["email"])

                        print("Capital Campaign form complete extraction")
                        the_package_code = ""
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"

                    # Set the package code.
                    #
                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"

                    # This will apply to both capital campaign and OCA batches that are
                    # payment batches. See if there is a giftid.
                    #
                    if scan_utils_obj.is_payment(batch):
                        the_gift_id, the_gift_id_parish = process_image_with_azure(
                            crop_image_to_base64(image, gift_id_bb),
                            callback_fn=extract_gift_id_and_parish,
                            api_key=azure_api_key,
                        )
                        print(f"The Gift ID Extracted: {the_gift_id}\nGift ID Parish: {the_gift_id_parish}")
                        new_row["misc4"] = the_gift_id
                        new_row["gift_id_parish"] = the_gift_id_parish
                        # input("EDR WAIT...")

                        if new_row["constid"]:
                            # We have a good donor id if we don't have a gift id try to see if there is
                            # one in the system.
                            if the_gift_id == "":

                                if scan_utils_obj.is_campaign(batch):
                                    print(f"Looking for CC gift id for {new_row['constid']}")

                                    oca_gift_id_set, cc_gift_id_set = (
                                        mongo_util_obj.new_function_get_all_gift_ids_for_donor(
                                            new_row["constid"]
                                        )
                                    )

                                    if len(cc_gift_id_set) == 1:
                                        # Retrieve the single element from the set without removing it
                                        new_row["misc4"] = next(iter(cc_gift_id_set))
                                        print(
                                            f"Found only one gift id for {new_row['constid']} {new_row['misc4']}"
                                        )
                                else:
                                    print(f"Looking for OCA gift id for {new_row['constid']}")
                                    oca_gift_id_set, cc_gift_id_set = (
                                        mongo_util_obj.new_function_get_all_gift_ids_for_donor(
                                            new_row["constid"]
                                        )
                                    )

                                    if len(oca_gift_id_set) == 1:
                                        # Retrieve the single element from the set without removing it
                                        new_row["misc4"] = next(iter(oca_gift_id_set))
                                        print(
                                            f"Found only one gift id for {new_row['constid']} {new_row['misc4']}"
                                        )

                # Extraxt information from the front of the check.
                #
                if "_A" in image and is_odd(image_number):

                    # Now check for the check number based on the check front
                    # image name. The check numbers have been read from the
                    # MICR.log file and are in a dictionary based on the
                    # image name that was in the MICR.log file.
                    check_number = ""
                    for c in chk_dict:
                        if new_row["checkFront"] in c:
                            check_number = chk_dict[c]
                            form_data["form_check_number"] = set_if_empty(
                                form_data["form_check_number"],
                                check_number,
                            )
                            print(
                                f"Found Check # in MICR: |{form_data['form_check_number']}|"
                            )
                            break

                    extracted_data = extract_data_from_image(
                        image_path=None,
                        base64_image=crop_image_to_base64(image, upper_check_bb),
                        prompt=the_prompts["check_a_side_prompt"],
                        api_key=claude_ai_api_key,
                    )

                    print(extracted_data.get("check_number", check_number))
                    print(form_data["form_check_number"])

                    # Capture everything extracted for this form about the check donation.
                    #
                    form_data["form_first"] = set_if_empty(
                        form_data["form_first"],
                        extracted_data.get("first_name", ""),
                    )

                    form_data["form_last"] = set_if_empty(
                        form_data["form_last"],
                        extracted_data.get("last_name", ""),
                    )

                    form_data["form_check_name_address_info"] = set_if_empty(
                        form_data["form_check_name_address_info"],
                        extracted_data.get("donor_name_and_address", ""),
                    )
                    form_data["form_check_amount"] = set_if_empty(
                        form_data["form_check_amount"],
                        extracted_data.get("check_amount", ""),
                    )

                    form_data["chk_date"] = set_if_empty(
                        form_data["chk_date"],
                        extracted_data.get("check_date", ""),
                    )

                    # See if we have a good package code. If not reset it.
                    if not is_valid_package_code(
                        form_data["form_package_code"], valid_package_codes
                    ):
                        form_data["form_package_code"] = ""

                    # Normalize the phone number, email and zip.
                    form_data["form_phone"] = normalize_phone(form_data["form_phone"])
                    form_data["form_email"] = normalize_email(form_data["form_email"])
                    form_data["form_new_zip"] = normalize_zip(form_data["form_new_zip"])

                    # Fields to normalize the dollar amounts
                    fields_to_normalize = [
                        "form_check_amount",
                        "form_balance_due",
                        "form_first_payment",
                        "form_total_pledge",
                    ]

                    # Process each field directly in the dictionary
                    for field in fields_to_normalize:
                        if field in form_data:
                            form_data[field] = normalize_dollar_amount(form_data[field])

                    pprint.pprint(extracted_data)
                    print("\n" + "-" * 80 + "\n")
                    pprint.pprint(form_data)

                    # See if we have got a good donor id.
                    (
                        donor_found,
                        donor_info,
                    ) = master_donor_data_obj.get_donor_info(form_data["form_donor_id"])

                    # If not a good donor set to unknown.
                    if not donor_found:
                        print("We need to try and find a donor")

                        # This will try what we extracted to find the donor.
                        found_donor_id, _ = find_a_donor(
                            form_data, master_donor_data_obj
                        )

                        if found_donor_id == "":
                            print("No donor was found.")
                            new_row["constid"] = "UNKNOWN"

                            # Fill in what we have.
                            new_row["address1"] = f"🌟{form_data['form_new_address']}🌟"
                            new_row["city"] = f"🌟{form_data['form_new_city']}🌟"
                            new_row["state"] = f"🌟{form_data['form_new_state']}🌟"
                            new_row["zip"] = f"🌟{form_data['form_new_zip']}🌟"
                            new_row["email"] = f"🌟{form_data['form_email']}🌟"
                            new_row["phone"] = f"🌟{form_data['form_phone']}🌟"
                        else:
                            new_row["constid"] = found_donor_id
                            (
                                donor_found,
                                donor_info,
                            ) = master_donor_data_obj.get_donor_info(found_donor_id)

                            if donor_found:
                                new_row = update_new_row(
                                    new_row, donor_info, master_donor_data_obj
                                )
                                new_row = compare_and_update_dictionaries(
                                    new_row, form_data
                                )

                                (
                                    emails_different,
                                    num_differences,
                                ) = are_emails_different(
                                    form_data.get("form_email", ""),
                                    new_row.get("email", ""),
                                )

                                # Are the emails different enough.
                                if emails_different and form_data["form_email"] != "":
                                    print("Updated email address they are different")
                                    new_row["email"] = f"🌟{form_data['form_email']}🌟"
                    else:
                        new_row["constid"] = form_data["form_donor_id"]
                        new_row = update_new_row(
                            new_row, donor_info, master_donor_data_obj
                        )
                        new_row = compare_and_update_dictionaries(new_row, form_data)

                        emails_different, num_differences = are_emails_different(
                            form_data.get("form_email", ""), new_row.get("email", "")
                        )

                        # Are the emails different enough.
                        if emails_different and form_data["form_email"] != "":
                            print("Updated email address they are different")
                            new_row["email"] = f"🌟{form_data['form_email']}🌟"

                    print("-" * 80)
                    print()
                    print(new_row)

                    # print(f"\nTotal pledge: {total_pledge}")
                    # print(f"Init Payment: {initial_payment}")
                    # print(f"# payments: {number_of_payments}\n")

                    print(a_image)
                    print(image)

                    if reviewing:
                        input("\nWAIT TO REVIEW ENTIRE CHECK")

                    # Add the extracted information to the dataframe.
                    mongo_dataframe = pd.concat(
                        [mongo_dataframe, pd.DataFrame([new_row])],
                        ignore_index=True,
                    )

                    # Since we added the data we can now clear and prepare for the next donor.
                    clear_df = True

                extracted_data = {}

                continue

            elif (
                scan_utils_obj.is_cash(batch)
                or scan_utils_obj.is_credit(batch)
                or scan_utils_obj.is_misc(batch)
                or scan_utils_obj.is_pledge(batch)
                or scan_utils_obj.is_payment_no_check(batch)
            ):
                # See if there is a bar code for anything. If it is wrong we will catch it
                # later and then try and find a donor.
                #
                bar_code_data = read_bar_code(image, False)
                print(f"Bar code data found: |{bar_code_data}|")
                form_data["form_donor_id"] = bar_code_data

                new_row["formFront"] = base_image_name
                new_row["formBack"] = base_image_name.replace("_A", "_B")

                # Set the payment type.
                #
                if scan_utils_obj.is_cash(batch):
                    new_row["payment_method"] = "Cash"
                    new_row["gfpaymeth"] = "Cash"
                    new_row["gftype"] = "Cash"

                elif scan_utils_obj.is_credit(batch):
                    new_row["payment_method"] = "Credit Card"
                    new_row["gfpaymeth"] = "Credit Card"
                    new_row["gftype"] = "Pledge"
                    form_data = create_form_dict()
                    extracted_data = {}
                    exp_extracted_data = {}
                    cc_extracted_data = {}

                    b_image = image.replace("_A", "_B")

                    print(
                        f"Getting CC info from {image} and {b_image} for donor {bar_code_data}"
                    )

                    # Get donation information.
                    extracted_data = extract_data_from_image(
                        image_path=None,
                        base64_image=crop_image_to_base64(image, None, True),
                        prompt=the_prompts["cc_donor_info_prompt"],
                        api_key=claude_ai_api_key,
                    )

                    # Get the lower part.
                    exp_extracted_data = extract_data_from_image(
                        image_path=None,
                        base64_image=crop_image_to_base64(b_image, cc_lower_bb, True),
                        prompt=the_prompts["oca_cc_lower_prompt"],
                        api_key=claude_ai_api_key,
                    )

                    # Get the upper part.
                    cc_extracted_data = extract_data_from_image(
                        image_path=None,
                        base64_image=crop_image_to_base64(b_image, cc_upper_bb, True),
                        prompt=the_prompts["oca_cc_upper_prompt"],
                        api_key=claude_ai_api_key,
                    )

                    # Make sure the cc is valid.
                    the_cc_num, is_valid_cc_number, the_cc_type = validate_credit_card(
                        cc_extracted_data.get("credit_card_number", "")
                    )
                    print(the_cc_num)
                    print(is_valid_cc_number)
                    print(the_cc_type)

                    # Set the CC # and type if it was valid.
                    if is_valid_cc_number:
                        form_data["cc_num"] = the_cc_num
                        form_data["cc_type"] = the_cc_type

                    # Set the exp date if valid.
                    if is_valid_exp_date(exp_extracted_data.get("exp_date", "")):
                        form_data["exp_date"] = exp_extracted_data.get("exp_date", "")

                    form_data["form_first_payment"] = remove_non_digits(
                        set_if_empty(
                            form_data["form_first_payment"],
                            extracted_data.get("first_payment", ""),
                        )
                    )

                    form_data["form_total_pledge"] = remove_non_digits(
                        set_if_empty(
                            form_data["form_total_pledge"],
                            extracted_data.get("total_pledge", ""),
                        )
                    )

                    # Get the number of payments.
                    form_data["form_num_payments"] = int_remove_non_digits(
                        set_if_empty(
                            form_data["form_num_payments"],
                            extracted_data.get("total_number_of_payments", ""),
                        )
                    )

                    print("\nExtraced Data")
                    pprint.pprint(extracted_data)

                    print("\nCC Data")
                    pprint.pprint(cc_extracted_data)

                    print("\nEXP Data")
                    pprint.pprint(exp_extracted_data)

                    print("\nForm Data")
                    pprint.pprint(form_data)

                    # Now see if we got a valid donor.
                    (
                        donor_found,
                        donor_info,
                    ) = master_donor_data_obj.get_donor_info(bar_code_data)

                    # We have a good donor id so set it.
                    if donor_found:
                        form_data["form_donor_id"] = bar_code_data
                    else:
                        # If the bar code was found don't change it.
                        form_data["form_donor_id"] = set_if_empty(
                            form_data["form_donor_id"],
                            extracted_data.get("form_donor_id", ""),
                        )

                        (
                            donor_found,
                            donor_info,
                        ) = master_donor_data_obj.get_donor_info(
                            form_data["form_donor_id"]
                        )

                    form_data["form_first"] = set_if_empty(
                        form_data["form_first"],
                        extracted_data.get("first_name", ""),
                    )
                    form_data["form_last"] = set_if_empty(
                        form_data["form_last"],
                        extracted_data.get("last_name", ""),
                    )
                    form_data["title"] = set_if_empty(
                        form_data["title"],
                        extracted_data.get("title", ""),
                    )

                    form_data["form_package_code"] = extracted_data.get(
                        "package_code", ""
                    )

                    if not is_valid_package_code(
                        form_data["form_package_code"], valid_package_codes
                    ):
                        form_data["form_package_code"] = ""

                    form_data["form_new_address"] = extracted_data.get(
                        "street_address", ""
                    )

                    form_data["form_email"] = normalize_email(
                        extracted_data.get("email", "")
                    )
                    form_data["form_phone"] = normalize_phone(
                        extracted_data.get("phone", "")
                    )

                    form_data["form_new_city"] = extracted_data.get("city", "")
                    form_data["form_new_state"] = extracted_data.get("state", "")
                    form_data["form_new_zip"] = normalize_zip(
                        extracted_data.get("zip", "")
                    )
                    form_data["form_num_payments"] = extracted_data.get(
                        "total_number_of_payments", "1"
                    )
                    form_data["form_total_pledge"] = set_if_empty(
                        form_data["form_total_pledge"],
                        extracted_data.get("total_pledge", ""),
                    )
                    form_data["form_first_payment"] = set_if_empty(
                        form_data["form_first_payment"],
                        extracted_data.get("first_payment", ""),
                    )
                    form_data["form_balance_due"] = set_if_empty(
                        form_data["form_balance_due"],
                        extracted_data.get("balance_due", ""),
                    )
                    form_data["form_language"] = extracted_data.get(
                        "preferred_lanauge", ""
                    )

                    # We found the donor so update the record.
                    if donor_found:
                        new_row = update_new_row(
                            new_row, donor_info, master_donor_data_obj
                        )
                        new_row["constid"] = bar_code_data
                    else:
                        # No donor found see if we can find one.
                        #
                        print("We need to try and find a donor")

                        # This will try what we extracted to find the donor.
                        found_donor_id, _ = find_a_donor(
                            form_data, master_donor_data_obj
                        )

                        if not found_donor_id:
                            print("No donor was found. Try the visitor parish.")

                            # Get the visitor parish id.
                            (
                                found_visitor_parish,
                                visitor_parish_df,
                            ) = master_donor_data_obj.get_visitor_parish_constid(
                                batch_parish
                            )

                            if not found_visitor_parish:
                                new_row["constid"] = "UNKNOWN"
                            else:
                                # Get the constid value(s)
                                if not visitor_parish_df.empty:
                                    # If you need just the first matching constid
                                    visitor_parish_constid = visitor_parish_df.iloc[0][
                                        "constid"
                                    ]
                                    print(
                                        f"Visitor parish {batch_parish} id {visitor_parish_constid}"
                                    )
                                    new_row["constid"] = visitor_parish_constid

                            # Fill in what we have.
                            new_row[
                                "address1"
                            ] = f"🌟{(form_data['form_new_address']).title()}🌟"
                            new_row["city"] = f"🌟{form_data['form_new_city'].title()}🌟"
                            new_row[
                                "state"
                            ] = f"🌟{form_data['form_new_state'].upper()}🌟"
                            new_row["zip"] = f"🌟{form_data['form_new_zip']}🌟"
                            new_row["email"] = f"🌟{form_data['form_email'].lower()}🌟"
                            new_row["phone"] = f"🌟{form_data['form_phone']}🌟"
                        else:
                            new_row["constid"] = found_donor_id
                            (
                                donor_found,
                                donor_info,
                            ) = master_donor_data_obj.get_donor_info(found_donor_id)

                            if donor_found:
                                new_row = update_new_row(
                                    new_row, donor_info, master_donor_data_obj
                                )
                                new_row = compare_and_update_dictionaries(
                                    new_row, form_data
                                )

                                (
                                    emails_different,
                                    num_differences,
                                ) = are_emails_different(
                                    form_data.get("form_email", ""),
                                    new_row.get("email", ""),
                                )

                                # Are the emails different enough.
                                if emails_different and form_data["form_email"] != "":
                                    print("Updated email address they are different")
                                    new_row["email"] = f"🌟{form_data['form_email']}🌟"

                    # Determine payment stuff.
                    (
                        total_pledge,
                        initial_payment,
                        number_of_payments,
                    ) = determine_payment_info(form_data)

                    form_data["form_total_pledge"] = total_pledge
                    form_data["form_first_payment"] = initial_payment
                    form_data["form_num_payments"] = number_of_payments

                    new_row["cc_exp"] = form_data["exp_date"]
                    new_row["cc_num"] = form_data["cc_num"]
                    new_row["cc_type"] = form_data["cc_type"]

                    new_row["gftamt"] = total_pledge
                    new_row["init_payment"] = initial_payment
                    new_row["inst_num"] = number_of_payments

                    print("\nNew Row")
                    print(new_row)

                    print("\nForm Data")
                    pprint.pprint(form_data)

                    print("\nExtracted data")
                    pprint.pprint(extracted_data)

                    print(image)
                    print(b_image)

                    if reviewing:
                        input("Review CC information...")

                elif scan_utils_obj.is_pledge(batch):
                    new_row["payment_method"] = "Pledge"
                    new_row["gfpaymeth"] = ""
                    new_row["gftype"] = "Pledge"

                elif scan_utils_obj.is_payment_no_check(batch):
                    if base_batch_name.endswith("_SS"):
                        new_row["attrdesc"] = "Parish Check through Shared Services"
                        new_row["gftype"] = "Pay-cash"
                        new_row["gfpaymeth"] = "Business Check"

                    if base_batch_name.endswith("_PC"):
                        new_row["attrdesc"] = "Payment received on a parish check"
                        new_row["gftype"] = "Pay-cash"
                        new_row["gfpaymeth"] = "Business Check"

                elif scan_utils_obj.is_misc(batch):
                    if base_batch_name.endswith("_SS"):
                        new_row["attrdesc"] = "Parish Check through Shared Services"
                        new_row["gftype"] = "Check"
                        new_row["gfpaymeth"] = "Business Check"

                    if base_batch_name.endswith("_PC"):
                        new_row["attrdesc"] = "Payment received on a parish check"
                        new_row["gftype"] = "Check"
                        new_row["gfpaymeth"] = "Business Check"

                    extracted_data = extract_data_from_image(
                        image_path=None,
                        base64_image=crop_image_to_base64(image, None, True),
                        prompt=the_prompts["misc_form_prompt"],
                        api_key=claude_ai_api_key,
                    )

                    # Capture everything extracted for this form about the donation.
                    form_data["gift_id"] = extracted_data.get("gift_id", "")

                    # We may have a bar code already.
                    form_data["form_donor_id"] = set_if_empty(
                        form_data["form_donor_id"],
                        extracted_data.get("form_donor_id", ""),
                    )

                    form_data["form_first"] = set_if_empty(
                        form_data["form_first"],
                        extracted_data.get("first_name", ""),
                    )
                    form_data["form_last"] = set_if_empty(
                        form_data["form_last"],
                        extracted_data.get("last_name", ""),
                    )
                    form_data["title"] = set_if_empty(
                        form_data["title"],
                        extracted_data.get("title", ""),
                    )

                    form_data["form_package_code"] = extracted_data.get(
                        "package_code", ""
                    )

                    if not is_valid_package_code(
                        form_data["form_package_code"], valid_package_codes
                    ):
                        form_data["form_package_code"] = ""

                    form_data["form_new_address"] = extracted_data.get(
                        "street_address", ""
                    )

                    form_data["form_email"] = normalize_email(
                        extracted_data.get("email", "")
                    )
                    form_data["form_phone"] = normalize_phone(
                        extracted_data.get("phone", "")
                    )

                    form_data["form_new_city"] = extracted_data.get("city", "")
                    form_data["form_new_state"] = extracted_data.get("state", "")
                    form_data["form_new_zip"] = normalize_zip(
                        extracted_data.get("zip", "")
                    )
                    form_data["form_num_payments"] = extracted_data.get(
                        "total_number_of_payments", "1"
                    )
                    form_data["form_total_pledge"] = set_if_empty(
                        form_data["form_total_pledge"],
                        extracted_data.get("total_pledge", ""),
                    )
                    form_data["form_first_payment"] = set_if_empty(
                        form_data["form_first_payment"],
                        extracted_data.get("first_payment", ""),
                    )
                    form_data["form_balance_due"] = set_if_empty(
                        form_data["form_balance_due"],
                        extracted_data.get("balance_due", ""),
                    )
                    form_data["form_language"] = extracted_data.get(
                        "preferred_lanauge", ""
                    )

                    form_data["form_total_pledge"] = set_if_empty(
                        form_data.get("form_total_pledge"),
                        extracted_data.get("total_pledge", "0.0"),
                    )
                    total_pledge = form_data["form_total_pledge"]

                    form_data["form_first_payment"] = set_if_empty(
                        form_data.get("form_first_payment"),
                        extracted_data.get("first_payment", "0.0"),
                    )
                    initial_payment = form_data["form_first_payment"]

                    form_data["form_num_payments"] = set_if_empty(
                        form_data.get("form_num_payments"),
                        extracted_data.get("total_number_of_payments", "1"),
                    )
                    number_of_payments = form_data["form_num_payments"]

                    # At the end, check and adjust the values as needed
                    if (
                        not form_data["form_total_pledge"]
                        or form_data["form_total_pledge"] == "0.0"
                    ):
                        form_data["form_total_pledge"] = initial_payment
                        total_pledge = form_data["form_total_pledge"]

                    if (
                        not form_data["form_first_payment"]
                        or form_data["form_first_payment"] == "0.0"
                    ):
                        form_data["form_first_payment"] = total_pledge
                        initial_payment = form_data["form_first_payment"]

                    pprint.pprint(extracted_data)

                    new_row["gftamt"] = total_pledge
                    new_row["init_payment"] = initial_payment
                    new_row["inst_num"] = number_of_payments

                    # See if we have a good donor.
                    (
                        donor_found,
                        donor_info,
                    ) = master_donor_data_obj.get_donor_info(form_data["form_donor_id"])

                    if donor_found:
                        # Get the information about the donor.
                        new_row["constid"] = form_data["form_donor_id"]
                        new_row = update_new_row(
                            new_row, donor_info, master_donor_data_obj
                        )
                        new_row = compare_and_update_dictionaries(new_row, form_data)

                        emails_different, num_differences = are_emails_different(
                            form_data.get("form_email", ""), new_row.get("email", "")
                        )

                        # Are the emails different enough.
                        if emails_different and form_data["form_email"] != "":
                            print("Updated email address they are different")
                            new_row["email"] = f"🌟{form_data['form_email']}🌟"

                    else:
                        print("We need to try and find a donor")

                        # This will try what we extracted to find the donor.
                        found_donor_id, _ = find_a_donor(
                            form_data, master_donor_data_obj
                        )

                        if not found_donor_id:
                            print("No donor was found. Try the visitor parish.")

                            # Get the visitor parish id.
                            (
                                found_visitor_parish,
                                visitor_parish_df,
                            ) = master_donor_data_obj.get_visitor_parish_constid(
                                batch_parish
                            )

                            if not found_visitor_parish:
                                new_row["constid"] = "UNKNOWN"
                            else:
                                # Get the constid value(s)
                                if not visitor_parish_df.empty:
                                    # If you need just the first matching constid
                                    visitor_parish_constid = visitor_parish_df.iloc[0][
                                        "constid"
                                    ]
                                    print(
                                        f"Visitor parish {batch_parish} id {visitor_parish_constid}"
                                    )
                                    new_row["constid"] = visitor_parish_constid

                            # Fill in what we have.
                            new_row[
                                "address1"
                            ] = f"🌟{(form_data['form_new_address']).title()}🌟"
                            new_row["city"] = f"🌟{form_data['form_new_city'].title()}🌟"
                            new_row[
                                "state"
                            ] = f"🌟{form_data['form_new_state'].upper()}🌟"
                            new_row["zip"] = f"🌟{form_data['form_new_zip']}🌟"
                            new_row["email"] = f"🌟{form_data['form_email'].lower()}🌟"
                            new_row["phone"] = f"🌟{form_data['form_phone']}🌟"
                        else:
                            new_row["constid"] = found_donor_id
                            (
                                donor_found,
                                donor_info,
                            ) = master_donor_data_obj.get_donor_info(found_donor_id)

                            if donor_found:
                                new_row = update_new_row(
                                    new_row, donor_info, master_donor_data_obj
                                )
                                new_row = compare_and_update_dictionaries(
                                    new_row, form_data
                                )

                                (
                                    emails_different,
                                    num_differences,
                                ) = are_emails_different(
                                    form_data.get("form_email", ""),
                                    new_row.get("email", ""),
                                )

                                # Are the emails different enough.
                                if emails_different and form_data["form_email"] != "":
                                    print("Updated email address they are different")
                                    new_row["email"] = f"🌟{form_data['form_email']}🌟"

                    # Set the package code.
                    #
                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"

                    pprint.pprint(extracted_data)
                    print()
                    print(form_data)
                    print()
                    new_row["gftamt"] = total_pledge
                    new_row["init_payment"] = initial_payment
                    new_row["inst_num"] = number_of_payments
                    pprint.pprint(new_row)
                    print(f"\nTotal pledge: {total_pledge}")
                    print(f"Init Payment: {initial_payment}")
                    print(f"# payments: {number_of_payments}")

                    print(image)

                    if reviewing:
                        input("Review Misc")

                else:
                    new_row["payment_method"] = "Other"
                    new_row["gfpaymeth"] = "Other"
                    new_row["gftype"] = ""

                    # Get the phone and email off the form this information is on the back of the
                    # form so use the B side to extract this.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        the_email = ""
                        the_phone = ""
                        the_package_code = ""
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"

                    else:

                        # No email or phone right now.
                        the_email = ""
                        the_phone = ""

                        the_package_code = process_image_with_azure(
                            crop_image_to_base64(image, package_f1_bb),
                            callback_fn=get_package_code,
                            api_key=azure_api_key,
                        )
                        print(f"Extracted package code: {the_package_code}\n")

                        if is_valid_package_code(the_package_code, valid_package_codes):
                            new_row["package"] = the_package_code
                        else:
                            new_row["package"] = ""

                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"

                    # if the_email != "":
                    #     print(f"Email: {the_email}")
                    #     new_row["email"] = the_email

                    # if the_phone != "":
                    #     print(f"Phone: {the_phone}")
                    #     new_row["phone"] = the_phone

                    if scan_utils_obj.is_campaign(batch):
                        (
                            bar_code_data,
                            name_address_string,
                        ) = capital_campaign_form_get_name_address_donor_id(
                            crop_image_to_base64(image, cap_donor_name_bb),
                            open_ai_api_key,
                        )

                # Use concat to add the new row to the existing DataFrame
                mongo_dataframe = pd.concat(
                    [mongo_dataframe, pd.DataFrame([new_row])],
                    ignore_index=True,
                )

                clear_df = True

        # This allows us to test without a real connection to MongoDB.
        #

        # Save both images and data dataframes to files in case we need
        # to look at them.
        #
        if testing:
            mongo_dataframe.to_csv("ERIC_REVIEW.csv", index=False)
            print(mongo_dataframe.columns)
            # mongo_dataframe.to_csv(f"{base_batch_name}.csv", index=False)
            mongo_dataframe.to_csv(
                f"{base_batch_name}.csv",
                columns=[
                    "constid",
                    "checkBack",
                    "checkFront",
                    "formBack",
                    "formFront",
                    "cc_exp",
                    "cc_name",
                    "cc_num",
                    "cc_type",
                    "chk_num",
                    "chk_date",
                    "gftamt",
                    "init_payment",
                    "language",
                    "inst_num",
                    "numberPayments",
                    "email",
                    "package",
                    "phone",
                    "last",
                    "first",
                    "address1",
                    "city",
                    "state",
                    "zip",
                    "note",
                    "misc4",
                ],
                index=False,
            )

        if not testing:
            # Load the data into MongoDB.

            print_phase_separator(f"Uploading batch {batch} into MongoDB.")
            mongo_util_obj.load_dataframe_into_mongodb(mongo_dataframe)
            total_donations_for_batch = len(mongo_dataframe)

            # Send email to email list to let them know the batches
            # have been uploaded and are ready for data validation.
            print_phase_separator("Notifying users of new batches that are available.")

            # Make sure we get the email sent.
            email_sent = False

            while not email_sent:
                # Email an the mail list that notifies that files
                # have been processed for a batch.
                email_sent = email_message(
                    batch, total_donations_for_batch, email_password
                )

                # This will post the batch to Trello.
                _ = email_trello(
                    batch, total_donations_for_batch, scan_utils_obj, email_password
                )

            scan_utils_obj.archive_batch(batch)

        print_phase_separator("Processed a total of 1 batch(es).")

        print(f"Copying {batch} to the archive directory.")

        print_phase_separator("Saving batch(es) that were processed.")


def get_prompts() -> Dict[str, str]:
    toml_path = "./config_data/donation_prompts.toml"
    try:
        # Get all prompts at once
        all_prompts = get_all_prompts(toml_path)

        for key, value in all_prompts.items():
            print(f"Prompt: {key} found")

        # Convert all keys to lowercase for consistency
        return {key.lower(): value for key, value in all_prompts.items()}

    except (FileNotFoundError, KeyError) as e:
        print(f"Error: {e}")
        return {}


# This is a new version that uses consolidated routines to retrieve check and donation form information.
#


def v3_process_a_batch(
    batch,
    scan_utils_obj,
    master_donor_data_obj,
    mongo_util_obj,
    current_appeal,
    parish_data,
    open_ai_api_key,
    azure_api_key,
    valid_package_codes,
    email_password,
    testing=True,
):
    print_phase_separator("Version 3 Process Scans Running.")

    # Create the bounding boxes so that information can be redacted from the scans.
    print_phase_separator("Establishing bounding boxes.")
    bounding_boxes = create_bounding_boxes()

    # List all the bounding boxes.
    print(list(bounding_boxes.keys()))

    cap_exp_bb = get_bounding_box(bounding_boxes, "cap_exp")
    cap_cc_num_bb = get_bounding_box(bounding_boxes, "cap_cc_num")
    chk_num_date_amt_bb = get_bounding_box(bounding_boxes, "chk_num_date_amt")
    chk_name_address_bb = get_bounding_box(bounding_boxes, "check_name_address")
    cc_num_bb = get_bounding_box(bounding_boxes, "cc_num_f1")
    exp_date_bb = get_bounding_box(bounding_boxes, "exp_date_f1")
    # total_pledge_bb = get_bounding_box(bounding_boxes, "total_pledge_f1")
    cap_donor_name_bb = get_bounding_box(bounding_boxes, "cap_donor_name")
    package_f1_bb = get_bounding_box(bounding_boxes, "package_f1")
    pew_cc_bb = get_bounding_box(bounding_boxes, "pew_cc_num")
    pew_exp_bb = get_bounding_box(bounding_boxes, "pew_exp")
    pew_amount_bb = get_bounding_box(bounding_boxes, "pew_amount")
    amount_cc_bb = get_bounding_box(bounding_boxes, "amount_cc")
    cap_amount_bb = get_bounding_box(bounding_boxes, "cap_amount")
    gift_id_bb = get_bounding_box(bounding_boxes, "gift_id")
    # gift_payment_amount_bb = get_bounding_box(bounding_boxes, "gift_payment_amount")
    donor_info_bb_payment = get_bounding_box(bounding_boxes, "donor_id_bb_payment")

    print_phase_separator(
        f"Converting images for {batch} from {original_scan_type} to {final_scan_type}."
    )

    scan_utils_obj.convert_bmp_to_png(batch)

    print(f"Starting to process {batch}")

    mongo_dataframe = pd.DataFrame(columns=output_columns)

    # Get the check numbers.
    #
    chk_dict = read_check_numbers(
        os.path.join(scan_utils_obj.get_scan_directory(), batch)
    )

    (
        batch_parish,
        batch_transmittal,
    ) = scan_utils_obj.extract_parish_and_transmittal(batch)

    # Drop all the path information.
    #
    base_batch_name = ntpath.basename(batch)

    if chk_dict:
        pprint.pprint(chk_dict)
        print(base_batch_name)

    # Make sure nothing about the naming of the batch is wrong. If everything
    # is good we will have the received date, batch number,
    # and batch type (check, cc, etc).
    (
        good_batch,
        batch_number,
        received_date,
        batch_type,
    ) = scan_utils_obj.validate_batch_info(base_batch_name)

    print(
        f"Batch Name: {base_batch_name}\nGood batch: {good_batch}\nReceived date: {received_date}\nBatch number: {batch_number}\nBatch type: {batch_type}"
    )

    # If something is wrong with the naming skip this batch.
    #
    if not good_batch:

        print(f"Bad batch name {base_batch_name}")

    else:

        # Set the scan date from the batch name.
        scan_date = get_todays_date()

        print(f"Processing batch - {batch} with {scan_date}")

        # Get a list of all the images in the batch.
        full_image_list = scan_utils_obj.find_png_files_in_batch(base_batch_name)

        clear_df = True

        bar_code_data = ""

        # Process each of the images. This is going to build up a dataset for
        # each image.
        #
        for image in full_image_list:

            # If the data needs to be cleared get a new row set up.
            # Data needs to be cleared when we save the data to MongoDB.
            if clear_df:
                clear_df = False
                new_row = initialize_row(
                    base_batch_name,
                    batch_number,
                    scan_date,
                    current_appeal,
                    batch_parish,
                    batch_transmittal,
                    parish_data.get_parish_by_id(batch_parish),
                    scan_utils_obj.get_gift_type(base_batch_name),
                )

                if False:
                    image_number = get_image_number(image)
                    if (
                        image_number > 1
                        and scan_utils_obj.is_credit(batch)
                        and "_B" in image
                    ):
                        print("*" * 80)
                        print(f"Review data extracted for: {image}")
                        input("Press enter to continue: ")

            # Get the base image name with no path information.
            base_image_name = ntpath.basename(image)

            # Determine the image number.
            image_number = get_image_number(image)

            # First image is Summary of total in batch
            # and no information is needed so skip it.
            if image_number == 1:
                clear_df = True
                continue

            # Process check batch if that is what we have.
            #
            if scan_utils_obj.is_check(batch) or scan_utils_obj.is_payment(batch):

                # Set things we know.
                new_row["payment_method"] = "Personal Check"
                new_row["gfpaymeth"] = "Personal Check"
                new_row["gftype"] = "Check"

                # Extraxt information from the front of the check.
                #
                if "_A" in image and is_odd(image_number):
                    print(f"Extracting check data from: {image}")

                    # Extract the check date, amount and number.
                    (
                        e_date,
                        e_form_check_amount,
                        e_chk_num,
                    ) = check_get_date_amount_chk_num(
                        crop_image_to_base64(image, chk_num_date_amt_bb),
                        open_ai_api_key,
                    )

                    print(f"Check Amount: {e_form_check_amount}")
                    print(f"Check Date: {e_date}")
                    print(f"Check #: {e_chk_num}")
                    print()

                    # Set the check date, amount and see if the check number wasn't in the MICR file.
                    new_row["chk_date"] = e_date

                    # Do a sanity check on the check number from the MICR log.
                    #
                    if (
                        new_row["chk_num"] == ""
                        or len(new_row["chk_num"]) < 3
                        or "@" in new_row["chk_num"]
                    ):
                        new_row["chk_num"] = e_chk_num

                    # Set the gift amount.
                    try:
                        new_row["gftamt"] = "{:.2f}".format(float(e_form_check_amount))
                    except Exception as e:
                        print(f"Exception {e} occurred setting gftamt to 0.00.")
                        new_row["gftamt"] = "0.00"

                    # If we didn't get a donor id off the donation form from the barcode or exact match
                    # on phone or email lets try and find it using the names on the check.
                    #
                    if new_row["constid"] == "":
                        # Double check since we didn't get a constid off the form that the package
                        # code we did get is valid. This is due to us reading it off the form and it
                        # might be wrong.
                        if not is_valid_package_code(
                            new_row["package"], valid_package_codes
                        ):
                            new_row["package"] = ""

                        print("\nNo DONOR ID found now trying to find one....\n")

                        # Lets try to get the check info match for a donor.
                        name_address_string = check_get_name_address(
                            crop_image_to_base64(image, chk_name_address_bb),
                            open_ai_api_key,
                        )
                        the_donor_id = (
                            master_donor_data_obj.find_donor_id_with_name_and_address(
                                name_address_string
                            )
                        )

                        print(f"\nCheck Name Address Id {the_donor_id}\n")

                        best_donor_id, match_criteria = best_donor_id_match(
                            the_donor_id,
                            "",
                            "",
                            name_address_string,
                            master_donor_data_obj,
                        )

                        print(
                            f"\nBest Donor ID: {best_donor_id}\nBased on: {match_criteria}\n"
                        )

                        # Now set the const id to the best we found and the note to why we picked what we did.
                        new_row["constid"] = best_donor_id
                        new_row["note"] = match_criteria

                        if best_donor_id != "UNKNOWN":
                            # Get the donor information if we have it and fill it in.
                            (
                                donor_found,
                                donor_info,
                            ) = master_donor_data_obj.get_donor_info(best_donor_id)

                            # If we found a donor lets do one more sanity check to see if the last name is in the address
                            # string.
                            #
                            if donor_found:
                                print(f"\n{donor_info}\n")

                                new_row[
                                    "fundid"
                                ] = master_donor_data_obj.get_last_gift_id(
                                    new_row["constid"]
                                )
                                new_row[
                                    "parish"
                                ] = master_donor_data_obj.get_parish_membership_by_constid(
                                    new_row["constid"]
                                )

                                new_row["first"] = donor_info["first"]
                                new_row["middle"] = donor_info["middle"]
                                new_row["last"] = donor_info["last"]
                                new_row["address1"] = donor_info["address1"]
                                new_row["city"] = donor_info["city"]
                                new_row["state"] = donor_info["state"]
                                new_row["zip"] = donor_info["zip"]

                                # Since we extract the phone and email if we have them keep themas they are
                                # the newest data we have for each.
                                #
                                # new_row["phone"] = the_phone
                                # new_row["email"] = the_email

                                new_row["title"] = donor_info["title"]
                                new_row["deceased"] = donor_info["deceased"]
                                new_row["inactive"] = donor_info["inactive"]
                                new_row["sdeceased"] = donor_info["sdeceased"]
                                new_row["language"] = donor_info["language"]
                                new_row["suffix"] = donor_info["suffix"]

                    # Add the extracted information to the dataframe.
                    mongo_dataframe = pd.concat(
                        [mongo_dataframe, pd.DataFrame([new_row])],
                        ignore_index=True,
                    )

                    # Since we added the data we can now clear and prepare for the next donor.
                    clear_df = True

                # This is the form which will contain the barcode that needs to be
                # read and will contain the donor id or OCA gift id.
                if "_A" in image and is_even(image_number):

                    new_row["formFront"] = base_image_name
                    new_row["formBack"] = base_image_name.replace("_A", "_B")

                    (
                        next_image_name_front,
                        next_image_name_back,
                    ) = get_next_images_names(image_number)

                    new_row["checkFront"] = next_image_name_front

                    # Now check for the check number based on the check front
                    # image name. The check numbers have been read from the
                    # MICR.log file and are in a dictionary based on the
                    # image name that was in the MICR.log file.
                    for c in chk_dict:
                        if next_image_name_front in c:
                            check_number_from_image = chk_dict[c]
                            new_row["chk_num"] = check_number_from_image
                            print(f"Found Check # in MICR: {check_number_from_image}")
                            break

                    new_row["checkBack"] = next_image_name_back

                    the_package_code = ""

                    # This will apply to both capital campaign and OCA batches that are payment batches.
                    #
                    if scan_utils_obj.is_payment(batch):
                        # the_gift_id = process_image_with_azure(
                        #     crop_image_to_base64(image, gift_id_bb),
                        #     callback_fn=old_extract_gift_id,
                        #     api_key=azure_api_key,
                        # )
                        # print(f"The Gift ID Extracted: {the_gift_id}\n")
                        # new_row["misc4"] = the_gift_id

                        the_gift_id, the_gift_id_parish = process_image_with_azure(
                            crop_image_to_base64(image, gift_id_bb),
                            callback_fn=extract_gift_id_and_parish,
                            api_key=azure_api_key,
                        )
                        print(f"The Gift ID Extracted: {the_gift_id}\nGift ID Parish: {the_gift_id_parish}")
                        new_row["misc4"] = the_gift_id
                        new_row["gift_id_parish"] = the_gift_id_parish
                        # input("EDR WAIT...")

                        bar_code_data = read_bar_code(image, False)

                        print(f"Bar code data found: |{bar_code_data}|")

                        # If there isn't a donor id in barcode lets try to get it from the
                        # form.
                        if not bar_code_data:
                            (
                                bar_code_data,
                                name_address_string,
                            ) = capital_campaign_form_get_name_address_donor_id(
                                crop_image_to_base64(image, donor_info_bb_payment),
                                open_ai_api_key,
                            )
                            print(f"Cap payment donor info: {bar_code_data}")
                            print(
                                f"Cap payment donor name address: {name_address_string}"
                            )

                        if bar_code_data:
                            print(f"Bar code data found: |{bar_code_data}|")

                            # We have a good donor id if we don't have a gift id try to see if there is
                            # one in the system.
                            if the_gift_id == "":
                                print(f"Looking for gift id for {bar_code_data}")
                                gift_id_set = (
                                    mongo_util_obj.function_get_all_gift_ids_for_donor(
                                        bar_code_data
                                    )
                                )

                                if len(gift_id_set) == 1:
                                    # Retrieve the single element from the set without removing it
                                    new_row["misc4"] = next(iter(gift_id_set))
                                    print(
                                        f"Found only one gift id for {bar_code_data} {new_row['misc4']}"
                                    )

                        else:
                            bar_code_data = ""

                        # This may be a future extraction. We are getting the amount from the
                        # check.
                        # donation_amount = process_image_with_azure(
                        #     crop_image_to_base64(image, gift_payment_amount_bb),
                        #     callback_fn=get_donation_amount,
                        #     api_key=azure_api_key,
                        #     open_ai_key=open_ai_api_key,
                        # )
                        # print(f"The Gift Amount: {donation_amount}")
                        # new_row["gftamt"] = "{:.2f}".format(float(donation_amount))
                        # new_row["gftype"] = "Check"

                    # Get the phone and email off the form this information is on the back of the
                    # form so use the B side to extract this.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        the_email = ""
                        the_phone = ""
                        the_package_code = ""
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"

                    else:

                        # Get the email and home phone number and package code.
                        print(f"Package code from {image}")

                        # No email or phone right now.
                        the_email = ""
                        the_phone = ""

                        the_package_code = process_image_with_azure(
                            crop_image_to_base64(image, package_f1_bb),
                            callback_fn=get_package_code,
                            api_key=azure_api_key,
                        )
                        print(f"Extracted package code: {the_package_code}\n")

                    # Set the package code.
                    #
                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"
                    elif "capcamp_" in batch.lower():
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"
                    else:
                        if is_valid_package_code(the_package_code, valid_package_codes):
                            new_row["package"] = the_package_code

                    if the_email != "":
                        print(f"Email: {the_email}")
                        new_row["email"] = the_email

                    if the_phone != "":
                        print(f"Phone: {the_phone}")
                        new_row["phone"] = the_phone

                    # If this is a capital campaign form the try and get the donor ID and name and address from this form.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        (
                            bar_code_data,
                            name_address_string,
                        ) = capital_campaign_form_get_name_address_donor_id(
                            crop_image_to_base64(image, cap_donor_name_bb),
                            open_ai_api_key,
                        )

                    else:  # This is one of the original forms

                        # Attempt to read the barcode from the original image
                        bar_code_data = read_bar_code(image, False)

                        if bar_code_data:
                            print(f"Bar code data found: |{bar_code_data}|")
                        else:
                            bar_code_data = ""

                    if bar_code_data == "":
                        new_row["constid"] = bar_code_data
                    else:
                        new_row["constid"] = bar_code_data
                        new_row["mailingCode"] = ""

                        (
                            donor_found,
                            donor_info,
                        ) = master_donor_data_obj.get_donor_info(bar_code_data)

                        print("SHOWING DONOR")
                        print(donor_info)

                        if not donor_found:
                            new_row["constid"] = f"{bar_code_data}"
                        else:
                            new_row["fundid"] = master_donor_data_obj.get_last_gift_id(
                                bar_code_data
                            )
                            new_row[
                                "parish"
                            ] = master_donor_data_obj.get_parish_membership_by_constid(
                                bar_code_data
                            )

                            new_row["first"] = donor_info["first"]
                            new_row["middle"] = donor_info["middle"]
                            new_row["last"] = donor_info["last"]
                            new_row["address1"] = donor_info["address1"]
                            new_row["city"] = donor_info["city"]
                            new_row["state"] = donor_info["state"]
                            new_row["zip"] = donor_info["zip"]

                            # Since we extract the phone and email if we have them keep them
                            # otherwise use what is in the donor data.
                            if new_row["phone"] == "":
                                new_row["phone"] = donor_info["phone"]

                            if new_row["email"] == "":
                                new_row["email"] = donor_info["email"]

                            new_row["title"] = donor_info["title"]
                            new_row["deceased"] = donor_info["deceased"]
                            new_row["inactive"] = donor_info["inactive"]
                            new_row["sdeceased"] = donor_info["sdeceased"]
                            new_row["language"] = donor_info["language"]
                            new_row["suffix"] = donor_info["suffix"]

                continue

            # Handle non check batches which will just have the forms.
            elif (
                scan_utils_obj.is_cash(batch)
                or scan_utils_obj.is_credit(batch)
                or scan_utils_obj.is_misc(batch)
                or scan_utils_obj.is_pledge(batch)
                or scan_utils_obj.is_payment_no_check(batch)
            ):
                # Set the payment type.
                #
                if scan_utils_obj.is_cash(batch):
                    new_row["payment_method"] = "Cash"
                    new_row["gfpaymeth"] = "Cash"
                    new_row["gftype"] = "Cash"
                elif scan_utils_obj.is_credit(batch):
                    new_row["payment_method"] = "Credit Card"
                    new_row["gfpaymeth"] = "Credit Card"
                    new_row["gftype"] = "Pledge"
                elif scan_utils_obj.is_pledge(batch):
                    new_row["payment_method"] = "Pledge"
                    new_row["gfpaymeth"] = ""
                    new_row["gftype"] = "Pledge"
                elif scan_utils_obj.is_payment_no_check(batch):
                    if base_batch_name.endswith("_SS"):
                        new_row["attrdesc"] = "Parish Check through Shared Services"
                        new_row["gftype"] = "Pay-cash"
                        new_row["gfpaymeth"] = "Business Check"

                    if base_batch_name.endswith("_PC"):
                        new_row["attrdesc"] = "Payment received on a parish check"
                        new_row["gftype"] = "Pay-cash"
                        new_row["gfpaymeth"] = "Business Check"
                elif scan_utils_obj.is_misc(batch):
                    if base_batch_name.endswith("_SS"):
                        new_row["attrdesc"] = "Parish Check through Shared Services"
                        new_row["gftype"] = "Check"
                        new_row["gfpaymeth"] = "Business Check"

                    if base_batch_name.endswith("_PC"):
                        new_row["attrdesc"] = "Payment received on a parish check"
                        new_row["gftype"] = "Check"
                        new_row["gfpaymeth"] = "Business Check"
                else:
                    new_row["payment_method"] = "Other"
                    new_row["gfpaymeth"] = "Other"
                    new_row["gftype"] = ""

                if "_A" in image:
                    temp_image = image.replace("_A", "_B")

                    # If this is a non check payment batch get the gift ID.
                    #
                    if scan_utils_obj.is_payment_no_check(batch):
                        print("Getting gift id from non check payment batch.")

                        the_gift_id, the_gift_id_parish = process_image_with_azure(
                            crop_image_to_base64(image, gift_id_bb),
                            callback_fn=extract_gift_id_and_parish,
                            api_key=azure_api_key,
                        )
                        print(f"The Gift ID Extracted: {the_gift_id}\nGift ID Parish: {the_gift_id_parish}")
                        new_row["misc4"] = the_gift_id
                        new_row["gift_id_parish"] = the_gift_id_parish
                        # input("EDR WAIT...")

                        # If there isn't a donor id in barcode lets try to get it from the
                        # form.
                        if not bar_code_data:
                            (
                                bar_code_data,
                                name_address_string,
                            ) = capital_campaign_form_get_name_address_donor_id(
                                crop_image_to_base64(image, donor_info_bb_payment),
                                open_ai_api_key,
                            )
                            print(f"Cap payment donor info: {bar_code_data}")
                            print(
                                f"Cap payment donor name address: {name_address_string}"
                            )

                        # We have a good donor id if we don't have a gift id try to see if there is
                        # one in the system.
                        if the_gift_id == "" and bar_code_data != "":
                            print(f"Looking for gift id for {bar_code_data}")
                            gift_id_set = (
                                mongo_util_obj.function_get_all_gift_ids_for_donor(
                                    bar_code_data
                                )
                            )

                            if len(gift_id_set) == 1:
                                # Retrieve the single element from the set without removing it
                                new_row["misc4"] = next(iter(gift_id_set))
                                print(
                                    f"Found only one gift id for {bar_code_data} {new_row['misc4']}"
                                )

                    if scan_utils_obj.is_credit(batch):

                        print(f"Getting CC info from {temp_image}")

                        # Get the CC and Exp Date from either the capital campaign form or the old form.
                        #
                        if scan_utils_obj.is_campaign(batch):

                            donation_amount = process_image_with_azure(
                                crop_image_to_base64(temp_image, cap_amount_bb),
                                callback_fn=get_donation_amount,
                                api_key=azure_api_key,
                                open_ai_key=open_ai_api_key,
                            )

                            (
                                final_cc_num,
                                valid_cc_number,
                                card_type,
                            ) = process_image_with_azure(
                                crop_image_to_base64(temp_image, cap_cc_num_bb),
                                callback_fn=get_cc_number,
                                api_key=azure_api_key,
                            )
                            print(
                                f"Card #: {final_cc_num}\nValid: {valid_cc_number}\nCard Type: {card_type}\n"
                            )

                            ocr_exp_date = process_image_with_azure(
                                crop_image_to_base64(temp_image, cap_exp_bb),
                                callback_fn=get_exp_date,
                                api_key=azure_api_key,
                            )
                            print(f"Extracted data: {ocr_exp_date}\n")

                            new_row["cc_exp"] = ocr_exp_date

                        else:
                            (
                                final_cc_num,
                                valid_cc_number,
                                card_type,
                            ) = process_image_with_azure(
                                crop_image_to_base64(temp_image, cc_num_bb),
                                callback_fn=get_cc_number,
                                api_key=azure_api_key,
                            )
                            print(
                                f"Card #: {final_cc_num}\nValid: {valid_cc_number}\nCard Type: {card_type}\n"
                            )

                            ocr_exp_date = process_image_with_azure(
                                crop_image_to_base64(temp_image, exp_date_bb),
                                callback_fn=get_exp_date,
                                api_key=azure_api_key,
                            )

                            oai_exp_date = get_expiration_date_from_open_ai(
                                crop_image_to_base64(temp_image, exp_date_bb),
                                open_ai_api_key,
                            )

                            if oai_exp_date != ocr_exp_date:
                                ocr_exp_date = oai_exp_date

                            print(f"CC Exp Date Retrieved: {ocr_exp_date}")
                            new_row["cc_exp"] = ocr_exp_date

                        # If we have a good number set it and the type of card.
                        if valid_cc_number:
                            new_row["cc_num"] = final_cc_num
                            new_row["cc_type"] = card_type
                            print(f"|{final_cc_num}|")
                        else:
                            print("Now trying PEW for cc and exp date.")
                            (
                                final_cc_num,
                                valid_cc_number,
                                card_type,
                            ) = process_image_with_azure(
                                crop_image_to_base64(temp_image, pew_cc_bb),
                                callback_fn=get_cc_number,
                                api_key=azure_api_key,
                            )
                            print(
                                f"Card #: {final_cc_num}\nValid: {valid_cc_number}\nCard Type: {card_type}\n"
                            )

                            ocr_exp_date = process_image_with_azure(
                                crop_image_to_base64(temp_image, pew_exp_bb),
                                callback_fn=get_exp_date,
                                api_key=azure_api_key,
                            )

                            oai_exp_date = get_expiration_date_from_open_ai(
                                crop_image_to_base64(temp_image, pew_exp_bb),
                                open_ai_api_key,
                            )

                            if oai_exp_date != ocr_exp_date:
                                ocr_exp_date = oai_exp_date

                            print(f"CC Exp Date Retrieved: {ocr_exp_date}")

                            if valid_cc_number:
                                new_row["cc_num"] = final_cc_num
                                new_row["cc_type"] = card_type
                                new_row["cc_exp"] = ocr_exp_date
                                print(f"|{final_cc_num}|")
                            else:
                                new_row["cc_num"] = final_cc_num
                                new_row["cc_type"] = "Unknown"

                            # Make sure we don't end up with all 0.
                            if new_row["cc_num"].strip("0") == "" or new_row[
                                "cc_num"
                            ].startswith("0"):
                                new_row["cc_num"] = final_cc_num

                            print(
                                f"Credit card number: {new_row['cc_num']}\nCredit card Type: {new_row['cc_type']}\nExp date: {new_row['cc_exp']}\n"
                            )

                    # Now lets try and convert the donation amount.
                    try:
                        donation_amount = ""
                        if not scan_utils_obj.is_campaign(batch):
                            donation_amount = process_image_with_azure(
                                crop_image_to_base64(temp_image, amount_cc_bb),
                                callback_fn=get_donation_amount,
                                api_key=azure_api_key,
                                open_ai_key=open_ai_api_key,
                            )

                            print(
                                f"Initial Donation amount extracted: |{donation_amount}|"
                            )

                        # Last attempt to see if we have a pew version.
                        if (
                            donation_amount in ["0.0", "0.00", "0", ".", ""]
                            or donation_amount.strip() == ""
                        ):
                            # See if we have a pew form.
                            donation_amount = process_image_with_azure(
                                crop_image_to_base64(temp_image, pew_amount_bb),
                                callback_fn=get_donation_amount,
                                api_key=azure_api_key,
                                open_ai_key=open_ai_api_key,
                            )

                            print(f"Donation amount extracted: |{donation_amount}|")

                        # Misc we want the donation to be 0.0.
                        if scan_utils_obj.is_misc(batch):
                            new_row["gftamt"] = "0.0"
                        elif scan_utils_obj.is_payment_no_check(batch):
                            new_row["gftamt"] = "0.0"
                        else:
                            new_row["gftamt"] = "{:.2f}".format(
                                int(float(donation_amount))
                            )

                    except Exception as e:
                        print("Here we are...")
                        print(f"Exception {e} occurred.")
                        new_row["gftamt"] = "0.0"

                    new_row["formFront"] = base_image_name
                    new_row["formBack"] = base_image_name.replace("_A", "_B")

                    # Get the phone and email off the form this information is on the back of the
                    # form so use the B side to extract this.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        the_email = ""
                        the_phone = ""
                        the_package_code = ""
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"

                    else:

                        # No email or phone right now.
                        the_email = ""
                        the_phone = ""

                        the_package_code = process_image_with_azure(
                            crop_image_to_base64(image, package_f1_bb),
                            callback_fn=get_package_code,
                            api_key=azure_api_key,
                        )
                        print(f"Extracted package code: {the_package_code}\n")

                        if is_valid_package_code(the_package_code, valid_package_codes):
                            new_row["package"] = the_package_code
                        else:
                            new_row["package"] = ""

                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"

                    if the_email != "":
                        print(f"Email: {the_email}")
                        new_row["email"] = the_email

                    if the_phone != "":
                        print(f"Phone: {the_phone}")
                        new_row["phone"] = the_phone

                    if scan_utils_obj.is_campaign(batch):
                        (
                            bar_code_data,
                            name_address_string,
                        ) = capital_campaign_form_get_name_address_donor_id(
                            crop_image_to_base64(image, cap_donor_name_bb),
                            open_ai_api_key,
                        )

                    else:

                        # Attempt to read the barcode from the original image
                        bar_code_data = read_bar_code(image, False)

                        if bar_code_data:
                            print(f"Bar code data found: |{bar_code_data}|")
                        else:
                            bar_code_data = ""

                    if bar_code_data != "":
                        new_row["constid"] = bar_code_data
                        new_row["mailingCode"] = ""

                        (
                            donor_found,
                            donor_info,
                        ) = master_donor_data_obj.get_donor_info(bar_code_data)

                        if not donor_found:
                            new_row["constid"] = f"{bar_code_data}"
                        else:
                            new_row["fundid"] = master_donor_data_obj.get_last_gift_id(
                                bar_code_data
                            )
                            new_row[
                                "parish"
                            ] = master_donor_data_obj.get_parish_membership_by_constid(
                                bar_code_data
                            )

                            new_row["first"] = donor_info["first"]
                            new_row["middle"] = donor_info["middle"]
                            new_row["last"] = donor_info["last"]
                            new_row["address1"] = donor_info["address1"]
                            new_row["city"] = donor_info["city"]
                            new_row["state"] = donor_info["state"]
                            new_row["zip"] = donor_info["zip"]

                            if new_row["phone"] == "":
                                new_row["phone"] = donor_info["phone"]

                            if new_row["email"] == "":
                                new_row["email"] = donor_info["email"]

                            new_row["title"] = donor_info["title"]
                            new_row["deceased"] = donor_info["deceased"]
                            new_row["inactive"] = donor_info["inactive"]
                            new_row["sdeceased"] = donor_info["sdeceased"]
                            new_row["language"] = donor_info["language"]
                            new_row["suffix"] = donor_info["suffix"]

                    # Use concat to add the new row to the existing DataFrame
                    mongo_dataframe = pd.concat(
                        [mongo_dataframe, pd.DataFrame([new_row])],
                        ignore_index=True,
                    )

                    if False:
                        pprint.pprint(new_row)

                    clear_df = True

        # This allows us to test without a real connection to MongoDB.
        #

        # Save both images and data dataframes to files in case we need
        # to look at them.
        #
        if testing:
            # mongo_dataframe.to_csv(f"{base_batch_name}.csv", index=False)
            mongo_dataframe.to_csv(
                f"{base_batch_name}.csv",
                columns=[
                    "constid",
                    "checkBack",
                    "checkFront",
                    "formBack",
                    "formFront",
                    "cc_exp",
                    "cc_name",
                    "cc_num",
                    "cc_type",
                    "chk_num",
                    "chk_date",
                    "gftamt",
                    "email",
                    "package",
                    "phone",
                    "last",
                    "first",
                    "address1",
                    "city",
                    "note",
                    "misc4",
                ],
                index=False,
            )

        if not testing:
            # Load the data into MongoDB.

            print_phase_separator(f"Uploading batch {batch} into MongoDB.")
            mongo_util_obj.load_dataframe_into_mongodb(mongo_dataframe)
            total_donations_for_batch = len(mongo_dataframe)

            # Send email to email list to let them know the batches
            # have been uploaded and are ready for data validation.
            print_phase_separator("Notifying users of new batches that are available.")

            # Make sure we get the email sent.
            email_sent = False

            while not email_sent:
                # Email an the mail list that notifies that files
                # have been processed for a batch.
                email_sent = email_message(
                    batch, total_donations_for_batch, email_password
                )

                # This will post the batch to Trello.
                _ = email_trello(
                    batch, total_donations_for_batch, scan_utils_obj, email_password
                )

            scan_utils_obj.archive_batch(batch)

        print_phase_separator("Processed a total of 1 batch(es).")

        print(f"Copying {batch} to the archive directory.")

        print_phase_separator("Saving batch(es) that were processed.")


# Function to get name and address using OpenAI, with redaction included
#


def capital_campaign_form_get_name_address_donor_id(base64_image, the_api_key):
    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Validate the Base64 image
        if not base64_image or not isinstance(base64_image, str):
            raise ValueError("Invalid or missing Base64 image.")

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a helpful assistant that responds in text. Help me with finding out the donor ID, "
                        "name, and address from this image. Return it as a string with data separated by `::`, with no "
                        "other information or newline characters. The donor ID will appear above the name and address "
                        "information. If nothing can be found, return empty strings."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the donor ID, name, and address in this image?",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{base64_image}",
                            },
                        },
                    ],
                },
            ],
            temperature=0.0,
        )

        # Extract response content
        info_back = response.choices[0].message.content.strip()

        # Split into donor ID and name/address
        if "::" in info_back:
            donor_id, name_address_info = info_back.split("::", 1)

            # Do a sanity check on the donor_id if any since we are trying to
            # get it from something other than a bar code. If it isn't reasonable
            # just set it to blank and let the user enter it.
            if not validate_constid(donor_id):
                donor_id = ""
        else:
            donor_id, name_address_info = "", ""

        return donor_id.strip(), name_address_info.strip()

    except Exception as e:
        print(f"Exception: {e}")
        return "UNKNOWN", ""


# Try OpenAI to get the exp date.
#
def get_expiration_date_from_open_ai(image_base64, api_key=None):

    # Get a valid MM and YY from the string.
    #
    def validate_expiration_date(info_back):
        # Check if the result matches the MM/YY format
        match = re.fullmatch(r"\b(0?[1-9]|1[0-2])[\/\-, ]?([0-9]{2})\b", info_back)
        if match:
            month, year = match.groups()
            return f"{int(month):02d}/{year}"  # Ensure the format is MM/YY
        return ""

    try:
        print("Trying OpenAI to extract expiration date from base64 image")

        MODEL = "gpt-4o"
        client = OpenAI(api_key=api_key)

        # Send the base64 image in the API request
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Extract only the expiration date from the provided image in the exact format MM/YY (e.g., 05/24). If no valid expiration date is found, return an empty string. Do not include any additional text or explanation in your response.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the expiration date?",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{image_base64}"
                            },
                        },
                    ],
                },
            ],
            temperature=0.0,
        )

        info_back = response.choices[0].message.content.strip()

        print(f"Extracted expiration date content: {info_back}")

        # Validate and return the expiration date
        return validate_expiration_date(info_back)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


# Get the donation amount from a string.
#
def get_donation_amount(the_string, the_api_key=None):
    def ensure_float_string(info_back):
        try:
            # Clean the input by removing non-numeric characters except '.' and ','
            cleaned_value = "".join(
                c for c in info_back if c.isdigit() or c in [".", ","]
            ).replace(",", "")
            # Convert to float and return as a string with two decimal places
            return f"{float(cleaned_value):.2f}"
        except (ValueError, TypeError):
            # Return "0.0" if the input is invalid or cannot be processed
            print("CRAP...")
            return "0.0"

    try:
        # Do a sanity check to see if there is any digits in the string.
        #
        if not any(char.isdigit() for char in the_string):
            return "0.0"

        print(f"Trying OpenAI to get the amount: {the_string}")

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Send the string in the API request
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant. Extract the donation amount from the provided text and return it as a number with two decimal places. Handle the following cases: 1. If the amount includes spaces or extra characters (e.g., '1.000 .00'), clean it and return as '1000.00'. 2. If the amount contains commas (e.g., '1,000.00'), treat them as thousand separators and return '1000.00'. 3. If the amount includes a currency symbol (e.g., '$100.00'), ignore the symbol and return '100.00'. 4. If the amount is written in words (e.g., 'one thousand dollars'), return '1000.00'. 5. If the amount exceeds '10000.00', divide it by 100 and return the result (e.g., '75000.00' should be returned as '750.00'). 6. If no valid amount is found in the text, return '0.0'. Always return only the amount as a numeric string with two decimal places, and handle edge cases robustly with no additional information."
                    # "content": "You are a helpful assistant. Extract the donation amount from the provided text and return it as a number with two decimal places. Handle the following cases: 1. If the amount includes spaces or extra characters (e.g., '1.000 .00'), clean it and return as '1000.00'. 2. If the amount contains commas (e.g., '1,000.00'), treat them as thousand separators and return '1000.00'. 3. If the amount includes a currency symbol (e.g., '$100.00'), ignore the symbol and return '100.00' 4. If the amount is written in words (e.g., 'one thousand dollars'), return '1000.00'. 5. If no valid amount is found in the text, return '0.0'. Always return only the amount as a numeric string with two decimal places, and handle edge cases robustlyand return no additional information.",
                },
                {
                    "role": "user",
                    "content": f"What is the donation amount? The input is: {the_string}",
                },
            ],
            temperature=0.0,
        )

        info_back = response.choices[0].message.content.strip()

        print(f"|{info_back}|")

        return ensure_float_string(info_back)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "0.0"


# ###############################################################################################################################
#                                        VERSION 3 ROUTINES TO PERFORM DATA EXTRACTIONS                                         #
# ###############################################################################################################################

# Crop an image with the bounding box and return as a base64 string.
#


def crop_image_to_base64(
    image_path,
    bounding_box=None,
    enhance_handwriting=True,
    enhancement_level="medium",
    debug=False,
):
    """
    Processes an image and converts it to base64 with robust error handling and debugging.

    Args:
        image_path (str): Path to the image file
        bounding_box (dict, optional): Dictionary with percentage coordinates
        enhance_handwriting (bool): Whether to enhance handwriting
        enhancement_level (str): Level of enhancement - "light", "medium", or "aggressive"
        debug (bool): Whether to print detailed debugging information

    Returns:
        str: Base64 encoded string of the processed image
    """

    # Open the image
    try:
        image = Image.open(image_path)
        if debug:
            print(f"Original image mode: {image.mode}")
            print(f"Original image size: {image.size}")

        # Ensure we're working with RGB (for color) or L (for grayscale)
        if image.mode not in ["RGB", "L"]:
            if debug:
                print(f"Converting image from {image.mode} to RGB")
            image = image.convert("RGB")
    except Exception as e:
        print(f"Error: Could not open or convert image. {e}")
        return ""

    # Process the cropping if bounding box is provided
    if bounding_box is not None:
        try:
            # Extract bounding box percentages
            x1_percent = bounding_box["x_upper_left_%"]
            y1_percent = bounding_box["y_upper_left_%"]
            x2_percent = bounding_box["x_lower_right_%"]
            y2_percent = bounding_box["y_lower_right_%"]

            # Get the dimensions of the image
            image_width, image_height = image.size

            # Calculate bounding box in pixels
            x1 = int(x1_percent * image_width)
            y1 = int(y1_percent * image_height)
            x2 = int(x2_percent * image_width)
            y2 = int(y2_percent * image_height)

            # Ensure coordinates are within image bounds
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(image_width, x2), min(image_height, y2)

            # Crop the image
            processed_image = image.crop((x1, y1, x2, y2))
            if debug:
                print(f"Cropped image mode: {processed_image.mode}")
                print(f"Cropped image size: {processed_image.size}")
        except KeyError as e:
            print(f"Error: Missing key in bounding box dictionary. {e}")
            return ""
    else:
        # Use the entire image if no bounding box is provided
        processed_image = image

    # Apply handwriting enhancement if requested
    if enhance_handwriting:
        original = processed_image.copy()  # Make a copy for backup

        try:
            # Determine if we need to work in grayscale
            is_aggressive = enhancement_level == "aggressive"

            # Safe conversion to the appropriate mode for enhancement
            if is_aggressive and processed_image.mode != "L":
                if debug:
                    print("Converting to grayscale for aggressive enhancement")
                processed_image = processed_image.convert("L")
            elif not is_aggressive and processed_image.mode != "RGB":
                if debug:
                    print("Converting to RGB for non-aggressive enhancement")
                processed_image = processed_image.convert("RGB")

            if debug:
                print(f"Pre-enhancement image mode: {processed_image.mode}")

            # Define enhancement parameters
            params = {
                "light": {"contrast": 1.2, "sharpness": 1.2},
                "medium": {"contrast": 1.4, "sharpness": 1.4},
                "aggressive": {"contrast": 1.8, "sharpness": 1.8, "threshold": 180},
            }

            # Get parameters for selected level
            level_params = params.get(enhancement_level, params["medium"])

            # Apply contrast enhancement
            if debug:
                print(f"Applying contrast factor: {level_params['contrast']}")
            enhancer = ImageEnhance.Contrast(processed_image)
            processed_image = enhancer.enhance(level_params["contrast"])

            # Apply sharpness enhancement
            if debug:
                print(f"Applying sharpness factor: {level_params['sharpness']}")
            enhancer = ImageEnhance.Sharpness(processed_image)
            processed_image = enhancer.enhance(level_params["sharpness"])

            # Apply thresholding for aggressive mode only
            if is_aggressive:
                if debug:
                    print(f"Applying threshold: {level_params.get('threshold', 180)}")
                threshold = level_params.get("threshold", 180)
                processed_image = processed_image.point(
                    lambda p: 255 if p > threshold else 0
                )

            if debug:
                print(f"Post-enhancement image mode: {processed_image.mode}")

        except Exception as e:
            print(
                f"Warning: Handwriting enhancement failed. Returning original image. {str(e)}"
            )
            if debug:
                import traceback

                traceback.print_exc()
            processed_image = original  # Revert to original if enhancement fails

    # Convert the processed image to a Base64 string
    try:
        buffered = BytesIO()
        processed_image.save(buffered, format="PNG")
        base64_image = base64.b64encode(buffered.getvalue()).decode("utf-8")
        return base64_image
        #
        # buffered = BytesIO()
        # processed_image.save(buffered, format="PNG")
        # base64_image = base64.b64encode(buffered.getvalue()).decode("utf-8")
        # # Save the image to a file
        # with open("base64.png", "wb") as f:
        #     f.write(buffered.getvalue())
        # input("REVIEW IMAGE")
        # return base64_image

    except Exception as e:
        print(f"Error: Could not convert image to Base64. {e}")
        return ""


# Get a bounding box for what we are going to extract.
#
def get_bounding_box(bounding_boxes, key):
    try:
        return bounding_boxes[key]
    except KeyError:
        raise KeyError(f"Bounding box with key '{key}' not found.")


# Create a dictionary of bounding boxes from predefined data.
#
# Returns:
#     dict: A dictionary with bounding box data.
#
def create_bounding_boxes():
    data = """
    data,x_upper_left_%,y_upper_left_%,x_lower_right_%,y_lower_right_%
    cc_num_f1,0.12745869394177814,0.508364312267658,0.508654602675059,0.5966542750929368
    exp_date_f1,0.36742722265932337,0.7333948339483395,0.5114083398898505,0.827490774907749
    total_pledge_f1,0.22541306058221872,0.33117483811285847,0.498426435877262,0.42183163737280294
    chk_num_date_amt,0.44453186467348543,0.005115089514066497,0.996066089693155,0.8269394714407502
    check_name_address,0.0011801730920535012,0.0025575447570332483,0.5357985837922895,0.32395566922421143
    cap_cc_num,0.508654602675059,0.7183856502242153,0.967741935483871,0.8233183856502242
    cap_exp,0.510228166797797,0.8304932735426009,0.7863886703383163,0.8941704035874439
    cap_donor_name,0.044846577498033044,0.22390722569134702,0.544846577498033,0.632471008028546
    package_f1,0.03855232100708104,0.26716141001855287,0.30881195908733283,0.35992578849721707
    pew_cc_num,0.24980330448465776,0.3778857837181045,0.8709677419354839,0.4738760631834751
    pew_exp,0.4252557041699449,0.6488456865127582,0.6467348544453186,0.7521263669501823
    amount_cc,0.22777340676632574,0.3210332103321033,0.498426435877262,0.42712177121771217
    pew_amount,0.31156569630212433,0.003745318352059925,0.516522423288749,0.10237203495630462
    cap_amount,0.2010228166797797,0.5741071428571428,0.4626278520849725,0.6794642857142857
    gift_id,0.0035405192761605035,0.8288169200264376,0.998426435877262,0.9973562458691342
    gift_payment_amount,0.496066089693155,0.29438822447102114,0.6742722265932337,0.3873045078196872
    donor_id_bb_payment,0.0011801730920535012,0.573502722323049,0.4287962234461054,0.8747731397459165
    upper_check_bb,0.0023603461841070024,0.00510204081632653,0.9972462627852084,0.6284013605442177
    cc_upper_bb,0.0023603461841070024,0.015873015873015872,0.8076317859952793,0.6373626373626373
    cc_lower_bb,0.0023603461841070024,0.6777777777777778,0.5318646734854445,0.850925925925926
    """

    # Split the lines and process the data
    lines = data.strip().split("\n")
    header = [h.strip() for h in lines[0].split(",")[1:]]  # Strip spaces in headers
    rows = [
        [cell.strip() for cell in line.split(",")] for line in lines[1:]
    ]  # Strip spaces in rows

    # Build and return the dictionary
    return {
        row[0]: {header[i]: float(row[i + 1]) for i in range(len(header))}
        for row in rows
    }


# Extract MM/YY from a string with various date formats.
#


def get_exp_date(input_string):

    # Month name to number mapping
    month_map = {
        "jan": "01",
        "january": "01",
        "feb": "02",
        "february": "02",
        "mar": "03",
        "march": "03",
        "apr": "04",
        "april": "04",
        "may": "05",
        "jun": "06",
        "june": "06",
        "jul": "07",
        "july": "07",
        "aug": "08",
        "august": "08",
        "sep": "09",
        "sept": "09",
        "september": "09",
        "oct": "10",
        "october": "10",
        "nov": "11",
        "november": "11",
        "dec": "12",
        "december": "12",
    }

    def is_valid_month_year(month, year):
        """Check if month (MM) and year (YY) are valid."""
        try:
            return 1 <= int(month) <= 12 and 0 <= int(year) <= 99
        except ValueError:
            return False

    def match_month_name(s):
        """Match a month name and extract the corresponding MM/YY."""
        for month_name, month_num in month_map.items():
            if month_name in s:
                year_match = re.search(r"\d{2}", s)  # Look for a 2-digit year
                if year_match:
                    year = year_match.group()
                    if is_valid_month_year(month_num, year):
                        return f"{month_num}/{year}"
        return None

    def match_numbers(s):
        """Match numeric formats and extract MM/YY."""
        numbers = re.findall(r"\d+", s)
        if len(numbers) >= 2:
            # Take first as month, second as year
            month, year = numbers[0].zfill(2), numbers[1].zfill(2)
            if is_valid_month_year(month, year):
                return f"{month}/{year}"
        elif len(numbers) == 1 and len(numbers[0]) >= 3:
            # Handle concatenated format like "125" -> "01/25"
            num = numbers[0]
            month, year = num[:-2].zfill(2), num[-2:]
            if is_valid_month_year(month, year):
                return f"{month}/{year}"
        return None

    # Normalize input and try to extract MM/YY
    input_string = input_string.lower().strip()
    print(f"Input: |{input_string}|")
    result = match_month_name(input_string) or match_numbers(input_string)

    return result or ""


# Get the credit card number from the text.
#
def get_cc_number(full_text):
    try:
        # Replace any / or \ with 1 in the full text
        full_text = full_text.replace("/", "1").replace("\\", "1")

        # Split the full text into lines
        lines = full_text.splitlines()

        # Filter and extract lines with 10 or more digits
        valid_numbers = []
        for line in lines:
            # Keep only digits in the line
            digits_only = "".join(filter(str.isdigit, line))
            print(
                f"Line: {line} -> Digits Only: {digits_only} (Count: {len(digits_only)})"
            )
            if len(digits_only) >= 10:
                # Truncate to the first 16 digits if longer
                truncated_number = digits_only[:16]
                valid_numbers.append(truncated_number)

        # Combine all valid numbers into a single string
        cc_number = " ".join(valid_numbers)

        return validate_credit_card(cc_number)

    except Exception as e:
        print(f"Error: {e}")
        return "", False, ""


# Validates the credit card number using the Luhn algorithm and determines the card type.
#
# Returns:
#     tuple: (formatted_number, is_valid, card_type)
#         - formatted_number (str): The credit card number formatted in groups of 4 digits.
#         - is_valid (bool): True if the number is valid, False otherwise.
#         - card_type (str): The type of the credit card (e.g., Visa, Mastercard).
#
def validate_credit_card(cc_number):
    try:
        # Helper function to calculate Luhn checksum correctly
        def luhn_checksum(card_number):
            digits = [int(d) for d in str(card_number)]

            # Double every second digit from right to left
            # If positions are 0-indexed from right, double odd-indexed digits (1,3,5...)
            for i in range(
                len(digits) - 2, -1, -2
            ):  # Start from second-to-last digit, go backwards by 2
                digits[i] *= 2
                if digits[i] > 9:
                    digits[
                        i
                    ] -= 9  # Equivalent to summing the digits (10→1, 12→3, 14→5, 16→7, 18→9)

            # Sum all digits
            checksum = sum(digits)

            # If sum modulo 10 is 0, then valid
            return checksum % 10

        # Helper function to determine the card type and valid lengths
        def get_card_type(card_number):
            card_types = {
                "Visa": lambda x: x.startswith("4") and len(x) in (13, 16, 19),
                "Mastercard": lambda x: (x.startswith("5") and len(x) == 16)
                or (x.startswith(("222100", "272099")) and len(x) == 16),
                "Discover": lambda x: (
                    x.startswith("6011")
                    or x.startswith("65")
                    or (x.startswith("644") and len(x[3:]) <= 7)
                    or (599999 < int(x[:6]) < 650000)
                )
                and len(x) in (16, 19),
                "American Express": lambda x: x.startswith(("34", "37"))
                and len(x) == 15,
                "Diners Club": lambda x: x.startswith(("30", "36", "38", "39"))
                and len(x) in (14, 16),
                "JCB": lambda x: (
                    x.startswith("35") or x.startswith("2131") or x.startswith("1800")
                )
                and len(x) in (15, 16, 19),
                "UnionPay": lambda x: x.startswith("62") and len(x) in (16, 17, 18, 19),
            }
            for card_type, condition in card_types.items():
                if condition(card_number):
                    return card_type
            return ""

        # Clean and validate input
        cc_number = str(cc_number).replace(" ", "").replace("-", "").replace(",", "")
        if not cc_number or not cc_number.isdigit():
            return "", False, ""

        # Check length before proceeding further
        if len(cc_number) < 13 or len(cc_number) > 19:
            return "", False, ""

        # Determine card type
        card_type = get_card_type(cc_number)
        if not card_type:
            return "", False, ""

        # Validate Luhn checksum
        if luhn_checksum(cc_number) == 0:
            formatted_number = " ".join(
                [cc_number[i : i + 4] for i in range(0, len(cc_number), 4)]
            )
            return formatted_number, True, card_type

        return "", False, ""

    except Exception as e:
        print(f"Error: {e}")
        return "", False, "", f"Error: {str(e)}"


def remove_non_digits(input_str):
    try:
        # Use regex to remove all characters except digits and decimal point
        cleaned_str = re.sub(r"[^\d.]", "", str(input_str))

        # Convert to float, format to 2 decimal places, and return as string
        return f"{float(cleaned_str):.2f}" if cleaned_str else "0.0"

    except ValueError:
        return "0.0"
    except Exception as e:
        print(f"Error: {e}")
        return "0.0"


def int_remove_non_digits(input_str):
    try:
        # Use regex to remove all characters except digits and decimal point
        cleaned_str = re.sub(r"[^\d.]", "", str(input_str))

        # Handle empty string case
        if not cleaned_str:
            return "1"  # Default to 1 for empty string

        # Convert to float, then to int, then to string
        # This handles decimal values by truncating
        return str(int(float(cleaned_str)))
    except ValueError:
        return "1"  # Default to 1 for value errors
    except Exception as e:
        print(f"Error: {e}")
        return "1"  # Default to 1 for any other errors


# Get the date, amount and check number.
#
def check_get_date_amount_chk_num(base64_image, the_api_key):
    def reformat_date(date_str):
        try:
            # Parse the input date string
            date_obj = parser.parse(date_str)

            # Get the current year and surrounding years
            current_date = datetime.now()
            current_year = current_date.year
            previous_year = current_year - 1
            next_year = current_year + 1

            # Heuristic check: if the year is not within previous, current, or next year, set it to the current year
            if date_obj.year not in {previous_year, current_year, next_year}:
                date_obj = date_obj.replace(year=current_year)

            # Format the date into MM/DD/YY without adjusting the month
            formatted_date = date_obj.strftime("%m/%d/%y")
            return formatted_date

        except Exception as e:
            print(f"Error occurred: {e}")
            return ""

    try:
        if not base64_image:
            return "", "", ""

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me find out the check date (e.g., format MM/DD/YY), check amount (always with decimals), and check number. Return as strings only, separated by :: and no other information. If anything is missing, make it blank.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the check date, amount, and check number on this check?",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{base64_image}"
                            },
                        },
                    ],
                },
            ],
            temperature=0.0,
        )

        info_back = response.choices[0].message.content

        print(f"Info Back: {info_back}")

        the_date, amount, check_number = info_back.split("::")

        return (
            reformat_date(the_date),
            remove_non_digits(amount),
            check_number.strip(),
        )

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "", "0.0", ""


# Get the name and address from the upper left corner of the check.
#
def check_get_name_address(base64_image, the_api_key):
    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in markdown. Help me find out the name and address from this form and return it as a single string with no other information. If nothing can be found, return an empty string with no quotes.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the name and address on this form?",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{base64_image}"
                            },
                        },
                    ],
                },
            ],
            temperature=0.0,
        )

        info_back = response.choices[0].message.content

        # Clean up the response by removing extra whitespace or newlines
        info_back = re.sub(r"[\r\n]+", " ", info_back).strip()

        return info_back.upper()

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


# Check exp data on cc to see if it is valid.
#
def is_valid_exp_date(exp_date):
    if not exp_date:
        return False
    # Check if format is MM/YY using regex
    if not re.match(r"^\d{1,2}/\d{2}$", exp_date):
        return False
    try:
        # Split the date into month and year
        month, year = map(int, exp_date.split("/"))
        # Validate month range
        if not (1 <= month <= 12):
            return False
        # Convert two-digit year to four-digit year
        full_year = 2000 + year if year < 100 else year
        # Get current date
        now = datetime.now()
        # Check if expiration date is in the future
        return full_year > now.year or (full_year == now.year and month >= now.month)
    except ValueError:
        return False


# OCR data from an image. A callback function is provided to do post processing on the data returned.
#
def process_image_with_azure(
    base64_image,
    callback_fn=None,
    api_key=None,
    open_ai_key=None,
    endpoint="https://lctestocr.cognitiveservices.azure.com/",
    save_image=False,
    save_directory="./",
    print_result=False,
):
    try:
        # Validate the Base64 image
        if not base64_image or not isinstance(base64_image, str):
            print("Invalid or zero-length Base64 image provided.")
            return ""

        # Attempt to decode the Base64 image
        try:
            image_data = base64.b64decode(base64_image)
            if not image_data:
                print("Decoded image data is empty.")
                return ""
        except Exception as e:
            print(f"Error decoding Base64 image: {e}")
            return ""

        # Save the image with a UUID name if required
        if save_image:
            if not os.path.exists(save_directory):
                os.makedirs(save_directory)
            unique_filename = f"{uuid.uuid4()}.png"
            image_save_path = os.path.join(save_directory, unique_filename)
            with open(image_save_path, "wb") as file:
                file.write(image_data)
            print(f"Image saved to {image_save_path}")

        # Create the client
        client = ImageAnalysisClient(
            endpoint=endpoint,
            credential=AzureKeyCredential(api_key),
            api_version="2024-02-01",
        )

        # Analyze the image
        result = client.analyze(
            image_data=image_data,
            visual_features=[VisualFeatures.READ],
        )

        # Optionally print the full result
        if print_result:
            print("Full Azure OCR Result:")
            print(result)

        # Extract text from the result
        lines = []
        if result.read is not None:
            for block in result.read.blocks:
                for line in block.lines:
                    if print_result:
                        print(f"Extracted line: {line.text}")
                    lines.append(line.text)

        full_text = " ".join(lines)

        if print_result:
            print(f"Complete extracted text: {full_text}")

        # Check if a callback function is provided and callable
        if callback_fn and callable(callback_fn):
            try:
                # There are cases we want OpenAI to try.
                if open_ai_key:
                    return callback_fn(full_text, open_ai_key)
                return callback_fn(full_text)
            except Exception as cb_error:
                print(f"Error in callback function: {cb_error}")
                return ""
        elif callback_fn:
            print("Provided callback_fn is not callable.")

        return full_text

    except Exception as e:
        print(f"Exception during OCR processing: {e}")
        return ""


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


# ########################### MAIN LOOP ############################

if __name__ == "__main__":
    # Create an instance of TOMLConfig with the path to your TOML file
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    # Get what version of the extraction we are going to use.
    run_v4_extraction = oca_config.get_value("run_v4_extraction")

    # Load in the valid package code list from the TOML.
    valid_package_codes = oca_config.get_value("package_codes.valid")

    use_multiprocessing = oca_config.get_value("use_multiprocessing_scans")
    we_are_testing = oca_config.get_value("testing_scans")

    print_phase_separator("Multiprocessing and Testing Settings")
    print(f"Multiprocessing: {use_multiprocessing}")
    print(f"Scan Testing: {we_are_testing}")

    current_appeal = oca_config.get_value("current_appeal")

    print_phase_separator("Loading Parish and Donor Data")

    # Load the parish data.
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"),
            oca_config.get_value("parish_master"),
        )
    )

    print("Done reading parsih data.")

    # Load the master donor data.
    master_donor_data = DonorData(
        os.path.join(
            oca_config.get_value("config_path"),
            oca_config.get_value("donor_master"),
        ),
        os.path.join(
            oca_config.get_value("config_path"),
            oca_config.get_value("additional_donors"),
        ),
        oca_config,
    )

    print("Done reading donor data.")

    # Set up the objects for the scan utility and the MongoDB utility.
    scan_utils_obj = ScanUtil(parish_data)
    mongo_util_obj = MongoDBDataUtil(oca_config)

    # email_trello("batch_01037_03-11-2024-Transmittal-Trans_5-5_CC_SS", 17, scan_utils_obj)
    # email_trello("batch_01038_03-11-2024-Transmittal-Trans_5-5_CHKS_PC", 17, scan_utils_obj)

    # exit(1)

    # REMOVE - ONLY WHEN THE MONGODB should be RESET.
    #
    #
    #
    # mongo_util_obj.clear_collection()
    #
    #
    #
    # REMOVE

    # Create the output dataframe based on columns we need for SOME.
    # This is the information that will be uploaded into MongoDB.
    #
    mongo_dataframe = pd.DataFrame(columns=output_columns)

    print_phase_separator("Looking for new Batches to Process")

    batches_ready_to_process = scan_utils_obj.get_batches_ready_to_process()

    if len(batches_ready_to_process) == 0:
        print("No batches found.")
    else:
        print(f"Found {len(batches_ready_to_process)} batches to process.")
        print(batches_ready_to_process)

        # Break down batches into smaller lists of up to 8 items
        batch_groups = [
            batches_ready_to_process[i : i + 8]
            for i in range(0, len(batches_ready_to_process), 8)
        ]

        batches_processed = 0

        print_phase_separator("Starting Processing of ready batches.")

        # Process each group of batches
        batches_processed = 0
        for group in batch_groups:
            procs = []
            print(f"Processing group of batches ({len(group)} batches)...")

            # Start all processes in this group
            for batch in group:
                print(f"Process {str(batches_processed).zfill(2)} processing {batch}")
                if use_multiprocessing:
                    if run_v4_extraction:
                        print(f"Starting v4 extraction process for batch {batch}...")
                        proc = Process(
                            target=v4_process_a_batch,
                            args=(
                                batch,
                                scan_utils_obj,
                                master_donor_data,
                                mongo_util_obj,
                                current_appeal,
                                parish_data,
                                oca_config.get_value("api_key"),
                                oca_config.get_value("azure_key"),
                                oca_config.get_value("anthropic_api_key"),
                                valid_package_codes,
                                oca_config.get_value("email_password"),
                                we_are_testing,
                                False,
                            ),
                        )
                        proc.start()  # Start the process
                        procs.append(proc)  # Add to list of processes
                    else:
                        print(f"Starting v3 extraction process for batch {batch}...")
                        proc = Process(
                            target=v3_process_a_batch,
                            args=(
                                batch,
                                scan_utils_obj,
                                master_donor_data,
                                mongo_util_obj,
                                current_appeal,
                                parish_data,
                                oca_config.get_value("api_key"),
                                oca_config.get_value("azure_key"),
                                valid_package_codes,
                                oca_config.get_value("email_password"),
                                we_are_testing,
                            ),
                        )
                        proc.start()  # Start the process
                        procs.append(proc)  # Add to list of processes
                else:
                    print("Single process running each batch...\n\n")
                    if run_v4_extraction:
                        # Run directly in the main process
                        v4_process_a_batch(
                            batch,
                            scan_utils_obj,
                            master_donor_data,
                            mongo_util_obj,
                            current_appeal,
                            parish_data,
                            oca_config.get_value("api_key"),
                            oca_config.get_value("azure_key"),
                            oca_config.get_value("anthropic_api_key"),
                            valid_package_codes,
                            oca_config.get_value("email_password"),
                            we_are_testing,
                            True,
                        )
                    else:
                        v3_process_a_batch(
                            batch,
                            scan_utils_obj,
                            master_donor_data,
                            mongo_util_obj,
                            current_appeal,
                            parish_data,
                            oca_config.get_value("api_key"),
                            oca_config.get_value("azure_key"),
                            valid_package_codes,
                            oca_config.get_value("email_password"),
                            we_are_testing,
                        )
                batches_processed += 1

            # Wait for all processes in this group to complete
            if use_multiprocessing and procs:
                print(
                    f"Waiting for {len(procs)} processes in current group to complete..."
                )
                for proc in procs:
                    proc.join()
                print("All processes in group completed.")

        print(f"{batches_processed} total batches have been processed.")
