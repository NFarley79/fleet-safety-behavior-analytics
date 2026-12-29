import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.generate_data import SimulationConfig, generate_dataset


class GenerateDatasetTests(unittest.TestCase):
    def test_population_and_driver_coverage(self):
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            config = SimulationConfig(
                districts=2,
                drivers_per_district=3,
                min_years=3,
                max_years=3,
                end_date=date(2026, 12, 29),
                seed=17,
                output_dir=Path(first_dir),
            )
            first_counts = generate_dataset(config)
            second_counts = generate_dataset(
                SimulationConfig(
                    districts=config.districts,
                    drivers_per_district=config.drivers_per_district,
                    min_years=config.min_years,
                    max_years=config.max_years,
                    end_date=config.end_date,
                    seed=config.seed,
                    output_dir=Path(second_dir),
                )
            )

            self.assertEqual(first_counts["districts"], 2)
            self.assertEqual(first_counts["drivers"], 6)
            self.assertGreater(first_counts["trips"], 0)
            self.assertEqual(first_counts, second_counts)
            for filename in (
                "districts.csv",
                "drivers.csv",
                "trips.csv",
                "behavior_events.csv",
                "incidents.csv",
            ):
                self.assertEqual(
                    (Path(first_dir) / filename).read_bytes(),
                    (Path(second_dir) / filename).read_bytes(),
                )

            with (Path(first_dir) / "drivers.csv").open(newline="", encoding="utf-8") as file:
                drivers = list(csv.DictReader(file))
            with (Path(first_dir) / "behavior_events.csv").open(newline="", encoding="utf-8") as file:
                events = list(csv.DictReader(file))
            self.assertEqual(len(drivers), 6)
            self.assertEqual(
                {row["district_id"] for row in drivers},
                {"DIST-01", "DIST-02"},
            )
            three_year_cutoff = date(2023, 12, 29)
            self.assertTrue(all(date.fromisoformat(row["start_date"]) <= three_year_cutoff for row in drivers))
            self.assertTrue(events)
            for event in events:
                if event["behavior"] == "speeding":
                    self.assertGreater(float(event["measured_value"]), float(event["threshold_value"]))
                elif event["behavior"] == "harsh_braking":
                    self.assertLessEqual(float(event["measured_value"]), float(event["threshold_value"]))
                else:
                    self.assertGreater(float(event["measured_value"]), float(event["threshold_value"]))

    def test_rejects_short_history(self):
        with tempfile.TemporaryDirectory() as output_dir:
            config = SimulationConfig(
                min_years=2,
                output_dir=Path(output_dir),
            )
            with self.assertRaisesRegex(ValueError, "3 <= min_years"):
                generate_dataset(config)


if __name__ == "__main__":
    unittest.main()
