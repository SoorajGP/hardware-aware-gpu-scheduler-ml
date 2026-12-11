# Hardware-Aware GPU Workload Scheduling

## Background

I started this project with a fairly simple question: are we actually using GPUs as efficiently as we could?

GPU scheduling is often approached as a resource allocation problem, where the objective is to distribute jobs across available devices while minimizing waiting time and maximizing utilization. However, GPUs are not interchangeable computational resources. Different architectures, memory bandwidths, workload characteristics, power consumption, and interactions between concurrently running workloads can significantly influence performance.

Two workloads that perform well independently may not necessarily perform well together. Similarly, the fastest available GPU may not always be the most efficient choice for a particular workload.

I wanted to explore whether a scheduler could make better decisions by understanding some of these underlying hardware characteristics rather than relying solely on GPU availability.

Another aspect I wanted to investigate was the relationship between computational workloads and infrastructure constraints, particularly electricity demand, power consumption, and cooling requirements.

This project is an attempt to bring these considerations together into a single scheduling system.

## What the project does

The system estimates workload execution characteristics and uses them to determine where and when a GPU workload should be scheduled.

Instead of treating scheduling purely as a queue management problem, it considers:

- GPU-specific workload throughput
- Compatibility between concurrently executing workloads
- Estimated execution time
- Workload arrival times, deadlines, and priorities
- GPU availability and resource reservations
- Facility-level power constraints
- Regional electricity demand
- Estimated energy and water consumption
- Uncertainty in model predictions

The objective is to explore the trade-offs between computational performance, resource utilization, and infrastructure efficiency.

The current implementation provides a local operations console where workloads can be submitted, scheduling decisions can be examined, facility constraints can be modified, and different scheduling approaches can be compared.

## System architecture

```mermaid
flowchart TD
    A[Workload Submission] --> B[Workload Queue]
    C[Historical GPU Traces] --> F[Execution Time Estimation]
    D[GPU Performance Profiles] --> G[Workload Compatibility Estimation]
    E[Historical Electricity Demand] --> H[Day-Ahead Load Forecasting]

    B --> I[Scheduling Engine]
    F --> I
    G --> I
    H --> I

    J[Facility Constraints] --> I
    K[Local Hardware Profiles] --> I

    I --> L[Workload Placement]
    L --> M[Schedule Visualization]
    L --> N[Energy and Resource Estimation]
    L --> O[Experiment Evaluation]
```

The architecture separates data processing, predictive modelling, scheduling, and evaluation so that individual components can be modified without redesigning the entire system.

## Datasets

One of the challenges in developing this project was obtaining realistic GPU workload data before collecting measurements from our own hardware.

Rather than constructing an entirely synthetic training dataset, the initial implementation uses publicly available research datasets.

| Dataset | Purpose |
|---|---|
| Alibaba GPU Cluster Trace 2023 | Understanding production workload requests and estimating job residence time |
| Stanford Gavel | Understanding workload throughput across heterogeneous GPUs and concurrent workload compatibility |
| Southern Region Hourly Electricity Load | Modelling regional electricity demand and exploring demand-aware scheduling |

The included Alibaba dataset contains 8,152 pod records and 1,213 GPU-node inventory records.

The Gavel dataset provides standalone and available co-location throughput measurements for workload configurations across NVIDIA K80, P100, and V100 GPUs.

The electricity dataset contains an extracted series of 2,000 hourly observations.

These datasets originate from independent sources. Their combination is intended for counterfactual scheduling experiments rather than representing observations from a single operational data centre.

Dataset sources, licensing information, revision details, and checksums are maintained within the repository.

## Predictive modelling

The current implementation uses three estimation components.

### 1. Workload execution time estimation

Historical GPU workload records are used to estimate pod residence time based on resource requests and workload characteristics.

The estimator considers GPU count, fractional GPU requests, CPU requests, and quality-of-service categories.

I used a grouped median estimator with fallback groups as an interpretable starting point rather than immediately introducing a complex regression model.

An important limitation is that historical pod residence time includes scheduling and execution-related overhead and should not be interpreted as pure GPU computation time.

### 2. Concurrent workload performance estimation

This component investigates how GPU workloads influence each other's performance when sharing a device.

The model estimates throughput retention, representing the fraction of standalone performance retained during concurrent execution.

The scheduler uses conservative throughput estimates alongside published co-location measurements to determine whether a particular pairing is worth considering.

This is particularly interesting because two workloads with similar GPU utilization may still have very different resource contention behaviour.

The current model is restricted to supported configurations and hardware profiles. Performance relationships learned from data centre GPUs are not assumed to transfer directly to consumer laptop GPUs.

### 3. Regional electricity demand forecasting

A day-ahead forecasting component estimates hourly electricity demand using historical observations.

The current approach evaluates ridge regression against a preceding-day baseline using features such as:

- Previous-day demand
- Previous-week demand
- Hour-of-day periodicity
- Weekend indicators

The predicted demand is used as one of several scheduling considerations, rather than as the sole deciding factor.

All three estimation components use separate training, calibration, and testing partitions, with chronological or grouped splitting depending on the nature of the data.

## Scheduling approach

The scheduling engine divides a day into fifteen-minute intervals and evaluates eligible workload placements.

For each candidate placement, it considers hardware compatibility, predicted completion time, resource availability, facility constraints, and scheduling cost.

The scheduling objective incorporates energy consumption, regional demand pressure, and priority-weighted workload delay.

Priority ageing is also included to reduce the possibility of lower-priority workloads being indefinitely postponed.

The current scheduler is heuristic-based. It does not guarantee a globally optimal schedule.

I chose this approach because the initial goal was to develop an understandable and extensible scheduling system before investigating more computationally expensive optimization techniques.

## Application

The project includes a browser-based interface for interacting with the scheduling system.

The application provides:

- **Overview:** Current workload and scheduling summary.
- **Jobs:** Workload submission, configuration, deadlines, and priorities.
- **Schedule:** Visualization of workload placement across GPU devices.
- **Hardware:** Hardware profiles and imported benchmark measurements.
- **Experiments:** Scheduling comparisons and reproducible result exports.
- **Settings:** Facility constraints and scheduling parameters.

The interface is intended to make scheduling decisions easier to inspect rather than presenting the predictive models as an isolated machine learning demonstration.

## Hardware benchmarking

Public datasets are useful for establishing an initial implementation, but they cannot fully describe the behaviour of our available hardware.

The next stage of this project involves collecting measurements from NVIDIA RTX 3050 and RTX 4050 laptop GPUs.

The benchmarking module currently supports collecting information related to:

- Computational throughput
- CUDA execution time
- GPU memory utilization
- GPU activity
- Board power consumption
- GPU temperature
- Energy consumption

The benchmark runner uses PyTorch, synchronized CUDA timing, and NVIDIA Management Library (NVML) telemetry.

The collected measurements can be exported and imported into the scheduler as device-specific performance profiles.

This will allow us to investigate how scheduling decisions change when the system has access to measurements from actual local hardware.

Further work is required to characterize thermal behaviour, sustained performance, and concurrent workload interference on these devices.

## Technology stack

| Component | Technology |
|---|---|
| Backend | Python 3.12 |
| API | FastAPI |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| GPU benchmarking | PyTorch, CUDA |
| Hardware telemetry | NVIDIA Management Library |
| Predictive modelling | Statistical estimation and regression |
| Scheduling | Constraint-aware heuristic scheduling |
| Testing | Python unittest |

The application is designed to operate locally without requiring an external cloud service or an API key.

## Running the project

### Windows release

Extract the complete release archive and run:

```text
Start-Scheduler.cmd
```

The application will open at:

```text
http://127.0.0.1:8765
```

The bundled release includes the Python runtime, dependencies, public dataset extracts, and fitted model parameters.

A physical GPU is not required to run scheduling simulations.

### Running from source

Python 3.12 is recommended.

Install the dependencies:

```bash
python -m pip install -r requirements.txt
```

Start the application:

```bash
python service.py --open
```

Alternatively, run the dependency-free simulation interface:

```bash
python app.py --open
```

### Dataset verification and model training

```bash
python fetch_data.py --verify
python training.py
python pairing.py
```

### Running tests

```bash
python -m unittest discover -s tests -v
```

### Running GPU benchmarks

A CUDA-enabled PyTorch installation and `nvidia-ml-py` are required for physical hardware benchmarking.

Discover available devices:

```bash
python -m benchmarks.runner discover
```

Run an initial benchmark:

```bash
python -m benchmarks.runner run --suite smoke --device GPU-UUID
```

Collect standalone workload measurements:

```bash
python -m benchmarks.runner run --suite standalone --repetitions 5 --device GPU-UUID --mode AC-balanced
```

Export the measurements:

```bash
python -m benchmarks.runner export --output laptop-runs.json
```

The exported profiles can be imported through the Hardware section of the application.

## Evaluation

The system includes an experiment framework for comparing scheduling decisions under different workload and infrastructure conditions.

Evaluation considers:

- Workload completion and deadline satisfaction
- Scheduling delay
- Resource utilization
- Estimated energy consumption
- Facility constraint compliance
- Workload placement decisions
- Predictive model error and uncertainty coverage

A separate historical replay mechanism is provided to evaluate FIFO scheduling and conservative admission policies using historical workload arrivals.

Experiment results can be exported alongside model versions, dataset hashes, scheduling decisions, and configuration details to improve reproducibility.

The objective is not simply to demonstrate that the proposed scheduler performs better, but to understand the conditions under which hardware-aware scheduling is beneficial and the conditions under which it may offer little improvement.

## Current limitations

The project is currently a research prototype rather than a production GPU orchestration platform.

Some important limitations are:

- Public data centre GPU profiles do not directly represent consumer laptop GPUs.
- Energy and water consumption figures are partly based on assumed infrastructure parameters.
- The electricity demand and GPU workload datasets were collected independently.
- The scheduler does not guarantee globally optimal placement.
- Real-time distributed workload execution is not currently supported.
- Physical GPU thermal behaviour and workload interference require further experimental validation.
- Imported local GPU profiles currently support exclusive device placement rather than concurrent workload execution.

The scheduling simulator and physical hardware execution components are separate. A simulated scheduling decision does not automatically trigger execution on a GPU.

These limitations are important when interpreting the results, particularly when comparing simulated resource savings against actual hardware performance.

## Future work

- Collect and validate device-specific datasets using RTX 3050 and RTX 4050 GPUs.
- Characterize compute-bound and memory-bound workload behaviour.
- Investigate memory bandwidth and computational resource contention.
- Develop thermal-aware execution time and power prediction models.
- Experimentally evaluate concurrent workload pairing on local GPUs.
- Compare hardware-aware scheduling against conventional scheduling policies.
- Investigate multi-objective optimization for workload placement.
- Study how prediction uncertainty affects scheduling reliability.
- Extend the system towards real-time telemetry-driven workload orchestration.

## Reflections

What interests me most about this project is that scheduling decisions cannot be made effectively by looking at a single metric.

Higher GPU utilization does not necessarily mean higher useful computational throughput. Running more workloads concurrently may introduce enough interference to reduce overall efficiency. Similarly, minimizing execution time, minimizing energy consumption, and meeting workload deadlines can lead to conflicting decisions.

Developing this system has also made me more aware of the distinction between a machine learning model that performs well on historical data and an engineering system that must make reliable decisions using incomplete information.

There is still a considerable amount of experimental work remaining, particularly on physical hardware. I see the current implementation as a foundation for investigating these problems rather than a final solution to GPU scheduling.

## References

- Weng et al. *Beware of Fragmentation: Scheduling GPU-Sharing Workloads with Fragmentation Gradient Descent.* USENIX ATC, 2023.
- Narayanan et al. *Heterogeneity-Aware Cluster Scheduling Policies for Deep Learning Workloads.* OSDI, 2020.
- Alibaba GPU Cluster Trace 2023.
- Stanford Gavel workload performance profiles.
- Grid-Sentinel — India Power Grid historical electricity demand data.
- NVIDIA Management Library documentation.
- PyTorch CUDA documentation.

---

An ongoing exploration of hardware-aware scheduling, machine learning, and resource-efficient computational systems.