"""What is wrong with something that the user has typed."""

from __future__ import annotations


class InputError(Exception):
    """A field of a form cannot be accepted as it is.

    The window shows the message beside the field. The message never repeats what was typed,
    because that can be private, such as a password in the wrong field.
    """

    def __init__(self, field: str, message: str) -> None:
        """Remember which field is meant.

        Args:
            field: The name of the field in the business record, such as "username".
            message: What the user can do about it.
        """
        super().__init__(message)
        self.field = field
