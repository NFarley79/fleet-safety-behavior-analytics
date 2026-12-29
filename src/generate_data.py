#!/usr/bin/env python3
"""Generate reproducible synthetic fleet trips, behavior events, and outcomes."""

from __future__ import annotations

import argparse
import csv
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path


BEHAVIOR_SPECS = {
    "speeding": {
        "group": "speed_management",
        "rate_per_1000_miles": 3.8,
        "threshold": 10.0,
        "unit": "km/h_over_limit",
    },
    "harsh_braking": {
        "group": "braking",
        "rate_per_1000_miles": 5.2,
        "threshold": -3.0,
        "unit": "m/s2_deceleration",
    },
    "rapid_acceleration": {
        "group": "acceleration",
        "rate_per_1000_miles": 4.0,
        "threshold": 0.30,
        "unit": "g",
    },
    "harsh_cornering": {
        "group": "cornering",
        "rate_per_1000_miles": 2.2,
        "threshold": 0.35,
        "unit": "lateral_g",
    },
}

SEVERITY_WEIGHTS = {"low": 0.5, "moderate": 1.0, "high": 2.0}
TRIP_FIELDS = (
    "trip_id",
    "driver_id",
    "district_id",
    "trip_date",
    "departure_hour",
    "route_type",
    "weather",
    "distance_miles",
    "duration_minutes",
)
EVENT_FIELDS = (
    "event_id",
    "trip_id",
    "driver_id",
    "district_id",
    "event_timestamp",
    "behavior_group",
    "behavior",
    "measured_value",
    "threshold_value",
    "unit",
    "severity",
)
INCIDENT_FIELDS = (
    "incident_id",
    "trip_id",
    "driver_id",
    "district_id",
    "incident_timestamp",
    "incident_type",
    "severity",
    "downtime_hours",
    "estimated_cost_usd",
    "cost_basis",
)


@dataclass(frozen=True)
class SimulationConfig:
    districts: int = 30
    drivers_per_district: int = 30
    min_years: int = 3
    max_years: int = 5
    end_date: date = date.today()
    seed: int = 2026
    output_dir: Path = Path("data/generated")


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _iter_weekdays(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def _poisson(rng: random.Random, mean: float) -> int:
    if mean <= 0:
        return 0
    cutoff = math.exp(-mean)
    product = 1.0
    count = 0
    while product > cutoff:
        count += 1
        product *= rng.random()
    return count - 1


def _severity(behavior: str, excess: float) -> str:
    if behavior == "speeding":
        if excess < 5:
            return "low"
        if excess < 12:
            return "moderate"
        return "high"
    if behavior == "harsh_braking":
        if excess < 0.5:
            return "low"
        if excess < 1.2:
            return "moderate"
        return "high"
    if behavior == "rapid_acceleration":
        if excess < 0.06:
            return "low"
        if excess < 0.13:
            return "moderate"
        return "high"
    if excess < 0.07:
        return "low"
    if excess < 0.14:
        return "moderate"
    return "high"


def _event_measurement(behavior: str, rng: random.Random) -> tuple[float, float, str]:
    spec = BEHAVIOR_SPECS[behavior]
    threshold = float(spec["threshold"])
    if behavior == "speeding":
        excess = rng.uniform(1.0, 20.0)
        measured = threshold + excess
    elif behavior == "harsh_braking":
        excess = rng.uniform(0.1, 2.0)
        measured = threshold - excess
    elif behavior == "rapid_acceleration":
        excess = rng.uniform(0.01, 0.20)
        measured = threshold + excess
    else:
        excess = rng.uniform(0.01, 0.20)
        measured = threshold + excess
    return round(measured, 3), round(threshold, 3), _severity(behavior, excess)


def _write_row(writer: csv.DictWriter, row: dict) -> None:
    writer.writerow(row)


def _trip_context(
    rng: random.Random,
    district: dict,
    trip_day: date,
) -> tuple[str, str, int, float, float]:
    urban_share = district["urban_share"]
    route_roll = rng.random()
    if route_roll < urban_share:
        route = "urban"
    elif route_roll < urban_share + (1 - urban_share) * 0.55:
        route = "suburban"
    else:
        route = "rural"

    month = trip_day.month
    seasonal_wet_adjustment = 0.10 if month in (11, 12, 1, 2) else 0.0
    wet_probability = min(0.75, district["wet_weather_probability"] + seasonal_wet_adjustment)
    weather = "wet" if rng.random() < wet_probability else "dry"

    hour = rng.choices(
        population=[7, 10, 14, 17, 21, 2],
        weights=[0.24, 0.12, 0.16, 0.25, 0.16, 0.07],
        k=1,
    )[0]
    mean_miles = {"urban": 31.0, "suburban": 49.0, "rural": 72.0}[route]
    distance = min(180.0, max(5.0, rng.lognormvariate(0.0, 0.42) * mean_miles))
    average_speed = {"urban": 31.0, "suburban": 44.0, "rural": 55.0}[route]
    duration = max(8.0, distance / average_speed * 60 * rng.uniform(0.85, 1.25))
    return route, weather, hour, round(distance, 2), round(duration, 1)


def _behavior_multiplier(behavior: str, route: str, weather: str, hour: int) -> float:
    route_multipliers = {
        "speeding": {"urban": 0.78, "suburban": 1.0, "rural": 1.30},
        "harsh_braking": {"urban": 1.30, "suburban": 1.0, "rural": 0.82},
        "rapid_acceleration": {"urban": 1.15, "suburban": 1.0, "rural": 0.90},
        "harsh_cornering": {"urban": 1.05, "suburban": 1.0, "rural": 1.08},
    }
    multiplier = route_multipliers[behavior][route]
    if weather == "wet" and behavior in ("harsh_braking", "harsh_cornering"):
        multiplier *= 1.45
    if hour < 6 or hour >= 21:
        multiplier *= 1.12
    return multiplier


def _sample_cost(incident_type: str, severity: str, rng: random.Random) -> tuple[float, float]:
    if incident_type == "near_miss":
        return 0.0, 0.0
    severity_scale = {"low": 0.55, "moderate": 1.0, "high": 2.3}[severity]
    base_cost = {"vehicle_damage": 1800.0, "injury": 12500.0}[incident_type]
    cost = rng.lognormvariate(0.0, 0.55) * base_cost * severity_scale
    downtime = rng.lognormvariate(1.3, 0.55) * severity_scale
    return round(cost, 2), round(downtime, 1)


def generate_dataset(config: SimulationConfig) -> dict[str, int]:
    if config.districts < 1 or config.drivers_per_district < 1:
        raise ValueError("district and driver counts must be at least 1")
    if config.min_years < 3 or config.max_years < config.min_years:
        raise ValueError("year range must satisfy 3 <= min_years <= max_years")

    rng = random.Random(config.seed)
    config.output_dir.mkdir(parents=True, exist_ok=True)
    district_path = config.output_dir / "districts.csv"
    driver_path = config.output_dir / "drivers.csv"
    trip_path = config.output_dir / "trips.csv"
    event_path = config.output_dir / "behavior_events.csv"
    incident_path = config.output_dir / "incidents.csv"

    district_rows = []
    district_by_id = {}
    for district_number in range(1, config.districts + 1):
        district_id = f"DIST-{district_number:02d}"
        district = {
            "district_id": district_id,
            "area_type": rng.choice(("urban", "mixed", "rural")),
            "urban_share": rng.uniform(0.25, 0.80),
            "wet_weather_probability": rng.uniform(0.12, 0.38),
            "risk_multiplier": rng.uniform(0.88, 1.18),
        }
        district_rows.append(
            {
                "district_id": district_id,
                "area_type": district["area_type"],
                "urban_share": round(district["urban_share"], 3),
                "wet_weather_probability": round(district["wet_weather_probability"], 3),
            }
        )
        district_by_id[district_id] = district

    driver_rows = []
    driver_specs = []
    driver_number = 1
    for district in district_by_id.values():
        for _ in range(config.drivers_per_district):
            driver_id = f"DRV-{driver_number:04d}"
            driver_number += 1
            experience = round(rng.uniform(0.5, 25.0), 1)
            extra_years = config.max_years - config.min_years
            start_date = _years_before(config.end_date, config.min_years) - timedelta(
                days=rng.randint(0, extra_years * 365) if extra_years else 0
            )
            experience_multiplier = 1.12 if experience < 3 else 0.90 if experience > 15 else 1.0
            driver_risk = min(
                2.2,
                max(0.5, rng.lognormvariate(-0.15, 0.35) * experience_multiplier),
            )
            driver_rows.append(
                {
                    "driver_id": driver_id,
                    "district_id": district["district_id"],
                    "start_date": start_date.isoformat(),
                    "years_experience": experience,
                }
            )
            driver_specs.append(
                {
                    "driver_id": driver_id,
                    "district": district,
                    "start_date": start_date,
                    "driver_risk": driver_risk,
                }
            )

    with district_path.open("w", newline="", encoding="utf-8") as district_file:
        writer = csv.DictWriter(
            district_file,
            fieldnames=("district_id", "area_type", "urban_share", "wet_weather_probability"),
        )
        writer.writeheader()
        writer.writerows(district_rows)
    with driver_path.open("w", newline="", encoding="utf-8") as driver_file:
        writer = csv.DictWriter(
            driver_file,
            fieldnames=("driver_id", "district_id", "start_date", "years_experience"),
        )
        writer.writeheader()
        writer.writerows(driver_rows)

    counts = {"districts": len(district_rows), "drivers": len(driver_rows), "trips": 0, "events": 0, "incidents": 0}
    with (
        trip_path.open("w", newline="", encoding="utf-8") as trip_file,
        event_path.open("w", newline="", encoding="utf-8") as event_file,
        incident_path.open("w", newline="", encoding="utf-8") as incident_file,
    ):
        trip_writer = csv.DictWriter(trip_file, fieldnames=TRIP_FIELDS)
        event_writer = csv.DictWriter(event_file, fieldnames=EVENT_FIELDS)
        incident_writer = csv.DictWriter(incident_file, fieldnames=INCIDENT_FIELDS)
        trip_writer.writeheader()
        event_writer.writeheader()
        incident_writer.writeheader()

        trip_number = 0
        event_number = 0
        incident_number = 0
        for driver in driver_specs:
            district = driver["district"]
            for trip_day in _iter_weekdays(driver["start_date"], config.end_date):
                trip_number += 1
                trip_id = f"TRIP-{trip_number:08d}"
                route, weather, hour, distance, duration = _trip_context(rng, district, trip_day)
                trip_start = datetime.combine(trip_day, time(hour=hour, minute=rng.randrange(60)))
                trip_writer.writerow(
                    {
                        "trip_id": trip_id,
                        "driver_id": driver["driver_id"],
                        "district_id": district["district_id"],
                        "trip_date": trip_day.isoformat(),
                        "departure_hour": hour,
                        "route_type": route,
                        "weather": weather,
                        "distance_miles": distance,
                        "duration_minutes": duration,
                    }
                )

                trip_risk_score = 0.0
                for behavior, spec in BEHAVIOR_SPECS.items():
                    base_rate = float(spec["rate_per_1000_miles"])
                    multiplier = (
                        driver["driver_risk"]
                        * district["risk_multiplier"]
                        * _behavior_multiplier(behavior, route, weather, hour)
                    )
                    expected_events = distance * base_rate * multiplier / 1000
                    for _ in range(_poisson(rng, expected_events)):
                        event_number += 1
                        measured, threshold, severity = _event_measurement(behavior, rng)
                        event_minute = rng.uniform(0, duration)
                        event_timestamp = trip_start + timedelta(minutes=event_minute)
                        event_writer.writerow(
                            {
                                "event_id": f"EVT-{event_number:08d}",
                                "trip_id": trip_id,
                                "driver_id": driver["driver_id"],
                                "district_id": district["district_id"],
                                "event_timestamp": event_timestamp.isoformat(timespec="minutes"),
                                "behavior_group": spec["group"],
                                "behavior": behavior,
                                "measured_value": measured,
                                "threshold_value": threshold,
                                "unit": spec["unit"],
                                "severity": severity,
                            }
                        )
                        trip_risk_score += SEVERITY_WEIGHTS[severity]

                incident_probability = min(0.02, 0.00020 + trip_risk_score * 0.00035)
                if rng.random() < incident_probability:
                    incident_number += 1
                    severity = rng.choices(
                        population=("low", "moderate", "high"),
                        weights=(0.56, 0.34, 0.10),
                        k=1,
                    )[0]
                    incident_type = rng.choices(
                        population=("near_miss", "vehicle_damage", "injury"),
                        weights=(0.38, 0.52, 0.10),
                        k=1,
                    )[0]
                    cost, downtime = _sample_cost(incident_type, severity, rng)
                    incident_timestamp = trip_start + timedelta(
                        minutes=rng.uniform(0, duration)
                    )
                    incident_writer.writerow(
                        {
                            "incident_id": f"INC-{incident_number:06d}",
                            "trip_id": trip_id,
                            "driver_id": driver["driver_id"],
                            "district_id": district["district_id"],
                            "incident_timestamp": incident_timestamp.isoformat(timespec="minutes"),
                            "incident_type": incident_type,
                            "severity": severity,
                            "downtime_hours": downtime,
                            "estimated_cost_usd": cost,
                            "cost_basis": "simulated",
                        }
                    )
        counts["trips"] = trip_number
        counts["events"] = event_number
        counts["incidents"] = incident_number
    return counts


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--districts", type=_positive_int, default=30)
    parser.add_argument("--drivers-per-district", type=_positive_int, default=30)
    parser.add_argument("--min-years", type=_positive_int, default=3)
    parser.add_argument("--max-years", type=_positive_int, default=5)
    parser.add_argument("--end-date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--output-dir", type=Path, default=Path("data/generated"))
    args = parser.parse_args(argv)
    try:
        counts = generate_dataset(
            SimulationConfig(
                districts=args.districts,
                drivers_per_district=args.drivers_per_district,
                min_years=args.min_years,
                max_years=args.max_years,
                end_date=args.end_date,
                seed=args.seed,
                output_dir=args.output_dir,
            )
        )
    except ValueError as error:
        parser.error(str(error))
    print(f"Wrote synthetic files to {args.output_dir}:")
    for name, count in counts.items():
        print(f"  {name}: {count:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
