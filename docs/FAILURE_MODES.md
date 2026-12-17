# Failure modes

## Statistical

- **Small samples.** PSI bin shares are noisy below a few hundred
  rows. A warning on 200 rows is a hint to collect more data, not a
  verdict. The report carries row counts so this stays visible.
- **KS over-rejection.** At 100k rows the KS test rejects for shifts
  nobody cares about. That is why the gate blocks on PSI (an effect
  size) and treats the KS p-value as optional.
- **Constant or near-constant reference columns** have degenerate
  quantile bins. The code falls back to a two-bin split at the
  constant value; mean shift in sigmas is reported as 0 when the
  reference standard deviation is 0.
- **New categories** in production inflate categorical PSI through
  the 1e-4 floor. That is intended — an unseen category is exactly
  the kind of change a gate should surface — but a high-cardinality
  ID column will always look drifted. Exclude IDs from the dataset
  you feed the gate.
- **Concept drift is invisible here.** If P(y|x) changes while P(x)
  holds still, input drift checks pass and the model still degrades.
  Monitor delayed labels separately.

## Operational

- **Registry file contention.** Two processes promoting at once can
  lose an update (last writer wins). Run promotions from one CI job,
  or move the registry behind a database.
- **Drift on irrelevant features** blocks promotion. The
  `max_critical_features` budget is the deliberate escape hatch;
  raising it should be a reviewed decision recorded in the report.
- **Metric gaming.** The gate trusts the metrics it is given. If the
  evaluation set leaks into training, the gate promotes confidently
  and wrongly. Keep evaluation data discipline upstream.
- **API exposure.** The HTTP API has no authentication. Bind it to
  localhost or put it behind a gateway; never expose it directly.
