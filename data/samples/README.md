# Sample Log Files

Ten logs to try LogReducer on. We made all of them, so they carry the same licence as the code.

Each one follows an invented incident in the line format its software really writes. They are messy on purpose: retry storms, stack traces, lines out of order, a clock that jumps back, a line cut short by a power failure. Hosts, people and addresses are invented.

## Files

- `android_logcat.log` (Android logcat): A map app crashes four times on a train with patchy network, then stops responding.
- `apache_access.log` (Apache access log): A bad deploy breaks the checkout. A scanner and a scraper arrive too.
- `hdfs_system.log` (Hadoop HDFS): A rack switch dies, 8 nodes drop out and their blocks are copied back.
- `hpc_cluster.log` (Slurm, Lustre and kernel syslog): One node's memory fails, then the shared file system hangs.
- `linux_system.log` (Linux syslog): A log partition fills, the OOM killer runs and the server loses power. It boots with a slow clock.
- `openstack_nova.log` (OpenStack Nova): The message queue drops, then the hypervisors run out of room.
- `postgres_server.log` (PostgreSQL): A migration holds a table lock until connections run out. Deadlocks follow.
- `proxy_client.log` (Desktop proxy client): A supplier's certificate expires. One program calls the same address every minute.
- `spark_application.log` (Apache Spark driver): Two oversized partitions, then an executor is killed and a stage runs again.
- `zookeeper_cluster.log` (Apache ZooKeeper): A five-node cluster loses its leader twice.

## Regenerating

`generate.py` writes all ten from fixed seeds, so the output is the same every time. Edit the generator, never a log, then run:

```bash
python data/samples/generate.py
```

## Usage

```bash
# Pattern extraction (default mode)
logreducer data/samples/apache_access.log

# Anomaly detection
logreducer data/samples/postgres_server.log --mode anomaly

# Temporal grouping
logreducer data/samples/openstack_nova.log --mode temporal
```

```python
import time
from logreducer import LogReducer

for path in ("apache_access", "hdfs_system", "spark_application"):
    start = time.time()
    result = LogReducer(level="enhanced").process_file(
        f"data/samples/{path}.log", return_metadata=True
    )
    pct = result["stats"]["reduction_percent"]
    print(f"{path}: {pct:.1f}% reduction in {time.time() - start:.2f}s")
```
