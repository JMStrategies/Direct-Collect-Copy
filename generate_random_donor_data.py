# -----------------------------------------------------------------------------
#  Purpose: This script generate random test data to load into the donor
#           collection for testing.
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

import csv
import datetime
import os
import random
import string

import pandas as pd
from faker import Faker

from config_reader import TOMLConfig
from donor_utils import DonorData


def format_credit_card(number):
    return " ".join(str(number)[i : i + 4] for i in range(0, len(str(number)), 4))


def generate_random_donor_id():
    digits = string.digits
    special_chars = "-/D"

    # Start with a random digit
    donor_id = random.choice(digits)

    # Generate the middle characters
    middle_chars = []
    for _ in range(7):  # A total of 9 characters with 2 special characters
        if "/" in middle_chars:
            char_choice = random.choice(digits + "-D")
        elif "-" in middle_chars:
            char_choice = random.choice(digits + "/D")
        else:
            char_choice = random.choice(digits + special_chars)
        middle_chars.append(char_choice)

    # Ensure only one '-' and one 'D' in the middle
    if middle_chars.count("-") > 1:
        middle_chars.remove("-")
    if middle_chars.count("D") > 1:
        middle_chars.remove("D")

    # Shuffle the middle characters to randomize positions
    random.shuffle(middle_chars)

    # Combine the donorID
    donor_id += "".join(middle_chars)

    # End with a random digit
    donor_id += random.choice(digits)

    return donor_id


# Create a Faker object
fake = Faker()


# Function to generate a random record
def generate_random_record(index, batch_id):
    formFront = "FormFront_" + str(index)
    formBack = "FormBack_" + str(index)
    checkFront = "CheckFront_" + str(index)
    checkBack = "CheckBack_" + str(index)

    # Generate random dates without times
    scanDate = datetime.date.today()
    checkCCDate = datetime.date.today() - datetime.timedelta(
        days=random.randint(1, 365)
    )
    # Generate a random date within the last year for dateReceived
    date_received = datetime.date.today() - datetime.timedelta(
        days=random.randint(1, 365)
    )
    # Format the date as "MM-DD-YYYY"
    formatted_date_received = date_received.strftime("%m-%d-%Y")

    # Generate a random date within the last year for depositDate
    deposit_date = datetime.date.today() - datetime.timedelta(
        days=random.randint(1, 365)
    )
    # Format the date as "MM-DD-YYYY"
    formatted_deposit_date = deposit_date.strftime("%m-%d-%Y")

    (
        donorID,
        first,
        mid,
        last,
        address,
        city,
        stateProvince,
        zip,
        phone,
    ) = master_donor_data.get_random_record()

    mailingCode = "MailingCode_" + str(index)
    review = random.choice(["Yes", "No"])
    prefix = ""
    suffix = ""
    companyOrganizationName = ""
    # address = fake.street_address()
    address2 = ""
    # city = fake.city()
    # stateProvince = fake.state()
    # zip = fake.zipcode()
    # phone = fake.phone_number()
    email = fake.email()

    if batch_id % 2 == 0:  # Check if batch_id is even
        paymentMethod = "Check"
    else:
        if batch_id == 5:  # Check if batch_id is even
            paymentMethod = "Cash"
        else:
            paymentMethod = "CC"

    amount = round(random.uniform(10.0, 1000.0), 2)

    batchNo = (str(batch_id)).zfill(5)
    note = "Note_" + str(index)
    tributeType = "TributeType_" + str(index)
    honoree = "Honoree_" + str(index)
    recipientFirstName = fake.first_name()
    recipientLastName = fake.last_name()
    recipientEmail = fake.email()
    recipientStreetAddress = fake.street_address()
    recipientCity = fake.city()
    recipientState = fake.state()
    recipientZip = fake.zipcode()
    if paymentMethod == "CC":
        ccNumber = fake.credit_card_number(card_type="mastercard")
        ccExpDate = fake.credit_card_expire()
        cvv = fake.credit_card_security_code(card_type="mastercard")
        cc_type = random.choice(["Mastercard", "Visa", "AMEX"])
        chk_date = checkNumber = ""
    else:
        checkNumber = chk_date = cc_type = ccNumber = ccExpDate = cvv = ""

        if paymentMethod == "Check":
            checkNumber = str(random.randint(1000, 9999))
            tmp_chk_date = datetime.date.today() - datetime.timedelta(
                days=random.randint(1, 365)
            )

            # Format the date as "MM-DD-YYYY"
            chk_date = tmp_chk_date.strftime("%m-%d-%Y")

    reviewed = random.choice(["Yes", "No"])
    prospectGroups = "ProspectGroups_" + str(index)
    recordUnderReview = random.choice(["Yes", "No"])
    whoEdited = random.choice(
        ["Josh", "Eric", "Cathy", "Arilas"]
    )  # Generate a random name for whoEdited
    dateComplete = datetime.datetime.now().strftime("%m-%d-%Y")

    # New columns
    language = random.choice(["English", "Spanish"])
    parish = str(random.randint(1, 100)).zfill(2)
    transmital = str(random.randint(1, 10000))
    inChurch = random.choice([True, False])
    numberPayments = str(random.randint(1, 10))

    deceased = random.choice(["Yes", "No"])
    divorced = random.choice(["Yes", "No"])

    batch_identifier = f"batch_{str(batch_id).zfill(5)}_{scanDate}_{paymentMethod}"

    return {
        "index": index,
        "constid": donorID,
        "address1": address,
        "address2": address2,
        "amount": f"{amount:.2f}",
        "appeal": "appeal",
        "attrcat": "attrcat",
        "attrcat2": "attrcat2",
        "attrcat3": "attrcat3",
        "attrdesc": "attrdesc",
        "attrdesc2": "attrdesc2",
        "attrdesc3": "attrdesc3",
        "batch": str(batch_id).zfill(5),
        "batch_id": batch_identifier,
        "cc_exp": ccExpDate,
        "cc_num": format_credit_card(ccNumber),
        "cc_type": cc_type,
        "checkBack": checkBack,
        "checkFront": checkFront,
        "chk_date": chk_date,
        "chk_num": checkNumber,
        "city": city,
        "cmpgn_id": "",
        "comments": "",
        "comments2": "",
        "comments3": "",
        "cvv": cvv,
        "date_complete": dateComplete,
        "dateReceived": formatted_date_received,
        "deceased": deceased,
        "depositDate": formatted_deposit_date,
        "divorced": divorced,
        "donor_adds": "",
        "donor_updated": "",
        "eft": "",
        "email": email,
        "first": fake.first_name(),
        "formBack": formBack,
        "formFront": formFront,
        "freq_num": "",
        "freq_opt": "",
        "fundid": "",
        "gfdate": "",
        "gfpaymeth": "",
        "gftamt": "",
        "gftype": "",
        "impid": "",
        "in_church": inChurch,
        "inactive": random.choice(["Yes", "No"]),
        "inst_freq": "",
        "inst_num": "",
        "language": language,
        "last": last,
        "mailingCode": mailingCode,
        "mics2": "",
        "middle": fake.first_name(),
        "misc1": "",
        "misc3": "",
        "misc4": "",
        "misc5": "",
        "month": "",
        "note": note,
        "num_day": "",
        "numberPayments": numberPayments,
        "ocr_chk_amt": "",
        "ocr_donation_amt": "",
        "ocr_chk_written_amt": "",
        "package": "",
        "parish": parish,
        "payment_method": paymentMethod,
        "phone": fake.phone_number(),
        "recordTransNum": "",
        "remind": "remind",
        "review": review,
        "reviewed": reviewed,
        "scanDate": scanDate,
        "sdeceased": random.choice(["Yes", "No"]),
        "start_date": "",
        "state": stateProvince,
        "suffix": "",
        "title": "",
        "transmital": transmital,
        "who_edited": whoEdited,
        "will": "No",
        "zip": zip,
    }


##################################### MAIN #############################################

if __name__ == "__main__":
    # Create an instance of TOMLConfig with the path to your TOML file
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    # Load the master donor data.
    master_donor_data = DonorData(
        os.path.join(
            oca_config.get_value("config_path"), oca_config.get_value("donor_master")
        )
    )

    # Define the number of records and batch IDs
    num_records = 100
    num_batches = 10

    # Create a list of records
    records = []

    # Generate random records
    for batch_id in range(1, num_batches + 1):
        for index in range(1, num_records // num_batches + 1):
            record = generate_random_record(index, batch_id)
            records.append(record)

    # Create a DataFrame
    df = pd.DataFrame(records)

    # Save the DataFrame to a CSV file
    df.to_csv("random_records.csv", index=False, quoting=csv.QUOTE_ALL)

    print("CSV file 'random_records.csv' has been created with 100 random records.")
