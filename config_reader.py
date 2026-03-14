# -----------------------------------------------------------------------------
#  Purpose: This provides access to the values in the OCA TOML file.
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

import toml

class TOMLConfig:
    def __init__(self, file_path):
        self.file_path = file_path
        self.config_data = self.load_config()

    # Load the TOML configuration file.
    #
    def load_config(self):
        try:
            with open(self.file_path, "r") as config_file:
                return toml.load(config_file)
        except FileNotFoundError:
            raise FileNotFoundError(f"The file '{self.file_path}' does not exist.")
        except toml.TomlDecodeError as e:
            raise toml.TomlDecodeError(f"Error decoding TOML: {e}")
        except Exception as e:
            raise Exception(f"An error occurred: {e}")

    # Return a value of a token in the TOML configuration file.
    #
    def get_value(self, key):
        # Split the key into nested keys, if any
        keys = key.split(".")
        current_data = self.config_data
        for sub_key in keys:
            if sub_key in current_data:
                current_data = current_data[sub_key]
            else:
                return None
        return current_data

    def get_capital_campaign_list(self):
        return self.config_data.get('capital_campaign_list', [])

    def get_section(self, section_name):
        return self.get_value(section_name) or {}

    def get_section_value(self, section_name, key):
        return self.get_value(f"{section_name}.{key}")

    def get_section_dict(self, section_name):
        section = self.get_value(section_name)
        if isinstance(section, dict):
            return section
        return {}
