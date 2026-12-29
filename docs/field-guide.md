# Field guide

## A planner's shift

**User** — A bike-share operations planner working with a limited transfer crew. This is an independent design scenario. No customer interviews or real field trial are claimed.

**Decision** — Which stations should exchange bikes, how much work would that require, and could a different radius serve the same goal? A planner can reject a recommendation simply by retaining the current controls. Preview updates a proposal and never commits a dispatch.

**Acceptance checks**

- A station cannot give away more bikes or take more bikes than allowed by the active data mode.
- The shortest feasible radius is checked against exhaustive enumeration on the held-out replay windows. A missed goal must have an explicit explanation.
- A changed feed or policy invalidates the previous CSV review. Replaying an identical input returns the same export.
- The public service must never depend on private rider data or credentials.

## Inputs and assumptions

Morning means 07:00 inclusive through 10:00 exclusive, evening 16:00 to 19:00, in Europe/Oslo. Each end of a ride can fall in a different window. Missing station events in a complete time bucket count as zero. The observed flow is returns minus departures. Positive flow above the chosen buffer can be offered and negative flow below its opposite can be served. The date controls expose the eight test days in September 2025.

For the live feed, balance is half the difference between reported available bikes and empty docks, truncated toward zero. This targets 50% of usable slots. The buffer reduces both offers and requests. Inactive stations, invalid coordinates, impossible counts and stations older than 15 minutes are excluded. The feed itself must be no older than ten minutes. Empty winter inventory can legitimately yield no proposals.

The radius agent is trained on first-half September replays with a six-bike buffer. Each case stores counts of donors and receivers, total supply and demand scaled by eight, and the shortest verified radius for each achievable bike goal. Euclidean distance in these four features selects at most five cases. The median of their labels initializes a binary search on 250 m increments. A midpoint is used if no labeled cases are available. More permitted lanes cannot shrink the feasible set. This invariant makes the final result independent of the learned starting point, including for live observations outside the training distribution. The model predicts a starting point only. No speedup is claimed.

## API

All operations are read-only. The public server accepts no client-supplied network URLs. [OpenAPI](https://stockrelay-oslo.onrender.com/openapi.json) describes the request schema.

| GET | Response |
| --- | --- |
| `/health` | Local archive readiness and accepted trip count |
| `/api/plan` | Input policy, station records, proposal, alternative, trace and content identifier |
| `/api/advice` | Goal feasibility, nearest-neighbor count and checked radius probes |
| `/api/evaluation` | Data digest, cohort size and validation and test scores |
| `/api/manifest.csv` | Proposal CSV given the same policy, `reviewed=yes` and the returned `plan_id` |

```bash
curl -fsS 'http://localhost:8000/api/plan?day=24&shift=am&buffer=6&radius=750&budget=100'
curl -fsS 'http://localhost:8000/api/advice?budget=100'
curl -fsS 'http://localhost:8000/api/plan?mode=live'
```

The defaults are replay, day 24, morning, a six-bike buffer, 750 m and 100 bikes. Modes are replay, forecast and live. Distances run from 250 through 4,000 m in 250 m steps. The budget is 10–120 bikes in tens. Buffers range from 1 to 12. Unknown fields fail validation. Returned moves have the form `[source_id, destination_id, bikes, metres]`. Replay counts are departures and arrivals. Live counts are available bikes and empty docks. Forecast omits raw counts to keep future observations out of the proposal.

The CSV contains numeric station IDs and server-derived measurements. Review is a user acknowledgement, not an authorization system. There is no authenticated identity, cross-user write state or durable sign-off history. A transaction with a real fleet system would require all three and a separate inventory reservation.

## Rebuild and verify

```bash
python -m relay.archive
python -c 'import gzip,pathlib; p=pathlib.Path("data/oslo.json"); assert p.read_bytes()==gzip.decompress(p.with_suffix(".json.gz").read_bytes())'
python -m relay.advisor
git diff --exit-code -- relay/neighbors.json
python -m unittest discover -s tests -v
```

The pinned CSV digest is `fa5320fa7553ebf819cf5a5435fd4325c800ff5e404fac12fca4cafd96e3e798`. The archive workflow downloads from the operator, caps the response at 256 MiB, validates each event and publishes aggregated station counts. The original import accepted 138,416 rows, rejected zero and assigned 138,658 endpoints to the two daily windows. If the publisher changes historical data, review the diff and rebuild the fixtures and metrics before replacing the snapshot.

## Operation and recovery

The container runs under UID 65532. It reads the bundled archive and serves same-origin assets and JSON. A bounded cache stores 48 historical plans. GBFS is read through a fixed host with a Client-Identifier and a 60-second cache. A failed request gets a 30-second cooldown. Computation slots are limited per process. Exports are generated in memory from a new check of the policy and current observation. There is no rider-level data in the public responses.

- **409** — The proposal changed or contains no moves. Refresh, review and request a fresh export.
- **422** — Check parameter spelling, ranges and grid increments.
- **503** — Retry after the cooldown. For feed issues check the operator status, timestamp, service flags and network. Keep replay available without presenting it as live.
- **Failed release** — Keep the previous known-good image serving. Verify health, the 54-bike replay, the 1,250 m advice result and CSV in a clean browser before promoting a replacement. Revert a bad release through a reviewed commit. No database migration is required.

Before a real fleet pilot, compare proposals to dispatch logs in shadow mode. Measure empty-station minutes, actual van kilometres, planned versus completed moves and manual rejection reasons. Use matched shifts for comparison. Add road routing, crew capacity, access controls, per-client throttling, persistent audit records, operational alerts and a service-level agreement before integrating dispatch.

## Design references

- [Oslo City Bike data contract](https://oslobysykkel.no/en/open-data/realtime)
- [GBFS specification](https://gbfs.mobilitydata.org/)
- [Google's minimum-cost flow overview](https://developers.google.com/optimization/flow/mincostflow). The solver in this repository is implemented in Python.
- [Oracle inventory rebalancing overview](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26b/faurp/overview-of-inventory-rebalancing.html)
