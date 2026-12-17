# Application replay · P1.02

The command reads one private JSON object from standard input. It produces private per-application scores, so redirect output inside a controlled private workspace. Do not upload the input, scores or identifiers. Install the models extra for scikit-learn.

    python -m credit_atlas.application_replay

See the synthetic fixture in tests/test_application_replay.py for a complete payload. The protocol fixes the target to first_90plus_within_365_days_of_booking, a common currency, a UTC holdout start, observation cutoff, review probability cutoff and total review capacity. Capacity is for the entire supplied evaluation window.

The input population must contain the actual decisions and all eligible rejects. Pass opaque application and borrower IDs. Each snapshot needs monthly income, the requested principal in the same currency and a bureau score, each with an availability instant and source SHA-256. Timestamps use UTC with a trailing Z. An evidence reference alone cannot prove feature availability. Independently reconcile decision logs, income, bureau vintage, consent and population coverage before relying on results.

Booked accounts need booking, observation-through and label-availability dates. The first qualifying delinquency timestamp is nullable. Rejects must have all four loan fields null. Early exits and interrupted tracking remain unlabelled without a complete 365-day window. This conservative rule may select for surviving accounts. Repeated applications within the same window are separate observations. Uncertainty would need borrower clustering.

The logistic regression and scaling fit only mature booked labels already available strictly before the holdout starts. Earlier borrowers are excluded from evaluation. Rejects may receive a research score but never enter observed outcome denominators. Each score reconciles to the intercept plus signed feature contributions on the log-odds scale. The queue orders descending scores, then application IDs to break ties. It simulates review capacity. It cannot approve credit or infer returns on rejected applicants.

The test population is intentionally tiny. No empirical OOT result, calibration acceptance, deployment right or P1.02 completion follows from the fixture. The available funded-month and rejected-day histories do not establish a common decision-time cohort.
