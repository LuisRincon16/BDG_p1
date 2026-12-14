from datetime import date

from django.utils import timezone


def selected_date_range(request):
    """Rango de fechas del filtro; por defecto hoy y nunca permite fechas futuras."""
    today = timezone.localdate()

    def parse(name):
        try:
            value = date.fromisoformat(request.GET.get(name, ""))
        except (TypeError, ValueError):
            return today
        return min(value, today)

    start = parse("desde")
    end = parse("hasta")
    if start > end:
        start = end
    return start, end
