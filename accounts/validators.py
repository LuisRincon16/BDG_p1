import re

from django.core.exceptions import ValidationError


class LetterAndNumberValidator:
    """La contraseña debe combinar al menos una letra y un número."""

    def validate(self, password, user=None):
        if not (re.search(r"[^\W\d_]", password) and re.search(r"\d", password)):
            raise ValidationError(
                "La contraseña debe tener al menos una letra y un número.",
                code="password_no_letter_and_number",
            )

    def get_help_text(self):
        return "Tu contraseña debe tener al menos una letra y un número."
