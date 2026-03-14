# -----------------------------------------------------------------------------
#  Purpose: This script has helper utilities for the to manage users for the
#           OCA donation processing system.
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

import csv
import datetime
import getpass
import os
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import toml
from cryptography.fernet import Fernet

from config_reader import TOMLConfig


class UserManager:
    def __init__(self, oca_config):
        self.oca_config = oca_config
        self.encryption_key_path = os.path.join(oca_config.get_value("config_path"), self.oca_config.get_value("encryption_key"))
        self.ensure_encryption_key()
        self.users_file = os.path.join(
            self.oca_config.get_value("config_path"), "users.csv"
        )
        self.fernet = Fernet(self.load_encryption_key())
        self.users = self.load_users_csv()  # Load users on init

    # Send email that a user failed to login 3 times.
    #
    def email_access_fail(self, the_user):
        email_to = "eroot@lclsystems.com,ebroennle@directoneinc.com"
        email_from = "lcldataautomation@gmail.com"
        email_cc = ""
        email_password = self.oca_config.get_value("email_password")

        try:
            email_subject = f"Login failure after 3 attempts for {the_user}"

            msg = MIMEMultipart()
            message = f"User {the_user} failed password check 3 times."

            # Build email message.
            #
            msg["From"] = email_from
            msg["To"] = email_to
            msg["Cc"] = email_cc
            msg["Subject"] = email_subject

            msg.attach(MIMEText(message, "plain"))

            # Connect to the server, send login credentials and send email.
            server = smtplib.SMTP("smtp.gmail.com: 587")
            server.starttls()
            server.login(msg["From"], email_password)
            server.sendmail(
                msg["From"], msg["To"].split(",") + msg["Cc"].split(","), msg.as_string()
            )
            server.quit()
            print()

            return True

        except Exception as e:
            print(e)
            print("Exception in sending password failed email.")
            return False

    def check_password_expiration(self, last_changed):
        if last_changed:
            last_changed_date = datetime.datetime.strptime(last_changed, "%m/%d/%y")
            current_date = datetime.datetime.now()
            days_since_last_change = (current_date - last_changed_date).days
            if days_since_last_change >= 180:
                return False
        return True

    def ensure_encryption_key(self):
        if not os.path.exists(self.encryption_key_path):
            key = Fernet.generate_key()
            with open(self.encryption_key_path, "wb") as f:
                f.write(key)

    def load_encryption_key(self):
        with open(self.encryption_key_path, "rb") as f:
            return f.read()

    def encrypt_password(self, password):
        return self.fernet.encrypt(password.encode()).decode()

    def decrypt_password(self, encrypted_password):
        return self.fernet.decrypt(encrypted_password.encode()).decode()

    def read_user(self, name):
        user_file = os.path.join(self.config_path, f"{name}.toml")
        if not os.path.exists(user_file):
            return None
        with open(user_file, "r") as f:
            user_data = toml.load(f)
        user_data["password"] = self.decrypt_password(user_data["password"])
        return user_data

    def show_users(self):
        users = []
        for user in self.users:
            user_info = {
                "name": user["name"],
                "email": user["email"],
                "power_user": user["power_user"],
            }
            users.append(user_info)

        return users

    def save_users_csv(self):
        with open(self.users_file, "w", newline="") as csvfile:
            fieldnames = ["name", "email", "password", "power_user", "last_changed"]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            writer.writeheader()
            for user in self.users:
                writer.writerow(user)

    def load_users_csv(self):
        if not os.path.exists(self.users_file):
            return []

        with open(self.users_file, "r", newline="") as csvfile:
            reader = csv.DictReader(csvfile)
            users = []
            for row in reader:
                users.append(dict(row))
            return users

    #######################################

    def add_user(self, name, email, password, power_user=False):
        name = name.upper()  # Convert to uppercase
        # Check if user with the same name already exists
        for user in self.users:
            if user["name"] == name:
                print(f"User with name '{name}' already exists.")
                return

        # If user doesn't exist, add them
        user_data = {
            "name": name,
            "email": email,
            "password": self.encrypt_password(password),
            "power_user": power_user,
            "last_changed": datetime.datetime.now().strftime("%Y-%m-%d"),
        }
        self.users.append(user_data)

    def remove_user(self, name):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                self.users.remove(user)
                print(f"User '{name}' removed.")
                return
        print(f"No user found with name '{name}'.")

    def is_power_user(self, name):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                return user["power_user"].upper() == "TRUE"
        return False

    def reset_password(self, name):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                while True:
                    new_password = getpass.getpass("Enter new password: ")
                    if self.decrypt_password(user["password"]) == new_password:
                        print("New password cannot be the same as the current password. Please try again.")
                        continue
                    if self.check_password_complexity(new_password):
                        user["password"] = self.encrypt_password(new_password)
                        user["last_changed"] = datetime.datetime.now().strftime("%m/%d/%y")
                        self.save_users_csv()  # Save the updated user data to the CSV file
                        print(f"Password for user '{name}' reset successfully.")
                        return
                    else:
                        print("Password does not meet complexity requirements. Please try again.")
        print(f"No user found '{name}'. Password not reset.")

    def update_user_email(self, name, new_email):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                user["email"] = new_email
                print(f"Email for user '{name}' updated successfully.")
                return
        print(f"No user found '{name}'. Email not updated.")

    def update_user_password(self, name, new_password):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                temp_password = getpass.getpass()
                user["password"] = self.encrypt_password(temp_password)
                print(f"Password for user '{name}' updated successfully.")
                return
        print(f"No user found '{name}'. Password not updated.")

    def update_user_power_status(self, name, new_power_status):
        name = name.upper()  # Convert to uppercase
        for user in self.users:
            if user["name"] == name:
                user["power_user"] = new_power_status
                print(f"Power user status for user '{name}' updated successfully.")
                return
        print(f"No user found '{name}'. Power user status not updated.")

    def is_valid_email(self, email):
        # Regular expression for validating an email address
        pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"

        # Check if the provided email matches the pattern
        if re.match(pattern, email):
            return True
        else:
            print(f"Invalid email address '{email}'.\n")
            return False

    def validate_credentials(self):
        for _ in range(3):
            username = input("Enter username: ")
            username = username.upper()
            user_found = False

            for user in self.users:
                if user["name"] == username:
                    user_found = True
                    password_attempts = 0

                    while password_attempts < 3:
                        password = getpass.getpass("Enter password: ")
                        decrypted_password = self.decrypt_password(user["password"])

                        if decrypted_password == password:
                            if not self.check_password_complexity(password):
                                print("Password does not meet complexity requirements. Please reset your password.")
                                self.reset_password(username)
                                self.log_login_attempt(username, "Success")
                                return username
                            elif not self.check_password_expiration(user["last_changed"]):
                                print("Password has expired. Please reset your password.")
                                self.reset_password(username)
                                self.log_login_attempt(username, "Success")
                                return username
                            else:
                                print("User and password are valid.")
                                self.log_login_attempt(username, "Success")
                                return username
                        else:
                            print("Invalid password. Please try again.")
                            password_attempts += 1

                    print("Failed after 3 attempts. Exiting...")
                    self.email_access_fail(username)
                    self.log_login_attempt(username, "Failure")
                    exit(1)

            if not user_found:
                print("Invalid username. Please try again.")

        print("Failed after 3 attempts. Exiting...")
        self.log_login_attempt(username, "Failure")
        exit(1)

    def log_login_attempt(self, username, status):
        current_datetime = datetime.datetime.now().strftime("%m/%d/%y %H:%M:%S")
        log_entry = f"{current_datetime} - User: {username} - Login: {status}\n"

        with open("log.txt", "a") as log_file:
            log_file.write(log_entry)

    def check_password_complexity(self, password):
        requirements = [
            (lambda x: len(x) >= 8, "Password must be at least 8 characters long."),
            (lambda x: re.search("[A-Z]", x) is not None, "Password must contain at least one uppercase letter (A-Z)."),
            (lambda x: re.search("[a-z]", x) is not None, "Password must contain at least one lowercase letter (a-z)."),
            (lambda x: re.search("[0-9]", x) is not None, "Password must contain at least one digit (0-9)."),
        ]

        is_valid = True
        for check, message in requirements:
            if not check(password):
                print(message)
                is_valid = False

        return is_valid

if __name__ == "__main__":
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    user_manager = UserManager(oca_config)

    #user_manager.validate_credentials()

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
            power_user = input("Is this a power user? (T/F): ").lower() == "t"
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
                    input("Enter the new power user status (T/F): ").lower() == "t"
                )
                user_manager.update_user_power_status(name, new_power_status)
            else:
                print(
                    "Invalid field name. Please choose from email (e), password (p), or power status (s)."
                )  # Updated message
        elif choice == "0":
            print("Exiting...")
            break
        else:
            print("Invalid choice. Please enter a number between 1 and 6.")
