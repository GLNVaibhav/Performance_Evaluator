# Resource benchmarks

Run `python deploy/measure_runtime.py` on the disposable Ubuntu verification stack after building the images and configuring an ephemeral operator as the existing workflow does. The runner records the Docker-served images, logical lengths of the SQLite and artifact trees, time from Compose start to healthy, and time spent stopping the stack. It collects three idle samples and continues collecting Docker CPU and memory statistics throughout the fixed-load, adaptive campaign and recovery stages. The interval is two seconds after a sample, plus collection latency. k6 process RSS and process-lifetime average CPU come from Linux process statistics while a process is visible.

Use the measured values as verification evidence for the exact workloads and runner. They cannot establish a minimum production capacity or predict sustained resource use. The extended workload stays at the existing 15-second container ceiling. The sequence contains discrete experiments.

Evidence status at instrumentation commit. Pending the Ubuntu container workflow.
