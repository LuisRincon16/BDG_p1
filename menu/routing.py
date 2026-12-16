import json
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

MAX_POINTS = 60
TIMEOUT = 4
FALLBACK_DESTINATION = (2.19310, -75.62500)


def restaurant_point():
    return (settings.RESTAURANT_LATITUDE, settings.RESTAURANT_LONGITUDE)


def maps_directions_url(order):
    from urllib.parse import quote

    start_lat, start_lng = restaurant_point()
    if order.delivery_latitude is not None and order.delivery_longitude is not None:
        destination = f"{float(order.delivery_latitude)},{float(order.delivery_longitude)}"
    else:
        destination = order.delivery_address
    return (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={quote(f'{start_lat},{start_lng}')}"
        f"&destination={quote(destination)}"
        "&travelmode=driving"
    )


def interpolate(start, end, steps=30):
    return [
        (
            start[0] + (end[0] - start[0]) * i / steps,
            start[1] + (end[1] - start[1]) * i / steps,
        )
        for i in range(steps + 1)
    ]


def thin(points, limit=MAX_POINTS):
    if len(points) <= limit:
        return points
    stride = (len(points) - 1) / (limit - 1)
    picked = [points[round(i * stride)] for i in range(limit)]
    picked[-1] = points[-1]
    return picked


def _fetch_osrm(start, end):
    url = (
        f"{settings.OSRM_URL}/route/v1/driving/"
        f"{start[1]},{start[0]};{end[1]},{end[0]}"
        "?overview=full&geometries=geojson"
    )
    request = Request(url, headers={"User-Agent": "BurgerDogGrill/1.0"})
    with urlopen(request, timeout=TIMEOUT) as response:
        data = json.load(response)
    coordinates = data["routes"][0]["geometry"]["coordinates"]
    return [(lat, lon) for lon, lat in coordinates]


def route_between(start, end):
    key = f"route:{start[0]:.5f},{start[1]:.5f}:{end[0]:.5f},{end[1]:.5f}"
    cached = cache.get(key)
    if cached:
        return cached
    try:
        points = thin(_fetch_osrm(start, end))
        if len(points) < 2:
            raise ValueError("ruta vacía")
        cache.set(key, points, 60 * 60)
        return points
    except Exception:
        return thin(interpolate(start, end))


def order_route(order):
    if order.delivery_latitude is None or order.delivery_longitude is None:
        return None
    end = (float(order.delivery_latitude), float(order.delivery_longitude))
    return route_between(restaurant_point(), end)


def demo_route(order=None):
    route = order_route(order) if order is not None else None
    if route:
        return route
    return thin(interpolate(restaurant_point(), FALLBACK_DESTINATION))
