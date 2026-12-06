# Resource benchmarks

Run `python deploy/measure_runtime.py` on the disposable Ubuntu verification stack after building the images and configuring an ephemeral operator as the existing workflow does. The runner records the Docker-served images, logical lengths of the SQLite and artifact trees, time from Compose start to healthy, and time spent stopping the stack. It collects three idle samples and continues collecting Docker CPU and memory statistics throughout the fixed-load, adaptive campaign and recovery stages. The interval is two seconds after a sample, plus collection latency. k6 process RSS and process-lifetime average CPU come from Linux process statistics while a process is visible.

Use the measured values as verification evidence for the exact workloads and runner. They cannot establish a minimum production capacity or predict sustained resource use. The extended workload stays at the existing 15-second container ceiling. The sequence contains discrete experiments.

## First observed run

The Ubuntu 24.04 GitHub-hosted Linux runner reported four logical CPUs and
16,367,500 kB of host memory. Compose limits were 1.5 CPUs and 1.5 GiB for the
backend, 0.5 CPU and 512 MiB for the demo, and 0.25 CPU and 128 MiB for
the frontend.

| Observation | Measured value |
|---|---:|
| Compose startup until healthy | 18.131 s |
| Compose stop | 0.638 s |
| First idle backend | 67.54 MiB at 0.07% Docker CPU |
| First idle demo | 39.8 MiB at 0.08% Docker CPU |
| First idle frontend | 5.383 MiB at 0.00% Docker CPU |
| First adaptive sample, backend | 89.28 MiB at 17.65% Docker CPU |
| First extended-load sample, backend | 90.71 MiB at 3.14% Docker CPU |
| SQLite volume growth, logical bytes | 45,056 |
| Artifact volume growth, logical bytes | 263,034 |
| Built image sizes, backend / frontend / demo | 242,392,930 / 60,623,283 / 152,475,305 bytes |

The first run collected 30 container samples without collection errors.
Its host process sampler produced no k6 observations. The next candidate
collects process statistics directly in the backend container. Retain the
tested resource caps as the initial allocation until repeated measurements
establish useful headroom at the intended workload.

[First resource sample series](evidence/phase6/workflow-47609890307-resources.json) · [Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47609890307)

The refreshed k6 2.4.0 container run recorded 28 container samples and
22 k6 process observations. The largest observed k6 RSS was 42,596 KiB,
and the largest observed process-lifetime CPU average was 5.556% of a core.
Startup to healthy was 17.231 s and stop took 0.585 s. Logical database and
artifact volume growth were 45,056 and 253,633 bytes, respectively.

[Refreshed Ubuntu run](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47610492285)
