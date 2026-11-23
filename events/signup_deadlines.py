from django.core.exceptions import ValidationError

from .models import EventSignupColumn


def closed_column_value(column, submitted, previous=None):
    """Preserve locked answers; disabled controls are absent from browser POSTs."""
    checkbox = column.field_type == EventSignupColumn.FIELD_TYPE_CHECKBOX
    expected = (previous or {}).get(column.key, False if checkbox else "")
    if column.key not in submitted:
        return expected
    value = submitted[column.key]
    if checkbox:
        if isinstance(value, str):
            value = value.strip().lower()
        if value in (True, 1, "1", "true", "yes", "on", "ja"):
            value = True
        elif value in (None, False, 0, "", "0", "false", "no", "off", "nein"):
            value = False
        else:
            value = object()
    elif value is None:
        value = ""
    elif isinstance(value, str):
        value = value.strip()
    else:
        value = object()
    if value != expected:
        raise ValidationError(
            f'Die Anmeldefrist für «{column.label}» ist abgelaufen. '
            "Bitte prüfe deine Auswahl. Für Änderungen kontaktiere die Organisatoren.",
            code="field_closed",
        )
    return expected
