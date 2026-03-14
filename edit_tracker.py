# -----------------------------------------------------------------------------
#  Purpose: This script has helper to track changes to a dataframe during
#           editing for the OCA application.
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

import pandas as pd


class EditTracker:
    def __init__(self, df):
        df = df.fillna("")
        self.df = df.copy()
        self.original_df = df.copy()
        self.edits = pd.DataFrame(False, index=df.index, columns=df.columns)
        self.adds = {}  # Dictionary to track added values for each row
        self.changes = {}  # Dictionary to track changes for each row

    def undo_edit(self, row, column):
        # Check if the cell was edited
        if self.edits.at[row, column]:
            # Revert the value to its original
            self.df.at[row, column] = self.original_df.at[row, column]
            # Update the edit tracking
            self.edits.at[row, column] = False

            # Remove the column from the adds dictionary if it exists
            if row in self.adds and column in self.adds[row]:
                self.adds[row].remove(column)
                # Clean up the adds dictionary for the row if it becomes empty
                if not self.adds[row]:
                    del self.adds[row]

            # Remove the column from the changes dictionary if it exists
            if row in self.changes and column in self.changes[row]:
                self.changes[row].remove(column)
                # Clean up the changes dictionary for the row if it becomes empty
                if not self.changes[row]:
                    del self.changes[row]
        else:
            # No change was made to this cell, so nothing to undo
            print(f"No edit to undo at row {row}, column {column}")

    def get_adds(self):
        return self.adds

    def get_changes(self):
        return self.changes

    def apply_updates_to_row(self, row, compare_df):
        for col in self.df.columns:
            if col not in ["_id", "index"]:
                original_value = self.original_df.at[row, col]
                other_value = compare_df.at[row, col]
                if self.edits.at[row, col] and original_value != other_value:
                    self.edit_cell(row, col, other_value)

    # Compare changes in a specific row between the original and another DataFrame,
    # excluding specified columns.

    def compare_row_changes(self, row, other_df, excluded_columns=None):
        if excluded_columns is None:
            excluded_columns = ["_id", "index"]

        changed_columns = []

        common_columns = set(self.df.columns) & set(other_df.columns)

        for col in common_columns:
            if col not in excluded_columns and self.edits.at[row, col]:
                original_value = self.original_df.at[row, col]
                edited_value = self.df.at[row, col]

                # Check if both values are None or if they are actually different
                if original_value is None and edited_value is None:
                    continue  # No change
                elif original_value != other_df.at[row, col]:
                    changed_columns.append(col)

        return changed_columns

    def edit_cell(self, row, column, new_value):
        current_value = self.df.at[row, column]
        original_value = self.original_df.at[row, column]

        # Determine if the value is being reset to its original value
        resetting_to_original = new_value == original_value

        # Update the DataFrame with the new value
        self.df.at[row, column] = new_value

        # Update the edits DataFrame and manage 'adds' and 'changes' lists
        if resetting_to_original:
            # Remove from edits, adds, and changes if resetting to original
            self.edits.at[row, column] = False
            self.adds.get(row, []).remove(column) if column in self.adds.get(
                row, []
            ) else None
            self.changes.get(row, []).remove(column) if column in self.changes.get(
                row, []
            ) else None
        else:
            # Mark as edited and add to 'adds' or 'changes' if necessary
            self.edits.at[row, column] = True
            if original_value == "":
                # Treat change from empty string as an addition
                self.adds.setdefault(row, []).append(
                    column
                ) if column not in self.adds.get(row, []) else None
            else:
                # Treat other changes as edits
                self.changes.setdefault(row, []).append(
                    column
                ) if column not in self.changes.get(row, []) else None

    def remove_edit(self, row, column):
        """Remove the edit from a specific cell, reverting it to its original value."""
        self.df.at[row, column] = self.original_df.at[row, column]
        self.edits.at[row, column] = False

    def get_edits(self):
        """Return a DataFrame indicating which cells were edited."""
        return self.edits

    def get_edited_dataframe(self):
        """Return the edited DataFrame."""
        return self.df

    def display_changes_all(self):
        """Display the original and edited DataFrames side by side for comparison."""
        try:
            changed_df = self.df.copy()
            for col in changed_df.columns:
                for row in changed_df.index:
                    if self.edits.at[row, col]:
                        original_value = self.original_df.at[row, col]
                        edited_value = changed_df.at[row, col]
                        changed_df.at[row, col] = f"{original_value} -> {edited_value}"
            return changed_df
        except Exception as e:
            print(f"An error occurred: {e}")
            return None

    def display_changes(self):
        """Display a DataFrame showing only the edited cells,
        with original and new values side by side for comparison."""

        def normalize_value(value):
            """Convert None, empty string, or empty single quotes to a common representation."""
            return "" if value is None else value  # Convert None to empty string

        try:
            # Identify columns that have been edited
            edited_columns = [
                col for col in self.edits.columns if self.edits[col].any()
            ]

            # Create a DataFrame to display changes
            changed_df = pd.DataFrame(index=self.df.index)
            for col in edited_columns:
                changed_col = []
                for row in self.df.index:
                    if self.edits.at[row, col]:
                        original_value = normalize_value(self.original_df.at[row, col])
                        edited_value = normalize_value(self.df.at[row, col])

                        # Check if both values are equivalent or if they are actually different
                        if original_value == edited_value:
                            changed_col.append("Unchanged")
                        else:
                            changed_col.append(f"{original_value} -> {edited_value}")
                    else:
                        changed_col.append(
                            "Unchanged"
                        )  # Indicate no change for unedited cells
                changed_df[col] = changed_col

            return changed_df
        except Exception as e:
            print(f"An error occurred: {e}")
            return None

    def display_changes2(self):
        """Display a DataFrame showing only the edited cells,
        with original and new values side by side for comparison."""
        try:
            # Identify columns that have been edited
            edited_columns = [
                col for col in self.edits.columns if self.edits[col].any()
            ]

            # Create a DataFrame to display changes
            changed_df = pd.DataFrame(index=self.df.index)
            for col in edited_columns:
                changed_col = []
                for row in self.df.index:
                    if self.edits.at[row, col]:
                        original_value = self.original_df.at[row, col]
                        edited_value = self.df.at[row, col]

                        # Check if both values are None or if they are actually different
                        if original_value is None and edited_value is None:
                            changed_col.append("Unchanged")
                        elif original_value != edited_value:
                            original_display = (
                                original_value if original_value is not None else "None"
                            )
                            edited_display = (
                                edited_value if edited_value is not None else "None"
                            )
                            changed_col.append(
                                f"{original_display} -> {edited_display}"
                            )
                        else:
                            changed_col.append("Unchanged")
                    else:
                        changed_col.append(
                            "Unchanged"
                        )  # Indicate no change for unedited cells
                changed_df[col] = changed_col

            return changed_df
        except Exception as e:
            print(f"An error occurred: {e}")
            return None

    def get_edited_columns_string(self):
        """Return a string of all edited columns and their new values."""
        edits_list = []
        for col in self.edits.columns:
            for row in self.edits.index:
                if self.edits.at[row, col]:
                    edits_list.append(f"{col}::{self.df.at[row, col]}")
        return "||".join(edits_list)

    def get_all_fields_for_mongo_update(self):
        fields_list = []
        for col in self.df.columns:
            if col == "_id":  # Skip the '_id' column
                continue
            for row in self.df.index:
                value = self.df.at[row, col]
                fields_list.append(f"{col}::{value}")
        return "||".join(fields_list)

    def get_edits_for_row(self, row):
        edits_list = []
        for col in self.edits.columns:
            if self.edits.at[row, col]:
                edits_list.append(f"{col}::{self.df.at[row, col]}")
        return "||".join(edits_list)

    # Return a list of columns that have been edited.
    #
    def get_edited_columns(self):
        edited_columns = [col for col in self.edits.columns if self.edits[col].any()]
        return edited_columns

    def get_update_summary(self):
        summary = []

        # Check for added fields
        for row in self.adds:
            for field in sorted(self.adds[row]):  # Sort added fields alphabetically
                if field not in self.changes.get(row, []):
                    summary.append(f"+{field}")

        # Check for changed fields
        for row in self.changes:
            for field in sorted(
                self.changes[row]
            ):  # Sort changed fields alphabetically
                summary.append(f"~{field}")

        if not summary:
            return "".join(summary)
        else:
            return ",".join(summary)

    def get_donor_edits_and_adds(self):
        summary = []
        valid_fields = {
            "constid",
            "parish",
            "language",
            "title",
            "suffix",
            "first",
            "last",
            "middle",
            "address1",
            "address2",
            "city",
            "state",
            "zip",
            "phone",
            "email",
            "inactive",
            "divorced",
            "deceased",
            "sdeceased",
            "will",
            "note",
        }

        # Check for added fields
        for row in self.adds:
            for field in sorted(self.adds[row]):  # Sort added fields alphabetically
                if field in valid_fields and field not in self.changes.get(row, []):
                    summary.append(f"+{field}")

        # Check for changed fields
        for row in self.changes:
            for field in sorted(
                self.changes[row]
            ):  # Sort changed fields alphabetically
                if field in valid_fields:
                    summary.append(f"~{field}")

        if not summary:
            return ""
        else:
            return ",".join(summary)

    def get_cell_value(self, row, column):
        try:
            return self.df.at[row, column]

        except KeyError as e:
            print(f"Error: {e}")
            return ""


# ########################### MAIN LOOP ############################

if __name__ == "__main__":
    # Example dataframe 1 (EditTracker dataframe)
    data1 = {
        "index": [0, 1, 2],
        "Name": ["", "Bob", "Charlie"],
        "Age": [25, 30, 35],
        "City": ["New York", "Los Angeles", "Chicago"],
        "_id": ["ID1", "ID2", "ID3"],
    }

    df1 = pd.DataFrame(data1)

    # Example dataframe 2 (to compare against)
    data2 = {
        "index": [0, 1, 2],
        "Name": ["", "Bob", "Charlie"],
        "Age": [25, 31, 35],  # Age for 'Bob' is changed
        "City": ["New York", "Los Angeles", "Chicago"],
        "_id": ["ID1", "ID2", "ID3"],
    }

    # Example dataframe 2 (to compare against)
    data3 = {
        "index": [0],
        "Name": ["A"],
        "Age": [1],  # Age for 'Bob' is changed
        "City": ["Orlando"],
        "_id": ["ID1"],
    }

    df3 = pd.DataFrame(data3)

    df2 = pd.DataFrame(data2)

    # Display df1 and df2
    print("Example DataFrame 1:")
    print(df1)

    print("\nExample DataFrame 2 (to compare against):")
    print(df2)

    # Create an EditTracker instance using df1
    edit_tracker = EditTracker(df1)

    # Make some edits to the dataframe (using edit_cell method)...
    # For example, let's change the Age for 'Bob' in row 1
    edit_tracker.edit_cell(1, "Age", 2)
    edit_tracker.edit_cell(1, "Name", "Eric")
    edit_tracker.edit_cell(0, "City", "St. Louis")
    edit_tracker.edit_cell(2, "Name", "Bobby")
    edit_tracker.edit_cell(0, "Name", "Alice")

    # edit_tracker.apply_updates_to_row(1, df3)

    # Compare changes for a specific row (e.g., row 1) excluding "_id" and "index"
    row_changes = edit_tracker.compare_row_changes(1, df2)
    print("Changed Columns in Row 1:", row_changes)

    print(edit_tracker.get_changes())
    print(edit_tracker.display_changes())

    print(edit_tracker.get_edits())

    print(f"Adds: {edit_tracker.get_adds()}")
    print(f"Changes: {edit_tracker.get_changes()}")

    print("=" * 80)

    edit_tracker.undo_edit(1, "Age")
    edit_tracker.undo_edit(1, "Name")
    edit_tracker.undo_edit(0, "City")
    edit_tracker.undo_edit(2, "Name")
    edit_tracker.undo_edit(0, "Name")

    print(edit_tracker.get_edits())

    print(f"Adds: {edit_tracker.get_adds()}")
    print(f"Changes: {edit_tracker.get_changes()}")

    print(edit_tracker.display_changes())

    exit(1)

    # Example usage
    # Sample DataFrame
    df = pd.DataFrame(
        {"Name": ["", "Eric", "Ernie", ""], "Amount": [0.0, 1.25, 12.11, 1.0]}
    )

    print(df)

    # Initialize EditTracker and make some edits
    tracker = EditTracker(df)
    tracker.edit_cell(0, "Name", "Cathy")
    tracker.edit_cell(0, "Amount", 123.99)
    tracker.edit_cell(1, "Amount", 23.99)
    tracker.edit_cell(0, "Name", "Josha")
    tracker.edit_cell(2, "Name", "Jeffry")
    tracker.edit_cell(3, "Name", "Cathy")

    # Display changes
    print(tracker.display_changes())

    for row in df.index:
        print(f"Row {row}: {tracker.get_edits_for_row(row)}")

    print(tracker.display_changes())

    print(f"Adds: {tracker.get_adds()}")
    print(f"Changes: {tracker.get_changes()}")
