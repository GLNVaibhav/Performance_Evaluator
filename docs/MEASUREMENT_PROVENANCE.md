# Measurement provenance

The canonical TestPlan provides configured workload parameters. The approval record links its digest to the executed run. The renderer generates a script from the validated plan and resolved workload. Real k6 exports the raw summary. The parser requires usable finite measurements, and the threshold evaluator calculates the verdict. SQLite commits the result and terminal execution state together.

| Measurement | Authoritative evidence |
| --- | --- |
| HTTP requests | k6 http_reqs count |
| Average throughput | k6 http_reqs rate in requests per second |
| Error rate | k6 http_req_failed rate as a fraction |
| Failed requests | k6 failure count when available, otherwise the parser's rounded count |
| Latency | k6 http_req_duration percentiles, average and maximum in milliseconds |
| Endpoint and status measurements | Tagged k6 metrics where available |

The comparison manifest captures k6 binary, script and summary hashes, resolved methods, and measurement policy. Comparisons retain policy-versioned snapshots. Analysis records link structured claims to their evidence. Adaptive decisions use measured verdicts and exclude execution errors. The original measurements remain unchanged when new snapshots are created.

Configured VUs describe the requested load, average throughput describes observed request rate, and HTTP requests count individual requests. A PASS or FAIL expresses deterministic threshold evaluation. An observed campaign bracket applies only to its tested conditions. The manifest does not establish target build identity, network isolation, machine resource state or live provider behavior.
