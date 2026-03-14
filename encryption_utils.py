# -----------------------------------------------------------------------------
#  Purpose: This script has helper utilities for the encryption library.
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

from cryptography.fernet import Fernet
import os


# Class to operate on a string.
#
class EncryptionUtils:
    def __init__(self, oca_config):
        self.oca_config = oca_config
        self.key = self.load_key()

    def load_key(self):
        with open(
            os.path.join(
                self.oca_config.get_value("config_path"),
                self.oca_config.get_value("encryption_key"),
            )
        ) as f:
            lines = f.readlines()
        for line in lines:
            key = line.strip()
        return key.encode()

    def decrypt_data(self, data):
        try:
            fernet = Fernet(self.key)
            return fernet.decrypt(data).decode()

        except Exception as e:
            print(f"Exception {e} occurred: could not decrypt data.")

    def encrypt_data(self, data):
        try:
            fernet = Fernet(self.key)
            return fernet.encrypt(data.encode())

        except Exception as e:
            print(f"Exception {e} occurred: could not encrypt data.")

    def encrypt_columns(self, dataframe, columns):
        encrypted_dataframe = dataframe.copy()
        for column in columns:
            if column in encrypted_dataframe.columns:
                encrypted_dataframe[column] = encrypted_dataframe[column].apply(
                    self.encrypt_data
                )
        return encrypted_dataframe


# Class to operate on a dataframe.
#
class DataFrameEncryptor:
    def __init__(self, oca_config):
        self.encryption_utils = EncryptionUtils(oca_config)

    def encrypt_columns(self, dataframe, columns):
        for column in columns:
            dataframe[column] = dataframe[column].apply(
                self.encryption_utils.encrypt_data
            )
        return dataframe

    def decrypt_columns(self, dataframe, columns):
        for column in columns:
            dataframe[column] = dataframe[column].apply(
                self.encryption_utils.decrypt_data
            )
        return dataframe
