# Fleet Safety Behavior Analytics

A reproducible synthetic-data project exploring how observable at-risk driving behaviors relate to simulated fleet incidents and estimated operational costs.

> **Important:** Every record is synthetic. The behavior thresholds, event rates, incident probabilities, and cost assumptions are illustrative—not industry standards, actual telematics data, or evidence that a behavior causes a loss.

## What the generator creates

The default simulation creates **30 districts with 30 drivers per district (900 drivers total)**. Every driver has at least three years of records; driver start dates vary up to roughly five years before the selected end date. It writes five related CSV files:

| File | Grain | Contents |
| --- | --- | --- |
| `districts.csv` | One row per synthetic district | Area mix and wet-weather probability |
| `drivers.csv` | One row per synthetic driver | District, simulated start date, and experience |
| `trips.csv` | One row per driver-day on weekdays | Route, weather, mileage, duration, and departure hour |
| `behavior_events.csv` | One row per detected simulated event | Behavior group, measured value, threshold, severity, and trip link |
| `incidents.csv` | One row per simulated outcome | Incident type, severity, downtime, and estimated cost |

`examples/sample_data/` contains the output of the smaller 2-district, 3-driver-per-district run below so the CSV shapes can be inspected without generating the full dataset.

Behavior groups are tied to measurable telematics-like signals:

| Group | Event | Signal and illustrative trigger |
| --- | --- | --- |
| Speed management | Speeding | Speed is more than 10 km/h over the modeled limit |
| Braking | Harsh braking | Deceleration is at or below -3.0 m/s² |
| Acceleration | Rapid acceleration | Longitudinal acceleration is above 0.30 g |
| Cornering | Harsh cornering | Lateral acceleration is above 0.35 g |

Distraction and seatbelt events are intentionally excluded: they require data sources (such as camera alerts or vehicle signals) that this simulation does not model.

## Run it

Python 3.10+ is required; the generator uses only the standard library.

```bash
python src/generate_data.py
```

By default, files are written to `data/generated/`, which is git-ignored because the full multi-year output can be large. Set all parameters, including the end date, to reproduce a run:

```bash
python src/generate_data.py \
  --districts 30 \
  --drivers-per-district 30 \
  --min-years 3 \
  --max-years 5 \
  --end-date 2026-12-29 \
  --seed 2026 \
  --output-dir data/generated
```

Use smaller counts for a quick smoke test:

```bash
python src/generate_data.py \
  --districts 2 \
  --drivers-per-district 3 \
  --min-years 3 \
  --max-years 3 \
  --end-date 2026-12-29 \
  --seed 17 \
  --output-dir /tmp/fleet-safety-sample
```

The checked-in example can be regenerated with the same command, using `--output-dir examples/sample_data`.

The same configuration and seed produce identical CSV contents. The CLI prints row counts after generation.

## Simulation design

- One weekday trip is generated for each active driver-day. Route mix, weather, trip distance, and departure time vary by district and date.
- Event counts are sampled using behavior-specific rates per 1,000 miles, then adjusted by driver experience, route, weather, and time of day. Events include a measured signal, an explicit threshold, and an event timestamp within the trip.
- Incident likelihood is simulated as `min(0.02, 0.00020 + 0.00035 × trip risk score)`, where the score sums event-severity weights (low 0.5, moderate 1, high 2). This is a designed association for demonstrating analysis—not causal evidence.
- Incident costs are independently simulated by outcome type and severity. A near miss has zero direct cost; other outcomes can include modeled damage, injury, and downtime costs. All amounts are illustrative USD estimates.
- Repeated trips from the same driver and drivers within a district are clustered observations. A sample size of 30 per district does **not** make the data or outcomes normally distributed. Analyses should inspect distributions and account for repeated measures and district clustering.

## Validate

```bash
python -m unittest discover -s tests -v
```

## Suggested analysis questions

- Which behavior groups have the highest event rates per 1,000 miles?
- How do event rates and simulated costs vary by district, route, weather, and time?
- Are driver-level behavior patterns stable or changing over time?
- How sensitive are results to the modeled event and cost assumptions?

Do not interpret group-level cost differences as causal effects or use the simulated records for real driver evaluation.
