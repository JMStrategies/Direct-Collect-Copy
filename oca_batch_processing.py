# -----------------------------------------------------------------------------
#  Purpose: This script will allow processing of OCA batches for donation
#           processing, it will allow the generation a variety
#           of reports needed for the OCA and Direct 1, allow for search of
#           the donors create batch directories for scanning and processing
#           of batches.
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
import copy
import ctypes
import datetime
import getpass
import math
import ntpath
import os
import platform
import re
import shutil
import signal
import smtplib
import ssl
import subprocess
import sys
import textwrap
import time
import uuid
from ctypes import wintypes
from datetime import date, timedelta
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from os import listdir, name, system
from os.path import isfile, join
from shutil import copyfile

# Third-party library imports
import cv2
import gridfs
import numpy as np
import pandas as pd
import psutil
import py7zr
import pyarrow as pa
import pyarrow.csv as csv
import pygetwindow as gw
import pymongo
import pysftp
import pywinauto
from bson import ObjectId
from cryptography.fernet import Fernet
from dateutil.relativedelta import relativedelta
from fpdf import FPDF
from PIL import Image
from pymongo import MongoClient
from rich import box, print
from rich.align import Align
from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from tabulate import tabulate
from thefuzz import fuzz

# Local application imports
from config_reader import TOMLConfig
from donor_utils import DonorData
from edit_tracker import EditTracker
from encryption_utils import DataFrameEncryptor, EncryptionUtils
from mongo_utils import MongoDBDataUtil
from parish_utils import ParishData
from scan_utils import ScanUtil
from user_manager import UserManager
from voice_to_text import VoiceToText

############################# UTILITY ROUTINES ###########################


# Removed old preview images.
#
def delete_old_png_files(directory):
    files_deleted = 0

    try:
        # Define the file pattern and the age limit (1 day)
        pattern = "_image.png"
        age_limit = timedelta(days=1)

        # Get the current time
        now = datetime.datetime.now()

        # Counters for files matching the pattern and files deleted

        # Loop through each file in the directory
        for filename in os.listdir(directory):
            # Check if file matches the pattern
            if filename.endswith(pattern):
                file_base = filename.split("_")[0]

                # Check if the first part is a valid UUID
                try:
                    uuid.UUID(file_base, version=4)
                except ValueError:
                    continue  # Skip this file if it's not a valid UUID

                # File matches the pattern and UUID check
                file_path = os.path.join(directory, filename)

                # Get the file's last modification time
                file_mod_time = datetime.datetime.fromtimestamp(
                    os.path.getmtime(file_path)
                )

                # Check if the file is older than 1 day
                if now - file_mod_time > age_limit:
                    try:
                        os.remove(file_path)
                        files_deleted += 1
                    except Exception as e:
                        print(f"Error deleting {filename}: {e}")

        print(f"Total preview images files deleted: {files_deleted}")
        return files_deleted

    except Exception as e:
        print(f"Error removing old image files: {e}")
        return files_deleted


# Display an image using view_image.py and switch focus back to the terminal that is used for editing.
# Handles both image display and window focus management in a single function.
#
# Args:
#     img_name (str): Path to the image file to display
#
def new_display_image(img_name):
    def switch_focus_windows():
        # Search for windows containing 'Command Prompt' in the title
        windows = gw.getWindowsWithTitle("Command Prompt")
        if windows:
            windows[0].activate()
            return True
        else:
            # Try a case-insensitive search if no exact match is found
            for window in gw.getAllTitles():
                if "command prompt" in window.lower():
                    win = gw.getWindowsWithTitle(window)[0]
                    win.activate()
                    return True

        print("Error: Command Prompt window not found.")
        return False

    def switch_focus_macos():
        try:
            # Try multiple common terminal apps with additional identifiers
            terminal_apps = [
                ("Terminal", "Terminal"),
                ("iTerm", "iTerm2"),
                ("Warp", "Warp"),
                ("Visual Studio Code", "Code"),
            ]

            for app_name, process_name in terminal_apps:
                # First check if the process is our parent
                current_process = psutil.Process(os.getpid())
                parent = current_process.parent()

                if parent and process_name.lower() in parent.name().lower():
                    script = f"""
                        tell application "{app_name}"
                            activate
                            return true
                        end tell
                    """
                    try:
                        result = subprocess.run(
                            ["osascript", "-e", script],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if result.returncode == 0 and result.stdout.strip() == "true":
                            return True
                    except:
                        continue

            return False

        except Exception as e:
            print(f"Error switching focus to terminal on macOS: {e}")
            return False

    try:
        # Verify the image file exists
        if not os.path.exists(img_name):
            raise FileNotFoundError(f"Image file not found: {img_name}")

        # Verify view_image.py exists in the current directory
        viewer_script = "view_image.py"
        if not os.path.exists(viewer_script):
            raise FileNotFoundError(f"Viewer script not found: {viewer_script}")

        try:
            # Attempt to launch the image viewer with 'python'
            subprocess.Popen(["python", viewer_script, "-i", img_name])
        except Exception as e:
            try:
                # Fall back to using 'py'
                subprocess.Popen(["py", viewer_script, "-i", img_name])
            except Exception as fallback_error:
                print(f"Failed to use 'py' as well: {fallback_error}")

        # Give the viewer a moment to start
        time.sleep(0.25)

        # Switch focus back to terminal based on platform
        focus_switched = False
        if platform.system() != "Darwin":
            focus_switched = switch_focus_windows()
        elif platform.system() == "Darwin":  # macOS
            focus_switched = switch_focus_macos()

        if not focus_switched:
            print("Warning: Failed to switch focus back to terminal")

    except FileNotFoundError as e:
        print(f"File error: {e}")
    except Exception as e:
        print(f"Error displaying {img_name} using view_image.py: {e}")


# Display the image in the image views and switches back to the application
# that is doing the editing.
#
def display_image(img_name):
    def switch_focus_to_terminal():
        if platform.system() == "Windows":
            try:
                # Find windows containing "OCA" in their titles (case-insensitive)
                windows = [w for w in gw.getAllTitles() if "oca" in w.lower()]
                if windows:
                    # Activate the first matching window
                    cmd_window = gw.getWindowsWithTitle(windows[0])[0]
                    cmd_window.activate()
                else:
                    print("OCA window not found.")
            except Exception as e:
                print(f"Error switching focus to terminal on Windows: {e}")
        elif platform.system() == "Darwin":  # macOS
            try:
                script = """
                tell application "iTerm2"
                    activate
                end tell
                """
                subprocess.run(["osascript", "-e", script], check=True)
                print("Switched focus to iTerm2 application.")

            except subprocess.CalledProcessError as e:
                print("Error: Warp application not found or cannot be activated.")
            except Exception as e:
                print(f"Error switching focus to terminal on macOS: {e}")

    try:
        # Verify the image file exists
        if not os.path.exists(img_name):
            raise FileNotFoundError(f"Image file not found: {img_name}")

        # Verify view_image.py exists in the current directory
        viewer_script = "view_image.py"
        if not os.path.exists(viewer_script):
            raise FileNotFoundError(f"Viewer script not found: {viewer_script}")

        # Launch the image viewer
        try:
            # Attempt to launch the image viewer with 'python'
            subprocess.Popen(["python", viewer_script, "-i", img_name])
        except Exception as e:
            try:
                # Fall back to using 'py'
                subprocess.Popen(["py", viewer_script, "-i", img_name])
            except Exception as fallback_error:
                print(f"Failed to use 'py' as well: {fallback_error}")

    except Exception as e:
        print(f"Error displaying {img_name} using view_image.py: {e}")


def resize_and_save_image(image_file_name, width, temp_image_name):
    try:
        with Image.open(image_file_name) as im:
            wpercent = width / float(im.size[0])
            hsize = int((float(im.size[1]) * float(wpercent)))
            im_resized = im.resize((width, hsize))
            im_resized.save(temp_image_name)
        return temp_image_name
    except Exception as e:
        print(f"Error resizing {image_file_name}: {e}")
        return ""


def combine_images(im_list, interpolation=cv2.INTER_LINEAR):
    try:
        w_min = min(im.shape[1] for im in im_list)
        im_list_resize = [
            cv2.resize(
                im,
                (w_min, int(im.shape[0] * w_min / im.shape[1])),
                interpolation=interpolation,
            )
            for im in im_list
        ]
        combined_img = cv2.vconcat(im_list_resize)
        combined_img_name = f"{uuid.uuid4()}_image.png"
        cv2.imwrite(combined_img_name, combined_img)
        return combined_img_name
    except Exception as e:
        print(f"Error combining images: {e}")
        return ""


def display_combined_images(
    form_front,
    form_back,
    check_front,
    check_back,
    user_id,
    batch_id,
    back_of_checks=False,
):
    try:
        temp_images = []

        # Check if form_front and form_back are files
        if os.path.isfile(form_front):
            temp_images.append(
                resize_and_save_image(form_front, 1024, f"{uuid.uuid4()}_front.png")
            )
        else:
            return None

        if os.path.isfile(form_back):
            temp_images.append(
                resize_and_save_image(form_back, 1024, f"{uuid.uuid4()}_back.png")
            )
        else:
            return None

        # Include check images only if they end with .png
        if check_front and check_front.endswith(".png"):
            if os.path.isfile(check_front):
                temp_images.append(
                    resize_and_save_image(
                        check_front, 1024, f"{uuid.uuid4()}_chk_front.png"
                    )
                )
            else:
                return None

        if check_back and check_back.endswith(".png"):
            if os.path.isfile(check_back):
                temp_images.append(
                    resize_and_save_image(
                        check_back, 1024, f"{uuid.uuid4()}_chk_back.png"
                    )
                )
            else:
                return None

        # Determine which images to combine
        if (
            ("_CHKS" in batch_id or "_PP" in batch_id)
            and not back_of_checks
            and len(temp_images) > 2
        ):
            # If processing checks and not the back of checks, include check front if available
            images_to_combine = [cv2.imread(img) for img in temp_images[:3]]
        else:
            # Combine all available images
            images_to_combine = [cv2.imread(img) for img in temp_images]

        # Combine and display images
        combined_img = combine_images(images_to_combine)

        # Cleanup temporary images
        for img in temp_images:
            os.remove(img)

        display_image(combined_img)
        # os.remove(combined_img)

        print("Leaving combined images.")

        return combined_img

    except Exception as e:
        print(f"Error displaying combined images: {e}")
        return None


# Define a custom signal handler function to catch Ctrl+C.
#


def signal_handler(sig, frame):
    try:
        return None

    except Exception as e:
        return None


def wrap_text_in_df(df, width=15):
    wrapped_df = df.copy()
    for column in wrapped_df.columns:
        wrapped_df[column] = wrapped_df[column].apply(
            lambda x: "\n".join(textwrap.wrap(x, width=width)) if pd.notnull(x) else x
        )
    return wrapped_df


# Print out the calendar for the current year.
#


def create_month_table(year, month, today_tuple):
    cal = calendar.Calendar()

    table = Table(
        title=f"{calendar.month_name[month]} {year}",
        style="green",
        box=box.SIMPLE_HEAVY,
        padding=0,
    )

    for week_day in cal.iterweekdays():
        table.add_column("{:.2}".format(calendar.day_name[week_day]), justify="right")

    month_days = cal.monthdayscalendar(year, month)
    for weekdays in month_days:
        days = []
        for index, day in enumerate(weekdays):
            day_label = Text(str(day or ""), style="magenta")
            if index in (5, 6):
                day_label.stylize("yellow")
            if day and (day, month, year) == today_tuple:
                day_label.stylize("white on dark_red")
            days.append(day_label)
        table.add_row(*days)

    return Align.center(table)


def print_calendar(year):
    today = datetime.date.today()
    year = int(year)
    today_tuple = today.day, today.month, today.year

    tables = [create_month_table(year, month, today_tuple) for month in range(1, 13)]

    console = Console()
    columns = Columns(tables, padding=0, expand=True)
    console.rule(str(year))
    console.print()
    console.print(columns)
    console.rule(str(year))


# Check to see if a path exists and if not creates it.
#
def create_path_if_not_exists(path):
    if not os.path.exists(path):
        os.makedirs(path)
        print(f"Path '{path}' created.")


# Get a string from the user.
#
def get_general_string(prompt, default_value=""):
    if default_value == "":
        data_input = input(f"{prompt}")
    else:
        data_input = input(f"default (Press Enter for {default_value}) {prompt}")
        if data_input == "":
            data_input = default_value

    data_input = data_input.replace('"', "")
    data_input = data_input.replace("'", "")
    data_input = data_input.replace(",", "")

    return data_input


# Make sure the directories exist for data.
#
def make_sure_data_directories_exist(user_id):
    create_path_if_not_exists(oca_config.get_value("data_path"))
    create_path_if_not_exists(oca_config.get_value("pdf_save_area"))

    # Make sure the scan directories exist.
    create_path_if_not_exists(oca_config.get_value("scan_directory"))
    create_path_if_not_exists(
        os.path.join(
            oca_config.get_value("scan_directory"), oca_config.get_value("scan_archive")
        )
    )

    create_path_if_not_exists(
        os.path.join(
            oca_config.get_value("scan_directory"), oca_config.get_value("scan_upload")
        )
    )

    create_path_if_not_exists(
        os.path.join(oca_config.get_value("data_path"), f"{user_id}")
    )
    create_path_if_not_exists(
        os.path.join(oca_config.get_value("pdf_save_area"), f"{user_id}")
    )


################################# SETTINGS ROUTINES #################################


def handle_set_deposit_date():
    # Get the batches from the user that need the deposit date set.
    batch_numbers_to_set_date = parse_numbers(True)

    if batch_numbers_to_set_date:
        # Make sure we don't inadventently change/reset any deposit dates.
        #
        any_already_set, which_are_set = mongo_util_obj.any_deposit_dates_already_set(
            batch_numbers_to_set_date
        )

        # If there are any batches that has the deposit date set ask the user if they want to continue.
        if any_already_set:
            print(
                f"The followng batches already have the deposit date set: {which_are_set}"
            )
            should_we_continue = input(
                "\nThere are batches that already have a deposit date set enter CONTINUE tp proceed:"
            )

            if should_we_continue.upper() != "CONTINUE":
                input("Skipping Setting the Deposit Date")
                return None
            else:
                print("Proceeding to set the deposit date.")

        new_deposit_date = get_valid_date()

        # Set the deposit date for each batch.
        #
        for a_batch in batch_numbers_to_set_date:
            mongo_util_obj.update_records_with_batch_and_deposit_date(
                a_batch, new_deposit_date
            )

        input("\n    Press enter to continue.")


def display_calendar_for_current_year():
    todays_date = date.today()
    print_calendar(todays_date.year)
    input("\n    Press enter to continue.")


def display_main_menu(
    oca_config,
    user_id,
    current_appeal,
    parish_data,
    mongo_util_obj,
    master_donor_data,
    scan_utils_obj,
    user_manager,
):
    start_date = datetime.date.today().strftime("%m-%d-%Y")
    end_date = datetime.date.today().strftime("%m-%d-%Y")

    while True:
        clear_screen()

        print_menu(user_id, start_date, end_date, current_appeal)

        choice = get_user_input()

        if choice == "0":
            exit_program(user_id)

        elif choice == "1":
            handled_crud_for_batches(user_id)

        elif choice == "2":
            search_for_donor_information(master_donor_data, oca_config, mongo_util_obj)

        elif choice == "3":
            try:
                perform_data_entry(
                    oca_config,
                    parish_data,
                    mongo_util_obj,
                    user_id,
                    master_donor_data,
                    scan_utils_obj,
                    user_manager,
                )
            except Exception as e:
                print(f"{e} occurred")
                input("WAIT...")

        elif choice == "4":
            display_oca_report_generation_menu(
                mongo_util_obj, user_id, scan_utils_obj, parish_data
            )

        elif choice == "5":
            display_transmittal_log_menu(mongo_util_obj, parish_data)

        elif choice == "6":
            if not user_manager.is_power_user(user_id):
                print("You do not have permission to perform this action.")
                input("Press enter to continue.")
            else:
                while True:
                    print(f"Menu:")
                    print("1. Add a user")
                    print("2. Remove a user")
                    print("3. List users")
                    print("4. Reset password for a user")
                    print("5. Save users")
                    print("6. Update user details")
                    print("0. Exit")

                    choice = input("Enter your choice (1-6): ")

                    if choice == "1":
                        name = input("Enter name: ")
                        valid_email = False
                        while not valid_email:
                            email = input("Enter email: ")
                            if user_manager.is_valid_email(email):
                                valid_email = True
                        password = getpass.getpass("Enter password: ")
                        power_user = (
                            input("Is this a power user? (T/F): ").lower() == "t"
                        )
                        user_manager.add_user(name, email, password, power_user)
                    elif choice == "2":
                        name = input("Enter name of the user to remove: ")
                        user_manager.remove_user(name)
                    elif choice == "3":
                        users = user_manager.show_users()
                        print("\nList of users:")
                        for user in users:
                            print(
                                f"Name: {user['name']}, Email: {user['email']}, Power User: {user['power_user']}"
                            )
                    elif choice == "4":
                        name = input("Enter the user to reset password: ")
                        user_manager.reset_password(name)
                    elif choice == "5":
                        user_manager.save_users_csv()
                        print("Users saved successfully.")
                    elif choice == "6":
                        name = input("Enter the name of the user to update: ")
                        field_to_update = input(
                            "Enter the field to update (e/p/s): "
                        )  # Updated prompt
                        if field_to_update.lower() == "e":
                            valid_email = False
                            while not valid_email:
                                new_email = input("Enter the new email: ")
                                if user_manager.is_valid_email(new_email):
                                    user_manager.update_user_email(name, new_email)
                                    valid_email = True
                        elif field_to_update.lower() == "p":
                            new_password = getpass.getpass("Enter the new password: ")
                            user_manager.update_user_password(name, new_password)
                        elif field_to_update.lower() == "s":
                            new_power_status = (
                                input("Enter the new power user status (T/F): ").lower()
                                == "t"
                            )
                            user_manager.update_user_power_status(
                                name, new_power_status
                            )
                        else:
                            print(
                                "Invalid field name. Please choose from email (e), password (p), or power status (s)."
                            )  # Updated message
                    elif choice == "0":
                        print("Exiting...")
                        break
                    else:
                        print("Invalid choice. Please enter a number between 1 and 6.")


def print_menu(user_id, start_date, end_date, current_appeal):
    clear_screen()
    panel_group = Group(
        Panel(
            f"[bold]User:\t\t[yellow]{user_id}[white]\nCurrent Appeal: [yellow]{current_appeal}[white]",
            # f"[bold]User:\t\t[yellow]{user_id}[white]\n[bold]Start Date:\t[yellow]{start_date}[white]\nEnd Date:\t[yellow]{end_date}[white]\nCurrent Appeal: [yellow]{current_appeal}[white]",
            title=f"[bold][green] 🔹 OCA Data Entry 🔹",
            border_style="blue",
        ),
        Panel(
            "1) Create, scan and process batches\n"
            "2) Search for donor or parish information\n"
            "3) Perform data entry/review of batches\n"
            "4) Generate OCA/D1 reports and data\n"
            "5) Transmittal Log Generation\n"
            "6) Admin of user accounts\n"
            "\n0) Exit",
            title="[green]Main Menu",
            style="bold",
            border_style="blue",
        ),
    )

    print(Panel(panel_group))


def transmittal_log_menu():
    # clear_screen()

    oca_search_panel_group = Group(
        Panel(
            "1) List Transmittal Batches\n2) Set Fields in Transmittal\n3) Generate Transmittal Log Excel File\n\n0) Exit",
            title="[green]Transmittal Log Menu",
            style="bold",
            border_style="blue",
        ),
    )

    print(Panel(oca_search_panel_group))


def display_transmittal_log_menu(mongo_util_obj, parish_data):
    try:
        continue_asking = True
        while continue_asking:
            transmittal_log_menu()
            choice = get_user_input()

            if choice == "0":
                continue_asking = False

            elif choice == "1":
                print("\nOptions:")
                print("1) See all transmittal batches")
                print("2) See all Unmatched transmittals")
                print("3) See all Matched transmittals")
                print("4) See all transmittal batches for a parish")

                # Ask the user for their choice
                choice = input("\nEnter your choice (1, 2, 3 or 4): ")
                print("\n")

                # Process the choice
                if choice == "1" or choice == "":
                    # Choice 1: See all transmittal batches
                    mongo_util_obj.output_transmittals_table(parish_data, False)

                elif choice == "2":
                    # Choice 2: See all Unmatched transmittals
                    mongo_util_obj.output_transmittals_table(
                        parish_data, False, "not completed", ""
                    )

                elif choice == "3":
                    # Choice 3: See all Matched transmittals
                    mongo_util_obj.output_transmittals_table(
                        parish_data, False, "completed"
                    )

                elif choice == "4":
                    the_parish_we_want = get_parish_id(parish_data)

                    if the_parish_we_want != "":
                        # Choice 4: See all transmittals for a parish
                        mongo_util_obj.output_transmittals_table(
                            parish_data, False, "by_parish", the_parish_we_want
                        )

                continue

            elif choice == "2":
                # Display options to the user
                print("\nWhich field would you like to update in the Transmittal?")
                print("1) Report Date")
                print("2) Date Received")
                print("3) Comments")
                print("4) Date Resolved")
                print("5) Data Matched")
                print("\n0) Exit")

                # Ask the user for their choice
                field_choice = input("\nEnter your choice: ")

                if field_choice == "0" or field_choice == "":
                    continue

                transmittal_batch_to_update = get_batch_string(
                    "Batch # of the Transmittal to update: "
                )

                # Mapping of choice to field names in the database that need to be updated.
                field_names = {
                    "1": "misc1",
                    "2": "dateReceived",
                    "3": "comments2",
                    "4": "misc2",
                    "5": "date_complete",
                }

                # Check if the choice is valid and ask for the new value
                if field_choice in field_names:
                    if field_choice == "3":  # For Comments
                        new_value = get_user_input(
                            "Comment or 'RESET' to remove all comments in transmittal: "
                        )
                    else:  # For other date fields
                        new_value = get_valid_date(
                            f"New date for {field_names[field_choice]} (mmddyy): "
                        )

                    # Update the field in the batch with the new value.
                    #
                    print(
                        mongo_util_obj.update_trans_batch_record_single_field(
                            transmittal_batch_to_update,
                            field_names[field_choice],
                            new_value,
                        )
                    )

            elif choice == "3":
                print("\nOptions to export excel file:")
                print("1) All transmittals batches")
                print("2) All Unmatched transmittals")
                print("3) All Matched transmittals")

                # Ask the user for their choice
                choice = input("\nEnter your choice (1, 2, or 3): ")
                print("\n")

                # Process the choice
                if choice == "1":
                    # Choice 1: See all transmittal batches
                    mongo_util_obj.output_transmittals_table(parish_data, True)

                elif choice == "2":
                    # Choice 2: See all Unmatched transmittals
                    mongo_util_obj.output_transmittals_table(
                        parish_data, True, "not completed"
                    )

                elif choice == "3":
                    # Choice 3: See all Matched transmittals
                    mongo_util_obj.output_transmittals_table(
                        parish_data, True, "completed"
                    )

    except Exception as e:
        print(f"{e} occurred")
        input("WAIT...")


def display_oca_report_menu():
    clear_screen()

    donor_report_panel_group = Group(
        Panel(
            "1) Create OCA Edits CSV file \n2) Create OCA Adds CSV file \n3) Create Deposit Date Pledges CSV file\n"
            "4) Create Credit Card Deposit Date Excel file\n5) Generate Daily Balancing Report\n6) Generate Daily Summary Report by Deposit Date\n7) Generate Daily Summary Report for a single batch\n8) List batches for deposit date\n9) Show all deposit dates and batches for each deposit date\n10) Show all transmittals and deposit dates\n11) Show batches for deposit date\n12) Show check batches for deposit date\n13) Generate Capital Campaign Report for deposit date\n14) Show all donation with OCA Gift Ids\n15) Generate monthly Direct One billing information\n16) Super 🦸Button🦸 for Reports\n\n0) Exit",
            title="[green]📊 Report and Data Generation 📊",
            style="bold",
            border_style="blue",
        ),
    )

    print(Panel(donor_report_panel_group))


# Should we get ready to rumble.
#
def rumble_now():
    import webbrowser

    file_name = "rumble.txt"
    video_url = "https://www.youtube.com/watch?v=I6eQ78HCGEA"

    if not os.path.exists(file_name):
        # Countdown from 10 to 1
        print("\nWelcome to the new era of Super Button.....\n")
        print("\nLets get ready to Rumble ")
        for i in range(10, 0, -1):
            print("💥" * i)
            time.sleep(1)

        # Launch browser with video
        webbrowser.open(video_url)

        # Create the file if it doesn't exist
        with open(file_name, "w") as f:
            f.write("Rumble time!")


def check_digits_only(lst):
    for item in lst:
        if not item.strip().isdigit():
            return False
    return True


def display_oca_report_generation_menu(
    mongo_util_obj, user_id, scan_utils_obj, parish_data
):
    try:
        continue_asking = True
        while continue_asking:
            display_oca_report_menu()
            choice = get_user_input()

            if choice == "0":
                continue_asking = False

            elif choice == "1":
                batches_to_export = parse_numbers(True)
                if check_digits_only(batches_to_export):
                    print(
                        f"Generating report that includes batches: {batches_to_export}"
                    )
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.generate_edits(batches_to_export, save_path)
                    input("Press enter to continue.")

            elif choice == "2":
                batches_to_export = parse_numbers(True)
                if check_digits_only(batches_to_export):
                    print(
                        f"Generating report that includes batches: {batches_to_export}"
                    )
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.export_new_donors(batches_to_export, save_path)
                    input("\n\nPress Enter to continue: ")

            elif choice == "3":
                batches_to_export = parse_numbers(True)
                if len(batches_to_export) > 0 and check_digits_only(batches_to_export):
                    print(
                        f"Generating report that includes batches: {batches_to_export}\n\n"
                    )
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.export_pledges(
                        batches_to_export, scan_utils_obj, save_path
                    )
                else:
                    print("No batches entered.\n")

                input("\n\nPress Enter to continue: ")

            elif choice == "4":
                batches_to_export = parse_numbers(True)
                if len(batches_to_export) > 0 and check_digits_only(batches_to_export):
                    print(
                        f"Generating report that includes batches: {batches_to_export}\n\n"
                    )
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.export_credit_card_deposits(
                        batches_to_export, scan_utils_obj, save_path
                    )
                else:
                    print("No batches entered.\n")

                input("\n\nPress Enter to continue: ")

            elif choice == "5":
                report_deposit_date = get_valid_date()
                if report_deposit_date != "":
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.create_daily_balancing_report(
                        report_deposit_date, oca_config.get_value("d1_logo"), save_path
                    )
                else:
                    print("Please enter a valid date.")

                input("\n\nPress Enter to continue: ")

            elif choice == "6":
                report_deposit_date = get_valid_date()
                if report_deposit_date != "":
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.create_daily_summary_report(
                        report_deposit_date,
                        oca_config.get_value("d1_logo"),
                        oca_config.get_value("signature_block"),
                        save_path,
                    )
                else:
                    print("Please enter a valid date.")

                input("\n\nPress Enter to continue: ")

            elif choice == "7":
                batches_to_export = parse_numbers(True)
                if check_digits_only(batches_to_export) and len(batches_to_export) == 1:
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.create_daily_summary_report_for_batch(
                        batches_to_export[0],
                        oca_config.get_value("d1_logo"),
                        oca_config.get_value("signature_block"),
                        save_path,
                    )
                    input("\n\nPress Enter to continue: ")
                else:
                    print("Please enter a single batch number.")
                    input("\n\nPress Enter to continue: ")

            elif choice == "8":
                deposit_date = get_valid_date()
                mongo_util_obj.show_batches_for_deposit_date(deposit_date)
                input("\n\nPress Enter to continue...")

            elif choice == "9":
                mongo_util_obj.list_deposit_dates()
                input("\nPress Enter to continue: ")

            elif choice == "10":
                mongo_util_obj.show_transmittal_batches()
                input("\nPress Enter to continue: ")

            elif choice == "11":
                deposit_date = get_valid_date()
                mongo_util_obj.show_batches_for_deposit_date(deposit_date)
                input("\n\nPress Enter to continue...")

            elif choice == "12":
                deposit_date = get_valid_date()
                mongo_util_obj.show_check_batches_for_deposit_date(deposit_date)
                input("\n\nPress Enter to continue...")

            elif choice == "13":
                deposit_date = get_valid_date()
                save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                mongo_util_obj.create_cap_campaign_report(
                    parish_data, deposit_date, save_path
                )
                input("\nPress Enter to continue...")

            elif choice == "14":
                mongo_util_obj.show_all_gift_ids()
                input("\nPress Enter to continue...")

            elif choice == "15":
                save_path = os.path.join(oca_config.get_value("data_path"), user_id)

                while True:
                    user_input = input(
                        "Enter deposit month and year (mmyyyy) or press Enter to cancel: "
                    ).strip()
                    if not user_input:
                        print("No input provided. Exiting deposit prompt.")
                        break

                    # Ensure the input contains only digits
                    if not user_input.isdigit():
                        print("Invalid input: Only numeric digits are allowed.")
                        continue

                    # Determine how to split the input based on its length.
                    # We support:
                    #   - 3 digits: m + yy      (e.g., "125" for month 1, year 25)
                    #   - 4 digits: mm + yy     (e.g., "1025" for month 10, year 25)
                    #   - 5 digits: m + yyyy    (e.g., "12025" for month 1, year 2025)
                    #   - 6 digits: mm + yyyy   (e.g., "012025" for month 01, year 2025)
                    if len(user_input) == 3:
                        month_str = user_input[0]
                        year_str = user_input[1:]
                    elif len(user_input) == 4:
                        month_str = user_input[:2]
                        year_str = user_input[2:]
                    elif len(user_input) == 5:
                        month_str = user_input[0]
                        year_str = user_input[1:]
                    elif len(user_input) == 6:
                        month_str = user_input[:2]
                        year_str = user_input[2:]
                    else:
                        print(
                            "Invalid input length. Please enter month and year as mmyyyy (e.g., 012025) or an equivalent format."
                        )
                        continue

                    try:
                        month = int(month_str)
                        year = int(year_str)
                    except ValueError:
                        print(
                            "Conversion error: Please ensure the month and year are numeric."
                        )
                        continue

                    # Validate the month is between 1 and 12
                    if month < 1 or month > 12:
                        print(
                            "Invalid month: Please enter a month value between 1 and 12."
                        )
                        continue

                    # If the year was provided as two digits, assume it's in the 2000s.
                    if len(year_str) == 2:
                        year += 2000

                    # Use the validated month and year in your MongoDB functions
                    month_year_df = (
                        mongo_util_obj.get_records_by_deposit_month_and_year(
                            month, year, save_path
                        )
                    )
                    month_year_df.to_csv("raw.csv", index=False)
                    summary_of_batches_df = mongo_util_obj.summarize_monthly_batches(
                        month_year_df, month, year, save_path
                    )

                    print("Report generated for month:", month, "and year:", year)
                    break  # Exit the loop after successful processing

                input("\nPress Enter to continue...")

            elif choice == "16":
                # Rumble if we need to.
                rumble_now()

                report_deposit_date = get_valid_date()
                if report_deposit_date != "":
                    # Start timing
                    start_time = time.time()

                    batches_to_export = mongo_util_obj.get_batches_for_deposit_date(
                        report_deposit_date
                    )
                    print(f"Total of {len(batches_to_export)} batches found.\n")

                    print(
                        f"Batching being used for {report_deposit_date}:\n{batches_to_export}\n"
                    )

                    # Run Menu Option 1 - Generate Edits
                    print(f"\nGenerating edits report.")
                    save_path = os.path.join(oca_config.get_value("data_path"), user_id)
                    mongo_util_obj.generate_edits(batches_to_export, save_path)

                    # Run Menu Option 2 - New Donors
                    print(f"\nGenerating new donors report.\n")
                    mongo_util_obj.export_new_donors(batches_to_export, save_path)

                    # Run Menu Option 3 - Pledges Report
                    print(f"\nGenerating pledges report.\n")
                    mongo_util_obj.export_pledges(
                        batches_to_export, scan_utils_obj, save_path
                    )

                    # Run Menu Option 4 - Credit Card Deposits
                    print("\nGenerating credit card deposits report.\n")
                    mongo_util_obj.export_credit_card_deposits(
                        batches_to_export, scan_utils_obj, save_path
                    )

                    # Run Menu Option 5 - Daily Balancing report
                    print("\nGenerating daily balancing report.\n")
                    mongo_util_obj.create_daily_balancing_report(
                        report_deposit_date, oca_config.get_value("d1_logo"), save_path
                    )

                    # Run Menu Option 6 - Daily Summary Report
                    print("\nGenerating daily summary report.\n")
                    mongo_util_obj.create_daily_summary_report(
                        report_deposit_date,
                        oca_config.get_value("d1_logo"),
                        oca_config.get_value("signature_block"),
                        save_path,
                    )

                    # Run Menu Option 13
                    print("\nGenerating capital campaign report.\n")
                    mongo_util_obj.create_cap_campaign_report(
                        parish_data, report_deposit_date, save_path
                    )

                    # End timing
                    elapsed_time = time.time() - start_time
                    print(
                        f"Total Super 🦸Button🦸 execution time: 🔥{elapsed_time:.2f}🔥 seconds"
                    )

                    input("\nPress Enter to continue...")

    except Exception as e:
        print(f"{e} occurred")
        input("WAIT...")


def exit_program(user_id):
    clear_screen()
    print(f"\n\nThanks {user_id} for working on the OCA project.\n\n")
    exit(0)


# Get a valid date from the user.
# Example clear_screen function:
def clear_screen():
    # Clear the screen logic here (platform-dependent).
    # for Windows
    if name == "nt":
        _ = system("cls")
    # for Mac and Linux (here, os.name is 'posix')
    else:
        _ = system("clear")


################################# SCAN ROUTINES ##################################


def display_menu_scans(received_date, next_available_batch_number):
    clear_screen()
    batch_info = (
        f"[bold]Received Date:\t\t\t[magenta]{received_date}[white]\n"
        f"Next Available Batch Number:\t[magenta]{next_available_batch_number}"
    )
    batch_settings = (
        f" 1) Set received date\n 2) Create batch [magenta]{next_available_batch_number}[white]\n"
        f" 3) Remove batch\n"
        f" 4) List current batches\n"
        f" 5) Check batches for extra checks and empty batches\n"
        f" 6) Process Batches\n 7) Reupload batch to FTP site. \n\n 0) Exit"
    )

    scan_panel_group = Group(
        Panel(batch_info, title="[bold][green] Batch Settings ", border_style="blue"),
        Panel(
            batch_settings,
            title="[bold][green] Create, Scan and Process Batches ",
            style="bold",
            border_style="blue",
        ),
    )

    print(Panel(scan_panel_group))


def handled_crud_for_batches(user_id):
    received_date = datetime.date.today().strftime("%m-%d-%Y")
    continue_asking = True

    while continue_asking:
        next_available_batch_number = scan_utils_obj.find_first_available_batch_number()
        display_menu_scans(received_date, next_available_batch_number)
        choice = get_user_input()

        if choice == "0":
            continue_asking = False

        elif choice == "1":
            print(f"Setting date received {received_date}.")
            received_date = get_valid_date()

        elif choice == "2":
            if received_date == "":
                print("*** Warning the received date is not set ***")
                print("Please set the received date before continuing.")
                input("\nPress Enter to continue: ")
            else:
                batch_created = scan_utils_obj.create_batch_directory(
                    next_available_batch_number, received_date
                )
                if batch_created:
                    print(f"Batch {next_available_batch_number} created.")
                else:
                    print(f"Batch was not created.")

                input("\n\nPress Enter to continue: ")

        elif choice == "3":
            batch_to_remove = get_batch_string("Enter the batch to remove:")
            scan_utils_obj.remove_batch_directory(batch_to_remove)
            input("\n\nPress Enter to continue: ")

        elif choice == "4":
            scan_utils_obj.list_batch_directories()
            input("\n\nPress Enter to continue: ")

        elif choice == "5":
            empty_batches = scan_utils_obj.find_batches_without_images()
            if len(empty_batches) > 0:
                print("=" * 80)
                for eb in empty_batches:
                    print(eb)
                print("=" * 80)
            else:
                print("\nThere are no empty batches.")

            input("\nPress enter to continue: ")

        elif choice == "6":
            start_time = time.time()

            try:
                # Attempt to run the process with 'python'
                subprocess.run(["python", "new_process_scans.py"], check=True)
            except Exception as e:
                try:
                    # Fall back to using 'py'
                    subprocess.run(["py", "new_process_scans.py"], check=True)
                except Exception as fallback_error:
                    print(
                        f"Failed to run 'new_process_scans.py' with 'py' as well: {fallback_error}"
                    )

            elapsed_time = time.time() - start_time
            minutes = int(elapsed_time // 60)
            seconds = int(elapsed_time % 60)

            print(
                f"The scan processing script took {minutes} minutes and {seconds} seconds to run."
            )
            input("\nPress enter to continue: ")

        elif choice == "7":
            print("Not yet...this can be done manually...")
            input("Press enter to continue: ")
            pass
            reupload_batch_to_ftp(save_path)


def is_posted_check_against_deposit_date(date_string, deposit_date_string):
    # Check if the input date string is empty or not in the correct format
    try:
        month, day, year = map(int, date_string.split("-"))
        input_date = datetime.date(year, month, day)
    except (ValueError, IndexError):
        return False

    dd_month, dd_day, dd_year = map(int, deposit_date_string.split("-"))
    dd_date = datetime.date(dd_year, dd_month, dd_day)

    # Compare the input date with the current date
    return input_date > dd_date


def is_posted_check(date_string):
    # Check if the input date string is empty or not in the correct format
    try:
        month, day, year = map(int, date_string.split("-"))
        input_date = datetime.date(year, month, day)
    except (ValueError, IndexError):
        return False

    # Get the current date
    current_date = datetime.date.today()

    # Compare the input date with the current date
    return input_date > current_date


############################## INPUT ROUTINES ####################################


# See if the package code is valid.
#
def is_valid_package_code(package_code):
    if isinstance(valid_package_codes, dict):
        valid_values = valid_package_codes.get("valid", [])
    elif isinstance(valid_package_codes, list):
        valid_values = valid_package_codes
    else:
        raise ValueError("valid_package_codes must be a dictionary or a list.")

    # Check if the package code is valid
    if (
        package_code in valid_values
        or "CAP" in package_code
        or package_code.startswith("TRANS")
        or package_code.startswith("CAPCAMP")
    ):
        return True
    else:
        print(f"Invalid package code |{package_code}|")
        return False


def get_package_code():
    while True:
        package_input = input(
            "Please enter a package code (tr followed by a number for Trans, n for NONE, enter for empty string, or any other package): "
        ).strip()

        if package_input.lower().startswith("tr") and package_input[2:].isdigit():
            trans_number = package_input[2:].zfill(2)
            return f"Trans {trans_number}"
        elif package_input == "":
            return ""
        elif package_input.lower() == "n":
            return "NONE"
        else:
            package_input = package_input.upper()
            if is_valid_package_code(package_input):
                return package_input.upper()
            else:
                print("Package code may not be valid.")
                keep_code = input("Do you want to keep it? (y/n): ")

                if keep_code.lower() == "y":
                    return package_input
                else:
                    continue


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


def get_payment_type():
    while True:
        payment_type = input(
            "Please enter the payment type (b for Business Check, m - Money Order, p for Personal Check, $ for Cash, cc for Credit Card, or Other press Enter for an empty string): "
        ).strip()

        if payment_type.lower() == "b":
            return "Business Check"
        elif payment_type.lower() == "p":
            return "Personal Check"
        elif payment_type.lower() == "$":
            return "Cash"
        elif payment_type.lower() == "cc":
            return "Credit Card"
        if payment_type.lower() == "m":
            return "Money Order"
        elif payment_type == "":
            return ""
        elif payment_type != "":
            return payment_type


def get_given_thru_type():
    while True:
        giving_type = (
            input(
                "Please giving type (t - Given thru Church, c - Gift Mailed Directly to Catholic Foundation, ss - Parish Check through Shared Services, pc - Payment received on a parish check: "
            )
            .strip()
            .lower()
        )

        if giving_type == "t":
            return "Given thru Church"
        elif giving_type == "c":
            return "Gift Mailed Directly to Catholic Foundation"
        elif giving_type == "ss":
            return "Parish Check through Shared Services"
        elif giving_type == "pc":
            return "Payment received on a parish check"
        else:
            print("Invalid input. Please enter a valid giving type.")


def get_gift_type():
    while True:
        gift_type = (
            input(
                "Please enter the gift type (pledge|p, cash|c|$, check|k, pay-cash/pc, credit card|cc, enter to reset): "
            )
            .strip()
            .lower()
        )

        if gift_type in ["pledge", "p"]:
            return "Pledge"
        elif gift_type in ["cash", "c", "$"]:
            return "Cash"
        elif gift_type in ["check", "k"]:
            return "Check"
        elif gift_type in ["pay-cash", "pc"]:
            return "Pay-cash"
        elif gift_type in ["credit card", "cc"]:
            return "Credit Card"
        elif gift_type in [""]:
            return ""
        else:
            print("Invalid input. Please enter a valid gift type.")


def get_payment_number():
    while True:
        user_input = input(
            "Enter a payment number (any integer, 0 = 10, or enter to reset): "
        )
        if user_input == "":
            return ""
        if user_input == "0":
            return "10"
        try:
            int(user_input)  # Validate it's an integer
            return user_input
        except ValueError:
            print(
                "Invalid input. Please enter an integer number or leave blank to cancel."
            )


def format_dollar_amount(amount):
    if not amount:  # Check if the amount is empty or None
        return ""

    # Remove $ sign and commas, then try to convert to float
    try:
        amount = amount.replace("$", "").replace(",", "")
        amount = float(amount)
        return f"{amount:.2f}"

    except ValueError:
        return ""


def get_dollar_amount():
    user_input = input(
        "Enter a dollar amount (e.g., 1234.56, , and $ will be removed): "
    )
    formatted_amount = format_dollar_amount(user_input)
    return formatted_amount


def get_credit_card_type():
    # Mapping of short codes to credit card types
    card_type_map = {
        "M": "Master Card",
        "V": "Visa",
        "A": "Amex",
        "D": "Discovery",
        "O": "Other",
    }

    # Creating a prompt string with card types and their codes
    card_types_list = [
        f"{code}:{card_type}" for code, card_type in card_type_map.items()
    ]
    prompt = "Enter a credit card type (" + ",".join(card_types_list) + "): "

    while True:
        user_input = input(prompt).strip().upper()

        if user_input == "":
            return ""

        # Check if the user input is in the card type map
        if user_input in card_type_map:
            return card_type_map[user_input]
        else:
            return user_input


def get_language_input():
    # Mapping of single-letter codes to languages
    language_map = {
        "E": "English",
        "S": "Spanish",
        "P": "Portuguese",
        "V": "Vietnamese",
        "C": "Creole",
        "K": "Korean",
        "CN": "Chinese",
        "F": "French",
        "G": "German",
        "L": "Latin",
        "O": "Other",
    }

    # Creating a prompt string with languages and their codes
    languages_list = [f"{code}:{language}" for code, language in language_map.items()]
    prompt = "Enter a language (" + ", ".join(languages_list) + "): "

    while True:
        user_input = input(prompt).strip().upper()

        # Check if the user input is in the language map
        if user_input in language_map:
            return language_map[user_input]
        elif user_input == "":
            return ""
        else:
            return user_input


def get_valid_parish_id_from_user_input(parish_data):
    while True:
        parish_id = input(
            "Enter a parish ID (3 or fewer digits) or partial parish name, lp to list parishes, fp to find parish or enter to exit: "
        ).strip()

        if parish_id == "":
            return ""

        if parish_id.lower() == "lp":
            parish_data.show_all()
            continue

        if parish_id.lower() == "fp":
            parish_search = input("Enter a parish name: ").strip()
            parish_list = find_parish(parish_search, True)
            if parish_list:
                for pl in parish_list:
                    print(pl)
            continue

        if parish_id.isdigit() and len(parish_id) <= 3:
            parish_name = parish_data.get_parish_by_id(parish_id)

            if parish_name:
                return f"{parish_id}"
            else:
                print("Invalid parish ID. Please try again.")
        else:
            find_parish(parish_id, True)


def get_valid_parish_name_from_user_input():
    while True:
        parish_id = input(
            "Enter a parish ID (three or fewer digits) or partial parish name, lp to list parishes, fp to find parish or enter to exit: : "
        ).strip()

        if parish_id == "":
            return ""

        if parish_id.lower() == "lp":
            parish_data.show_all()
            continue

        if parish_id.lower() == "fp":
            parish_search = input("Enter a parish name: ").strip()
            parish_list = find_parish(parish_search, True)
            if parish_list:
                for pl in parish_list:
                    print(pl)
            continue

        if parish_id.isdigit() and len(parish_id) <= 3:
            parish_name = parish_data.get_parish_by_id(parish_id)

            if parish_name:
                return f"{parish_name}"
            else:
                print("Invalid parish ID. Please try again.")
        else:
            print("Handling not digit.")
            find_parish(parish_id, True)


def get_valid_state_code_from_user_input():
    valid_state_abbreviations = [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    ]

    while True:
        state_code = (
            input("Enter a valid U.S. state code (two characters): ").strip().upper()
        )

        if state_code == "":
            return ""
        elif len(state_code) == 2 and state_code in valid_state_abbreviations:
            return state_code
        else:
            print(
                "Invalid state code. Please enter a valid two-character U.S. state abbreviation."
            )


def valid_zip(zip_code):
    # Define a regular expression pattern to match valid zip codes
    zip_code_pattern = r"^\d{5}(?:-\d{4})?$"

    # Use the regular expression to validate the zip code
    match = re.match(zip_code_pattern, zip_code)

    return bool(match)


def get_valid_zip_code_from_user_input():
    while True:
        user_input = input(
            "Enter a zip code (5 or 5+4 format, with or without hyphen): "
        )

        if not user_input:
            return ""  # Return None if the user enters an empty string to exit

        # Define a regular expression pattern to match valid zip codes
        zip_code_pattern = r"^\d{5}(?:-\d{4})?$"

        # Use the regular expression to validate the zip code
        match = re.match(zip_code_pattern, user_input)

        if match:
            return user_input  # Return the valid zip code
        else:
            print("Invalid zip code. Please try again.")


def get_cvv_from_user_input():
    while True:
        user_input = input("Enter the CVV (3 or 4 digits): ")

        if user_input == "":
            return ""

        if user_input == " ":
            return " "

        # Define a regular expression pattern to match valid CVV codes
        cvv_pattern = r"^\d{3,4}$"

        # Use the regular expression to validate the CVV code
        match = re.match(cvv_pattern, user_input)

        if match:
            return user_input  # Return the valid CVV code
        else:
            print("Invalid CVV. Please try again.")


# Prompt the user to enter a constituent ID (letters, digits, hyphens, and slashes only).
# Returns the constituent ID if valid, or an empty string if no input is provided.
#
def get_just_constid(the_prompt):
    while True:
        input_string = input(f"{the_prompt}").strip()
        if input_string == "":
            return ""

        # Use fullmatch to ensure the entire string is valid.
        if re.fullmatch(r"[A-Za-z0-9/\-]+", input_string):
            return input_string
        else:
            print("Invalid constituent ID. Please try again.")


def get_valid_constituent_id_from_user_input(master_donor_data):
    while True:
        # Get input from the user
        input_string = input(
            "Enter a constituent ID (letters, digits, hyphens, and slashes only) or NW for new ID or V for visitor list: "
        )

        if input_string.lower() == "":
            return ""

        # Generate a new constituent ID if the user enters 'nw'.
        if input_string.lower() == "nw":
            input_string = master_donor_data.create_new_constituent_id()

        # Allow the user to find the visitor parish.
        if input_string.lower() == "v":
            while True:
                input_visitor_parish = (
                    input(
                        "Enter the parish id or D for the Orlando Diocese or enter to exit: "
                    )
                    .strip()
                    .lower()
                )

                if input_visitor_parish == "":
                    return ""

                if input_visitor_parish == "d" or input_visitor_parish.isdigit():
                    (
                        found_the_visitor_parish,
                        visitor_df,
                    ) = master_donor_data.get_visitor_parish_constid(
                        input_visitor_parish
                    )
                    if found_the_visitor_parish:
                        input_string = input(
                            "Enter the constituent ID to add to or enter to exit: "
                        )

                    if input_string == "":
                        return ""
                    else:
                        return input_string
                else:
                    print(
                        "You entered bad input. Please enter 'D' or 'd' or parish id.\n"
                    )

        # Define a regular expression pattern to match valid constid
        constid_pattern = r"^[A-Za-z0-9/\-]+$"

        # Use the regular expression to find a valid constid in the input string
        match = re.search(constid_pattern, input_string)

        if match:
            # Extract and return the valid constid
            constid = match.group(0)
            return constid
        else:
            print("Invalid constituent ID. Please try again.")


def get_yes_or_no():
    while True:
        user_input = input("Please enter 'y' for YES or 'n' for NO: ").strip().lower()
        if user_input == "":
            return ""
        elif user_input == "y":
            return "Yes"
        elif user_input == "n":
            return "No"
        else:
            print("Invalid input. Please enter only 'y' or 'n'.")


def get_valid_installment_type():
    valid_inputs = {"A", "M", "S", "Q", ""}

    while True:
        user_input = (
            input(
                "Enter M-onthly, Q-uarterly, S-emiannual, A-nnual, or press Enter to skip: "
            )
            .strip()
            .upper()
        )

        if user_input in valid_inputs:
            return user_input
        else:
            print(
                'Invalid input. Please enter "M", "Q", "S", "A", or press Enter to skip.'
            )


def get_valid_email_address():
    while True:
        email = input("Enter an email address: ")

        if email == "":
            return ""

        # Check if the email address matches a basic format using regular expression
        if re.match(r"^[\w\.-]+@[\w\.-]+$", email):
            return email.lower()
        else:
            print("Invalid email address. Please enter a valid email address.")


def get_valid_phone_number():
    while True:
        phone_number = input(
            "Enter a phone number (e.g., 123-456-7890, (123) 456-7890, or just 10 digits): "
        )

        if phone_number == "":
            return ""

        # Remove any non-digit characters from the input
        cleaned_number = re.sub(r"\D", "", phone_number)

        # Check if the cleaned number has exactly 10 digits (common format)
        if len(cleaned_number) == 10:
            formatted_number = (
                f"({cleaned_number[:3]}) {cleaned_number[3:6]}-{cleaned_number[6:]}"
            )
            return formatted_number
        # Check if the cleaned number has 10 digits but without dashes or parentheses
        elif len(cleaned_number) == 10:
            formatted_number = (
                f"{cleaned_number[:3]}-{cleaned_number[3:6]}-{cleaned_number[6:]}"
            )
            return formatted_number
        else:
            print(
                "Invalid phone number. Please use one of the following formats: 123-456-7890, (123) 456-7890, or just 10 digits."
            )


def return_valid_phone(phone_text):
    # Remove any non-digit characters from the input
    cleaned_number = re.sub(r"\D", "", phone_text)

    # Check if the cleaned number has exactly 10 digits (common format)
    if len(cleaned_number) == 10:
        formatted_number = (
            f"({cleaned_number[:3]}) {cleaned_number[3:6]}-{cleaned_number[6:]}"
        )
        return formatted_number
    else:
        return phone_text


def is_valid_expiration_date_format(input_string):
    # Define a regular expression pattern to match the "MM/YY" format
    date_pattern = r"^\d{2}/\d{2}$"

    if re.match(date_pattern, input_string):
        try:
            # Attempt to parse the input string as a date in the "MM/YY" format
            date_obj = datetime.datetime.strptime(input_string, "%m/%y")

            # Check if the parsed date is a valid date
            return True
        except ValueError:
            # If parsing fails, it's not a valid date
            return False

    return False


def get_valid_expiry_date(prompt="Enter expiry date (mmyy) or (mm/yy): "):
    while True:
        temp_date = input(prompt)

        if temp_date == "":
            # Return an indication of no input if the user presses Enter without input
            return ""

        # # Handle specific inputs directly
        # if temp_date in ["0999", "999", "9/99", "09/99"]:
        #     return "09/99"

        try:
            temp_date = temp_date.replace("/", "")

            # Adjusted to handle mmyy format
            date_obj = datetime.datetime.strptime(temp_date, "%m%y")

            # Ensure the entered date is not in the past
            if date_obj.date() < datetime.datetime.now().date().replace(day=1):
                print("The entered date is in the past. Please enter a future date.")
                continue

            return date_obj.strftime("%m/%y")

        except ValueError:
            print(f"Invalid date format: {temp_date}. Please use mmyy or mm/yy format.")


def get_valid_check_number(prompt="Enter check number: "):
    while True:
        check_number = input(prompt)

        # Allow empty string and return it
        if check_number == "":
            return ""

        # Check if the input is composed only of digits
        if check_number.isdigit():
            return check_number
        else:
            print(
                "Invalid input. Please enter a valid check number (only digits) or leave blank."
            )


def valid_check_number(check_num):
    # Check if the input is composed only of digits
    if check_num.isdigit():
        return True
    else:
        return False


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
            date_obj = datetime.datetime.strptime(temp_date, "%m%d%y")
            return date_obj.strftime("%m-%d-%Y")
        except ValueError:
            print(f"Invalid date format: {temp_date}. Please use mmddyy format.")


# Check for valid date.
#
def is_valid_date(date_str):
    from datetime import datetime

    # Define acceptable formats
    formats = ["%m-%d-%Y"]

    for fmt in formats:
        try:
            # Attempt to parse the string as a date in one of the formats
            datetime.strptime(date_str, fmt)
            return True
        except ValueError:
            continue

    return False


# Test for valid installment type.
#
def is_valid_installment_type(input_str):
    valid_types = {"M", "Q", "S", "A"}
    return input_str.upper() in valid_types


# The Luhn algorithm or Luhn formula, also known as the "modulus 10"
# or "mod 10" algorithm, named after its creator, IBM scientist Hans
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
# Luhn's algorithm consists of the following three steps. They are,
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
        return "", "Empty input."

    if not (cc_number.isdigit() and (len(cc_number) == 15 or len(cc_number) == 16)):
        return "", "Length must be 15 or 16 digits."

    if len(cc_number) == 15 and cc_number.startswith(("34", "37")):
        if luhn_checksum(cc_number) == 0:
            return " ".join([cc_number[i : i + 4] for i in range(0, 15, 4)]), None
        else:
            return "", "Invalid cc number."

    if len(cc_number) == 16 and cc_number[0] in ("4", "5", "6"):
        if luhn_checksum(cc_number) == 0:
            return " ".join([cc_number[i : i + 4] for i in range(0, 16, 4)]), None
        else:
            return "", "Invalid cc number."

    return (
        None,
        "Invalid cc number. Must be 15 digits (AMEX) starting with 34 or 37, or 16 digits starting with 4, 5, or 6.",
    )


def get_cc_number():
    while True:
        cc_number = input("Enter cc number (with or without spaces): ")

        if cc_number == "":
            return ""

        formatted_cc, error_message = validate_cc_number(cc_number)

        if error_message:
            print(error_message)
        else:
            return formatted_cc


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


# This will parse a set of index numbers in the form of :
# "1,2,5-7,10" and return a list of numbers. There is an
# option to zero-pad the numbers if we are dealing with batches.


def parse_numbers(zero_pad=False):
    try:
        input_string = input("Please enter batch numbers, commas, and dashes: ")

        input_string = input_string.replace(" ", "")

        # Check if the input_string contains only numbers, commas, and dashes
        if not re.match(r"^\d+(-\d+)?(,\d+(-\d+)?)*$", input_string):
            print(
                "Input contains invalid characters. Only numbers, commas, and dashes are allowed."
            )
            return []

        # Split the string by commas
        segments = input_string.split(",")

        # Initialize the final list of numbers
        numbers_list = []

        # Iterate through segments and process each one
        for segment in segments:
            if "-" in segment:
                # Split the segment into start and end
                start, end = map(int, segment.split("-"))

                # Generate the range of numbers and extend the final list
                numbers_list.extend(range(start, end + 1))
            else:
                # Add the single number to the final list
                numbers_list.append(int(segment))

        if zero_pad:
            zero_padded_numbers = [str(num).zfill(5) for num in numbers_list]
            zero_padded_numbers.sort()
            return zero_padded_numbers
        else:
            numbers_list.sort()
            return numbers_list

    except ValueError as e:
        print(f"ValueError: {e}")
        return []


def get_user_input(prompt="What would you like to do: "):
    user_input = input(prompt)
    return user_input


# Allow the user to enter an OCA gift ID.
# Accepts three input formats:
#   - Full format: '00001-XXX-XXXXXXXXXX' (e.g., '00001-545-1234567890')
#   - Partial format: 'XXX-XXXXXXXXXX' (e.g., '545-1234567890') - adds '00001-' prefix
#   - Short format: 'XXXXXXXXXX' (e.g., '1234567890') - adds '00001-545-' prefix
# Returns empty string if skipped.
#
def get_oca_gift_id():
    prefix = "00001-"
    default_middle = "545-"

    # Patterns for the three accepted formats
    full_pattern = r"^00001-\d{3}-\d{10}$"  # 00001-545-1234567890
    partial_pattern = r"^\d{3}-\d{10}$"  # 545-1234567890
    short_pattern = r"^\d{10}$"  # 1234567890

    while True:
        user_input = input(
            f"Enter the OCA Gift ID in one of the following formats:\n"
            f"  - '00001-545-1234567890' (full format)\n"
            f"  - '545-1234567890' (will add '00001-' prefix)\n"
            f"  - '1234567890' (will add '00001-545-' prefix)\n"
            f"Or press Enter to skip: "
        ).strip()

        if user_input == "":
            return ""

        if re.match(full_pattern, user_input):
            return user_input
        elif re.match(partial_pattern, user_input):
            return prefix + user_input
        elif re.match(short_pattern, user_input):
            return prefix + default_middle + user_input

        print(
            "Invalid input. Please enter in one of the accepted formats:\n"
            "  - '00001-XXX-XXXXXXXXXX'\n"
            "  - 'XXX-XXXXXXXXXX'\n"
            "  - 'XXXXXXXXXX' (10 digits)"
        )


############################# DATA ENTRY/REVIEW ###################################


def copy_and_rename_image(
    org_path, org_image, final_path, final_image, archive_dir, upload_dir
):
    # Construct full paths for the original, archive, and final images
    org_full_path = os.path.join(org_path, org_image)
    archive_full_path = os.path.join(archive_dir, org_path, org_image)
    upload_dir = os.path.join(upload_dir, final_path)

    os.makedirs(upload_dir, exist_ok=True)
    upload_full_path = os.path.join(upload_dir, final_image)

    # Copy the file from the original location to the archive and upload locations
    shutil.copy(archive_full_path, upload_full_path)


def transform_batch_string(input_string):
    # Split the string on underscores
    parts = input_string.split("_")

    # Extract and process the necessary parts
    # Convert 'batch' to 'Batch' and '00001'/'00072' to '1'/'72'
    batch_part = parts[0].capitalize()
    number_part = str(
        int(parts[1])
    )  # Convert string number with leading zeros to integer

    # Initialize later_part
    later_part = ""

    # Check the format of the input string and process accordingly
    if "Mail" in input_string:
        # For the 'Mail' format
        mail_part = parts[2].split("-")[
            -1
        ]  # Extract the word between the hyphen and the underscore
        later_part = (
            mail_part + "_" + parts[3]
        )  # Retain the underscore between 'Mail' and 'CHKS'
    elif "Trans" in input_string:
        # For the 'Trans' format
        for part in parts:
            if (
                "Trans" in part and part != "Transmittal"
            ):  # Avoid including 'Transmittal'
                later_part = "Trans" + part.split("Trans")[-1]
                break

        # If there's more after 'Trans', add it to later_part
        if len(parts) > parts.index(part) + 1:
            later_part += " " + parts[parts.index(part) + 1]
    elif "CapitalCampaign" in input_string:
        # For the 'CapitalCampaign' format, similar to Trans
        for part in parts:
            if "CapitalCampaign" in part:
                later_part = "CapitalCampaign" + part.split("CapitalCampaign")[-1]
                break
        # If there's more after 'CapitalCampaign', add it to later_part
        if len(parts) > parts.index(part) + 1:
            later_part += " " + parts[parts.index(part) + 1]

    # Assemble the final string
    final_string = f"{batch_part} {number_part} {later_part}".strip()

    print(f"Final string: {final_string}")

    return final_string


def wrap_text_in_df(df, width=20):
    # Define a function to wrap text in DataFrame cells
    return df.apply(
        lambda col: col.map(lambda x: "\n".join(textwrap.wrap(str(x), width=width)))
    )


def show_batch_summary(batch_to_edit_df):
    try:
        if batch_to_edit_df.empty:
            print(f"\nThere are no records in {batch_to_edit}\n")
        else:
            # Determine the payment method.
            payment_method_used = set(batch_to_edit_df["gfpaymeth"])

            # Base columns that are always included
            columns_to_print = [
                "constid",
                "last",
                "address1",
                "gftamt",
                "gfpaymeth",
                "who_edited",
                "depositDate",
                # "misc5",
                "_id",
            ]

            # Extend the list with additional columns based on payment method
            if "Credit Card" in payment_method_used:
                columns_to_print.extend(["cc_num", "cc_exp"])
            elif "Personal Check" in payment_method_used:
                columns_to_print.extend(["chk_num", "chk_date"])

            # Calculate and print the total editing seconds
            total_seconds = 0
            num_records = len(batch_to_edit_df)
            for value in batch_to_edit_df["misc5"]:
                if value != "":
                    total_seconds += int(value)

            # Print the table
            print(
                tabulate(
                    wrap_text_in_df(batch_to_edit_df[columns_to_print], width=25),
                    headers="keys",
                    tablefmt="fancy_grid",
                    showindex=True,
                    floatfmt=".2f",
                    numalign="right",
                    stralign="center",
                )
            )

            # Calculate and print the total amount
            # Convert 'gftamt' to float and sum
            total_amount = (
                batch_to_edit_df["gftamt"]
                .replace("[\$,]", "", regex=True)
                .astype(float)
                .sum()
            )
            print(f"\nTotal Gift Amounts: {total_amount:.2f}")

            # Print the total editing seconds and average per record
            print(f"Total Editing Seconds: {total_seconds}")
            print(
                f"Average Editing Seconds per Record: {total_seconds / num_records:.2f}"
            )

        input("\nPress Enter to continue: ")

    except Exception as e:
        print(f"Exception {e} occurred.")
        input("\nPress Enter to continue: ")


# Allow user to see batches by batch type.
#
def display_batch_menu(mongo_util_obj):
    # Displays a simple menu for the user to select a batch type and calls get_filtered_batches().
    #
    # Parameters:
    #     mongo_util_obj: The MongoDB utility object that provides the get_filtered_batches method.

    batch_options = {
        "1": ("Capital Campaign", "CapitalCampaign"),
        "2": ("Check Batches", "_CHKS_"),
        "3": ("Credit Card Batches", "_CC_"),
        "4": ("Misc Batches", "_MISC_"),
        "5": ("Payments _PP or PX Batches", "_PP|_PX"),
        "6": ("Pledge batches", "_PL"),
        "7": ("All batches", ".*"),
        "0": ("Exit", None),
    }

    while True:
        print("\n📌 Select a Batch Type to View:")
        for key, (desc, _) in batch_options.items():
            print(f"{key}. {desc}")

        choice = input("\nEnter your choice (0-5): ").strip()

        if choice == "":
            return False

        if choice in batch_options:
            _, filter_pattern = batch_options[choice]

            if filter_pattern is None:
                print("Exiting menu.")
                break  # Exit the menu loop

            print(f"\n🔍 Retrieving batches that match: {batch_options[choice][0]}")
            mongo_util_obj.get_filtered_batches(
                filter_pattern
            )  # Call method with selected filter

        else:
            print("\n❌ Invalid choice. Please select a valid option.")


def perform_data_entry(
    oca_config,
    parish_data,
    mongo_util_obj,
    user_id,
    master_donor_data,
    scan_utils_obj,
    user_manager,
):
    sample_size = 0.20

    def display_data_entry_menu():
        clear_screen()
        menu_text = (
            " 1) Show batches that need data entry\n"
            " 2) Perform data entry for a batch\n"
            f" 3) Review Random Samples {sample_size * 100}% of batch\n"
            " 4) List all batches in the system\n"
            " 5) Show summary of a batch\n"
            " 6) Show batches that have records not reviewed and saved\n"
            " 7) Delete a record from the database\n"
            " 8) Set deposit date for batches\n"
            " 9) Remove a batch from the database and image archive\n"
            "10) Copy images to Uploads for OCA review\n"
            "11) Show any batches a user has edited\n"
            "12) Audit batches for posted checks, missing cc info, missing deposit dates, pledges with 0 amounts and CC payments not in CC batches\n"
            "13) Show note field in batches\n"
            "14) Show information about edit times in batches\n"
            "15) Show batches for a deposit date\n"
            "16) Show total donors in batches\n"
            "17) List batches by batch type\n"
            "\n 0) Exit"
        )
        data_entry_panel_group = Group(
            Panel(
                menu_text,
                title="[green] 🚀 Data Entry/Review Menu 🚀 ",
                style="bold",
                border_style="blue",
            )
        )
        print(Panel(data_entry_panel_group))

    def process_menu_choice(choice, parish_data):
        if choice == "0":
            return False

        elif choice == "1":
            (
                batches_needing_edits,
                total_unedited,
            ) = mongo_util_obj.get_batches_with_empty_and_non_empty_who_edited()

            if batches_needing_edits:
                print("\n" + "\n".join(batches_needing_edits))

            print(f"\nThere are {total_unedited} records that need data entry.\n")

            input("\nPress Enter to continue: ")

        elif choice == "2":
            batch_num_to_review = get_batch_string("Enter batch number to edit: ")
            if batch_num_to_review != "":
                review_all_in_batch_number(
                    oca_config,
                    batch_num_to_review,
                    parish_data,
                    mongo_util_obj,
                    user_id,
                    master_donor_data,
                )

        elif choice == "3":
            print("Not implemented at this time...")
            input("Press Enter to continue: ")
            pass

        elif choice == "4":
            all_batches = mongo_util_obj.get_batches_with_payment_methods()

            if all_batches:
                print(
                    "\n" + "\n".join(f"[green]{batch}[white]" for batch in all_batches)
                )

            input("\n\nPress Enter to continue : ")

        elif choice == "5":
            batch_to_edit = get_batch_string("Enter batch number to see summary: ")

            type_of_batch = mongo_util_obj.get_batch_type_by_number(batch_to_edit)

            if type_of_batch == "CC" or type_of_batch == "PL":
                batch_to_edit_df = mongo_util_obj.get_df_by_batch(batch_to_edit)
            else:
                batch_to_edit_df = mongo_util_obj.get_df_by_batch_show_paycash(
                    batch_to_edit
                )

            if len(batch_to_edit_df) > 0:
                show_batch_summary(batch_to_edit_df)
            else:
                print(f"Batch {batch_to_edit} does not exist.")
                input("\nPress Enter to continue: ")

        elif choice == "6":
            batch_edit_summary = mongo_util_obj.get_batches_with_empty_who_edited()
            # List the batches that need editing.
            print("\nBatches that have records that have not been reviewed and saved.")
            print("-" * 80)
            for be in batch_edit_summary:
                print(be)
            print("-" * 80)
            input("\nPress enter to continue...")

        elif choice == "7":
            # Make sure the user has permission to delete records.
            if not user_manager.is_power_user(user_id):
                input("Sorry you do not have permission to delete records.")
            else:
                record_to_delete = input(
                    "Enter object id to delete (this removes the record from the database): "
                )

                try:
                    # Convert the input string to an ObjectId
                    object_id_to_delete = ObjectId(record_to_delete)

                    rec_to_remove_df = mongo_util_obj.get_df_by_obj_id(record_to_delete)

                    # Make sure the record exists.
                    if not rec_to_remove_df.empty:
                        print(f"formFront: {rec_to_remove_df['formFront'].values[0]}")
                        print(f"formBack: {rec_to_remove_df['formBack'].values[0]}")
                        print(f"checkFront: {rec_to_remove_df['checkFront'].values[0]}")
                        print(f"checkBack: {rec_to_remove_df['checkBack'].values[0]}")
                        print(f"Batch id: {rec_to_remove_df['batch_id'].values[0]}")

                        input("Waiting1... Press Enter to continue: ")
                        # Lets remove the images from the batch.
                        scan_utils_obj.remove_image_from_batch(
                            rec_to_remove_df["checkFront"].values[0],
                            rec_to_remove_df["checkBack"].values[0],
                            rec_to_remove_df["formFront"].values[0],
                            rec_to_remove_df["formBack"].values[0],
                            rec_to_remove_df["batch_id"].values[0],
                        )
                        input("Waiting2... Press Enter to continue: ")

                    rec_removed = mongo_util_obj.delete_record_by_id(
                        object_id_to_delete
                    )
                    if rec_removed:
                        input("\nSuccess record removed. Press Enter to continue: ")
                    else:
                        input("\nRecord NOT removed. Press Enter to continue: ")

                except Exception as e:
                    print(f"{e} occurred trying to delete {record_to_delete}")
                    input("\nPress Enter to continue: ")

        elif choice == "8":
            handle_set_deposit_date()

        elif choice == "9":
            # Make sure the user has permission to remove batches from archive.
            if not user_manager.is_power_user(user_id):
                input(
                    "Sorry you do not have permission to remove batches from archive."
                )
            else:
                delete_continue = input(
                    "THIS WILL DELETE THE BATCH FROM THE DATABASE AND ARCHIVE. ENTER CONTINUE to proceed:"
                )

                if delete_continue == "CONTINUE":
                    batch_to_delete = get_batch_string("Enter batch number to delete: ")
                    if batch_to_delete != "":
                        mongo_util_obj.remove_batch_by_batch_id(batch_to_delete)
                        scan_utils_obj.remove_batch_from_archive(batch_to_delete)
                        input("\nPress Enter to continue: ")

        elif choice == "10":
            batches_to_adjust_images = parse_numbers(True)

            for batch_to_adjust_images in batches_to_adjust_images:
                batch_image_adjust_df = mongo_util_obj.get_df_by_batch(
                    batch_to_adjust_images
                )

                if len(batch_image_adjust_df) == 0:
                    print(f"Skipping batch {batch_to_adjust_images} does not exist.")
                else:
                    print(f"Preparing images for batch {batch_to_adjust_images}...")
                    for index, row in batch_image_adjust_df.iterrows():
                        try:
                            final_path = transform_batch_string(row["batch_id"])
                            form_front = row["formFront"]
                            final_form_front = form_front.replace(
                                "_A.", f"_{row['last']}_({row['constid']})_A."
                            )
                            final_form_front = final_form_front.replace(".png", ".bmp")

                            final_form_front = final_form_front.replace("/", "_")
                            print(f"{final_form_front}")

                            copy_and_rename_image(
                                row["batch_id"],
                                row["formFront"].replace(".png", ".bmp"),
                                final_path,
                                final_form_front,
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_archive"),
                                ),
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_upload"),
                                ),
                            )

                            final_path = transform_batch_string(row["batch_id"])
                            form_back = row["formBack"]
                            final_form_back = form_back.replace(
                                "_B.", f"_{row['last']}_({row['constid']})_B."
                            )
                            final_form_back = final_form_back.replace(".png", ".bmp")

                            final_form_back = final_form_back.replace("/", "_")
                            print(f"{final_form_back}")

                            copy_and_rename_image(
                                row["batch_id"],
                                row["formBack"].replace(".png", ".bmp"),
                                final_path,
                                final_form_back,
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_archive"),
                                ),
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_upload"),
                                ),
                            )

                            final_path = transform_batch_string(row["batch_id"])
                            check_front = row["checkFront"]
                            final_check_front = check_front.replace(
                                "_A.", f"_{row['last']}_({row['constid']})_A."
                            )
                            final_check_front = final_check_front.replace(
                                ".png", ".bmp"
                            )

                            final_check_front = final_check_front.replace("/", "_")
                            print(f"{final_check_front}")

                            copy_and_rename_image(
                                row["batch_id"],
                                row["checkFront"].replace(".png", ".bmp"),
                                final_path,
                                final_check_front,
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_archive"),
                                ),
                                os.path.join(
                                    oca_config.get_value("scan_directory"),
                                    oca_config.get_value("scan_upload"),
                                ),
                            )

                        except Exception as e:
                            print(f"Exception {e} occurred.")
                            continue

            input("\n\nPress Enter to continue...")

        elif choice == "11":
            user_to_find = get_user_input(
                "\nEnter the user to find any batches they have edited: "
            )
            user_batches = mongo_util_obj.find_batches_user_edited(user_to_find)
            if user_batches:
                print()
                for ub in user_batches:
                    print(ub)
                input("\n\nPress Enter to continue...")

        elif choice == "12":
            batches_to_check_for_post_dated_check = parse_numbers(True)
            print("\n")

            # Get the data from the batch for auditing.
            #
            for post_date_batch in batches_to_check_for_post_dated_check:
                batch_check_for_postdated_check_df = mongo_util_obj.get_df_by_batch(
                    post_date_batch
                )

                if len(batch_check_for_postdated_check_df) == 0:
                    continue
                else:
                    # Iterate over each row in the dataframe
                    for index, row in batch_check_for_postdated_check_df.iterrows():
                        # Make sure there is no initial payment for pledge batches.
                        if "_PL_" in row["batch_id"]:
                            # Check if init_payment has a value (not empty string) and is not zero
                            if (
                                row["init_payment"] != ""
                                and float(row["init_payment"] or 0) > 0
                            ):
                                print(
                                    f"Found a record with an initial payment for a pledge batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}\n"
                                )

                        # Check transmittal batches to make sure the parish isn't different
                        # in the records than the transmittals.
                        if row["batch_id"].endswith("T"):
                            # Define a regular expression pattern to extract the number
                            pattern = r"Trans_(\d+)-\d+_.*?T$"
                            match = re.search(pattern, row["batch_id"])

                            if match:
                                the_parsih_number = match.group(1)

                                # Check that each record matches the parish id for the batch.
                                if row["fundid"] != the_parsih_number:
                                    print(
                                        f"Found a record with a different parish number {row['fundid']} than the transmittal parsih {the_parsih_number} {row['constid']} [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}\n"
                                    )
                                    batch_check_for_postdated_check_df.to_csv(
                                        "AUDIT.csv", index=False
                                    )

                        if row["depositDate"] == "":
                            print(
                                f"Found a record with no deposit date set [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}\n"
                            )

                        if row["constid"] == "":
                            print(
                                f"Found a record with no constid set [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}\n"
                            )

                        # Check for Pledge with no gift amount
                        if row["gftype"] == "Pledge" and (
                            row["gftamt"] == "0"
                            or row["gftamt"] == "0.00"
                            or row["gftamt"] == ""
                        ):
                            print(
                                f"Pledge with no gift amount found in batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                            )

                        # Make sure more than one person reviewed this.
                        if "," not in row["who_edited"]:
                            print(
                                f"Donation found in [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}. Only a single person edited this donation |{row['who_edited']}|."
                            )

                        # Check to see if we have a shared services with multiple payments and if so it should be set to Pay Cash.
                        #
                        if row["batch_id"].endswith("_SS"):
                            if int(row["inst_num"]) > 1:
                                if not (
                                    row["gftype"] == "Pay-cash"
                                    and row["gfpaymeth"] == "Business Check"
                                ):
                                    print(
                                        f"Donation found in [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}. Number of payments set to > 1 but not set to Pay-Cash and Business Check."
                                    )

                        if "_CC_" not in row["batch_id"]:
                            if row["gfpaymeth"] == "Credit Card":
                                print(
                                    f"Found a Credit Card found in batch in a not credit card batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID"
                                )

                        if "_CHKS_" in row["batch_id"]:
                            # If is_posted_dated_check returns True, print a warning
                            if row[
                                "depositDate"
                            ] != "" and is_posted_check_against_deposit_date(
                                row["chk_date"], row["depositDate"]
                            ):
                                print(
                                    f"Warning Batch {row['batch']}: Post-dated check check date: {row['chk_date']} and deposit date: {row['depositDate']} batch {row['batch_id']} record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                            if row["chk_num"] == "" and valid_check_number(
                                row["chk_num"]
                            ):
                                print(
                                    f"Warning Batch {row['batch']}: The check number is not set or may be invalid for [bold blue]{row['batch_id']}[/bold blue] record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                        elif "_CC_" in row["batch_id"]:
                            if (
                                isinstance(row["cc_type"], str)
                                and row["cc_type"].isdigit()
                            ):
                                print(
                                    f"Warning 'cc_type' {row['batch']}: is all digits found in batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"cc_type: {row['cc_type']}\n")

                            if not is_valid_expiration_date_format(row["cc_exp"]):
                                print(
                                    f"Warning Batch {row['batch']}: Invalid CC expiration date found in batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                            if row["cc_name"] == "" or len(row["cc_name"]) < 5:
                                print(
                                    f"Warning Batch {row['batch']}: Invalid CC name may not be complete for [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                            if not validate_cc_number(row["cc_num"]):
                                print(
                                    f"Warning Batch {row['batch']}: Invalid CC number found in batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                            if not valid_zip(row["cc_zip"]):
                                print(
                                    f"Warning Batch {row['batch']}: Invalid credit card zip code found in batch [bold blue]{row['batch_id']}[/bold blue] for record {index + 1} ObjID {row['_id']}"
                                )
                                print(f"Note to OCA: {row['note']}\n")
                        else:
                            continue

            input("\n\nPress Enter to continue...")

        elif choice == "13":
            batches_to_show_notes = parse_numbers(True)
            print("\n")

            for batch_for_notes in batches_to_show_notes:
                data = []

                batch_notes_df = mongo_util_obj.get_df_by_batch(batch_for_notes)

                if len(batch_notes_df) == 0:
                    continue
                else:
                    # Iterate over each row in the dataframe to show any non-blank note fields.
                    for index, row in batch_notes_df.iterrows():
                        # Check if the note is empty or contains only spaces
                        if row["note"].strip() != "":
                            data.append(
                                [f"{row['batch_id']}", f"{index + 1}", row["note"]]
                            )

                    if len(data) > 0:
                        headers = ["Batch ID", "Record", "Note"]
                        table = tabulate(data, headers, tablefmt="fancy_grid")
                        print(table)
                    else:
                        print(f"\nNo notes found for batch {batch_for_notes}.\n")

            input("\n\nPress Enter to continue...")

        elif choice == "14":
            batches_to_check_edit_time = parse_numbers(True)
            print("\n")

            # Initialize lists to store data, statistics, and all edit times
            data = []
            statistics_summary = []
            all_edit_times = []
            file_path = "edit_times.csv"

            # Loop through each batch
            for batch_for_edit_time in batches_to_check_edit_time:
                batch_edit_time_df = mongo_util_obj.get_df_by_batch(batch_for_edit_time)

                # Select specific columns and rename 'misc5' to 'total_edit_time'
                output_df = batch_edit_time_df[
                    ["batch_id", "who_edited", "misc5"]
                ].rename(columns={"misc5": "total_edit_time"})

                # Export the total edit time of the batches and append to the CSV file.
                #
                if not os.path.isfile(file_path):
                    output_df.to_csv(file_path, mode="w", header=True, index=False)
                else:
                    output_df.to_csv(file_path, mode="a", header=False, index=False)

                if len(batch_edit_time_df) == 0:
                    continue
                else:
                    # Initialize a list to store edit times for the current batch
                    edit_times = []

                    # Iterate over each row in the dataframe to get the edit time
                    for index, row in batch_edit_time_df.iterrows():
                        edit_time = float(row["misc5"])

                        # Check if the edit time is not null
                        if not pd.isnull(edit_time):
                            data.append(
                                [
                                    f"batch {row['batch_id']}",
                                    f"record {index + 1}",
                                    edit_time,
                                ]
                            )
                            edit_times.append(edit_time)
                            all_edit_times.append(
                                edit_time
                            )  # Also add to all edit times list

                    # Calculate statistics for each batch if edit_times is not empty
                    if edit_times:
                        min_edit_time = min(edit_times)
                        max_edit_time = max(edit_times)
                        avg_edit_time = np.mean(edit_times)
                        median_edit_time = np.median(edit_times)
                        std_dev_edit_time = np.std(edit_times)

                        # Store statistics in a summary list
                        statistics_summary.append(
                            f"Batch {batch_for_edit_time} - Min: {min_edit_time:.2f} seconds, "
                            f"Max: {max_edit_time:.2f} seconds, Avg: {avg_edit_time:.2f} seconds, "
                            f"Median: {median_edit_time:.2f} seconds, Std Dev: {std_dev_edit_time:.2f} seconds"
                        )

            # Print each batch's statistics
            for stat in statistics_summary:
                print(stat)

            # Calculate and print overall statistics if all_edit_times is not empty
            if all_edit_times:
                overall_min = min(all_edit_times)
                overall_max = max(all_edit_times)
                overall_avg = np.mean(all_edit_times)
                overall_median = np.median(all_edit_times)
                overall_std_dev = np.std(all_edit_times)

                print("\nOverall Statistics:")
                print(
                    f"All Batches - Min: {overall_min:.2f} seconds, Max: {overall_max:.2f} seconds, "
                    f"Avg: {overall_avg:.2f} seconds, Median: {overall_median:.2f} seconds, "
                    f"Std Dev: {overall_std_dev:.2f} seconds"
                )

            # Print explanations for each statistic
            print("\nExplanation of Statistics:")
            print("Min: The shortest edit time in the batch.")
            print("Max: The longest edit time in the batch.")
            print(
                "Avg: The average edit time, summing all times and dividing by the number of edits."
            )
            print(
                "Median: The middle value in the edit time list, dividing the list into two equal halves."
            )
            print(
                "Std Dev: Measures how much variation or dispersion exists from the average (mean) edit time."
            )

            input("\n\nPress Enter to continue...")

        elif choice == "15":
            deposit_date = get_valid_date()
            mongo_util_obj.show_batches_for_deposit_date(deposit_date)
            input("\n\nPress Enter to continue...")

        elif choice == "16":
            batches_to_get_record_count = parse_numbers(True)
            print(
                f"Total records for batches: {mongo_util_obj.get_record_count(batches_to_get_record_count)}"
            )

            input("\n\nPress Enter to continue...")

        elif choice == "17":
            display_batch_menu(mongo_util_obj)

        # POSSIBLE FUTURE CAPABILITIES
        #
        # elif choice == "15":
        #     batches_to_zip = parse_numbers(True)

        #     for batch_to_zip in batches_to_zip:
        #         batch_to_zip_df = mongo_util_obj.get_df_by_batch(batch_to_zip)

        #         if len(batch_to_zip_df) == 0:
        #             print(f"Skipping batch {batch_to_zip} does not exist.")
        #         else:
        #             unique_batch_names = set(batch_to_zip_df["batch_id"].unique())

        #             if len(unique_batch_names) == 1:
        #                 the_batch_name = next(iter(unique_batch_names), None)
        #                 scan_utils_obj.zip_batch(the_batch_name)

        #     input("\n\nPress Enter to continue...")

        return True

    continue_asking = True

    while continue_asking:
        display_data_entry_menu()
        choice = get_user_input()
        continue_asking = process_menu_choice(choice, parish_data)


##################################  EDIT RECORDS  #####################################


def display_edit_information(
    output_of_fields,
    batch_id,
    cur_rec,
    total_recs,
    parish_data,
    the_batch_type,
    master_donor_data,
    any_warnings,
):
    try:
        # This is extra information that is displayed in the edit panel to assist the user.
        # The parish name and a list of all phone numbers for the donor.
        #
        parish_id = (re.sub(r"\[.*?\]", "", output_of_fields["fundid"])).lstrip("0")
        parish_name = parish_data.get_parish_by_id(parish_id)

        if parish_name:
            parish_name = " | " + parish_name

        donor_id = re.sub(r"\[.*?\]", "", output_of_fields["constid"])
        all_phone_numbers = master_donor_data.get_all_phone_numbers(donor_id)
        if len(all_phone_numbers) > 0:
            all_phone_numbers = " |" + all_phone_numbers

        # Get the gift parish id.
        gift_parish_id = output_of_fields.get("gift_id_parish", "")

        if gift_parish_id and gift_parish_id.strip() != "":
            # Extract just digits from both values
            fundid_val = re.sub(r"\D", "", str(output_of_fields.get("fundid", "")))
            parish_val = re.sub(r"\D", "", str(gift_parish_id))

            if fundid_val and parish_val and fundid_val != parish_val:
                # Strong highlight when mismatch
                gift_parish_id = f"[bold red]Gift ID Parish: {parish_val}[/bold red]"

                # Add a warning about the Parish and Gift Parish mismatch.
                any_warnings = (
                    f"\n\nParish and Gift Parish mismatch {parish_val}/{fundid_val}"
                    if any_warnings == ""
                    else any_warnings
                    + f", Parish and Gift Parish mismatch {parish_val}/{fundid_val}"
                )
            else:
                # Nothing shown when it matches
                gift_parish_id = ""
        else:
            # Blank stays blank
            gift_parish_id = ""

        edit_panel_group = Group(
            Panel(
                f"Who Edited :\t{output_of_fields['who_edited']:<40}\t\t\t\t90. Camp Id :\t{output_of_fields['cmpgn_id']}\n"
                + f"91. Package :\t{output_of_fields['package']:<40}\t\t\t\t92. Appeal :\t{output_of_fields['appeal']}\n"
                + f"43. Fund Id:        {output_of_fields['fundid']} {parish_name}\t{gift_parish_id}\n"
                + f"Forms :\t{output_of_fields['formFront']}  |  {output_of_fields['formBack']}",
                title=f"[bold][green]Batch {batch_id.zfill(5)} - {the_batch_type} - {cur_rec}/{total_recs}\n",
                style="bold",
                border_style="blue",
            ),
            Panel(
                f"  1. ConstID:    {output_of_fields['constid']:<40}\t\t\n  2. Parish:     {output_of_fields['parish']:40}\t\t\n"
                + f"  4. Title:      {output_of_fields['title']:<40}\t\t 5. Suffix:     {output_of_fields['suffix']:<40}\n"
                + f" v6. First:      {output_of_fields['first']:<40}\t\tv7. Last:       {output_of_fields['last']:<40}\t\n  8. Middle:\t{output_of_fields['middle']:<40}\n"
                + f" v9. Address 1:  {output_of_fields['address1']:<40}\t\t10. Address 2:  {output_of_fields['address2']:<40}\t\t\t\n"
                + f"v11. City:       {output_of_fields['city']:<40}\t\t12. State:      {output_of_fields['state']:<40}\t\n 13. Zip:        {output_of_fields['zip']:<40}\n"
                + f" 14. Phone:      {output_of_fields['phone']:<30}{all_phone_numbers}\n"
                + f" 15. Email:      {output_of_fields['email']:<40}\n"
                + f" 16. Inactive:   {output_of_fields['inactive']:<40}\t\t17. Divorced:   {output_of_fields['divorced']:<40}\t\t\n 18. Deceased:   {output_of_fields['deceased']:<40}\t\t19. Spouse Dec: {output_of_fields['sdeceased']:40}\t\t\n 20. Will : {output_of_fields['will']}\n"
                + f"  3. Language:   {output_of_fields['language']:<40}",
                title="[green]Donor Information",
                style="bold",
                border_style="blue",
            ),
            Panel(
                f" 30. Pledge Amount:     {output_of_fields['gftamt']:<40}\t\t\t\t\t\n 31. # Payments:        {output_of_fields['inst_num']:<40}\n"
                f" 40. Init Payment:      {output_of_fields['init_payment']:<40}\n"
                f" 45. Installment Type:  {output_of_fields['misc3']:<40}\n"
                f" 46. Payment Start:     {output_of_fields['start_date']:<40}\n"
                f" 47. OCA Gift ID:       {output_of_fields['misc4']:<40}\n"
                f" 32. Payment Type:      {output_of_fields['gftype']:<40}\t\t\t\t\t\n 33. Payment Method:    {output_of_fields['gfpaymeth']:<40}\n"
                f" 41. Check Num:         {output_of_fields['chk_num']:<40}\n 42. Check Date:        {output_of_fields['chk_date']:<40}\n"
                f" 34. CC Num:            {output_of_fields['cc_num']:<40}\t\t\t\t\t\n 35. Card Type:         {output_of_fields['cc_type']:<40}\n"
                f" 36. Exp date:          {output_of_fields['cc_exp']:<40}\t\t\t\t\t\n 37. Billing Zip:       {output_of_fields['cc_zip']:<20}\t\t\n"
                f" 39. CC Name:           {output_of_fields['cc_name']:<40}\t\t\t\t\t\n"
                # f" 43. Fund Id:        {output_of_fields['fundid']}{parish_name}\n"
                f" 44. How Gift Given:    {output_of_fields['attrdesc']:<40}\t\t\t\t\t",
                title="[green]Financial Information",
                style="bold",
                border_style="blue",
            ),
            Panel(
                f" v80. Note: {output_of_fields['note']}\n\n"
                + f"    Donor updated: {output_of_fields['comments']}"
                + f"{any_warnings}",
                title=f"[green]Notes and Donor Updated Information",
                style="bold",
                border_style="blue",
            ),
        )
        print(Panel(edit_panel_group))

    except KeyError as e:
        print(f"Error: {e} not found in output_of_fields.")
    except Exception as e:
        print(f"Error: {e} occurred")


#  This function updates the existing string with the new user_id, if it's not already present.
#


def update_who_edited(existing_string, user_id):
    # Split the existing string into a list of names
    users = existing_string.split(", ") if existing_string else []

    # Check if the user_id is already in the list
    if user_id not in users:
        # Add the user_id to the list if not present
        users.append(user_id)

    # Join the list back into a string and return
    return ", ".join(users)


def review_all_in_batch_number(
    oca_config, batch_to_edit, parish_data, mongo_util_obj, user_id, master_donor_data
):
    def find_index_by_string(input_string, edit_dict):
        for index, value in edit_dict.items():
            if value == input_string:
                return index
        return ""

    scan_path = oca_config.get_value("scan_directory")
    archive_path = oca_config.get_value("scan_archive")
    show_image = True

    images_available = True

    output_of_fields = {}

    warnings_fields = ["package", "fundid", "gftamt", "gftype", "gfpaymeth", "attrdesc"]
    chk_warnings_fields = ["chk_num", "chk_date"]
    cc_warnings_fields = ["cc_exp", "cc_num", "cc_name", "cc_zip", "cc_type"]

    highlight_fields = [
        "who_edited",
        "note",
        "comments",
    ]

    payment_fields = [
        "gftamt",
        "gftype",
        "gfpaymeth",
        "cc_num",
        "cc_type",
        "cc_exp",
        "cvv",
        "cc_zip",
        "cc_name",
        "init_payment",
        "chk_num",
        "chk_date",
        "fundid",
        "inst_num",
        "misc3",
        "start_date",
        "misc4",
    ]

    edit_dict = {
        1: "constid",
        2: "parish",
        3: "language",
        4: "title",
        5: "suffix",
        6: "first",
        7: "last",
        8: "middle",
        9: "address1",
        10: "address2",
        11: "city",
        12: "state",
        13: "zip",
        14: "phone",
        15: "email",
        16: "inactive",
        17: "divorced",
        18: "deceased",
        19: "sdeceased",
        20: "will",
        30: "gftamt",
        31: "inst_num",
        32: "gftype",
        33: "gfpaymeth",
        34: "cc_num",
        35: "cc_type",
        36: "cc_exp",
        37: "cc_zip",
        38: "cvv",
        39: "cc_name",
        40: "init_payment",
        41: "chk_num",
        42: "chk_date",
        43: "fundid",
        44: "attrdesc",
        45: "misc3",
        46: "start_date",
        47: "misc4",
        80: "note",
        91: "package",
    }

    field_pairs = [
        "constid:constid",
        "title:title",
        "first:first",
        "last:last",
        "middle:middle",
        "suffix:suffix",
        "address1:address1",
        "city:city",
        "state:state",
        "zip:zip",
        "phone:phone",
        "email:email",
        "inactive:inactive",
        "deceased:deceased",
        "language:language",
        "sdeceased:sdeceased",
        "fundid:fundid",
        "comments:comments",
        "note:note",
        "attrdesc:attrdesc",
    ]

    def clear_all_data_columns(df, column_names_list):
        # Make a full copy of the original DataFrame
        clear_batch_df = copy.deepcopy(df)

        # Loop over the column names and clear the values in each column
        for cn in column_names_list:
            parts = cn.split(":")
            clear_batch_df[parts[1]] = ""

        return clear_batch_df

    def copy_data_between_dataframes(source_df, target_df, field_pairs):
        for field_pair in field_pairs:
            source_column, target_column = field_pair.split(":")

            # Check if both the source and target columns exist
            if (
                source_column in source_df.columns
                and target_column in target_df.columns
            ):
                target_df[target_column] = source_df[source_column].iloc[0]

        target_df = target_df.fillna("")

        return target_df

    def set_string(field1, field2):
        if donor_data[f"{field1}"].values[0] != batch_df.loc[current_rec, f"{field2}"]:
            temp_string = f"[magenta]{batch_df.loc[current_rec, f'{field2}']}[white]"
        else:
            temp_string = f"[white]{donor_data[f'{field1}'].values[0]}[white]"

        return temp_string

    # ------------------------------ EDITING LOOP ------------------------------------

    try:
        vtt = VoiceToText(oca_config.get_value("whisper_api_key"))

        # Retrieve the data from mongo for the batch.
        batch_df = mongo_util_obj.get_df_by_batch(batch_to_edit)

        if len(batch_df) == 0:
            input(
                f"Nothing found for batch id {batch_to_edit} press enter to continue: "
            )
            return False
        else:
            is_capital_campaign = mongo_util_obj.is_capital_campaign(batch_to_edit)

            print(f"Is this a capital campaign: {is_capital_campaign}")

            the_batch_type = mongo_util_obj.get_batch_type_by_number(batch_to_edit)

            print("Batch type: " + the_batch_type)

            print(
                f"\nThere are {len(batch_df)} records for batch number {batch_to_edit}"
            )

            current_rec = 0

            # First clear everything that is from MongoDB we need to reconstruct
            # the donor edits.
            edited_batch_df = clear_all_data_columns(batch_df, field_pairs)

            user_edited = False

            clear_donor_edits = False

            get_parish_info = True

            # Capture the start time for editing. We only keep track when saving.
            start_time = time.time()

            cc_name_updated = False

            use_parish_check_info = False

            current_donor_id = batch_df.loc[current_rec, "constid"]

            previous_gift_id = ""

            while True:
                if the_batch_type == "CHKS":
                    # Only check for gift IDs when first loading a record or when donor ID changes
                    if (
                        current_donor_id != batch_df.loc[current_rec, "constid"]
                        or not user_edited
                    ):
                        current_donor_id = batch_df.loc[current_rec, "constid"]
                        gifts_exist = mongo_util_obj.check_for_gift_id_for_donor(
                            batch_df.loc[current_rec, "_id"], current_donor_id
                        )
                        # print(f"Found Existing Gifts: {gifts_exist}")
                        if gifts_exist:
                            previous_gift_id = f"[red]There is a Gift ID found for this donor on other records[white], "
                        else:
                            previous_gift_id = ""  # Clear the message if no gifts exist

                any_warnings = ""

                # If it is a new donor ID get it from there and not the records.
                if batch_df.loc[current_rec, "constid"].startswith("NW-"):
                    print(f"{batch_df.loc[current_rec, 'constid']}")
                    donor_found, donor_data = master_donor_data.get_df_by_constid(
                        batch_df.loc[current_rec, "constid"]
                    )
                else:
                    # Get the unedited donor data for this batch.
                    #
                    donor_found, donor_data = master_donor_data.get_df_by_constid(
                        batch_df.loc[current_rec, "constid"]
                    )

                if not user_edited:
                    if (
                        mongo_util_obj.is_parish_check_batch(batch_to_edit)
                        and current_rec == 0
                        and get_parish_info
                    ):
                        print(
                            "\nThis a parish check batch would you like to set check number and date for all records? (y/n): "
                        )
                        user_choice = get_yes_or_no()
                        if user_choice == "Yes":
                            parish_check_number = get_valid_check_number(
                                "Enter the parish check number:"
                            )
                            parish_check_date = get_valid_date(
                                "Enter parish check date (mmddyy) : "
                            )
                            use_parish_check_info = True
                            get_parish_info = False
                        else:
                            use_parish_check_info = False
                            get_parish_info = False
                            parish_check_number = ""
                            parish_check_date = ""

                    # Just get a single row and column values.
                    current_edited_batch_row_df = edited_batch_df.iloc[
                        current_rec : current_rec + 1
                    ].copy()

                    # Update with the original donor data since it has been cleared.
                    updated_with_donor_data_df = copy_data_between_dataframes(
                        donor_data, current_edited_batch_row_df, field_pairs
                    )

                    # Now lets start tracking the changes that we are going to make.
                    edit_tracker = EditTracker(updated_with_donor_data_df)

                    final_columns = []

                    for fp in field_pairs:
                        parts = fp.split(":")
                        final_columns.append(parts[1])

                    # Apply all the updates.
                    for column_name, value in batch_df.iloc[current_rec].items():
                        if column_name in final_columns:
                            edit_tracker.edit_cell(current_rec, column_name, value)

                if mongo_util_obj.is_ss_batch(batch_to_edit):
                    check_inst_num = 0
                    try:
                        check_inst_num = int(
                            edit_tracker.get_cell_value(current_rec, edit_dict[31])
                        )
                    except Exception as e:
                        check_inst_num = 0

                    # If we have number of installments > 1 Pay-cash needs to also be checked.
                    if check_inst_num > 1:
                        check_pay_cash = edit_tracker.get_cell_value(
                            current_rec, edit_dict[32]
                        )

                        if check_pay_cash != "Pay-cash":
                            # any_warnings += f"[red]Since # Payments is {edit_tracker.get_cell_value(current_rec, edit_dict[31])} and > 1 please set {edit_tracker.get_cell_value(current_rec, edit_dict[32])} to Pay-cash, "
                            # If it isn't right make it "Pay-cash automatically"
                            edit_tracker.edit_cell(
                                current_rec,
                                edit_dict[int("32")],
                                "Pay-cash",
                            )

                # Automatically update the parish check number and date.
                if use_parish_check_info:
                    edit_tracker.edit_cell(
                        current_rec,
                        edit_dict[int("41")],
                        parish_check_number,
                    )

                    edit_tracker.edit_cell(
                        current_rec,
                        edit_dict[int("42")],
                        parish_check_date,
                    )

                # Set the default values.
                # if edit_tracker.get_cell_value(current_rec, "who_edited") == "":
                # If we have a gift amount and number of payments is set to 1 then set initial payment to
                # gift amount.
                if (
                    edit_tracker.get_cell_value(current_rec, edit_dict[int("30")]) != ""
                    and edit_tracker.get_cell_value(current_rec, edit_dict[int("31")])
                    == "1"
                    and edit_tracker.get_cell_value(current_rec, edit_dict[int("40")])
                    == ""
                ):
                    edit_tracker.edit_cell(
                        current_rec,
                        edit_dict[int("40")],
                        edit_tracker.get_cell_value(current_rec, edit_dict[int("30")]),
                    )

                    if the_batch_type == "CC":
                        # Set the default name on the credit card.
                        cc_f_name = edit_tracker.get_cell_value(
                            current_rec, edit_dict[int("6")]
                        )
                        cc_l_name = edit_tracker.get_cell_value(
                            current_rec, edit_dict[int("7")]
                        )

                        # Set the name if it is blank otherwise leave it alone.
                        if (
                            edit_tracker.get_cell_value(current_rec, edit_dict[39])
                            == ""
                            and not cc_name_updated
                        ):
                            edit_tracker.edit_cell(
                                current_rec,
                                edit_dict[int("39")],
                                f"{cc_f_name} {cc_l_name}",
                            )

                        billing_zip = edit_tracker.get_cell_value(
                            current_rec, edit_dict[int("13")]
                        )
                        edit_tracker.edit_cell(
                            current_rec, edit_dict[int("37")], f"{billing_zip[:5]}"
                        )

                update_columns = edit_tracker.get_edited_columns()

                final_updated_df = edit_tracker.get_edited_dataframe()

                edit_tracker.edit_cell(
                    current_rec, "comments", edit_tracker.get_donor_edits_and_adds()
                )

                # Only care for capital campaigns.
                #
                if (
                    is_capital_campaign
                    and edit_tracker.get_cell_value(current_rec, edit_dict[31]) != "1"
                ):
                    # Check for valid installment type.
                    if not is_valid_installment_type(
                        edit_tracker.get_cell_value(current_rec, edit_dict[45])
                    ):
                        any_warnings += (
                            f"[red]Installment type not set valid M, Q, S, A[white], "
                        )

                    # Check for valid start_date for recurring payments.
                    if not is_valid_date(
                        edit_tracker.get_cell_value(current_rec, edit_dict[46])
                    ):
                        any_warnings += f"[red]Payment Start is not set [white], "

                if the_batch_type == "CC":
                    if not is_valid_expiration_date_format(
                        edit_tracker.get_cell_value(current_rec, edit_dict[36])
                    ):
                        any_warnings += f"[red]Credit card exp date {edit_tracker.get_cell_value(current_rec, edit_dict[36])} not valid[white], "

                    # If there are no spaces in the credit card number then warn the user.
                    # When scanning we format the number with spaces where needed
                    # depending on the type of card. If the number isn't a valid
                    # credit card number we just store the number as is.
                    #
                    if " " not in edit_tracker.get_cell_value(
                        current_rec, edit_dict[34]
                    ):
                        any_warnings += f"[red]Credit card number is not valid[white], "

                # This will highlight any fields that have been updated.
                for column_name, value in final_updated_df.iloc[0].items():
                    temp_string = f"[white]{value}[white]"
                    if column_name in update_columns:
                        temp_string = f"[magenta]{value}[white]"
                    elif column_name in highlight_fields:
                        temp_string = f"[yellow]{value}[white]"
                    elif column_name in payment_fields:
                        temp_string = f"[magenta]{value}[white]"

                    if column_name in warnings_fields and value == "":
                        blank_field_number = find_index_by_string(
                            column_name, edit_dict
                        )
                        any_warnings += f"[red]{blank_field_number}[white], "

                    if column_name == "package" and not is_valid_package_code(value):
                        blank_field_number = find_index_by_string(
                            column_name, edit_dict
                        )
                        any_warnings += f"[red]{blank_field_number}[white] may be invalid package code, "

                    if the_batch_type == "CHKS":
                        if column_name in chk_warnings_fields and value == "":
                            blank_field_number = find_index_by_string(
                                column_name, edit_dict
                            )
                            any_warnings += f"[red]{blank_field_number}[white], "

                        if column_name == "chk_date" and is_posted_check(value):
                            blank_field_number = find_index_by_string(
                                column_name, edit_dict
                            )
                            any_warnings += f"[red]Check date {blank_field_number} is post dated ensure that is ok[white], "

                    elif the_batch_type == "CC":
                        if column_name in cc_warnings_fields and value == "":
                            blank_field_number = find_index_by_string(
                                column_name, edit_dict
                            )
                            any_warnings += f"[red]{blank_field_number}[white], "

                    output_of_fields[column_name] = temp_string

                # Display the image to the user.
                if show_image:
                    the_image_path = os.path.join(
                        scan_path, archive_path, batch_df.loc[current_rec, "batch_id"]
                    )

                    ff = os.path.join(
                        the_image_path, batch_df.loc[current_rec, "formFront"]
                    )
                    fb = os.path.join(
                        the_image_path, batch_df.loc[current_rec, "formBack"]
                    )
                    cf = os.path.join(
                        the_image_path, batch_df.loc[current_rec, "checkFront"]
                    )
                    cb = os.path.join(
                        the_image_path, batch_df.loc[current_rec, "checkBack"]
                    )

                    # Dynamically determine if images are available to display.
                    #
                    if images_available:
                        if not display_combined_images(
                            ff,
                            fb,
                            cf,
                            cb,
                            user_id,
                            batch_df.loc[current_rec, "batch_id"],
                        ):
                            images_available = False

                    show_image = False

                if previous_gift_id != "":
                    any_warnings += previous_gift_id

                any_warnings = (
                    f"\n\n[yellow]Warning key fields have no or invalid values: {any_warnings.rstrip(', ')}[white]"
                    if any_warnings.endswith(", ")
                    else ""
                )

                # EDREDR

                # Display current field values.
                display_edit_information(
                    output_of_fields,
                    batch_to_edit,
                    current_rec + 1,
                    len(batch_df),
                    parish_data,
                    the_batch_type,
                    master_donor_data,
                    any_warnings,
                )

                user_input = input(
                    "Field #=edit, '0'=exit, 'N'=next, 'P'=previous, 'R'=Rec #, 'G'=Find Gift 'CN'=~Name, 'CA|VA'=~Addr, 'CP'=~ Phone, 'CE'=~email 'S'=Save Edits: "
                ).upper()

                try:
                    if (
                        user_input == "0"
                        or user_input == "N"
                        or user_input == "P"
                        or user_input == "R"
                        or user_input == "CN"
                        or user_input == "CA"
                        or user_input
                        or user_input == "CP"
                        or user_input == "CE"
                        or user_input == "S"
                    ):
                        pass

                    if (
                        user_input.isdigit()
                        and user_input != "0"
                        and (int(user_input) not in edit_dict)
                    ):
                        print("Invalid field number. Please try again.")
                        input("Press enter to continue.")
                        continue

                except ValueError:
                    pass

                if user_input == "0":
                    return True

                # Deal with option of voice input.
                if (
                    user_input == "v9"
                    or user_input == "V9"
                    or user_input == "v6"
                    or user_input == "V6"
                    or user_input == "v7"
                    or user_input == "V7"
                    or user_input == "v11"
                    or user_input == "V11"
                    or user_input == "v80"
                    or user_input == "V80"
                ):
                    user_input = user_input.replace("v", "")
                    user_input = user_input.replace("V", "")
                    voice_input = True
                else:
                    voice_input = False

                if user_input.isdigit():
                    if user_input == "1":
                        data_entered = get_valid_constituent_id_from_user_input(
                            master_donor_data
                        )
                        if data_entered != "":
                            if master_donor_data.donor_exists(data_entered):
                                print("Donor found...")
                                current_donor_id = data_entered
                            else:
                                print("Donor not found...")
                                current_donor_id = data_entered

                        if data_entered != "" and master_donor_data.donor_exists(
                            data_entered
                        ):
                            # print(f"Donor {data_entered} found in database.")
                            (
                                found_donor,
                                donor_lookup,
                            ) = master_donor_data.get_donor_info(data_entered)

                            # print(f"Found donor {found_donor} in database.")
                            donor_lookup_df = pd.DataFrame(donor_lookup, index=[0])
                            if found_donor:
                                current_donor_id = data_entered
                                donor_lookup_df["constid"] = data_entered
                                clear_donor_edits = True
                            # print(f"{donor_lookup_df}")

                            if not donor_lookup_df.empty:
                                # Assuming there is only one row, so we use iloc[0] to access it
                                row = donor_lookup_df.iloc[0]

                                for column in donor_lookup_df.columns:
                                    # Don't adjust...it will always be blank.
                                    if column != "attrdesc":
                                        edit_tracker.edit_cell(
                                            current_rec, column, row[column]
                                        )
                                clear_donor_edits = False
                            else:
                                print("The DataFrame is empty.")
                        else:
                            clear_donor_edits = False
                            print(f"No donor {data_entered} found in database.")
                    elif user_input == "2":
                        data_entered = get_valid_parish_name_from_user_input()
                    elif user_input == "3":
                        data_entered = get_language_input()
                    elif (
                        user_input
                        in [
                            "4",
                            "5",
                            "6",
                            "7",
                            "8",
                            "9",
                            "10",
                            "11",
                            "39",
                            "80",
                        ]
                        and not voice_input
                    ):
                        data_entered = get_user_input(
                            f"Update {edit_dict[int(user_input)]} press Enter to reset to original value: "
                        )

                        if user_input == "39":
                            cc_name_updated = True
                    elif (
                        user_input
                        in [
                            "6",
                            "7",
                            "9",
                            "11",
                            "14",
                            "80",
                        ]
                        and voice_input
                    ):
                        keep_recording = True
                        while keep_recording:
                            # Prompt the user to press enter or specify the number of seconds for recording
                            recording_input = input(
                                "Press enter to record. Please say value you want to use or 0 to exit: "
                            )

                            if user_input == "0":
                                data_entered = ""
                                keep_recording = False
                                continue
                            elif (
                                user_input == "11"
                                or user_input == "6"
                                or user_input == "7"
                            ):
                                recording_duration = 3
                            elif user_input == "9":
                                recording_duration = 6
                            else:
                                recording_duration = 6

                            # For certain fields we just want the raw data not adjusting
                            # for Drive -> Dr and Florida -> FL etc.
                            if (
                                user_input == "6"
                                or user_input == "7"
                                or user_input == "11"
                                or user_input == "80"
                            ):
                                data_entered = vtt.get_text_from_voice_raw(
                                    recording_duration
                                )
                                data_entered = data_entered.strip()
                            else:
                                # Call the voice-to-text function with the determined duration
                                data_entered = vtt.get_text_from_voice(
                                    recording_duration
                                )
                                data_entered = data_entered.strip()

                            if user_input == "80":
                                data_entered = data_entered.capitalize() + "."

                            print(f"\nSpoken data: {data_entered}")

                            # Ask the user to confirm the extracted address
                            user_choice = input(
                                "Press Enter accept result, 0 to exit or any other key to retry: "
                            )

                            if user_choice == "0":
                                data_entered = ""
                                keep_recording = False
                                break

                            if user_choice.lower() == "":
                                keep_recording = False

                    elif user_input == "91":
                        data_entered = get_package_code()
                    elif user_input == "12":
                        data_entered = get_valid_state_code_from_user_input()
                    elif user_input == "13":
                        data_entered = get_valid_zip_code_from_user_input()
                    elif user_input == "14":
                        data_entered = get_valid_phone_number()
                    elif user_input == "15":
                        data_entered = get_valid_email_address()
                    elif user_input in ["16", "17", "18", "19", "20"]:
                        data_entered = get_yes_or_no()
                    elif user_input in ["30", "40"]:
                        data_entered = get_dollar_amount()

                        print("In gift update...")
                        if (
                            user_input == "30"
                            and data_entered != ""
                            and edit_tracker.get_cell_value(
                                current_rec, edit_dict[int("31")]
                            ).isdigit()
                        ):
                            value_30 = float(data_entered.replace(",", ""))
                            value_31 = int(
                                edit_tracker.get_cell_value(
                                    current_rec, edit_dict[int("31")]
                                )
                            )

                            if value_31 != 0:  # Avoid division by zero
                                result = value_30 / value_31
                                formatted_result = (
                                    f"{result:.2f}"  # Format result to 2 decimal places
                                )
                                edit_tracker.edit_cell(
                                    current_rec,
                                    edit_dict[int("40")],
                                    formatted_result,
                                )
                            else:
                                print("Error: Division by zero")

                    elif user_input in ["31"]:
                        data_entered = get_payment_number()

                        if (
                            edit_tracker.get_cell_value(
                                current_rec, edit_dict[int("30")]
                            )
                            != ""
                            and data_entered.isdigit()
                        ):
                            value_30 = float(
                                edit_tracker.get_cell_value(
                                    current_rec, edit_dict[int("30")]
                                ).replace(",", "")
                            )
                            value_31 = int(data_entered)

                            if value_31 != 0:  # Avoid division by zero
                                result = value_30 / value_31
                                formatted_result = (
                                    f"{result:.2f}"  # Format result to 2 decimal places
                                )
                                edit_tracker.edit_cell(
                                    current_rec,
                                    edit_dict[int("40")],
                                    formatted_result,
                                )

                        # This will change to pay cash if the batch type is CHKS and the installments is
                        # not 1.
                        if (
                            the_batch_type == "CHKS"
                            # and edit_tracker.get_cell_value(current_rec, "who_edited")
                            # == ""
                        ):
                            inst_num_value = data_entered
                            print(f"{inst_num_value}")
                            if inst_num_value.isdigit() and int(inst_num_value) != 1:
                                # Set field "32" "gftype" to "Pay-cash"
                                edit_tracker.edit_cell(
                                    current_rec, edit_dict[int("32")], "Pay-cash"
                                )
                            elif inst_num_value.isdigit() and int(inst_num_value) == 1:
                                # Set field "32" "gftype" to "Pay-cash"
                                edit_tracker.edit_cell(
                                    current_rec, edit_dict[int("32")], "Check"
                                )

                    elif user_input == "32":
                        data_entered = get_gift_type()
                    elif user_input == "33":
                        data_entered = get_payment_type()
                    elif user_input == "34":
                        data_entered = get_cc_number()
                        print(data_entered)
                        if data_entered == "":
                            edit_tracker.edit_cell(
                                current_rec, edit_dict[int("34")], ""
                            )
                        else:
                            the_card_type = get_type_of_card_based_on_number(
                                data_entered
                            )
                            edit_tracker.edit_cell(
                                current_rec, edit_dict[int("35")], the_card_type
                            )
                    elif user_input == "35":
                        data_entered = get_credit_card_type()
                        edit_tracker.edit_cell(
                            current_rec, edit_dict[int(user_input)], data_entered
                        )
                    elif user_input == "36":
                        data_entered = get_valid_expiry_date()
                    elif user_input == "37":
                        data_entered = get_valid_zip_code_from_user_input()
                    elif user_input == "38":
                        data_entered = get_cvv_from_user_input()
                    elif user_input == "41":
                        data_entered = get_valid_check_number()
                    elif user_input == "42":
                        data_entered = get_valid_date()
                    elif user_input == "43":
                        data_entered = get_valid_parish_id_from_user_input(parish_data)
                    elif user_input == "44":
                        data_entered = get_given_thru_type()
                    elif user_input == "45":
                        data_entered = get_valid_installment_type()
                    elif user_input == "46":
                        data_entered = get_valid_date()
                    elif user_input == "47":
                        data_entered = get_oca_gift_id()
                    else:
                        data_entered = ""

                    # if data_entered == "":
                    #     edit_tracker.undo_edit(current_rec, edit_dict[int(user_input)])
                    # else:
                    edit_tracker.edit_cell(
                        current_rec, edit_dict[int(user_input)], data_entered
                    )

                    clear_donor_edits = False

                    user_edited = True

                elif user_input == "":
                    continue

                # Move to the next record.
                elif user_input.lower() == "n" and current_rec < len(batch_df) - 1:
                    current_rec += 1
                    show_image = True
                    clear_donor_edits = False
                    # Reset the start time for the next record.
                    start_time = time.time()
                    user_edited = False
                    cc_name_updated = False

                # Move to the previous record.
                elif user_input.lower() == "p" and current_rec > 0:
                    current_rec -= 1
                    show_image = True
                    clear_donor_edits = False
                    # Reset the start time for the next record.
                    start_time = time.time()
                    user_edited = False
                    cc_name_updated = False

                elif user_input.lower() == "cn":
                    c_id = search_by_first_and_last_name()

                elif user_input.lower() == "ce":
                    c_id = search_by_email()

                elif user_input.lower() == "cp":
                    c_id = search_by_phone()

                elif user_input.lower() == "g":
                    current_donor_id = (
                        str(batch_df.loc[current_rec, "constid"]).strip() or ""
                    )

                    user_choice = get_just_constid(
                        f"Press Enter to use the current donor ID ({current_donor_id}), or enter a new donor ID: "
                    )

                    temp_donor_id = user_choice if user_choice else current_donor_id

                    if temp_donor_id:
                        print(f"Finding any gift IDs for - {temp_donor_id}")

                        # Lets get them oca and cc gift id's.
                        oca_gifts, cc_gifts = (
                            mongo_util_obj.new_function_get_all_gift_ids_for_donor(
                                temp_donor_id
                            )
                        )

                        if oca_gifts:
                            print()
                            print("OCA Gift Ids:")
                            for g in sorted(oca_gifts):
                                print(f"  - {g}")

                        if cc_gifts:
                            print()
                            print(f"CC Gift Ids: {cc_gifts}")
                            for g in sorted(cc_gifts):
                                print(f"  - {g}")

                        print()

                        gift_ids = mongo_util_obj.find_all_gift_ids_for_donor(
                            temp_donor_id
                        )

                        if gift_ids:
                            selected_gift_id = mongo_util_obj.display_gift_data(
                                gift_ids
                            )
                            edit_tracker.edit_cell(
                                current_rec, edit_dict.get(47, ""), selected_gift_id
                            )
                        else:
                            print(f"No gift IDs found for donor {temp_donor_id}.")
                            input("Press enter to continue: ")

                        edit_tracker.edit_cell(
                            current_rec, edit_dict.get(32, ""), "Pay-cash"
                        )

                elif user_input.lower() == "ca":
                    the_donor_id_to_use = search_by_close_address()

                elif user_input.lower() == "va":
                    search_by_close_address_voice(oca_config)

                elif user_input.lower() == "s":
                    end_time = time.time()  # Capture the end time
                    total_edit_time = int(
                        end_time - start_time
                    )  # Calculate the total edit time

                    if any_warnings != "":
                        continue_save = input(
                            "There are some warnings do you still want to save (Y|y): "
                        ).lower()
                    else:
                        continue_save = "y"

                    if continue_save.lower() != "y":
                        continue
                    else:
                        print("Preparing to save record data...")

                        # Update who is editing this record since we are saving.
                        who_edited_field = edit_tracker.get_cell_value(
                            current_rec, "who_edited"
                        )
                        who_edited_field = update_who_edited(who_edited_field, user_id)
                        edit_tracker.edit_cell(
                            current_rec, "who_edited", who_edited_field
                        )

                        misc5_value = edit_tracker.get_cell_value(current_rec, "misc5")

                        # Handle no edit time.
                        if misc5_value == "":
                            earlier_edit_time = 0
                        else:
                            earlier_edit_time = int(misc5_value)

                        edit_tracker.edit_cell(
                            current_rec,
                            "misc5",
                            int(earlier_edit_time + total_edit_time),
                        )

                        print(
                            f"Total edit time: {edit_tracker.get_cell_value(current_rec, 'misc5')}s"
                        )

                        # Reset the start time for the next record.
                        start_time = time.time()

                        record_id = edit_tracker.get_cell_value(current_rec, "_id")

                        if clear_donor_edits:
                            edit_info = edit_tracker.get_cell_value(
                                current_rec, "comments"
                            )

                        all_fields = edit_tracker.get_all_fields_for_mongo_update()
                        rec_data_updated = mongo_util_obj.update_record(
                            record_id, all_fields
                        )

                        show_image = True

                        if (
                            edit_tracker.get_cell_value(current_rec, "constid")
                        ).startswith("NW-"):
                            if master_donor_data.donor_exists(
                                edit_tracker.get_cell_value(current_rec, "constid")
                            ):
                                print("Exists so need to update....")
                                master_donor_data.update_donor_info(
                                    edit_tracker.get_cell_value(current_rec, "constid"),
                                    all_fields,
                                )
                            else:
                                print(
                                    f"Need to save new donor to new donors: {edit_tracker.get_cell_value(current_rec, 'constid')}"
                                )
                                master_donor_data.add_donor_new(
                                    all_fields,
                                )

                        cc_name_updated = False

                        if rec_data_updated:
                            print(f"Record {record_id} successfully updated.")
                            # Reload the data we just updated.
                            batch_df = mongo_util_obj.get_df_by_batch(batch_to_edit)
                            edited_batch_df = clear_all_data_columns(
                                batch_df, field_pairs
                            )
                        else:
                            print("Record {record_id} failed to update.")

                        current_rec += 1
                        edited_batch_df = clear_all_data_columns(batch_df, field_pairs)
                        user_edited = False
                        clear_donor_edits = False

                        # If there are no more records then stay of the current record.
                        if current_rec >= len(batch_df):
                            input(
                                "\nCongratulations you are finished with all the records in the batch. Press enter to continue: "
                            )
                            return True

                # Go to a record.
                elif user_input.lower() == "r":
                    try:
                        cc_name_updated = False

                        record_to_move_to = int(input("Enter record #: ")) - 1
                        if 0 <= record_to_move_to < len(batch_df):
                            current_rec = record_to_move_to
                        else:
                            print(
                                f"Record number {record_to_move_to} is out of range. Please enter a number between 0 and {len(batch_df) - 1}."
                            )
                        show_image = True

                        clear_donor_edits = False
                        # Reset the start time for the next record.
                        start_time = time.time()
                        user_edited = False
                        cc_name_updated = False

                    except ValueError:
                        print("Invalid input. Please enter a valid record number.")

                else:
                    print("Reached record boundary. Please try again.")

    except Exception as e:
        print(f"Error: {e} occurred while editing.")
        input("WAIT... Press Enter to continue : ")


############################## DONOR/PARISH SEARCH ####################################


def display_donor_search_menu():
    clear_screen()

    donor_search_panel_group = Group(
        Panel(
            " 1) Find with donor id\n 2) Find by close email\n 3) Find by close first and last name\n"
            " 4) Find all batches that contain a donor id\n 5) Find by close address\n 6) Find by phone\n 7) Find by close last name\n 8) Find Parish\n 9) List all Parishes\n10) Voice close address search\n11) Find an OCA gift id\n12) Find OCA gift for donor\n\n 0) Exit",
            title="[green]🔍 Donor/Parish Information Search 🔍",
            style="bold",
            border_style="blue",
        ),
    )

    print(Panel(donor_search_panel_group))


def search_by_first_and_last_name():
    first_name = input("\nEnter the first name to find - enter to exit: ")

    if first_name == "":
        return None
    else:
        last_name = input("\nEnter the last name to find - enter to exit: ")

        if last_name == "":
            return None

        name_matches = master_donor_data.find_close_first_last(first_name, last_name)

        if name_matches:
            formatted_strings = [
                "{:<3} - {:<13} - {:<12} - {:<12} - {:<30} - {:<15} - {:<3}".format(
                    *tup
                )
                for tup in name_matches
            ]
            print("\n" + "\n".join(formatted_strings))

        constid = input("\n\nPress Enter to continue: ")

        return constid


def find_all_batches_with_id():
    try:
        the_id = input(
            "Enter the donor id find all batches it occurs - enter to exit : "
        )

        if the_id == "":
            return None
        else:
            batches_with_id = mongo_util_obj.find_all_batches_with_constid(the_id)

        if batches_with_id:
            print(f"\nThe following batch(es) contain the donor id {the_id}\n")
            print("\n".join(map(str, batches_with_id)))

            input("\n\nPress Enter to continue : ")

    except Exception as e:
        print(f"Error: {e} occurred while finding batches with id.")
        input("WAIT... Press Enter to continue : ")


def search_by_email():
    s_email = get_valid_email_address()

    if s_email != "":
        emails = master_donor_data.find_close_email(s_email)

        if emails:
            formatted_strings = [
                "{:<3} - {:<13} - {:<25}".format(*tup) for tup in emails
            ]

            print("\n" + "\n".join(formatted_strings))

        input("\n\nPress Enter to continue : ")


def search_by_close_address():
    s_street = input("\nEnter the street : ")
    s_city = input("\nEnter the city : ")
    s_state = input("\nEnter the state : ")

    (
        address_matches,
        found_something,
    ) = master_donor_data.find_close_address(s_street, s_city, s_state)

    if address_matches and found_something:
        sorted_address_matches = sorted(address_matches)
        formatted_strings = [
            "{:<3} - {:<13} - {:<12} - {:<12} - {:<30} - {:<15} - {:<3}".format(*tup)
            for tup in sorted_address_matches
        ]
        print("\n" + "\n".join(formatted_strings))
    else:
        print("No matches found.")

    input("\n\nPress Enter to continue : ")


def search_by_close_address_voice2(oca_config):
    vtt = VoiceToText(oca_config.get_value("whisper_api_key"))

    delay_default = 7

    keep_recording = True
    while keep_recording:
        # Prompt the user to press enter or specify the number of seconds for recording
        recording_input = input(
            f"Press enter to record for {delay_default} seconds, or enter the number of seconds to record. Please say the street, city, and state (e.g., 123 Main St, Anytown, FL) or 0 to exit: "
        )

        # Determine the recording duration based on user input
        if recording_input.isdigit():
            if recording_input == "0":
                return True
            else:
                recording_duration = int(recording_input)
        else:  # If the user just pressed enter
            recording_duration = delay_default

        # Call the voice-to-text function with the determined duration
        address_extracted = vtt.get_text_from_voice(recording_duration)

        print(f"\nAddress that will be searched for is: {address_extracted}")

        # Ask the user to confirm the extracted address
        user_choice = input(
            "Press Enter continue or anything else to try again or 0 to exit: "
        )

        if user_choice.lower() == "":
            keep_recording = False

        if user_choice == "0":
            return True

    address_matches, found_something = master_donor_data.find_close_address(
        address_extracted, "", ""
    )

    if address_matches and found_something:
        sorted_address_matches = sorted(address_matches)
        formatted_strings = [
            "{:<3} - {:<13} - {:<12} - {:<12} - {:<30} - {:<15} - {:<3}".format(*tup)
            for tup in sorted_address_matches
        ]
        print("\n" + "\n".join(formatted_strings))
    else:
        print("Nothing was found. Please try again.")

    input("\n\nPress Enter to continue : ")


def search_by_close_address_voice(oca_config):
    vtt = VoiceToText(oca_config.get_value("whisper_api_key"))

    delay_default = 7

    while True:
        # Prompt the user to press enter or specify the number of seconds for recording
        recording_input = input(
            f"Press enter to record for {delay_default} seconds, or enter the number of seconds to record. Please say the street, city, and state (e.g., 123 Main St, Anytown, FL): "
        )

        # Determine the recording duration based on user input
        if recording_input.isdigit():  # If the user entered a number
            recording_duration = int(recording_input)
        else:  # If the user just pressed enter
            recording_duration = delay_default

        # Call the voice-to-text function with the determined duration
        address_extracted = vtt.get_text_from_voice(recording_duration)

        print(f"\nAddress that will be searched for is: {address_extracted}")

        # Ask the user to confirm the extracted address or to exit
        user_choice = input(
            "Press Enter to search, or enter '0' to exit or any other key to enter an address again: "
        )

        if user_choice == "0":
            return True
        elif user_choice != "":
            continue

        # If the loop ends without returning, it means user chose to continue
        address_matches, found_something = master_donor_data.find_close_address(
            address_extracted, "", ""
        )

        if address_matches and found_something:
            sorted_address_matches = sorted(address_matches)
            formatted_strings = [
                "{:<3} - {:<13} - {:<12} - {:<12} - {:<30} - {:<15} - {:<3}".format(
                    *tup
                )
                for tup in sorted_address_matches
            ]
            print("\n" + "\n".join(formatted_strings))
        else:
            print("Nothing was found. Please try again.")

        user_choice = input("\n\nPress Enter to search again or '0' to exit : ")

        if user_choice == "":
            continue  # Continue to next iteration of the loop for another recording
        elif user_choice == "0":
            return True  # Exit the function if user chooses to exit


def search_by_phone():
    s_phone = get_valid_phone_number()
    if s_phone == "":
        return None
    else:
        constid = master_donor_data.get_donor_by_phone(s_phone)
        if constid:
            print(f"\n{constid}")
        else:
            print("\nNo donor found for that phone number.")
        input("\n\nPress Enter to continue : ")


def search_by_close_last():
    last_name = input("\nEnter the last name to find - enter to exit: ")

    if last_name == "":
        return None
    else:
        last_names = master_donor_data.find_id_by_last_name(last_name)

        if last_names:
            sorted_last_names = sorted(last_names)
            formatted_strings = [
                "{:<3} - {:<13} - {:<12} - {:<12} - {:<30} - {:<15} - {:<3}".format(
                    *tup
                )
                for tup in sorted_last_names
            ]
            print("\n" + "\n".join(formatted_strings))

        input("\n\nPress Enter to continue : ")


def find_parish(parish_name="", show_name=False):
    if parish_name == "":
        parish_name = input("\nEnter any part of the parish name - enter to exit: ")

    if parish_name == "":
        return ""
    else:
        parish_names = parish_data.find_parish_by_string(parish_name, show_name)

        if parish_names:
            print("\n" + "\n".join(map(str, parish_names)))

        # input("\n\nPress Enter to continue : ")


def search_for_donor_information(master_donor_data, oca_config, mongo_util_obj):
    continue_asking = True

    while continue_asking:
        display_donor_search_menu()
        choice = get_user_input()

        if choice == "0":
            continue_asking = False

        elif choice == "1":
            # find_batches_with_id()
            id_to_find = input("Enter the ID to find: ")
            if id_to_find != "":
                found_donor, dinfo = master_donor_data.get_donor_info(id_to_find)
                if found_donor:
                    for key, value in dinfo.items():
                        formatted_key = (
                            (key[:20] + "..") if len(key) > 20 else key.ljust(20)
                        )
                        print(f"{formatted_key}: {value}")
                    input("\nPress Enter to continue : ")
                else:
                    print(f"Donor with id {id_to_find} not found.")
                    input("\nPress Enter to continue : ")

        elif choice == "2":
            search_by_email()

        elif choice == "3":
            search_by_first_and_last_name()

        elif choice == "4":
            find_all_batches_with_id()

        elif choice == "5":
            search_by_close_address()

        elif choice == "6":
            search_by_phone()

        elif choice == "7":
            search_by_close_last()

        elif choice == "8":
            find_parish("", True)
            input("\nPress enter to continue: ")

        elif choice == "9":
            parish_data.show_all()
            input("\nPress enter to continue: ")

        elif choice == "10":
            search_by_close_address_voice(oca_config)

        elif choice == "11":
            the_gift_id = get_oca_gift_id()

            if the_gift_id == "":
                continue

            print(f"\nFinding any records for OCA Gift id - {the_gift_id}\n")
            mongo_util_obj.find_gift_id(the_gift_id)
            input("\nEnter to continue: ")

        elif choice == "12":
            id_to_find = input("Enter the ID to find: ")
            if id_to_find != "":
                oca_gifts, cc_gifts = (
                    mongo_util_obj.new_function_get_all_gift_ids_for_donor(id_to_find)
                )

                if oca_gifts:
                    print()
                    print("OCA Gift Ids:")
                    for g in sorted(oca_gifts):
                        print(f"  - {g}")

                if cc_gifts:
                    print()
                    print(f"CC Gift Ids: {cc_gifts}")
                    for g in sorted(cc_gifts):
                        print(f"  - {g}")

                print()

                gift_ids = mongo_util_obj.find_all_gift_ids_for_donor(id_to_find)

                if gift_ids:
                    selected_gift_id = mongo_util_obj.display_gift_data(gift_ids)


def get_parish_id(parish_data):
    while True:
        parish_entered = input(
            "Enter Parish ID (digits only) or 'l' to list all parishes (Enter to exit): "
        ).strip()

        if not parish_entered:  # Allow user to exit by pressing Enter
            return ""

        if parish_entered.lower() == "l":  # Show all parishes if 'l' is entered
            parish_data.show_all()
            input("\nPress enter to continue: ")
            continue

        if not parish_entered.isdigit():  # Ensure only digits are entered
            print("Invalid input. Please enter a valid Parish ID (digits only).")
            continue

        parish_info = str(parish_data.get_parish_by_id(parish_entered))

        if parish_info == "":  # Handle incorrect parish ID
            print("The parish entered is incorrect. Please try again.")
        else:
            return str(parish_entered)  # Return valid parish info


# Set the name of the window for the context switch.
#
def set_window_title(title):
    system = platform.system()

    if system == "Windows":
        try:
            # Use os.system to set the console title on Windows
            os.system(f"title {title}")
            print(f"Window title set to '{title}' on Windows.")
        except Exception as e:
            print(f"Error setting window title on Windows: {e}")
    elif system == "Darwin":  # macOS
        try:
            # Use AppleScript to set the terminal title on macOS
            script = f"""
            tell application "Terminal"
                set currentTab to selected tab of front window
                set custom title of currentTab to "{title}"
            end tell
            """
            os.system(f"osascript -e '{script}'")
            print(f"Window title set to '{title}' on macOS.")
        except Exception as e:
            print(f"Error setting window title on macOS: {e}")
    else:
        print(f"Setting window title is not supported on {system}.")


################################## MAIN ####################################

valid_package_codes = None

if __name__ == "__main__":
    # Set the window title for getting focus on the OCA window after
    # displaying images.
    set_window_title("OCA")

    signal.signal(signal.SIGINT, signal_handler)

    # This will remove old preview files that are from days earlier than today.
    delete_old_png_files(".")

    # Create an instance of TOMLConfig with the path to your TOML file
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    # Load in the valid package code list from the TOML.
    valid_package_codes = oca_config.get_value("package_codes.valid")

    # Make sure this user should be logging in to do donation processing.
    user_manager = UserManager(oca_config)
    user_id = user_manager.validate_credentials()

    # Load the parish data.
    parish_data = ParishData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("parish_master")
        )
    )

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

    scan_utils_obj = ScanUtil(parish_data)

    current_appeal = oca_config.get_value("current_appeal")

    # Make sure the directories exist for data.
    make_sure_data_directories_exist(user_id)

    # Load the encryption key
    encryption_utils = EncryptionUtils(oca_config)
    df_encryptor = DataFrameEncryptor(oca_config)

    # Establish MongoDB utilities to retrieve batches.
    mongo_util_obj = MongoDBDataUtil(oca_config)

    # Add any OCA gift ids to records in MongoDB. This comes from a CSV file that the
    # OCA provides. The path to this file is set in the OCA.toml file.
    #
    if mongo_util_obj.process_csv_files_and_update_gift_ids():
        print("\nOCA Gift Ids finished processing.\n")
        time.sleep(2)

    # Start the main menu loop.
    while True:
        try:
            display_main_menu(
                oca_config,
                user_id,
                current_appeal,
                parish_data,
                mongo_util_obj,
                master_donor_data,
                scan_utils_obj,
                user_manager,
            )
        except Exception as e:
            print(f"Exception {e} occurred.")
            pass
