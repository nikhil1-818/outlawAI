"""Fictional courier vans, schematic street-grid routes, delivery zones, and parcel catalogue."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DeliveryZone:
    """Target delivery zone along a van's route."""

    name: str
    x: float
    y: float
    radius: float


@dataclass(frozen=True)
class VanRoute:
    """Static route and metadata for a fictional delivery van."""

    van_id: str
    van_name: str
    driver_name: str
    primary_parcel_id: str
    color: str
    waypoints: tuple[tuple[float, float], ...]
    delivery_zone: DeliveryZone
    initial_progress: float = 0.0


DEPOT_COORDS = (120.0, 300.0)
GRID_WIDTH = 1000
GRID_HEIGHT = 600

VAN_ROUTES: dict[str, VanRoute] = {
    "VAN-01": VanRoute(
        van_id="VAN-01",
        van_name="Chandni Chowk Express",
        driver_name="Rohit Sharma",
        primary_parcel_id="PCL-101",
        color="#2563EB",
        waypoints=(
            (120.0, 300.0),
            (120.0, 140.0),
            (320.0, 140.0),
            (320.0, 90.0),
            (560.0, 90.0),
            (760.0, 90.0),
            (860.0, 90.0),
            (860.0, 220.0),
            (560.0, 220.0),
            (280.0, 220.0),
            (280.0, 300.0),
            (120.0, 300.0),
        ),
        delivery_zone=DeliveryZone(
            name="Nehru Place IT Hub",
            x=760.0,
            y=90.0,
            radius=42.0,
        ),
        initial_progress=0.04,
    ),
    "VAN-02": VanRoute(
        van_id="VAN-02",
        van_name="Sarojini Rapid",
        driver_name="Amit Verma",
        primary_parcel_id="PCL-202",
        color="#059669",
        waypoints=(
            (120.0, 300.0),
            (280.0, 300.0),
            (280.0, 360.0),
            (520.0, 360.0),
            (520.0, 280.0),
            (680.0, 280.0),
            (840.0, 280.0),
            (840.0, 380.0),
            (620.0, 380.0),
            (280.0, 380.0),
            (120.0, 300.0),
        ),
        delivery_zone=DeliveryZone(
            name="Lajpat Nagar Market",
            x=680.0,
            y=280.0,
            radius=42.0,
        ),
        initial_progress=0.08,
    ),
    "VAN-03": VanRoute(
        van_id="VAN-03",
        van_name="Okhla Runner",
        driver_name="Priya Nair",
        primary_parcel_id="PCL-303",
        color="#D97706",
        waypoints=(
            (120.0, 300.0),
            (120.0, 480.0),
            (320.0, 480.0),
            (320.0, 520.0),
            (600.0, 520.0),
            (820.0, 520.0),
            (900.0, 520.0),
            (900.0, 420.0),
            (600.0, 420.0),
            (240.0, 420.0),
            (240.0, 300.0),
            (120.0, 300.0),
        ),
        delivery_zone=DeliveryZone(
            name="Pragati Maidan Complex",
            x=820.0,
            y=520.0,
            radius=42.0,
        ),
        initial_progress=0.02,
    ),
}

PARCEL_CATALOGUE: list[dict[str, Any]] = [
    {
        "parcel_id": "PCL-101",
        "van_id": "VAN-01",
        "recipient_name": "Vikram Mehra — Nehru Place Electronics",
        "delivery_address": "Shop 42, Nehru Place, South Delhi",
        "zone_name": "Nehru Place IT Hub",
        "contents_summary": "Optical LiDAR calibration kit",
        "weight_kg": 4.2,
        "priority": "Priority Express",
        "scheduled_window": "14:00 - 15:00 IST",
    },
    {
        "parcel_id": "PCL-104",
        "van_id": "VAN-01",
        "recipient_name": "Deepa Kulkarni — AIIMS Research Wing",
        "delivery_address": "AIIMS Campus, Ansari Nagar, Ring Road",
        "zone_name": "Nehru Place IT Hub",
        "contents_summary": "Cold-pack reagent canisters",
        "weight_kg": 2.8,
        "priority": "Same-Day Medical",
        "scheduled_window": "14:15 - 15:15 IST",
    },
    {
        "parcel_id": "PCL-202",
        "van_id": "VAN-02",
        "recipient_name": "Rajan Kapoor — Lajpat Nagar Traders",
        "delivery_address": "Central Market, Lajpat Nagar II",
        "zone_name": "Lajpat Nagar Market",
        "contents_summary": "Espresso thermal valve assembly",
        "weight_kg": 6.5,
        "priority": "Standard Commercial",
        "scheduled_window": "14:00 - 16:00 IST",
    },
    {
        "parcel_id": "PCL-205",
        "van_id": "VAN-02",
        "recipient_name": "Sunita Joshi — Khan Market Pharmacy",
        "delivery_address": "Shop 14, Khan Market, Central Delhi",
        "zone_name": "Lajpat Nagar Market",
        "contents_summary": "Automated blister-pack supplies",
        "weight_kg": 3.1,
        "priority": "Priority Express",
        "scheduled_window": "14:30 - 15:30 IST",
    },
    {
        "parcel_id": "PCL-303",
        "van_id": "VAN-03",
        "recipient_name": "Samir Patel — Pragati Maidan Expo",
        "delivery_address": "Hall 7, Pragati Maidan, Mathura Road",
        "zone_name": "Pragati Maidan Complex",
        "contents_summary": "Industrial sensor array unit",
        "weight_kg": 7.9,
        "priority": "Priority Freight",
        "scheduled_window": "14:00 - 15:30 IST",
    },
    {
        "parcel_id": "PCL-306",
        "van_id": "VAN-03",
        "recipient_name": "Ananya Reddy — Okhla Industrial Estate",
        "delivery_address": "Phase III, Okhla Industrial Area, Gate C",
        "zone_name": "Pragati Maidan Complex",
        "contents_summary": "Sealed manifest hardware tokens",
        "weight_kg": 1.4,
        "priority": "Same-Day Courier",
        "scheduled_window": "14:15 - 15:45 IST",
    },
]


def _segment_lengths(waypoints: tuple[tuple[float, float], ...]) -> list[float]:
    lengths: list[float] = []
    for i in range(len(waypoints) - 1):
        x1, y1 = waypoints[i]
        x2, y2 = waypoints[i + 1]
        lengths.append(math.hypot(x2 - x1, y2 - y1))
    return lengths


def _zone_progress(route: VanRoute) -> float:
    """Return the route progress fraction [0, 1] closest to the delivery zone center."""
    lengths = _segment_lengths(route.waypoints)
    total = sum(lengths) or 1.0
    cum = 0.0
    best_dist = float("inf")
    best_prog = 0.5
    zx, zy = route.delivery_zone.x, route.delivery_zone.y
    for i, seg_len in enumerate(lengths):
        x1, y1 = route.waypoints[i]
        x2, y2 = route.waypoints[i + 1]
        d1 = math.hypot(x1 - zx, y1 - zy)
        if d1 < best_dist:
            best_dist = d1
            best_prog = cum / total
        cum += seg_len
        d2 = math.hypot(x2 - zx, y2 - zy)
        if d2 < best_dist:
            best_dist = d2
            best_prog = cum / total
    return best_prog


ZONE_PROGRESS_BY_VAN: dict[str, float] = {
    van_id: _zone_progress(route) for van_id, route in VAN_ROUTES.items()
}


def sample_route(van_id: str, progress: float) -> tuple[float, float, int]:
    """Interpolate (x, y, waypoint_index) along the van's route for progress in [0, 1)."""
    route = VAN_ROUTES[van_id]
    wrapped = progress % 1.0
    lengths = _segment_lengths(route.waypoints)
    total = sum(lengths) or 1.0
    target_dist = wrapped * total
    accumulated = 0.0

    for idx, seg_len in enumerate(lengths):
        if accumulated + seg_len >= target_dist or idx == len(lengths) - 1:
            x1, y1 = route.waypoints[idx]
            x2, y2 = route.waypoints[idx + 1]
            t = 0.0 if seg_len == 0 else (target_dist - accumulated) / seg_len
            t = max(0.0, min(1.0, t))
            return (round(x1 + (x2 - x1) * t, 2), round(y1 + (y2 - y1) * t, 2), idx)
        accumulated += seg_len

    x0, y0 = route.waypoints[0]
    return (x0, y0, 0)


def compute_eta(van_id: str, progress: float, cycle_seconds: float) -> tuple[float, str]:
    """Return (eta_seconds, eta_target) from the latest processed route progress."""
    route = VAN_ROUTES[van_id]
    wrapped = progress % 1.0
    zone_prog = ZONE_PROGRESS_BY_VAN[van_id]

    if wrapped <= zone_prog:
        remaining = max(0.0, zone_prog - wrapped)
        return (round(remaining * cycle_seconds, 1), route.delivery_zone.name)

    remaining_to_depot = max(0.0, 1.0 - wrapped)
    return (round(remaining_to_depot * cycle_seconds, 1), "Central Depot")


def is_in_delivery_zone(van_id: str, x: float, y: float) -> bool:
    """Return True when coordinates fall inside the van's delivery zone radius."""
    zone = VAN_ROUTES[van_id].delivery_zone
    return math.hypot(x - zone.x, y - zone.y) <= zone.radius


def route_metadata_payload() -> dict[str, Any]:
    """Serialize static route geometry and zones for the frontend street grid."""
    return {
        "grid_width": GRID_WIDTH,
        "grid_height": GRID_HEIGHT,
        "depot": {"name": "Karol Bagh Dispatch Depot", "x": DEPOT_COORDS[0], "y": DEPOT_COORDS[1]},
        "vans": [
            {
                "van_id": r.van_id,
                "van_name": r.van_name,
                "driver_name": r.driver_name,
                "primary_parcel_id": r.primary_parcel_id,
                "color": r.color,
                "waypoints": [{"x": wx, "y": wy} for wx, wy in r.waypoints],
                "delivery_zone": {
                    "name": r.delivery_zone.name,
                    "x": r.delivery_zone.x,
                    "y": r.delivery_zone.y,
                    "radius": r.delivery_zone.radius,
                },
            }
            for r in VAN_ROUTES.values()
        ],
    }
