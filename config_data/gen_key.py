# -----------------------------------------------------------------------------
#  Purpose: This script will generate a new encryption key.
# -----------------------------------------------------------------------------
#  Copyright (C) 2023 Light Castle, LLC. All Rights Reserved.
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

from cryptography.fernet import Fernet

# Generate a Fernet key
fernet_key = Fernet.generate_key()

# Convert the key to a string format (optional)
fernet_key_str = fernet_key.decode()

# Print the Fernet key
print("Fernet Key:", fernet_key_str)
