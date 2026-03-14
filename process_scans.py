# -----------------------------------------------------------------------------
#  Purpose: This script is process OCA batches. There are four types of
#           batch directories. Credit card, checks, cash and misc batches.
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

import ntpath
import os
import os.path
import pprint
import re
import shutil
import smtplib
import uuid
from datetime import date, datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from multiprocessing import Process
from shutil import copyfile

import cv2
import pandas as pd
from azure.cognitiveservices.vision.computervision import ComputerVisionClient
from azure.cognitiveservices.vision.computervision.models import OperationStatusCodes
from dateparser.search import search_dates
from msrest.authentication import CognitiveServicesCredentials
from pyzbar.pyzbar import decode

from config_reader import TOMLConfig
from donor_utils import DonorData
from mongo_utils import MongoDBDataUtil
from parish_utils import ParishData
from scan_utils import ScanUtil
from openai import OpenAI
import base64
from dateutil import parser
import time
from PIL import Image, ImageDraw, ImageEnhance
import cv2
import numpy as np

# Module-level config for secrets access
_oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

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
    "chk_date",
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


def format_to_float_with_two_decimals(s):
    try:
        # Convert to float and format
        return "{:.2f}".format(float(s))
    except ValueError:
        # Return the original string if it can't be converted to float
        return s


# ---------------------------------------------------------------------
# This is the code for extracting amount and date from check images.
# ---------------------------------------------------------------------


def new_extract_first_date(full_string, the_api_key):

    print(f"Processing {full_string}")

    MODEL = "gpt-4o"
    client = OpenAI(api_key=the_api_key)

    def within_x_days(date_str, days_threshold):
        try:
            date_obj = datetime.strptime(date_str, "%m-%d-%y")
            current_date = datetime.now()
            return (
                current_date - timedelta(days=days_threshold)
                <= date_obj
                <= current_date
            )
        except ValueError:
            return False

    def replace_year_with_current(date_str, use_current_year=True):
        for date_format in ("%m-%d-%Y", "%m-%d-%y", "%m/%d/%Y", "%m/%d/%y"):
            try:
                date_obj = datetime.strptime(date_str, date_format)
                target_year = (
                    datetime.now().year if use_current_year else datetime.now().year - 1
                )
                date_obj = date_obj.replace(year=target_year)
                return date_obj.strftime("%m-%d-%y")
            except ValueError:
                continue

        try:
            date_obj = datetime.strptime(date_str, "%m-%d-%y")
            return date_obj.strftime("%m-%d-%y")
        except ValueError:
            return ""

    prompt = (
        "Find the first date in the following text and return it in MM-DD-YY format. It can be forms like this 1211/23 where the / and/or - might be missing or a . and should be returned as 12-11-23"
        "Do not provide any explanation or additional text: "
        f"'{full_string}'"
    )

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Just return the date in MM-DD-YY format with no additional information.",
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0.0,
        )

        date_str = response.choices[0].message.content.strip()

        print(date_str)

        days_threshold = 120
        if not within_x_days(date_str, days_threshold):
            date_str = replace_year_with_current(date_str)
            if not within_x_days(date_str, days_threshold):
                date_str = replace_year_with_current(date_str, False)
                if not within_x_days(date_str, days_threshold):
                    return ""
                else:
                    return date_str

        return "".join(char for char in date_str if char.isdigit() or char == "-")

    except Exception as e:
        print(f"Error: {e}")
        return ""


# Parallel get the date for a redacted image.
#


def p_get_date(img_file, date_img):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        with open(date_img, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("=" * 50)
        print("Extracted text:")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    print(line.text)
                    lines.append(line.text)
            full_text = " ".join(lines)
            print(f":{full_text}:")

        date_log = date_img.replace(".png", ".txt")

        # ENABLE
        os.remove(date_img)

        # return llm_extract_dates_from_string(full_text)
        # Get the date from the full text and return it.
        # return updated_extract_dates_from_string(full_text)
        return new_extract_first_date(
            full_text, _oca_config.get_value("api_key")
        )

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


def extract_dollar_amounts_with_chatgpt(text):
    client = OpenAI(api_key=_oca_config.get_value("api_key"))

    try:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an assistant that extracts and formats monetary values from text. "
                        "Ensure all returned values are in proper numeric format without any non-numeric characters."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Extract the most likely single monetary values from the following text, ensuring they are in proper numeric format. "
                        f"If a number like '100 00' appears, interpret it as '100.00'. Remove any redundant characters like extra decimal points, "
                        f"so '100.00.0' should become '100.00'. Exclude non-numeric characters like commas and dollar signs. "
                        f"Process the text: '{text}'"
                    ),
                },
            ],
            temperature=0.1,
            max_tokens=100,
        )

        # Extract the content from the response
        extracted_text = response.choices[0].message.content.strip()

        # Split the extracted text by commas and clean up each amount
        amounts = [
            amount.strip() for amount in extracted_text.split(",") if amount.strip()
        ]

        return amounts

    except Exception as e:
        # Handle API errors gracefully
        print(f"An error occurred while communicating with OpenAI: {e}")
        return []


def format_amount_to_decimal(amount):
    """
    Convert and format a dollar amount to a decimal string with two decimal places.
    """
    try:
        amount = float(amount)
        # if amount >= 2500.00:
        #     amount /= 100.00
        return "{:.2f}".format(amount)
    except ValueError:
        return "0.00"


# Extract and format the maximum dollar amount from the text.
#
def get_the_amount(full_text):
    try:
        # First pass: Replace ',00 ', '0 00', and '0,00' with '0.00'
        intermediate_text = re.sub(r"(\d+)[ ,](00)", r"\1.\2", full_text)

        intermediate_text = re.sub(r"[^ \d.]+", "", intermediate_text)

        # Second pass: Remove everything except numbers, spaces, and the decimal point
        cleaned_text = re.sub(r"[^\d\s.]", "", intermediate_text)

        print(f"Full text: {full_text}\nCleaned Text: {cleaned_text}\n\n")

        # Call the function to extract dollar amounts using ChatGPT
        dollar_amounts = extract_dollar_amounts_with_chatgpt(cleaned_text)
        max_amount = max(map(float, dollar_amounts), default=0.0)

        # Format and return the maximum amount
        return format_amount_to_decimal(max_amount)
    except Exception as e:
        print(f"Error: {e}")
        return "0.00"


# Parallel get the amount from the check.
#


def p_get_amount(img_file, amount_file):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(amount_file, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    print(line.text)
                    lines.append(line.text)
            full_text = " ".join(lines)

        # Remove the amount file when finished.
        # ENABLE
        os.remove(amount_file)

        # Get the amount from the full text and return it.
        return get_the_amount(full_text)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "0.0"


def extract_dollar_amounts_with_chatgpt(text):

    client = OpenAI(api_key=_oca_config.get_value("api_key"))

    try:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an assistant that extracts and formats monetary values from text. "
                        "Ensure all returned values are in proper numeric format without any non-numeric characters."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Extract the most likely single monetary values from the following text, ensuring they are in proper numeric format. "
                        f"If a number like '100 00' appears, interpret it as '100.00'. Remove any redundant characters like extra decimal points, "
                        f"so '100.00.0' should become '100.00'. Exclude non-numeric characters like commas and dollar signs. Return each value seperated by ::"
                        f"Process the text: '{text}'"
                    ),
                },
            ],
            temperature=0.1,
            max_tokens=100,
        )

        # Extract the content from the response
        extracted_text = response.choices[0].message.content.strip()

        # Split the extracted text by commas and clean up each amount
        amounts = [
            amount.strip() for amount in extracted_text.split("::") if amount.strip()
        ]

        # Return the first amount found, or an empty string if none found
        return amounts[0] if amounts else ""

    except Exception as e:
        # Handle API errors gracefully
        print(f"An error occurred while communicating with OpenAI: {e}")
        return "0.00"


def p_get_written_amount(img_file, amount_file):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(amount_file, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    print(line.text)
                    lines.append(line.text)
            full_text = " ".join(lines)

        full_text = ""

        # Remove the amount file when finished.
        os.remove(amount_file)

        written_amount = extract_dollar_amounts_with_chatgpt(full_text)

        # Get the amount from the full text and return it.
        return written_amount

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "0.0"


# Get the amount from the check.
#


def p_get_name_address(img_file, name_address_img):
    def starts_with_pay_to(input_string):
        return input_string.lower().startswith("pay to")

    def contains_no_letters(input_string):
        return not any(char.isalpha() for char in input_string)

    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(name_address_img, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    if not contains_no_letters(line.text) and not starts_with_pay_to(
                        line.text
                    ):
                        print(line.text)
                        lines.append(line.text)
            full_text = " ".join(lines)
            print(f":{full_text}:")

        print("-" * 50)
        print("Cleaned Amount")

        # ENABLE
        os.remove(name_address_img)

        return full_text

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


def p_redact_except_written_amount(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the first rectangle (full width, top to 40% height)
        first_rectangle = (0, 0, width, int(height * 0.40))

        # Define the second rectangle (full width, 60% height to bottom)
        second_rectangle = (0, int(height * 0.60), width, height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


def p_redact_except_cc_number(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the first rectangle (full width, top to 55% height)
        first_rectangle = (0, 0, width, int(height * 0.52))

        # Define the second rectangle (full width, 60% height to bottom)
        second_rectangle = (0, int(height * 0.62), width, height)

        # Define the third rectangle (leftmost 10% width, full height)
        third_rectangle = (0, 0, int(width * 0.12), height)

        # Define the fourth rectangle (55% to rightmost width, full height)
        fourth_rectangle = (int(width * 0.52), 0, width, height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")
        draw.rectangle(third_rectangle, fill="white")
        draw.rectangle(fourth_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


def p_redact_all_but_exp_date(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the first rectangle
        first_rectangle = (0, 0, width, int(height * 0.74))

        # Define the second rectangle
        second_rectangle = (0, 0, int(width * 0.38), height)

        # Define the third rectangle
        third_rectangle = (int(width * 0.51), 0, width, height)

        # Define the fourth rectangle
        fourth_rectangle = (0, int(height * 0.85), width, height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")
        draw.rectangle(third_rectangle, fill="white")
        draw.rectangle(fourth_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


def p_redact_all_but_name(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the first rectangle
        first_rectangle = (0, 0, width, int(height * 0.82))

        # Define the second rectangle
        second_rectangle = (0, 0, int(width * 0.18), height)

        # Define the third rectangle
        third_rectangle = (int(width * 0.53), 0, width, height)

        # Define the fourth rectangle
        fourth_rectangle = (0, int(height * 0.95), width, height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")
        draw.rectangle(third_rectangle, fill="white")
        draw.rectangle(fourth_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


def p_redact_except_package_code(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Update for the latest mailing.
        first_rectangle = (0, 0, width, int(height * 0.24))

        # Define the second rectangle (full width, 39% height to bottom)
        second_rectangle = (0, int(height * 0.30), width, height)

        # Define the third rectangle (right half of the image)
        third_rectangle = (int(width * 0.09), 0, width, height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")
        draw.rectangle(third_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


def p_get_package_code(pkg_code_file):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(pkg_code_file, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    print(line.text)
                    lines.append(line.text)
            full_text = " ".join(lines)

        # Remove the OCR file when finished.
        os.remove(pkg_code_file)

        package_code_info = full_text.split("-", 1)[0].strip()

        # Check if the package code is longer than 3 characters
        if len(package_code_info) > 3:
            return ""

        return package_code_info

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


def p_get_exp_date(cc_exp_file):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(cc_exp_file, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    print(line.text)
                    lines.append(line.text)
            full_text = " ".join(lines)

        # Remove the OCR file when finished.
        os.remove(cc_exp_file)

        # Get the exp date from the full text and return it.
        digits_only = re.sub(r"\D", "", full_text.strip())

        # Insert a '/' after the first two digits and return the remaining digits
        formatted_result = digits_only[:2] + "/" + digits_only[2:]

        return formatted_result

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


# def p_get_cc_name(cc_name_file):
#     try:
#         # Set your Computer Vision subscription key and endpoint
#         subscription_key = _oca_config.get_value("azure_key")
#         endpoint = "https://lctestocr.cognitiveservices.azure.com/"

#         # Create a client
#         computervision_client = ComputerVisionClient(
#             endpoint, CognitiveServicesCredentials(subscription_key)
#         )

#         # Open the file "amount.png" in binary mode for reading.
#         with open(cc_name_file, "rb") as image_file:
#             # Pass the file object directly to the `read_in_stream` method.
#             recognize_results = computervision_client.read_in_stream(
#                 image_file, raw=True
#             )

#         # Get the operation location (URL with an ID at the end) from the response
#         operation_location_remote = recognize_results.headers["Operation-Location"]

#         # Grab the ID from the URL
#         operation_id = operation_location_remote.split("/")[-1]

#         # Call the "GET" API and wait for it to retrieve the results
#         while True:
#             get_printed_text_results = computervision_client.get_read_result(
#                 operation_id
#             )
#             if get_printed_text_results.status not in ["notStarted", "running"]:
#                 break

#         print("\n" + "=" * 50 + "\n")
#         print("Original")
#         print("-" * 50)

#         # Print the detected text, line by line
#         if get_printed_text_results.status == OperationStatusCodes.succeeded:
#             lines = []
#             for text_result in get_printed_text_results.analyze_result.read_results:
#                 for line in text_result.lines:
#                     print(line.text)
#                     lines.append(line.text)
#             full_text = " ".join(lines)

#         # Remove the OCR file when finished.
#         os.remove(cc_name_file)

#         # Get the name from the full text and return it.
#         return re.sub(r"[^a-zA-Z0-9\s]", "", full_text.strip())

#     except Exception as e:
#         print(f"Exception: {e} occurred.")
#         return ""


def p_get_cc_number(cc_code_file):
    try:
        # Set your Computer Vision subscription key and endpoint
        subscription_key = _oca_config.get_value("azure_key")
        endpoint = "https://lctestocr.cognitiveservices.azure.com/"

        # Create a client
        computervision_client = ComputerVisionClient(
            endpoint, CognitiveServicesCredentials(subscription_key)
        )

        # Open the file "amount.png" in binary mode for reading.
        with open(cc_code_file, "rb") as image_file:
            # Pass the file object directly to the `read_in_stream` method.
            recognize_results = computervision_client.read_in_stream(
                image_file, raw=True
            )

        # Get the operation location (URL with an ID at the end) from the response
        operation_location_remote = recognize_results.headers["Operation-Location"]

        # Grab the ID from the URL
        operation_id = operation_location_remote.split("/")[-1]

        # Call the "GET" API and wait for it to retrieve the results
        while True:
            get_printed_text_results = computervision_client.get_read_result(
                operation_id
            )
            if get_printed_text_results.status not in ["notStarted", "running"]:
                break

        print("\n" + "=" * 50 + "\n")
        print("Original")
        print("-" * 50)

        # Print the detected text, line by line
        # I only want numbers so filter everything out and remove lines with less than 10 digits.
        if get_printed_text_results.status == OperationStatusCodes.succeeded:
            lines = []
            for text_result in get_printed_text_results.analyze_result.read_results:
                for line in text_result.lines:
                    # Keep only digits in the line
                    digits_only = "".join(filter(str.isdigit, line.text))
                    # Print the number of digits remaining
                    print(
                        f"Line: {line.text} -> Digits: {digits_only} (Count: {len(digits_only)})"
                    )
                    # Add the line if it has 10 or more digits
                    if len(digits_only) >= 10:
                        lines.append(digits_only)
            full_text = " ".join(lines)
            print(f"Filtered Full Text: {full_text}")

        # Remove the OCR file when finished.
        os.remove(cc_code_file)

        # Get the amount from the full text and return it.
        return re.sub(r"\D", "", full_text.strip())

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return ""


def get_type_of_card_based_on_number(card_number):
    card_number = str(card_number)
    card_number = card_number.replace(" ", "").replace("-", "").replace(",", "")
    if card_number.startswith("4"):
        if len(card_number) == 13 or len(card_number) == 16:
            return "Visa"
    elif card_number.startswith("5"):
        if len(card_number) == 16:
            return "Mastercard"
    elif card_number.startswith("6"):
        if len(card_number) == 16:
            return "Discover"
    elif card_number.startswith("34") or card_number.startswith("37"):
        if len(card_number) == 15:
            return "American Express"
    elif (
        card_number.startswith("30")
        or card_number.startswith("36")
        or card_number.startswith("38")
        or card_number.startswith("39")
    ):
        if len(card_number) == 14:
            return "Diners Club"
    elif card_number.startswith("35"):
        if len(card_number) == 16:
            return "JCB"
    # Add more card types and conditions here as needed
    else:
        return ""


# The Luhn algorithm or Luhn formula, also known as the “modulus 10”
# or “mod 10” algorithm, named after its creator, IBM scientist Hans
# Peter Luhn, is a simple checksum formula used to validate a variety
# of identification numbers, such as credit card numbers, IMEI numbers,
# National Provider Identifier numbers, etc.
# The algorithm is in the public domain and is in wide use today.
# It is specified in ISO/IEC 7812–1. It is not intended to be a
# cryptographically secure hash function; it was designed to protect against
# accidental errors, not malicious attacks. Most credit cards and many
# government identification numbers use the algorithm as a simple method
# of distinguishing valid numbers from mistyped or otherwise incorrect numbers.
#
# How does it work?
#
# Luhn’s algorithm consists of the following three steps. They are,
#
# 1. Starting from the rightmost digit, double every second digit.
#             3 - 7 - 5 - 6 - 2 - 1 - 9 - 8 - 6 - 7
#       x 2   3  14   5  12   2   2   9  16   6  14
#
# 2. If the result is greater than 10, i,e if the result is a two-digit number
#    add the individual digits to make it a single digit. In the above example,
#    we have 4 two-digit numbers such as 10, 18, 18, and 18. Add the individual
#    digits to make it 1, 9, 9, and 9.
#
#           3  14   5  12   2   2   9  16   6  14
#           3 + 5 + 5 + 3 + 2 + 2 + 9 + 7 + 6 + 5 = 47 % 10 = 7 Non valid number
#
# 3. Add all the digits together and find the sum. If the modulus of the sum
#    is 0 or in other words if the sum is a multiple of 10, the credit card
#    number is valid.
#
#           3 + 5 + 5 + 3 + 2 + 2 + 9 + 7 + 6 + 5 = 47 % 10 = 7 Non valid #
#


def luhn_checksum(card_number):
    def digits_of(n):
        return [int(d) for d in str(n)]

    digits = digits_of(card_number)
    odd_digits = digits[-1::-2]
    even_digits = digits[-2::-2]
    checksum = 0
    checksum += sum(odd_digits)
    for d in even_digits:
        checksum += sum(digits_of(d * 2))
    return checksum % 10


def validate_cc_number(cc_number):
    cc_number = cc_number.replace(" ", "").replace("-", "").replace(",", "")

    if not cc_number:
        return "", False

    if not (cc_number.isdigit() and (len(cc_number) == 15 or len(cc_number) == 16)):
        return "", False

    if len(cc_number) == 15 and cc_number.startswith(("34", "37")):
        if luhn_checksum(cc_number) == 0:
            return " ".join([cc_number[i : i + 4] for i in range(0, 15, 4)]), True
        else:
            return "", False

    if len(cc_number) == 16 and cc_number[0] in ("4", "5", "6"):
        if luhn_checksum(cc_number) == 0:
            return " ".join([cc_number[i : i + 4] for i in range(0, 16, 4)]), True
        else:
            return "", False

    return (
        "",
        False,
    )


def p_redact_donation_amount(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the first rectangle (full width, top to 40% height)
        first_rectangle = (0, 0, width, int(height * 0.45))

        # Define the second rectangle (full width, 60% height to bottom)
        second_rectangle = (0, int(height * 0.55), width, height)

        # Define the third rectangle (left half of the image)
        third_rectangle = (0, 0, int(width * 0.50), height)

        # Draw the rectangles
        draw.rectangle(first_rectangle, fill="white")
        draw.rectangle(second_rectangle, fill="white")
        draw.rectangle(third_rectangle, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Parallel only keep the name and address on the top left corner of the image.
#


def p_redact_all_but_name_address(image_path):
    try:
        return None

        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the area for the white box (bottom 85% of the image)
        start_point = (0, int(0.35 * height))
        end_point = (width, height)

        # Draw the white rectangle
        draw.rectangle([start_point, end_point], fill="white")

        # Define the area for the white box (right half of the image)
        start_point = (int(width * 0.50), 0)
        end_point = (width, height)

        # Draw the white rectangle to redact the right half of the image
        draw.rectangle([start_point, end_point], fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Parallel redact everything on the check expect the date.
#


def p_redact_all_but_date(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the area for the first white box (top 15% of the image)
        start_point1 = (0, 0)
        end_point1 = (width, int(0.15 * height))

        # Draw the first white rectangle
        draw.rectangle([start_point1, end_point1], fill="white")

        # Define the area for the second white box (bottom 50% of the image)
        start_point2 = (0, int(0.35 * height))
        end_point2 = (width, height)

        # Draw the second white rectangle
        draw.rectangle([start_point2, end_point2], fill="white")

        # Define the area for the third white box (left half of the image)
        start_point3 = (0, 0)
        end_point3 = (int(width * 0.50), height)

        # Draw the third white rectangle
        draw.rectangle([start_point3, end_point3], fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Parallel safe redact everything on the check expect the amount.
#


def p_redact_all_but_amount(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the area for the first white box (top 15% of the image)
        start_point1 = (0, 0)
        end_point1 = (width, int(0.32 * height))

        # Draw the first white rectangle
        draw.rectangle([start_point1, end_point1], fill="white")

        # Define the area for the second white box (bottom 50% of the image)
        start_point2 = (0, int(0.50 * height))
        end_point2 = (width, height)

        # Draw the second white rectangle
        draw.rectangle([start_point2, end_point2], fill="white")

        # Define the area for the third white box (left half of the image)
        start_point3 = (0, 0)
        end_point3 = (int(width * 0.75), height)

        # Draw the third white rectangle
        draw.rectangle([start_point3, end_point3], fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Send exception that occurred.
#
def email_exception(the_exception, the_procedure):
    email_to = "eroot@lclsystems.com"
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = _oca_config.get_value("email_password")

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
            msg["From"], msg["To"].split(",") + msg["Cc"].split(","), msg.as_string()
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


def email_trello(batch_id, number_of_donation_records, scan_utils):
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
            return ""

    email_to = "eroot+fhr2v49w3iewgvlmrol7@boards.trello.com"
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = _oca_config.get_value("email_password")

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
            msg["From"], msg["To"].split(",") + msg["Cc"].split(","), msg.as_string()
        )
        server.quit()
        print(f"{batch_id} successfully added to Trello board.")

        return True

    except Exception as e:
        print("Exception in sending email.")
        email_exception(e, "def email_trello")
        return False


# Notify by email what has been downloaded.
#


def email_message(batch_id, number_of_donation_records):
    email_to = (
        "eroot@lclsystems.com, ebroennle@directoneinc.com, jeisenberg@directoneinc.com"
    )
    email_from = "lcldataautomation@gmail.com"
    email_cc = ""
    email_password = _oca_config.get_value("email_password")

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
            msg["From"], msg["To"].split(",") + msg["Cc"].split(","), msg.as_string()
        )
        server.quit()
        print("Successfully sent email to %s" % (msg["To"]))
        print("Successfully sent email Cc %s" % (msg["Cc"]))
        print()

        return True

    except Exception as e:
        print("Exception in sending email.")
        email_exception(e, "def email_message")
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

    # Save the binary image
    png_file = image_file.replace(".png", "_bc_scan.png")
    success = cv2.imwrite(png_file, thresholded_image)

    # Check if the image was successfully saved
    if not success:
        print(f"Failed to save image at {png_file}")
        return None

    return png_file


# Read the bar code from a file.
#
# This function has been modified to allow for the barcode to be read
# from a special .png file that is created to make the forms black and white.
# To revert this back to the original function which will read the barcode
# from the unaltered image just change the if True to False


def read_bar_code(image_file, use_new_way=True):
    try:
        if use_new_way:
            bar_code_image = convert_to_bw_for_bar_code(image_file)
        else:
            bar_code_image = image_file

        if not bar_code_image:
            return ""
        else:
            img = Image.open(bar_code_image)
            result = decode(img)

            bar_code = ""
            for r in result:
                bar_code_type = str(r.type)

                # Only want CODE39 barcode skip QR and other barcode types.
                if bar_code_type == "CODE39" and bar_code == "":
                    bar_code = r.data.decode("utf-8")

            # The BMP must not be deleted.
            if bar_code_image.endswith(".png") and use_new_way:
                os.remove(bar_code_image)

            return bar_code

    except Exception as e:
        print(e)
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
        return BAD_IMAGE_INDEX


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


# Recursive copy file and allow directory to be there.
#
def recursive_overwrite(src, dest, ignore=None):
    if os.path.isdir(src):
        if not os.path.isdir(dest):
            os.makedirs(dest)
        files = os.listdir(src)
        if ignore is not None:
            ignored = ignore(src, files)
        else:
            ignored = set()
        for f in files:
            if f not in ignored:
                recursive_overwrite(os.path.join(src, f), os.path.join(dest, f), ignore)
    else:
        shutil.copyfile(src, dest)


# Return the check number from the dictionary if there is one. Return
# an empty string if there isn't a check number.
#
def get_check_number(check_dictionary, key):
    try:
        return check_dictionary[key]
    except KeyError:
        return ""


# Determine the most likely donation amount given the three values extracted
# via OCR - check amount, donation amount, and written amount on the check.
#


def determine_most_likely_value(val1, val2, val3):
    # Convert string values to floats, handling any non-numeric strings
    try:
        f_val1 = float(val1) if val1 else 0.0
        f_val2 = float(val2) if val2 else 0.0
        f_val3 = float(val3) if val3 else 0.0
    except ValueError:
        print("ret1")
        # Return '0.00' when conversion to float fails for any input
        return "0.00"

    # Filter out absolutely crazy values.
    if f_val1 > 100000.0:
        f_val1 = 0.0
    if f_val2 > 100000.0:
        f_val2 = 0.0
    if f_val3 > 100000.0:
        f_val3 = 0.0

    # If all values are 0.0, return '0.00' formatted as a string
    if f_val1 == 0.0 and f_val2 == 0.0 and f_val3 == 0.0:
        print("ret2")
        return "0.00"

    # Apply the original voting logic
    if f_val1 == f_val2 or f_val1 == f_val3:
        return (
            "{:.2f}".format(f_val1)
            if f_val1 != 0.0
            else "{:.2f}".format(f_val2)
            if f_val2 != 0.0
            else "{:.2f}".format(f_val3)
        )
    elif f_val2 == f_val3:
        return "{:.2f}".format(f_val2) if f_val2 != 0.0 else "{:.2f}".format(f_val1)
    else:
        # Determine the difference between the largest and smallest values
        max_value = max(f_val1, f_val2, f_val3)

        non_zero_values = [val for val in [f_val1, f_val2, f_val3] if val != 0.0]

        # Check if there are non-zero values
        if non_zero_values:
            # Determine the minimum non-zero value
            min_value = min(non_zero_values)
        else:
            # Handle the case where all values are zero
            # You can choose to return a specific value or raise an error
            return "0.00"  # Or handle this case as per your requirements

        # Check if min_value is not zero to avoid division by zero
        # Check the size ratio and return the minimum if the largest value is
        # greater than 10 times the smallest value.
        if min_value != 0.0 and max_value / min_value >= 10:
            # Return the minimum value formatted as a string
            return "{:.2f}".format(min_value)
        else:
            # If all three values are different and the difference is not greater than 15 times,
            # or min_value is zero, return the largest value formatted as a string
            return "{:.2f}".format(max_value)


def is_valid_package_code(package_code):
    valid_values = [
        "LCS",
        "LY1",
        "LY2",
        "LY3",
        "NDL",
        "NG1",
        "NG2",
        "NG3",
        "PCB",
        "PCL",
        "PCN",
        "SCS",
        "SY1",
        "SY2",
        "SY3",
        "U50",
        "PAS2",
    ]

    if package_code in valid_values or "CAP" in package_code:
        print(f"Valid package code |{package_code}|")
        return True
    else:
        print(f"Invalid package code |{package_code}|")
        return False


# This routine will read in a file that is generated by the check scanner.
# This file contains the check number from the Magnetic ink
# character recognition (MICR) at the bottom of the check.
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
def read_check_numbers(batch):
    chk_file = os.path.join(batch, "MICR Log.csv")

    check_number_dict = {}

    # This build the dictionary of image_name to check numbers.
    #
    def get_check_number(chk_info, image_name):
        try:
            if chk_info.startswith("@"):
                return False

            if chk_info.startswith(":") and chk_info.endswith("<"):
                segments = chk_info.split("<")
                results = [
                    seg.split(":")[-1] for seg in segments if seg.startswith(":")
                ]
                check_number_dict[image_name] = results[0]
                return True

            if "=" in chk_info:
                chk_num_parts = chk_info.split(":")
                final_chk_num_parts = chk_num_parts[2].split("=")
                check_number_dict[image_name] = final_chk_num_parts[0]
                return True

            elif chk_info.startswith(":"):
                less_count = chk_info.count("<")

                if less_count == 1:
                    chk_num_parts = chk_info.split("<")
                    check_number_dict[image_name] = chk_num_parts[1]
                    return True

                elif less_count == 2 or less_count == 3:
                    chk_num_parts = chk_info.split("<")
                    check_number_dict[image_name] = chk_num_parts[2]
                    return True

            elif chk_info.startswith("<"):
                chk_num_parts = chk_info.split("<")
                check_number_dict[image_name] = chk_num_parts[1]
                return True

            return False

        except Exception as e:
            print(f"{e} in get check numbers first exception handler")
            print(f"{image_name}|{chk_info}|")
            return False

    try:
        # Attempt to read in the check number file.
        #
        with open(chk_file) as f:
            lines = f.readlines()

        # Process each link in the check number file.
        #
        for line in lines:
            clean_string = line.strip()
            clean_string = clean_string.replace('"', "")
            clean_string = clean_string.replace("Scan", "Process")
            clean_string = clean_string.replace(".bmp", ".png")
            clean_string = clean_string.strip()
            if "_A." in clean_string:
                parts = clean_string.split(",")
                got_check_num = get_check_number(parts[2], ntpath.basename(parts[1]))

    except Exception as e:
        print(f"{e} in get check numbers second exception handler")
        return {}

    if check_number_dict:
        print(check_number_dict)

    return check_number_dict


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
            return "UNKNOWN", "No donor id was matched for check, phone, or email"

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
                        donor_found_phone, donor_info_phone = get_donor_info_cached(
                            phone_id
                        )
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
                        donor_found_email, donor_info_email = get_donor_info_cached(
                            email_id
                        )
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


# This is the new version that will start using OpenAI for extraction of check data.
#


def v2_process_a_batch(
    batch,
    scan_utils_obj,
    master_donor_data_obj,
    mongo_util_obj,
    current_appeal,
    parish_data,
    api_key,
):

    print_phase_separator("V2 Process Batch Running.")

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

    batch_parish, batch_transmittal = scan_utils_obj.extract_parish_and_transmittal(
        batch
    )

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

        chk_amount = 0.0
        chk_date = ""
        clear_df = True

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
            if scan_utils_obj.is_check(batch):
                new_row["payment_method"] = "Personal Check"
                new_row["gfpaymeth"] = "Personal Check"
                new_row["gftype"] = "Check"

                # Extraxt information from the front of the check.
                #
                if "_A" in image and is_odd(image_number):
                    print(f"Extracting check info from: {image}")

                    # Extract the check date, amount and number.
                    e_date, e_chk_amount, e_chk_num = v2_check_get_date_amount_chk_num(
                        image, api_key
                    )

                    print(f"Check Amount: {e_chk_amount}")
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
                        new_row["gftamt"] = "{:.2f}".format(float(e_chk_amount))
                    except Exception as e:
                        new_row["gftamt"] = "0.00"

                    # If we didn't get a donor id off the donation form from the barcode or exact match
                    # on phone or email lets try and fnd it using the names on the check.
                    #
                    if new_row["constid"] == "":
                        # Double check since we didn't get a constid off the form that the package
                        # code we did get is valid. This is due to us reading it off the form and it
                        # might be wrong.
                        if not is_valid_package_code(new_row["package"]):
                            new_row["package"] = ""

                        print("\nNo DONOR ID found now trying to find one....\n")

                        # Lets try to get the check info match for a donor.
                        name_address_string = v2_check_get_name_address(image, api_key)
                        the_donor_id = (
                            master_donor_data_obj.find_donor_id_with_name_and_address(
                                name_address_string
                            )
                        )

                        # We retrieved the email and phone if they exist on the form which is even so
                        # is checked before the check.
                        print(f"Searching for donor by email: {the_email}")
                        (
                            match_value,
                            the_email_donor_id,
                            found_email,
                        ) = master_donor_data_obj.find_best_email_match(the_email)
                        print(f"Email Match: {match_value} {the_email_donor_id}")

                        print(f"Searching for donor by phone: {the_phone}")
                        (
                            the_phone_donor_id,
                            what_was_found,
                        ) = master_donor_data_obj.search_for_donor_by_phone(the_phone)
                        if the_phone_donor_id:
                            print(f"{the_phone_donor_id} {what_was_found}")

                        print(
                            f"\nCheck Name Address Id {the_donor_id}\nEmail Id {the_email_donor_id}\nPhone Id {the_phone_donor_id}\n"
                        )

                        best_donor_id, match_criteria = best_donor_id_match(
                            the_donor_id,
                            the_phone_donor_id,
                            the_email_donor_id,
                            name_address_string,
                            master_donor_data_obj,
                        )

                        print(
                            f"\nBest Donor ID: {best_donor_id}\nBased on: {match_criteria}\n"
                        )

                        # time.sleep(10)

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
                                new_row["phone"] = the_phone
                                new_row["email"] = the_email

                                new_row["title"] = donor_info["title"]
                                new_row["deceased"] = donor_info["deceased"]
                                new_row["inactive"] = donor_info["inactive"]
                                new_row["sdeceased"] = donor_info["sdeceased"]
                                new_row["language"] = donor_info["language"]
                                new_row["suffix"] = donor_info["suffix"]

                    # Add the extracted information to the dataframe.
                    mongo_dataframe = pd.concat(
                        [mongo_dataframe, pd.DataFrame([new_row])], ignore_index=True
                    )

                    if False:
                        pprint.pprint(new_row)

                    # Since we added the data we can now clear and prepare for the next donor.
                    clear_df = True

                # This is the form which will contain the barcode that needs to be
                # read and will contain the donor id.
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

                    # Get the phone and email off the form this information is on the back of the
                    # form so use the B side to extract this.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        temp_image = image.replace("_A", "_B")
                        (
                            the_email,
                            the_phone,
                        ) = v2_capital_campaign_get_home_phone_and_email(
                            temp_image, api_key
                        )

                    else:

                        # Get the email and home phone number and package code.
                        print(
                            f"Extracting email and home phone package code from {image}"
                        )
                        (
                            the_email,
                            the_phone,
                            the_package_code,
                        ) = v2_get_home_phone_and_email_and_package_code(image, api_key)

                    # Set the package code.
                    #
                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"
                    elif "capcamp_" in batch.lower():
                        new_row["package"] = f"CAPCAMP {batch_transmittal}"
                    else:
                        if is_valid_package_code(the_package_code):
                            new_row["package"] = the_package_code

                    print(f"Package Code: {new_row['package']}")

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
                        ) = v2_capital_campaign_form_get_name_address_donor_id(
                            image, api_key
                        )

                    else:  # This is one of the original forms

                        # We try and read the bar code on the normal scan
                        # a BW verson.
                        bar_code_data_org = read_bar_code(image, False)
                        bar_code_data_bw = read_bar_code(image, True)

                        if bar_code_data_bw != "":
                            bar_code_data = bar_code_data_bw
                            print(f"BW Bar code data found: |{bar_code_data}|")
                        elif bar_code_data_org != "":
                            bar_code_data = bar_code_data_org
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

                    print(f"Getting CC info from {temp_image}")

                    if scan_utils_obj.is_credit(batch):

                        # Get the CC and Exp Date from either the capital campaign form or the old form.
                        #
                        if scan_utils_obj.is_campaign(batch):
                            ocr_cc_num, ocr_exp_date = v2_capaign_form_get_cc_exp_date(
                                temp_image, api_key
                            )
                            new_row["cc_exp"] = ocr_exp_date
                            final_cc_num, valid_cc_number = validate_cc_number(
                                ocr_cc_num
                            )
                        else:
                            ocr_exp_date = v2_old_form_get_exp_date(temp_image, api_key)
                            print(f"CC Exp Date Retrieved: {ocr_exp_date}")
                            new_row["cc_exp"] = ocr_exp_date

                            # Use the Azure Vision to try first.
                            #
                            cc_num_image = p_redact_except_cc_number(temp_image)
                            if cc_num_image is not None:
                                ocr_cc_num = p_get_cc_number(cc_num_image)
                                final_cc_num, valid_cc_number = validate_cc_number(
                                    ocr_cc_num
                                )

                        # If we have a good number set it and the type of card.
                        if valid_cc_number:
                            new_row["cc_num"] = final_cc_num
                            new_row["cc_type"] = get_type_of_card_based_on_number(
                                final_cc_num
                            )
                            print(f"|{final_cc_num}|")
                        else:
                            print(
                                "Did not get valid cc number from Azure trying Open AI : "
                            )

                            # Try OpenAI
                            ocr_cc_num = v2_old_form_get_cc_number(temp_image, api_key)
                            final_cc_num, valid_cc_number = validate_cc_number(
                                ocr_cc_num
                            )

                            if valid_cc_number:
                                new_row["cc_num"] = final_cc_num
                                new_row["cc_type"] = get_type_of_card_based_on_number(
                                    final_cc_num
                                )
                                print(f"|{final_cc_num}|")
                            else:
                                new_row["cc_num"] = ocr_cc_num
                                new_row["cc_type"] = "Unknown"

                                # One final try with a pew form but not for campaigns.
                                #
                                if not scan_utils_obj.is_campaign(batch) and (
                                    len(ocr_cc_num) <= 13
                                    or not all(
                                        char.isdigit() or char.isspace()
                                        for char in ocr_cc_num
                                    )
                                ):
                                    print(
                                        "One final try this might be a pew form - we will try the top half of form for cc and bottom for exp date."
                                    )
                                    (
                                        ocr_cc_num,
                                        ocr_exp_date,
                                    ) = v2_pew_form_get_cc_exp_date(temp_image, api_key)
                                    new_row["cc_exp"] = ocr_exp_date
                                    final_cc_num, valid_cc_number = validate_cc_number(
                                        ocr_cc_num
                                    )
                                    if valid_cc_number:
                                        new_row["cc_num"] = final_cc_num
                                        new_row[
                                            "cc_type"
                                        ] = get_type_of_card_based_on_number(
                                            final_cc_num
                                        )
                                    else:
                                        new_row["cc_num"] = ocr_cc_num
                                        new_row["cc_type"] = "Unknown"
                                else:
                                    new_row["cc_num"] = ocr_cc_num
                                    new_row["cc_type"] = "Unknown"

                            # Make sure we don't end up with all 0.
                            if new_row["cc_num"].strip("0") == "" or new_row[
                                "cc_num"
                            ].startswith("0"):
                                new_row["cc_num"] = ""

                            print(
                                f"Credit card number: {new_row['cc_num']}\nCredit card Type: {new_row['cc_type']}\nExp date: {new_row['cc_exp']}\n"
                            )

                    # Now lets try and convert the donation amount.
                    try:
                        donation_amount = float(
                            v2_both_forms_get_amount(temp_image, api_key)
                        )
                        print(f"Donation amount extracted: |{donation_amount}|")

                        # Misc we want the donation to be 0.0.
                        if scan_utils_obj.is_misc(batch):
                            new_row["gftamt"] = "0.0"
                        else:
                            new_row["gftamt"] = "{:.2f}".format(
                                int(float(donation_amount))
                            )

                    except Exception as e:
                        new_row["gftamt"] = "0.0"

                    new_row["formFront"] = base_image_name
                    new_row["formBack"] = base_image_name.replace("_A", "_B")

                    # Get the phone and email off the form this information is on the back of the
                    # form so use the B side to extract this.
                    #
                    if scan_utils_obj.is_campaign(batch):

                        temp_image = image.replace("_A", "_B")
                        (
                            the_email,
                            the_phone,
                        ) = v2_capital_campaign_get_home_phone_and_email(
                            temp_image, api_key
                        )

                        new_row["package"] = f"CAPCAMP {batch_transmittal}"

                    else:

                        # Get the email and home phone number and package code.
                        print(f"Extracting email and home phone from {image}")
                        (
                            the_email,
                            the_phone,
                            the_package_code,
                        ) = v2_get_home_phone_and_email_and_package_code(image, api_key)

                        if is_valid_package_code(the_package_code):
                            new_row["package"] = the_package_code
                        else:
                            new_row["package"] = ""

                    if "trans_" in batch.lower():
                        new_row["package"] = f"TRANS {batch_transmittal}"

                    print(f"Package Code: {new_row['package']}")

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
                        ) = v2_capital_campaign_form_get_name_address_donor_id(
                            image, api_key
                        )
                    else:

                        bar_code_data_org = read_bar_code(image, False)
                        bar_code_data_bw = read_bar_code(image, True)

                        if bar_code_data_bw != "":
                            bar_code_data = bar_code_data_bw
                            print(f"BW Bar code data found: |{bar_code_data}|")
                        elif bar_code_data_org != "":
                            bar_code_data = bar_code_data_org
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
                        [mongo_dataframe, pd.DataFrame([new_row])], ignore_index=True
                    )

                    if False:
                        pprint.pprint(new_row)

                    clear_df = True

        # This allows us to test without a real connection to MongoDB.
        #
        mongo_dataframe["ocr_chk_amt"] = mongo_dataframe["ocr_chk_amt"].apply(
            format_to_float_with_two_decimals
        )

        mongo_dataframe["ocr_donation_amt"] = mongo_dataframe["ocr_donation_amt"].apply(
            format_to_float_with_two_decimals
        )

        mongo_dataframe["ocr_chk_written_amt"] = mongo_dataframe[
            "ocr_chk_written_amt"
        ].apply(format_to_float_with_two_decimals)

        # Save both images and data dataframes to files in case we need
        # to look at them.
        #
        if False:
            # mongo_dataframe.to_csv(f"{base_batch_name}.csv", index=False)
            mongo_dataframe.to_csv(
                f"{base_batch_name}.csv",
                columns=[
                    "constid",
                    "checkBack",
                    "checkFront",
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
                ],
                index=False,
            )

        if True:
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
                email_sent = email_message(batch, total_donations_for_batch)

                # This will post the batch to Trello.
                _ = email_trello(batch, total_donations_for_batch, scan_utils_obj)

            scan_utils_obj.archive_batch(batch)

        print_phase_separator(f"Processed a total of 1 batch(es).")

        print(f"Copying {batch} to the archive directory.")

        print_phase_separator("Saving batch(es) that were processed.")


### NEW CC and CHECK EXTRACTION ###

# Get the home phone and email address.
#


def v2_capital_campaign_get_home_phone_and_email(img_file, the_api_key):

    return "", ""

    try:
        rectangles_name_email = [
            (0, 0, 1, 0.60),  # First rectangle
            (0.80, 0, 1, 1),  # Second rectangle
            (0, 0, 0.49, 1),  # Third rectangle
            (0, 0.82, 1, 1),  # Fourth rectangle
        ]

        tmp_image = redact_image_with_rectangles(img_file, rectangles_name_email)

        if tmp_image is None:
            return "", "", "", ""

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(tmp_image)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Please extract the following items from the form: Email, Phone. If an item cannot be determined, return a single space for that item. Separate each item with :: so that the final string contains exactly three :: separators and no additional information.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the email, phone?",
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
        os.remove(tmp_image)

        if info_back.count("::") > 1:
            return "", ""
        else:
            the_email, home_phone = [item.strip() for item in info_back.split("::")]
            return the_email, format_phone_number(home_phone)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        # os.remove(tmp_image)
        return "", ""


# Function to redact all but the name and address
#
def v2_redact_all_but_name_address_and_donor_id_capital_campaign(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        width, height = img.size

        # Create a draw object
        draw = ImageDraw.Draw(img)

        # Define the area for the white box (right half of the image, top 90% of the height)
        start_point = (int(width * 0.50), 0)
        end_point = (width, int(1.0 * height))

        # Draw the white rectangle to redact the right half of the top 90% of the image
        draw.rectangle([start_point, end_point], fill="white")

        # Define the area for the white box (bottom 10% of the image)
        start_point = (0, int(0.6 * height))
        end_point = (width, height)

        # Draw the white rectangle to redact the bottom 10% of the image
        draw.rectangle([start_point, end_point], fill="white")

        # **New Code**: Define the area for the white box (top 20% of the image)
        start_point_top = (0, 0)
        end_point_top = (width, int(0.2 * height))

        # Draw the white rectangle to redact the top 20% of the image
        draw.rectangle([start_point_top, end_point_top], fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Function to get name and address using OpenAI, with redaction included
#


def v2_capital_campaign_form_get_name_address_donor_id(original_img_path, the_api_key):
    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Redact the original image to keep only the name and address
        redacted_image_path = (
            v2_redact_all_but_name_address_and_donor_id_capital_campaign(
                original_img_path
            )
        )

        if not redacted_image_path:
            return None, None

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(redacted_image_path)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me with finding out the donor id and name and address from this image and return it as a string with data seperated by :: with no other information and new lines character and returns removed; the donor id will appear above the name and address information; if nothing can be found, return empty strings.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the donor id and name and address on this image?",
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

        donor_id, name_address_info = info_back.split("::", 1)

        # Clean up: remove the redacted image file
        os.remove(redacted_image_path)

        return donor_id, name_address_info

    except Exception as e:
        print(f"Exception: {e} occurred.")
        if redacted_image_path and os.path.exists(redacted_image_path):
            os.remove(redacted_image_path)
        return "UNKNOWN", ""


def v2_capital_campaign_form_get_email_address(original_img_path, the_api_key):
    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Redact the original image to keep only the email address aread
        redacted_image_path = v2_redact_all_but_email_address_capital_campaign(
            original_img_path
        )

        if not redacted_image_path:
            return None, None

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(redacted_image_path)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me with finding out the email address from this image and return it as a string with no other information and new lines character and returns removed; if nothing can be found, return an empty string with no quotes.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the email address on this image?",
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

        # Clean up: remove the redacted image file
        os.remove(redacted_image_path)

        return info_back

    except Exception as e:
        print(f"Exception: {e} occurred.")
        if redacted_image_path and os.path.exists(redacted_image_path):
            os.remove(redacted_image_path)
        return ""


# Redacts parts of an image based on a set of rectangles.
#


def redact_image_with_rectangles(image_path, rectangles):
    try:
        # Open the original image file
        img = Image.open(image_path)
        width, height = img.size

        # Generate a unique filename using UUID for the temporary copy
        temp_filename = str(uuid.uuid4()) + ".png"
        temp_path = os.path.join(".", temp_filename)

        # Save the original image as the temp file
        img.save(temp_path)

        # Reload the image from the temp file to operate on it
        img = Image.open(temp_path)
        draw = ImageDraw.Draw(img)

        # Draw each rectangle defined in the rectangles list
        for rect in rectangles:
            rect_coords = (
                int(rect[0] * width),
                int(rect[1] * height),
                int(rect[2] * width),
                int(rect[3] * height),
            )
            draw.rectangle(rect_coords, fill="white")

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the new image with the unique filename
        img.save(output_path)

        os.remove(temp_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(temp_path)
        return None


# See if an email address is valid.
#


def is_valid_email(email):
    # Regular expression for validating an email address
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    return bool(re.match(pattern, email))


# Validate the MM and YY for the exp date.
#


def validate_mm_yy(input_string):
    # Remove all characters except digits (0-9) and '/'
    cleaned_string = re.sub(r"[^0-9/]", "", input_string)
    return (
        cleaned_string
        if re.fullmatch(r"(0[1-9]|1[0-2])/([0-9]{2})", cleaned_string)
        else ""
    )


# This will get the CC and exp date on the CC for the Capital Campaign forms.
#


def v2_capaign_form_get_cc_exp_date(cc_image_img, the_api_key):
    def azure_get_cc_number(cc_code_file):
        try:
            # Set your Computer Vision subscription key and endpoint
            subscription_key = _oca_config.get_value("azure_key")
            endpoint = "https://lctestocr.cognitiveservices.azure.com/"

            # Create a client
            computervision_client = ComputerVisionClient(
                endpoint, CognitiveServicesCredentials(subscription_key)
            )

            # Open the file "amount.png" in binary mode for reading.
            with open(cc_code_file, "rb") as image_file:
                # Pass the file object directly to the `read_in_stream` method.
                recognize_results = computervision_client.read_in_stream(
                    image_file, raw=True
                )

            # Get the operation location (URL with an ID at the end) from the response
            operation_location_remote = recognize_results.headers["Operation-Location"]

            # Grab the ID from the URL
            operation_id = operation_location_remote.split("/")[-1]

            # Call the "GET" API and wait for it to retrieve the results
            while True:
                get_printed_text_results = computervision_client.get_read_result(
                    operation_id
                )
                if get_printed_text_results.status not in ["notStarted", "running"]:
                    break

            print("\n" + "=" * 50 + "\n")
            print("Original")
            print("-" * 50)

            # I only want numbers so filter everything out and remove lines with less than 10 digits.
            if get_printed_text_results.status == OperationStatusCodes.succeeded:
                lines = []
                for text_result in get_printed_text_results.analyze_result.read_results:
                    for line in text_result.lines:
                        # Keep only digits in the line
                        digits_only = "".join(filter(str.isdigit, line.text))
                        # Print the number of digits remaining
                        print(
                            f"Line: {line.text} -> Digits: {digits_only} (Count: {len(digits_only)})"
                        )
                        # Add the line if it has 10 or more digits
                        if len(digits_only) >= 10:
                            lines.append(digits_only)
                full_text = " ".join(lines)
                print(f"Filtered Full Text: {full_text}")

            return re.sub(r"\D", "", full_text.strip())

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return ""

    # Open the image file and encode it as a base64 string
    def encode_image(image_path):
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode("utf-8")

    try:
        # For v2_capaign_form_redact_all_but_exp_date
        rectangles_exp_date = [
            (0, 0, 1, 0.80),  # First rectangle
            (0.80, 0, 0.95, 0.95),  # Second rectangle
            (0, 0, 0.49, 1),  # Third rectangle
            (0, 0.95, 0.95, 0.95),  # Fourth rectangle
        ]

        # For v2_capaign_form_redact_all_but_cc
        rectangles_cc = [
            (0, 0, 1, 0.74),  # First rectangle
            (0, 0, 0.49, 1),  # Third rectangle
            (0, 0.82, 1, 1),  # Fourth rectangle
        ]

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # First try Azure to get the cc number.
        cc_num_img = redact_image_with_rectangles(cc_image_img, rectangles_cc)
        print(cc_num_img)
        azure_cc_number = azure_get_cc_number(cc_num_img)
        azure_cc_number = azure_cc_number.replace(".", "")
        final_cc_number, is_valid_number = validate_cc_number(azure_cc_number)

        # If it isn't valid lets try OpenAI.
        if is_valid_number:

            print(f"Azure retrieved a valid cc number")

        else:

            # print("Didn't get a valid cc from Azure now trying OpenAI")
            # cc_num_img2 = redact_image_with_rectangles(cc_image_img, rectangles_cc)
            # base64_image = encode_image(cc_num_img2)
            # #os.remove(cc_num_img2)
            # print(cc_num_img2)

            # response = client.chat.completions.create(
            #     model=MODEL,
            #     messages=[
            #         {
            #             "role": "system",
            #             "content": "You are a helpful assistant that analyzes the content of images. Your task is to find a sequence of numbers in an image and return it as a single string without spaces. If no sequence of numbers is present, return an empty string. Provide only the numbers, no additional information.",
            #         },
            #         {
            #             "role": "user",
            #             "content": [
            #                 {
            #                     "type": "text",
            #                     "text": "What is the sequence of numbers?",
            #                 },
            #                 {
            #                     "type": "image_url",
            #                     "image_url": {
            #                         "url": f"data:image/png;base64,{base64_image}"
            #                     },
            #                 },
            #             ],
            #         },
            #     ],
            #     temperature=0.0,
            # )

            # info_back = response.choices[0].message.content
            # final_cc_number = re.sub(r'\D', '', info_back)
            # print(f"Info Back: |{info_back}|")
            # print(f"Final number: |{final_cc_number}|")

            final_cc_number = ""

        # Don't bother on date if no CC number.
        #
        if not is_valid_number:
            exp_date = ""
        else:
            # Now get the Expiration date.
            exp_date_img = redact_image_with_rectangles(
                cc_image_img, rectangles_exp_date
            )
            base64_image = encode_image(exp_date_img)

            # Now lets get the exp date.
            #
            response = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a helpful assistant that responds in text. Help me to find the expiration date in MM/YY format return it with no additional information. If nothing is found return no data",
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "What is the expiration data?",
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
            exp_date = info_back
            os.remove(exp_date_img) if os.path.isfile(exp_date_img) else None

        # if final_cc_number == "" or len(final_cc_number) <= 13:
        #     final_cc_number, ex_date = v2_pew_form_get_cc_exp_date(
        #         cc_image_img, the_api_key
        #     )

        os.remove(cc_num_img) if os.path.isfile(cc_num_img) else None

        if final_cc_number == '""':
            final_cc_number = ""

        print(f"||{final_cc_number}||")
        print(validate_mm_yy(exp_date))

        return final_cc_number, validate_mm_yy(exp_date)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "", ""


def v2_both_forms_get_amount(cc_image_img, the_api_key):
    def ensure_float_string(info_back):
        try:
            # Remove any $ or spaces
            cleaned_value = info_back.replace("$", "").replace(" ", "")
            # Convert to float and then to string
            float_value = float(cleaned_value)
            return f"{float_value:.2f}"
        except ValueError:
            # Handle the case where info_back is not a valid floating-point number
            return "0.0"

    def v2_old_form_amount(image_path):
        try:
            # Open the original image file
            img = Image.open(image_path)
            width, height = img.size

            # Generate a unique filename using UUID for the temporary copy
            temp_filename = str(uuid.uuid4()) + ".png"
            temp_path = os.path.join(".", temp_filename)

            # Save the original image as the temp file
            img.save(temp_path)

            # Create a draw object
            draw = ImageDraw.Draw(img)

            # Define the rectangle for the right half of the image
            right_half_rectangle = (int(width * 0.5), 0, width, height)

            # Define the rectangle for the lower 2/3 of the image
            lower_two_thirds_rectangle = (0, int(height * (1 / 3)), width, height)

            # Draw the rectangles
            draw.rectangle(right_half_rectangle, fill="white")
            draw.rectangle(lower_two_thirds_rectangle, fill="white")

            # Generate a unique filename using UUID
            unique_filename = str(uuid.uuid4()) + ".png"
            output_path = os.path.join(".", unique_filename)

            # Save the new image with the unique filename
            img.save(output_path)

            os.remove(temp_path)

            # Return the file path of the saved image
            return output_path

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return None

    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        donation_amount_image = v2_old_form_amount(cc_image_img)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(donation_amount_image)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me to find amount of the domation and return just the number with 2 delical places if nothing can be found return 0.0",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the donation amount?",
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

        os.remove(donation_amount_image)

        return ensure_float_string(info_back)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(donation_amount_image)
        return "0.0"


# Get the cc number from the old form.
#


def v2_old_form_get_cc_number(cc_image_img, the_api_key):
    def v2_old_form_redact_except_cc_number(image_path):
        try:
            # Open the original image file
            img = Image.open(image_path)
            width, height = img.size

            # Convert the image to grayscale (black and white)
            img = img.convert("L")

            # Increase the contrast
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(2.0)  # Adjust this value as needed

            # Binarize the image using a threshold
            threshold = 64  # You can adjust this threshold (0-255)
            img = img.point(lambda p: 255 if p > threshold else 0)

            # Generate a unique filename using UUID for the temporary copy
            temp_filename = str(uuid.uuid4()) + ".png"
            temp_path = os.path.join(".", temp_filename)

            # Save the original image as the temp file
            img.save(temp_path)

            # Reload the image from the temp file to operate on it
            img = Image.open(temp_path)
            draw = ImageDraw.Draw(img)

            # Define the rectangles to redact
            first_rectangle = (0, 0, width, int(height * 0.48))
            second_rectangle = (0, int(height * 0.62), width, height)
            third_rectangle = (0, 0, int(width * 0.12), height)
            fourth_rectangle = (int(width * 0.52), 0, width, height)

            # Draw the rectangles on the image
            draw.rectangle(first_rectangle, fill="white")
            draw.rectangle(second_rectangle, fill="white")
            draw.rectangle(third_rectangle, fill="white")
            draw.rectangle(fourth_rectangle, fill="white")

            # Generate a new unique filename for the redacted image
            output_filename = str(uuid.uuid4()) + ".png"
            output_path = os.path.join(".", output_filename)

            # Save the redacted image
            img.save(output_path)

            # Clean up by removing the temporary file
            os.remove(temp_path)

            print(output_path)

            # Return the path of the saved redacted image
            return output_path

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return None

    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        cc_num_img = v2_old_form_redact_except_cc_number(cc_image_img)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(cc_num_img)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me to find the long number in this image and return just that with no additional information and don't include spaces between numbers. If a number can't be found return an empty string.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the long number number?",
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
        os.remove(cc_num_img)

        return info_back.replace(" ", "")

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(cc_num_img)
        return ""


# Get the exp date from the old form.
#


def v2_old_form_get_exp_date(cc_image_img, the_api_key):
    def v2_old_form_redact_all_but_exp_date(image_path):
        try:
            # Open the original image file
            img = Image.open(image_path)
            width, height = img.size

            # Generate a unique filename using UUID for the temporary copy
            temp_filename = str(uuid.uuid4()) + ".png"
            temp_path = os.path.join(".", temp_filename)

            # Save the original image as the temp file
            img.save(temp_path)

            # Reload the image from the temp file to operate on it
            img = Image.open(temp_path)
            draw = ImageDraw.Draw(img)

            # Define the first rectangle
            first_rectangle = (0, 0, width, int(height * 0.72))

            # Define the second rectangle
            second_rectangle = (0, 0, int(width * 0.38), height)

            # Define the third rectangle
            third_rectangle = (int(width * 0.51), 0, width, height)

            # Define the fourth rectangle
            fourth_rectangle = (0, int(height * 0.85), width, height)

            # Draw the rectangles
            draw.rectangle(first_rectangle, fill="white")
            draw.rectangle(second_rectangle, fill="white")
            draw.rectangle(third_rectangle, fill="white")
            draw.rectangle(fourth_rectangle, fill="white")

            # Generate a unique filename using UUID
            unique_filename = str(uuid.uuid4()) + ".png"
            output_path = os.path.join(".", unique_filename)

            # Save the new image with the unique filename
            img.save(output_path)

            os.remove(temp_path)

            # Return the file path of the saved image
            return output_path

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return None

    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        exp_date_img = v2_old_form_redact_all_but_exp_date(cc_image_img)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(exp_date_img)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me to find the credit card expiration date and return it in MM/YY format with no additional information.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the expiration data?",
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
        os.remove(exp_date_img)

        exp_date = validate_mm_yy(info_back)

        return exp_date

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(exp_date_img)
        return ""


# Format the phone number (xxx) xxx-xxxx
def format_phone_number(phone):
    # Remove any parentheses, dots, spaces, and other non-digit characters
    phone = re.sub(r"[().\s-]", "", phone)

    # Ensure the string contains only digits
    phone = re.sub(r"\D", "", phone)

    # Remove leading 1 or 1- from the phone number
    if phone.startswith("1"):
        phone = phone[1:]

    # Format the phone number with the pattern (XXX) XXX-XXXX
    if len(phone) == 10:
        phone = f"({phone[:3]}) {phone[3:6]}-{phone[6:]}"

    return phone


# Get the package code only. Stopped email and phone.
#


def v2_get_home_phone_and_email_and_package_code(date_amount_file, the_api_key):

    try:
        tmp_image = v2_duplicate_image(date_amount_file)

        if tmp_image is None:
            return "", "", ""

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(tmp_image)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Please extract the package Code, which is the first set of consecutive characters located above the barcode in the upper left corner of the form to the left of the first - if there is one. The code will always start with a letter (A-Z) and will not begin with a number but can contain numbers. If the Package Code cannot be determined, return a single blank space. There should be no additional text or explanation.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the package code?",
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
        os.remove(tmp_image)

        only_package_string = info_back.replace(" ", "").replace("::", "")

        only_package_string = only_package_string.split("-")[0][:4]

        if is_valid_package_code(only_package_string):
            return "", "", only_package_string
        else:
            return "", "", ""

        # if info_back.count("::") == 1:
        #     _, package_code = [item.strip() for item in info_back.split("::")]

        #     if is_valid_package_code(package_code):
        #         return "", "", package_code
        #     else:
        #         return "", "", ""
        # else:
        #     the_email, home_phone, package_code = [
        #         item.strip() for item in info_back.split("::")
        #     ]

        #     # This will deal with the package code coming back ending in I where it should be a 1.
        #     if package_code and len(package_code) == 3:
        #         package_code = (
        #             package_code[:-1] + "1"
        #             if package_code[-1].lower() == "i"
        #             else package_code
        #         )

        #     return the_email, format_phone_number(home_phone), package_code.strip()

    except Exception as e:
        print(f"Exception: {e} occurred.")
        # os.remove(tmp_image)
        return "", "", ""


def v2_duplicate_image(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)

        # Generate a unique filename using UUID
        unique_filename = str(uuid.uuid4()) + ".png"
        output_path = os.path.join(".", unique_filename)

        # Save the image with the unique filename
        img.save(output_path)

        # Return the file path of the saved image
        return output_path

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return None


# Get the package code off the piece.
#


def v2_get_package_code(date_amount_file, the_api_key):

    try:
        tmp_image = v2_duplicate_image(date_amount_file)

        if tmp_image is None:
            return "", "", "", ""

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(tmp_image)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Please extract the Package Code (the first three characters above the barcode in the upper left of the form it will start with letters A thru Z not a number). If an item cannot be determined, return a single blank space for that item and only return the 3 character package code and no other text or description.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the package code?",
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
        os.remove(tmp_image)

        cleaned_info = info_back.strip().replace('"', "").replace("'", "")[:3]
        return (
            cleaned_info
            if cleaned_info and cleaned_info[0].upper() in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            else ""
        )

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(tmp_image)
        return ""


# Get the date, check amount and check number from an image.
#


def v2_check_get_date_amount_chk_num(date_amount_file, the_api_key):
    def v2_redact_all_but_date_amount_check_num(image_path):
        try:
            # Open the image file
            img = Image.open(image_path)
            width, height = img.size

            # Create a draw object
            draw = ImageDraw.Draw(img)

            # Define the area for the white box (left half of the image)
            left_start_point = (0, 0)
            left_end_point = (int(0.5 * width), height)
            draw.rectangle([left_start_point, left_end_point], fill="white")

            # Define the area for the white box (bottom 15% of the right half of the image)
            right_bottom_start_point = (int(0.5 * width), int(0.75 * height))
            right_bottom_end_point = (width, height)
            draw.rectangle(
                [right_bottom_start_point, right_bottom_end_point], fill="white"
            )

            # Generate a unique filename using UUID
            unique_filename = str(uuid.uuid4()) + ".png"
            output_path = os.path.join(".", unique_filename)

            # Save the new image with the unique filename
            img.save(output_path)

            # Return the file path of the saved image
            return output_path

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return None

    def remove_non_digits(input_str):
        try:
            # Use regular expression to remove all characters except digits and decimal point
            cleaned_str = re.sub(r"[^\d.]", "", input_str)
            return cleaned_str

        except Exception as e:
            print(f"{e} occurred")
            return "0.0"

    # Format the date and do a sanity check on the year.
    #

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

    def adjust_year(date_str):
        try:
            # Remove
            return date_str

            # Parse the input date string
            date = parser.parse(date_str)

            # Get the current year
            current_year = datetime.now().year

            # Determine if the year is current, previous, or next
            if (
                date.year == current_year
                or date.year == current_year - 1
                or date.year == current_year + 1
            ):
                return date_str
            else:
                # Adjust the date to the current year
                adjusted_date = date.replace(year=current_year)
                return adjusted_date.strftime("%m/%d/%Y")

        except ValueError:
            print("Exception adjusting year in date...")
            return date_str

    try:
        tmp_image = v2_redact_all_but_date_amount_check_num(date_amount_file)

        if tmp_image is None:
            return "", "", ""

        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(tmp_image)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me with find out the check date (e.g. format MM/DD/YY) and check amount always with decimals and check number. Return as strings only sepereated by :: and no other information if anything is missing make it blank",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the check date, amount and check number on this check?",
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

        # Make sure the year is reasonable.
        # the_date = adjust_year(the_date)

        os.remove(tmp_image)

        return reformat_date(the_date), remove_non_digits(amount), check_number.strip()

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(tmp_image)
        return "", "0.0", ""


# Get the name and address from the upper left corner of the check.
#


def v2_check_get_name_address(check_img, the_api_key):

    # Keep the name and address on the top left corner of the check image.
    #

    def v2_redact_all_but_name_address_on_check(image_path):
        try:
            # Open the image file
            img = Image.open(image_path)
            width, height = img.size

            # Create a draw object
            draw = ImageDraw.Draw(img)

            # Define the area for the white box (right half of the image, top 90% of the height)
            start_point = (int(width * 0.50), 0)
            end_point = (width, int(1.0 * height))

            # Draw the white rectangle to redact the right half of the top 90% of the image
            draw.rectangle([start_point, end_point], fill="white")

            # Define the area for the white box (bottom 10% of the image)
            start_point = (0, int(0.85 * height))
            end_point = (width, height)

            # Draw the white rectangle to redact the bottom 10% of the image
            draw.rectangle([start_point, end_point], fill="white")

            # Generate a unique filename using UUID
            unique_filename = str(uuid.uuid4()) + ".png"
            output_path = os.path.join(".", unique_filename)

            # Save the new image with the unique filename
            img.save(output_path)

            # Return the file path of the saved image
            return output_path

        except Exception as e:
            print(f"Exception: {e} occurred.")
            return None

    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        name_address_img = v2_redact_all_but_name_address_on_check(check_img)

        # Open the image file and encode it as a base64 string
        def encode_image(image_path):
            with open(image_path, "rb") as image_file:
                return base64.b64encode(image_file.read()).decode("utf-8")

        base64_image = encode_image(name_address_img)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me with find out the name and address from this check and return it as a single string with no other information if nothing can be found return and empty string with no quotes.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the name and address on this check?",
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
        os.remove(name_address_img)

        info_back = re.sub(r"[\r\n]+", " ", info_back)

        return info_back

    except Exception as e:
        print(f"Exception: {e} occurred.")
        os.remove(name_address_img)
        return ""


# Get the cc number and exp from a pew form.
#


def v2_pew_form_get_cc_exp_date(cc_image_img, the_api_key):

    # Open the image file and encode it as a base64 string
    def encode_image(image_path):
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode("utf-8")

    try:
        MODEL = "gpt-4o"
        client = OpenAI(api_key=the_api_key)

        rectangles_lower_half = [
            (0, 0.5, 1, 1)  # A single rectangle covering the lower half of the image
        ]

        print(
            "Didn't get a valid cc from anything now trying OpenAI on the upper part to get cc number"
        )
        cc_num_img = redact_image_with_rectangles(cc_image_img, rectangles_lower_half)
        base64_image = encode_image(cc_num_img)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me to find the credit card number in this image and return just that with no additional information and don't include spaces between numbers. If a number can't be found return an empty string.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the credit card number?",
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
        final_cc_number = info_back

        rectangles_upper_half = [
            (0, 0, 1, 0.5)  # A single rectangle covering the upper half of the image
        ]

        exp_date_img = redact_image_with_rectangles(cc_image_img, rectangles_upper_half)
        base64_image = encode_image(exp_date_img)

        # Now lets get the exp date.
        #
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a helpful assistant that responds in text. Help me to find the expiration date in MM/YY format return it with no additional information.",
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "What is the expiration data?",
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
        exp_date = info_back

        os.remove(exp_date_img)
        os.remove(cc_num_img)

        if final_cc_number == '""':
            final_cc_number = ""

        return final_cc_number, validate_mm_yy(exp_date)

    except Exception as e:
        print(f"Exception: {e} occurred.")
        return "", ""


# ########################### MAIN LOOP ############################

if __name__ == "__main__":

    # Create an instance of TOMLConfig with the path to your TOML file
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    current_appeal = oca_config.get_value("current_appeal")

    print_phase_separator("Loading Parish and Donor Data")

    # Load the parish data.
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )

    print("Done reading parsih data.")

    # Load the master donor data.
    master_donor_data = DonorData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("donor_master")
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

    ## REMOVE
    ##
    ##
    ##
    # mongo_util_obj.clear_collection()
    ##
    ##
    ##
    ## REMOVE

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
        for group in batch_groups:
            procs = []
            print("Processing group of batches...")

            for batch in group:
                print(f"Process {str(batches_processed).zfill(2)} processing {batch}")
                print("USING OPEN AI in addition to computer vision algorithms.")
                proc = Process(
                    target=v2_process_a_batch,
                    args=(
                        batch,
                        scan_utils_obj,
                        master_donor_data,
                        mongo_util_obj,
                        current_appeal,
                        parish_data,
                        oca_config.get_value("api_key"),
                    ),
                )

                procs.append(proc)
                proc.start()
                batches_processed += 1

            # Wait for processes in the current group to complete
            for proc in procs:
                proc.join()

        print(f"{batches_processed} batches have been processed.")
