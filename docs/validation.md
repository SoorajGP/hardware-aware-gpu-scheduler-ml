# Validation record

The supported release target is a single-user Windows x64 desktop, historical simulation mode. Public datasets and pretrained JSON artifacts are included. Dataset ingestion and model retraining ran on CPU.

| Requirement | Implementation and verification |
|---|---|
| Offline launch and persistence | Local FastAPI service, browser console and SQLite. Verified HTTP startup, job creation, policy comparison and export with a real headless Chrome session. |
| Public data | 8,152 Alibaba pod rows, 1,213 node rows, 2,000 southern-region demand hours and 78 Gavel single-device configurations. Four canonical dataset checksums verified by fetch_data.py --verify. |
| Trace-duration model | 185 eligible successful GPU pods. Three rows fall outside the purged train/calibration/test sets. Split 117 / 31 / 34. Held-out MAE 2,475 s, compared with 2,560 s for the global training median. One-sided calibrated upper bound covered 34/34 test jobs. Its large offset reflects high uncertainty. |
| Grid-demand model | Split 1,200 / 312 / 320 valid lagged hours. Ridge test MAE 1,024 MW; previous-day baseline 1,316 MW. Nominal 90% band test coverage 94.1%. The UI displays a complete historical day, 24 March 2019. |
| Co-location model | Split 1,253 / 237 / 391 ordered profile records, grouped by unordered workload configuration pair. Test MAE 0.0823 in throughput-retention units versus 0.1418 for the global median. One-sided coverage 92.1%. Multiple rows can represent related device or orientation measurements; these are not independent laptop runs. |
| Resource constraints | Tests check time bounds, unique decisions, atomic paired starts, exclusive occupancy, both edges of power ramps, peak facility and water limits, and integrated power/water accounting. |
| Replay | Deterministic event-based FIFO on eight exclusive devices. Checks release and multi-device requirements. Measured residence times drive completion after the policy admits a job. |
| Local measurements | Tested import/placement with a labeled test fixture in a temporary database. CUDA runner, actual thermal response, board energy and laptop throughput remain unverified on physical devices. |
| Data access | Simulation runs entirely from the bundle. Python fetch adapter uses immutable Git blob IDs for future online reconstruction. External URLs in the fetch adapter were not exercised from the offline launch environment. |
| Browser workflow | Eight routes, submitting a job, comparing policies and downloading the saved experiment validated in headless Chrome. Local server tests cover invalid requests and foreign-origin writes. |

## Reference run

The default joint policy placed 6/6 scenario jobs. It estimated 0.39825 kW peak, 2.673 kWh facility energy and 1.980 L direct cooling water. Earliest finish placed 6/6 with an estimated 0.66825 kW peak and 2.663 kWh facility energy. The lower peak in this example costs slightly more energy. Both trace policies completed the same 34/34 held-out jobs within their assumed 12-hour deadlines. See reference-experiment.json for the exact inputs and decisions. These are scenario results, not savings measured at a facility.

## Differences from the master specification

* This distribution uses SQLite, FastAPI, a dependency-free browser frontend and a rolling greedy scheduler. CP-SAT optimality, PostgreSQL, React, Docker Compose, multi-user access control, background task cancellation and enterprise deployment are outside the tested build.
* It provides four placement policies, two trace admission policies and five sensitivity cases. It does not evaluate all eight requested research policies or compute confidence intervals across independent facilities.
* Main-memory requests and GPU counts are preserved in the trace. Profiled reference jobs use the published feasible configuration/device combinations. The planner does not predict general-purpose VRAM occupancy, enforce topology for distributed training, or infer new GPU SKUs.
* Independent sources are combined only in a labeled scenario. Historical grid load is real, facility estimates use fixed PUE/WUE. Weather-conditioned cooling, measured facility power, calibrated thermal dynamics and optimization over power caps require additional data.
* The native runner covers standalone matrix and copy workloads. Concurrent local benchmarks and full neural-network benchmark suites remain pending. Local devices stay exclusive after import. Real execution requires an explicit manual invocation and a matching device UUID.
* Model evaluation is limited to the documented hardware and dates. Performance on RTX 3050/4050, current Indian demand and institutional deployment have not been validated.

## Repeat the checks

    python fetch_data.py --verify
    python training.py
    python pairing.py
    python -m unittest discover -s tests -v
    node tests/browser.mjs

The browser test requires Node 22+ with WebSocket support, Chrome, and a Python environment containing the pinned API dependencies. PYTHON and CHROME environment variables can select executables. The test uses a fresh temporary profile and database. Use build.py to recreate the portable release.
