# RustiFlow Troubleshooting & Operations Guide

**Last Updated**: 2026-04-19  
**Target Audience**: Operations, DevOps, and Advanced Users  
**Estimated Reading Time**: 25-35 minutes

## Table of Contents

1. [Quick Diagnostics](#quick-diagnostics)
2. [Common Errors & Solutions](#common-errors--solutions)
3. [Performance Tuning](#performance-tuning)
4. [Deployment Topologies](#deployment-topologies)
5. [Monitoring & Observability](#monitoring--observability)
6. [Debugging Strategies](#debugging-strategies)
7. [System Limits & Configuration](#system-limits--configuration)
8. [Disaster Recovery](#disaster-recovery)
9. [Operations Checklist](#operations-checklist)

---

## Quick Diagnostics

### 1. Health Check Script

```bash
#!/bin/bash
# rustiflow-health-check.sh

echo "=== RustiFlow Health Check ==="

# Check binary
echo -n "Binary available: "
if [ -x "$(command -v rustiflow)" ]; then
    echo "✓"
    rustiflow --version
else
    echo "✗ (not found or not executable)"
fi

# Check dependencies
echo -n "libpcap installed: "
if ldconfig -p | grep libpcap > /dev/null; then
    echo "✓"
else
    echo "✗"
fi

# Check eBPF support
echo -n "eBPF support: "
if [ -f /sys/kernel/debug/tracing/kprobe_events ]; then
    echo "✓"
else
    echo "✗ (check kernel version >= 5.8)"
fi

# Check permissions
echo -n "CAP_SYS_ADMIN (for eBPF): "
if [ "$EUID" -eq 0 ]; then
    echo "✓ (running as root)"
else
    echo "⚠ (requires root for real-time capture)"
fi

# Check network interfaces
echo "Available network interfaces:"
ip link show | grep "^[0-9]:" | awk '{print "  " $2}'

echo "=== Diagnostics Complete ==="
```

**Run it**:
```bash
chmod +x rustiflow-health-check.sh
./rustiflow-health-check.sh
```

### 2. Verify Installation

```bash
# Check version
rustiflow --version
# Output: rustiflow 0.1.0

# Check available feature sets
rustiflow help realtime 2>&1 | grep -A 10 "Possible values"

# Check available output formats
rustiflow help realtime 2>&1 | grep -A 5 "output <OUTPUT>"

# Dry-run with PCAP (no permissions needed)
rustiflow pcap /dev/null -f basic -o print 2>&1 | head -5
```

### 3. Check System Resources

```bash
# CPU cores available
nproc
# Output: 16

# RAM available
free -h
# Output: Mem: 31Gi used 8Gi avail 23Gi

# Disk space
df -h / /tmp
# Output: /tmp: 50Gi free (adequate for PCAP files)

# Network interfaces
ethtool -i eth0 2>/dev/null | grep driver
# Output: driver: ixgbe (Intel NIC - good for eBPF)

# Check XDP support (needed for real-time)
ethtool -k eth0 2>/dev/null | grep xdp
# Output: xdp: on (supports XDP)
```

---

## Common Errors & Solutions

### Error Category 1: Installation & Build

#### **Error**: "libpcap-dev not installed"

```
error: linker `cc` not found ... libpcap
```

**Solution**:
```bash
# Ubuntu/Debian
sudo apt install libpcap-dev

# macOS
brew install libpcap

# RHEL/CentOS
sudo yum install libpcap-devel

# Verify
libpcap-config --version
```

---

#### **Error**: "eBPF linker not found"

```
error: could not find native static library for: bpf
```

**Solution**:
```bash
# Install bpf-linker
cargo install bpf-linker

# Verify
which bpf-linker
# Output: /home/user/.cargo/bin/bpf-linker

# Make sure Rust toolchain is correct
rustup toolchain list | grep nightly
rustup component list --toolchain=nightly | grep rust-src
```

---

#### **Error**: "Rust version mismatch"

```
error: failed to parse manifest at `Cargo.toml`
```

**Solution**:
```bash
# Update Rust
rustup update stable
rustup update nightly --component rust-src

# Verify versions
rustc --version  # Should be recent stable
cargo +nightly --version

# Rebuild
cargo clean
cargo build --release
```

---

### Error Category 2: Runtime Permissions

#### **Error**: "Permission denied" when running real-time capture

```
Error: Failed to attach eBPF program: Permission denied (os error 13)
```

**Solution**:
```bash
# Option 1: Run with sudo (recommended for testing)
sudo ./target/release/rustiflow realtime eth0

# Option 2: Grant CAP_SYS_ADMIN capability (production)
sudo setcap cap_sys_admin+ep ./target/release/rustiflow
./target/release/rustiflow realtime eth0

# Option 3: Verify interface support
sudo ip link show | grep -i "xdp\|bpf"
ethtool -k eth0 2>/dev/null | grep -i "xdp\|bpf"
```

---

#### **Error**: "Network interface not found"

```
Error: No such device (os error 19)
```

**Solution**:
```bash
# List all interfaces
ip link show

# Try alternative interface
sudo rustiflow realtime enp5s0  # Intel NIC naming
sudo rustiflow realtime wlo1    # WiFi interface
sudo rustiflow realtime docker0 # Docker bridge (for testing)

# For Docker containers
docker run --rm --network host rustiflow realtime eth0
```

---

### Error Category 3: Data & File I/O

#### **Error**: "PCAP file not found"

```
Error: No such file or directory (os error 2)
```

**Solution**:
```bash
# Verify file exists
ls -lh /path/to/file.pcap

# Check permissions
stat /path/to/file.pcap
# Ensure you have read permission

# Try absolute path
rustiflow pcap /home/user/captures/traffic.pcap

# Check available PCAP files
find ~ -name "*.pcap" -o -name "*.pcapng" 2>/dev/null
```

---

#### **Error**: "CSV file cannot be written"

```
Error: Failed to open output file: Permission denied
```

**Solution**:
```bash
# Verify output directory exists and is writable
mkdir -p ~/results
ls -ld ~/results
# Output should show: drwxr-xr-x user user ...

# Try with explicit path
rustiflow pcap input.pcap -o csv --export-path ~/results/output.csv

# Check disk space
df -h ~/
# Output: /home 50G free (plenty of space)
```

---

### Error Category 4: Feature Extraction

#### **Error**: "Feature count mismatch"

```
Error: Expected 83 features for CIC, got 82
```

**Solution**:
```bash
# Verify feature set implementation
grep -n "fn feature_names" rustiflow/src/flows/cic_flow.rs

# Check actual feature count in output
rustiflow pcap test.pcap -f cic -o print | head -1 | tr ',' '\n' | wc -l

# If mismatch, check for missing features:
# 1. Review recent code changes
# 2. Look for conditional feature inclusion
# 3. Check features/mod.rs for disabled calculators
```

---

### Error Category 5: Performance & Resource Issues

#### **Error**: "Out of memory (OOM)"

```
Killed
# (Kernel OOM killer engaged)
```

**Root Causes**:
- Too many active flows
- Large PCAP file, small buffer
- Memory leak in feature extraction

**Solution**:
```bash
# Reduce active timeout (expire flows sooner)
rustiflow realtime eth0 --active-timeout 600 -f basic

# Increase thread count (distribute load)
rustiflow realtime eth0 --threads 16

# Monitor memory usage
while true; do
    ps aux | grep rustiflow | grep -v grep | awk '{print $6}'
    sleep 1
done

# For PCAP: use smaller chunks
split -n 10 huge.pcap chunk_
for f in chunk_*; do
    rustiflow pcap $f -o csv --export-path results/$f.csv
    rm $f
done
```

---

#### **Error**: "Low throughput (<1M pps)"

**Potential causes**:
- Single-threaded processing
- Network contention
- Slow storage backend

**Solution**:
```bash
# Increase thread count
rustiflow realtime eth0 --threads 8  # Default is CPU count

# Use faster output (avoid disk I/O)
rustiflow realtime eth0 -o print | tee results.txt  # Buffer in memory first

# Check system load
top -b -n 1 | head -15
# Look for CPU usage, free memory, I/O wait

# Verify NIC driver supports eBPF
ethtool -i eth0 | grep driver
# Good drivers: ixgbe (Intel), mlx5 (Mellanox)
# Consider: bnxt, qede

# Use lightweight feature set
rustiflow realtime eth0 -f basic  # 12 features vs 83 for CIC
```

---

### Error Category 6: Integration Issues

#### **Error**: "Argus connection refused"

```
Error: Connection refused (os error 111)
```

**Solution**:
```bash
# Verify Argus server is running
ps aux | grep argus | grep -v grep

# Start Argus server
sudo argus -i eth0 -w argus.data

# Check network connectivity
nc -zv localhost 561  # Default Argus port

# Verify RustiFlow is configured for correct Argus endpoint
# In config file or command line:
--argus-host 127.0.0.1 --argus-port 561
```

---

#### **Error**: "IDS pipeline timeout"

```
Error: Timeout waiting for results (exceeded 30s)
```

**Solution**:
```bash
# Check if RustiFlow is producing data
rustiflow realtime eth0 -f cic -o print | head -20

# Verify IDS pipeline is listening
ss -tlnp | grep 5555  # Default ZMQ port

# Increase timeout in pipeline config
# ids-tesis/src/config.py:
# RESULT_TIMEOUT = 60  # Increase from 30

# Check for network issues
ping -c 3 127.0.0.1
netstat -tlnp | grep LISTEN
```

---

## Performance Tuning

### Throughput Optimization

**Goal**: Maximize packets processed per second

```bash
# Benchmark: Baseline (1 thread, basic features)
rustiflow pcap traffic.pcap -f basic --threads 1 -o print 2>&1 | \
  tail -1  # Shows total packets & duration

# Optimization 1: Use more threads (usually linear up to ~16)
rustiflow pcap traffic.pcap -f basic --threads 8 -o print

# Optimization 2: Use simpler feature set
rustiflow pcap traffic.pcap -f basic -o print   # 12 features
rustiflow pcap traffic.pcap -f cidds -o print   # 10 features

# Optimization 3: Disable unnecessary output
rustiflow pcap traffic.pcap -f basic -o print > /dev/null  # Avoid disk I/O

# Optimization 4: Increase timeout check interval
rustiflow pcap traffic.pcap -f basic --expiration-check-interval 300

# Expected improvement: 2-8x throughput increase
```

### Latency Optimization

**Goal**: Minimize time from packet arrival to feature export

```bash
# Enable early export for sub-second flow latency
rustiflow realtime eth0 -f basic --early-export 1 -o print

# Use faster output method (memory > network > disk)
# 1. Console (print): ~1μs per flow
# 2. Network (ZMQ): ~10-50μs per flow
# 3. Disk (CSV): ~100-500μs per flow

# Reduce active timeout to expire flows faster
rustiflow realtime eth0 --active-timeout 60  # Expire after 1 min
```

### Memory Optimization

**Goal**: Reduce memory footprint for embedded deployments

```bash
# Monitor memory usage
/usr/bin/time -v ./target/release/rustiflow pcap traffic.pcap

# Strategies to reduce memory:

# 1. Reduce active flow timeout (fewer flows in memory)
rustiflow realtime eth0 --active-timeout 600  # 10 min (default 1 hour)

# 2. Use simpler feature set (less per-flow data)
rustiflow realtime eth0 -f basic  # ~500B/flow vs ~2KB for RustiFlow

# 3. Single-thread processing (no thread pool overhead)
rustiflow realtime eth0 --threads 1

# Expected memory usage:
# • 10K flows + 8 threads: ~50-100MB
# • 100K flows + 8 threads: ~200-500MB
# • 1M flows + 8 threads: ~2-5GB
```

### I/O Optimization

**Goal**: Maximize file I/O performance for large PCAP processing

```bash
# Use local SSD instead of network storage
rustiflow pcap /mnt/ssd/traffic.pcap -o csv --export-path /mnt/ssd/output.csv

# Pre-allocate output file (avoids dynamic allocation)
# Create empty file: touch output.csv
# Or use: fallocate -l 100G output.csv

# Use buffered output
rustiflow pcap traffic.pcap -o csv --export-path output.csv > /tmp/buffer

# Profile I/O
iotop -b -n 1 -o
```

---

## Deployment Topologies

### Topology 1: Single Machine (Development)

```
┌─────────────────────────────────────┐
│ Development Workstation             │
│                                     │
│ ┌─────────────────────────────────┐ │
│ │ Real-time Capture               │ │
│ │ eth0 ─► rustiflow ─► CSV/Console│ │
│ └─────────────────────────────────┘ │
│           OR                         │
│ ┌─────────────────────────────────┐ │
│ │ Offline PCAP Processing         │ │
│ │ file.pcap ─► rustiflow ─► CSV   │ │
│ └─────────────────────────────────┘ │
└─────────────────────────────────────┘
```

**Setup**:
```bash
# Install locally
sudo apt install libpcap-dev
cargo build --release

# Run
./target/release/rustiflow realtime eth0 -f cic -o csv --export-path output.csv
```

**Pros**: Simple, fast iteration, full control  
**Cons**: Tied to workstation, not scalable

---

### Topology 2: Docker Container (Testing/CI)

```
┌──────────────────────────────────────┐
│ Docker Container                     │
│ (rustiflow:latest)                   │
├──────────────────────────────────────┤
│ FROM rust:latest                     │
│ RUN apt install libpcap-dev          │
│ COPY rustiflow /app/                 │
│ ENTRYPOINT ["/app/rustiflow"]        │
└────────────┬───────────────────────┘
             │
    ┌────────┴────────┐
    ▼                 ▼
┌─────────┐     ┌──────────┐
│ Volume  │     │ Network  │
│ Mounts  │     │ Host     │
└─────────┘     └──────────┘
```

**Build**:
```bash
# In RustiFlow/
docker build -t rustiflow:latest .

# Run offline
docker run --rm \
  -v $(pwd)/data:/data \
  rustiflow:latest \
  pcap /data/traffic.pcap -f cic -o csv --export-path /data/output.csv

# Run real-time (requires --network host)
docker run --rm --privileged --network host \
  rustiflow:latest \
  realtime eth0 -f basic -o print
```

**Pros**: Consistent environment, CI/CD friendly, reproducible  
**Cons**: Overhead, network mode requires special setup

---

### Topology 3: Kubernetes Deployment (Production)

```
┌────────────────────────────────────┐
│ Kubernetes Cluster                 │
├────────────────────────────────────┤
│                                    │
│  Pod 1: rustiflow (eth0)           │
│  Pod 2: rustiflow (eth1)           │
│  Pod N: rustiflow (ethN)           │
│          │       │       │         │
│          └───┬───┴───┬───┘         │
│              ▼       ▼             │
│          Collector Pod (Argus)    │
│              │                    │
│              ▼                    │
│          Persistent Storage       │
│          (NFS/S3)                │
│                                    │
└────────────────────────────────────┘
```

**Manifest** (`k8s-deployment.yaml`):
```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: rustiflow
spec:
  selector:
    matchLabels:
      app: rustiflow
  template:
    metadata:
      labels:
        app: rustiflow
    spec:
      hostNetwork: true
      containers:
      - name: rustiflow
        image: rustiflow:latest
        securityContext:
          privileged: true
        args:
          - "realtime"
          - "eth0"
          - "-f"
          - "cic"
          - "-o"
          - "zmq"
          - "--export-path"
          - "tcp://collector:5555"
        resources:
          limits:
            memory: "512Mi"
            cpu: "1"
```

**Deploy**:
```bash
kubectl apply -f k8s-deployment.yaml
kubectl get pods -l app=rustiflow
kubectl logs -l app=rustiflow -f
```

**Pros**: Auto-scaling, high availability, managed infrastructure  
**Cons**: Complex setup, requires Kubernetes, networking overhead

---

### Topology 4: Virtual Machine (Isolated Testing)

```
┌──────────────────────────────┐
│ Host Machine                 │
├──────────────────────────────┤
│ ┌────────────────────────────┐
│ │ Vagrant VM (veth testbed)  │
│ │                            │
│ │ veth0 ─► rustiflow ─► CSV  │
│ └────────────────────────────┘
│           │
│           ▼ (traffic replay)
│      tcpreplay / iperf
└──────────────────────────────┘
```

**Setup**:
```bash
# Create Vagrant file
vagrant init ubuntu/focal64

# Configure VM
Vagrant.configure("2") do |config|
  config.vm.box = "ubuntu/focal64"
  config.vm.network :private_network, ip: "192.168.50.2"
  config.vm.synced_folder ".", "/workspace"
end

# Start VM
vagrant up
vagrant ssh

# Inside VM:
cd /workspace/RustiFlow
cargo build --release

# Create veth for traffic generation
sudo ip link add veth0 type veth peer name veth1
sudo ip link set veth0 up
sudo ip link set veth1 up

# On terminal 1: Start capture
sudo ./target/release/rustiflow realtime veth0 -f cic -o print

# On terminal 2: Generate traffic
sudo tcpreplay -i veth1 traffic.pcap
```

**Pros**: Isolated environment, reproducible, good for testing  
**Cons**: Some overhead, testing only

---

### Topology 5: LXD Container (Lightweight Virtualization)

```
┌──────────────────────────────┐
│ Host Machine                 │
├──────────────────────────────┤
│ ┌────────────────────────────┐
│ │ LXD Container (rustiflow)  │
│ │                            │
│ │ eth0 ─► rustiflow ─► CSV   │
│ └────────────────────────────┘
│   ▲
│   │ (shared network)
│   ▼
│ Bridge br0
└──────────────────────────────┘
```

**Setup**:
```bash
# Install LXD
sudo apt install lxd

# Create profile
lxc profile create rustiflow
lxc profile edit rustiflow
# Add:
# devices:
#   eth0:
#     nictype: macvlan
#     parent: eth0

# Launch container
lxc launch ubuntu:focal rustiflow -p rustiflow

# Enter container
lxc exec rustiflow bash

# Inside container:
sudo apt install libpcap-dev
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# ... build and run rustiflow
```

**Pros**: Lightweight, near-native performance, shared kernel  
**Cons**: Linux-only, fewer isolation guarantees than VM

---

## Monitoring & Observability

### 1. Real-time Monitoring Dashboard

```bash
#!/bin/bash
# monitor.sh - Simple monitoring script

watch -n 1 'echo "=== RustiFlow Monitor ===" && \
             ps aux | grep rustiflow | grep -v grep | \
             awk "{print \"PID: \" \$2, \"CPU: \" \$3\"%\", \"MEM: \" \$6\"KB\"}" && \
             echo "---" && \
             ss -tlnp | grep rustiflow && \
             echo "---" && \
             free -h | head -2'
```

**Run it**:
```bash
chmod +x monitor.sh
./monitor.sh
```

---

### 2. Log Aggregation

**With systemd (journald)**:
```bash
# Run rustiflow as systemd service
sudo tee /etc/systemd/system/rustiflow.service > /dev/null << EOF
[Unit]
Description=RustiFlow Network Monitoring
After=network.target

[Service]
Type=simple
User=rustiflow
ExecStart=/usr/local/bin/rustiflow realtime eth0 -f cic -o csv --export-path /var/log/rustiflow/output.csv
Restart=on-failure
RestartSec=10
Environment="RUST_LOG=info"

[Install]
WantedBy=multi-user.target
EOF

# Start service
sudo systemctl daemon-reload
sudo systemctl start rustiflow
sudo systemctl enable rustiflow

# View logs
journalctl -u rustiflow -f
```

**With ELK Stack**:
```bash
# Pipe logs to filebeat → Elasticsearch → Kibana
RUST_LOG=info rustiflow realtime eth0 2>&1 | \
  sed 's/^/{"timestamp":"'$(date -u +%s)'"} /' | \
  jq . | \
  filebeat -
```

---

### 3. Metrics Export

```bash
# Prometheus metrics endpoint
# Create custom metrics collector:

#!/bin/bash
# prometheus-metrics.sh

while true; do
  echo "# HELP rustiflow_packets_processed Total packets processed"
  echo "# TYPE rustiflow_packets_processed counter"
  ps aux | grep rustiflow | awk '{print "rustiflow_memory_bytes{pid=\"'$2'\"} " $6 * 1024}'
  sleep 1
done | nc -l 9090
```

---

### 4. Alerting Rules

**Example alerts** (Prometheus AlertManager):
```yaml
groups:
- name: rustiflow
  rules:
  - alert: RustiFlowHighMemory
    expr: process_resident_memory_bytes{job="rustiflow"} > 5e9  # 5GB
    for: 5m
    annotations:
      summary: "RustiFlow using {{ $value | humanize }}B memory"

  - alert: RustiFlowHighCPU
    expr: rate(process_cpu_seconds_total{job="rustiflow"}[5m]) > 0.8
    annotations:
      summary: "RustiFlow CPU > 80%"

  - alert: RustiFlowDown
    expr: up{job="rustiflow"} == 0
    for: 1m
    annotations:
      summary: "RustiFlow instance is down"
```

---

## Debugging Strategies

### Strategy 1: Binary Search Approach

**When**: Feature combination causes issues

```
1. Reproduce with single feature set
   rustiflow pcap traffic.pcap -f basic
   
2. If fails, try simpler set
   rustiflow pcap traffic.pcap -f cidds
   
3. If passes, narrow down problematic feature set
   Try: basic → cidds → nfstream → cic → rustiflow
   
4. Isolate specific feature calculator
   Edit rustiflow/src/flows/cic_flow.rs
   Comment out features one by one
```

---

### Strategy 2: Strace for System Call Tracing

```bash
# Trace all system calls
strace -e trace=all ./target/release/rustiflow pcap input.pcap 2>&1 | head -50

# Trace file operations
strace -e open,openat,read,write,mmap ./target/release/rustiflow pcap input.pcap

# Find where it hangs
strace -f -e trace=all ./target/release/rustiflow realtime eth0 &
# Ctrl+C and check last syscall
```

---

### Strategy 3: Ltrace for Library Call Tracing

```bash
# Trace libc function calls
ltrace ./target/release/rustiflow pcap input.pcap 2>&1 | tail -50

# Focus on libpcap calls
ltrace -e 'pcap*' ./target/release/rustiflow pcap input.pcap
```

---

### Strategy 4: Core Dump Analysis

```bash
# Enable core dumps
ulimit -c unlimited

# Run to collect core dump
./target/release/rustiflow pcap input.pcap
# If it crashes, generates core file

# Analyze with gdb
gdb ./target/release/rustiflow core
(gdb) backtrace
(gdb) frame 0
(gdb) print variable_name
(gdb) info locals
```

---

## System Limits & Configuration

### Kernel Parameters

```bash
# Check current limits
sysctl -a | grep net.core

# Increase for high-speed capture
sudo sysctl -w net.core.rmem_max=134217728
sudo sysctl -w net.core.wmem_max=134217728
sudo sysctl -w net.core.rmem_default=134217728

# Make persistent
echo "net.core.rmem_max = 134217728" | sudo tee -a /etc/sysctl.conf
sudo sysctl -p
```

### File Descriptor Limits

```bash
# Check limits
ulimit -n

# Increase for many concurrent flows
ulimit -n 1000000

# Make persistent (add to ~/.bashrc or /etc/security/limits.conf)
echo "* soft nofile 1000000" | sudo tee -a /etc/security/limits.conf
echo "* hard nofile 1000000" | sudo tee -a /etc/security/limits.conf
```

### CPU Scheduling

```bash
# Pin rustiflow to specific CPUs (NUMA systems)
numactl --cpunodebind=0,1 ./target/release/rustiflow realtime eth0

# Set process priority
nice -n -10 ./target/release/rustiflow pcap traffic.pcap

# Set CPU affinity
taskset -c 0-7 ./target/release/rustiflow realtime eth0
```

---

## Disaster Recovery

### Scenario 1: Out of Disk Space

```bash
# Check disk usage
df -h

# Find large files
du -sh /* | sort -rh | head -10

# Clean old capture files
rm -rf /var/log/rustiflow/*.pcap.gz

# Rotate logs
sudo logrotate -f /etc/logrotate.d/rustiflow
```

### Scenario 2: Memory Leak

```bash
# Monitor memory growth over time
watch -n 5 'ps aux | grep rustiflow | grep -v grep | awk "{print \$6}"'

# Capture memory profile
valgrind --leak-check=full ./target/release/rustiflow pcap traffic.pcap 2>&1 | grep -A 10 "LEAK"

# Report issue with details
# Include: memory graph, feature set, input file size, command line args
```

### Scenario 3: Hung Process

```bash
# Find stuck process
ps aux | grep rustiflow

# Send debug signal (if available)
kill -USR1 $PID  # May trigger debug output

# Force kill (last resort)
kill -9 $PID

# Check for zombie processes
ps aux | grep Z | grep rustiflow
# If found, kill parent: kill -9 $PPID
```

### Scenario 4: Corrupted Output File

```bash
# Validate CSV format
head -1 output.csv | tr ',' '\n' | wc -l  # Should match feature count

# Check for truncation
tail -1 output.csv | tr ',' '\n' | wc -l

# Try recovering from partial output
# 1. Stop rustiflow
# 2. Backup corrupted file: cp output.csv output.csv.bak
# 3. Reprocess input: rustiflow pcap input.pcap -o csv --export-path output.csv
```

---

## Operations Checklist

### Pre-Deployment Checklist

- [ ] Build passes: `cargo build --release`
- [ ] Tests pass: `cargo test -p rustiflow` (199/199)
- [ ] No clippy warnings: `cargo clippy --all-targets`
- [ ] Format check: `cargo fmt -- --check`
- [ ] Health check script runs: `./rustiflow-health-check.sh`
- [ ] PCAP test works: `rustiflow pcap test.pcap -f basic -o print`
- [ ] Documentation updated
- [ ] Deployment topology documented
- [ ] Monitoring/alerting configured
- [ ] Rollback plan documented

### Routine Maintenance

**Daily**:
- [ ] Monitor disk usage (output files)
- [ ] Check error logs for anomalies
- [ ] Verify all instances are running

**Weekly**:
- [ ] Rotate logs
- [ ] Review performance metrics
- [ ] Test disaster recovery procedures
- [ ] Update dependencies: `cargo update`

**Monthly**:
- [ ] Full system backup
- [ ] Capacity planning review
- [ ] Security updates: `rustup update`
- [ ] Performance trend analysis

### Incident Response

**1. Identify**: Check logs, metrics, alerts
```bash
journalctl -u rustiflow -n 100 -p err
ps aux | grep rustiflow
```

**2. Isolate**: Stop affected instance
```bash
sudo systemctl stop rustiflow
```

**3. Diagnose**: Collect diagnostics
```bash
./rustiflow-health-check.sh
ps aux | grep rustiflow
netstat -tlnp | grep rustiflow
```

**4. Resolve**: Apply fix
```bash
# Review recent changes
git log --oneline -10

# Fix and rebuild
git revert <commit>  # or git reset
cargo build --release
```

**5. Deploy**: Restart service
```bash
sudo systemctl start rustiflow
journalctl -u rustiflow -f
```

**6. Document**: Post-incident review
- What happened
- Root cause
- What we fixed
- Prevention for future

---

## Performance Troubleshooting Tree

```
Low Throughput?
  ├─ Check feature set complexity
  │  └─ Simplify: cidds (10) → basic (12) → cic (83)
  │
  ├─ Check thread count
  │  └─ Increase: --threads $(nproc)
  │
  ├─ Check I/O bottleneck
  │  └─ Use faster storage or /dev/null output
  │
  ├─ Check CPU usage
  │  └─ Profile: perf record -g ./rustiflow ...
  │
  └─ Check network saturation
     └─ Monitor: iftop -i eth0

High Memory Usage?
  ├─ Check active timeout
  │  └─ Reduce: --active-timeout 600
  │
  ├─ Check flow count
  │  └─ Monitor with: watch 'ss -s'
  │
  ├─ Check for memory leak
  │  └─ Profile: valgrind --leak-check=full
  │
  └─ Check thread overhead
     └─ Reduce: --threads 1 (if throughput ok)

High Latency?
  ├─ Enable early export
  │  └─ Add: --early-export 1
  │
  ├─ Reduce timeout check interval
  │  └─ Set: --expiration-check-interval 10
  │
  └─ Use faster output
     └─ Switch: csv → print (for testing)
```

---

## Quick Reference Commands

```bash
# Health check
./rustiflow-health-check.sh

# Test installation
rustiflow pcap /dev/null -f basic -o print

# Monitor in real-time
watch -n 1 'ps aux | grep rustiflow'

# Check system limits
ulimit -a
sysctl -a | grep net.core

# Profile performance
time ./target/release/rustiflow pcap traffic.pcap -f basic -o print

# Get detailed timing
/usr/bin/time -v ./target/release/rustiflow pcap traffic.pcap

# Find resource usage
ps aux | grep rustiflow
top -p $(pgrep rustiflow)

# Check network interfaces
ip link show
ethtool -k eth0 | grep xdp

# View logs (systemd)
journalctl -u rustiflow -f

# Check open file descriptors
lsof -p $(pgrep rustiflow)
```

---

## Additional Resources

- **Architecture Guide**: `docs/ARCHITECTURE.md`
- **Onboarding Guide**: `docs/ONBOARDING.md`
- **Build Instructions**: `BUILD.md`
- **Error Handling**: `docs/ERROR_HANDLING.md`
- **Monitoring Guide**: `docs/MONITORING.md`

---

**Document Version**: 1.0  
**Last Updated**: 2026-04-19  
**Maintained by**: RustiFlow Operations Team
