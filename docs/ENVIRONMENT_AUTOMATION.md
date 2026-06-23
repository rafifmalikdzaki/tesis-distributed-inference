# Environment Automation Guide

This guide covers automated setup for RustiFlow IDS experiments across different deployment topologies.

## Overview

Three deployment options:
1. **Single-Machine veth Testbed** - Fastest, for development/testing
2. **Vagrant Multi-VM** - Isolated VMs, closer to production
3. **Docker Compose** - Container-based, easiest deployment
4. **LXD Containers** - Privileged containers for eBPF support

## Single-Machine veth Testbed (Fastest)

### Quick Start

```bash
# Setup virtual ethernet pair
sudo bash scripts/setup-veth-testbed.sh start

# Run RustiFlow IDS pipeline
sudo rustiflow realtime veth-test-0 cic --export-path ./results/flows.csv

# In another terminal, send traffic
sudo tcpreplay --multiplier=1 --intf1=veth-test-0 ./data/traffic.pcap

# Cleanup
sudo bash scripts/setup-veth-testbed.sh stop
```

### How It Works

```
┌─────────────────────────────────────────────┐
│ Host Machine                                 │
│                                             │
│  tcpreplay → veth0 ─── veth1 → RustiFlow   │
│  (host)     (capture)   (isolated)  (eBPF) │
│                                   ↓        │
│                            IDS Classification
│                                   ↓        │
│                           CSV Export Output
└─────────────────────────────────────────────┘
```

### Features

- **Shared CPU** - Generator and processor compete (realistic)
- **Immediate** - No VM boot overhead
- **Development-friendly** - Easy to modify/debug
- **Good for** - Functional testing, feature development

### Management

```bash
# Check status
sudo bash scripts/setup-veth-testbed.sh status

# Clean all data
sudo bash scripts/setup-veth-testbed.sh clean

# Remove infrastructure
sudo bash scripts/setup-veth-testbed.sh stop
```

### Environment Variables

```bash
# Custom interface names
VETH_PAIR_NAME=my-test bash scripts/setup-veth-testbed.sh start

# Custom namespace
NAMESPACE=my-ns bash scripts/setup-veth-testbed.sh start
```

## Docker Compose Deployment

### Prerequisites

```bash
# Install Docker and Docker Compose
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
```

### Quick Start

```bash
cd RustiFlow

# Build images
docker-compose -f docker-compose-ids.yml build

# Start environment
docker-compose -f docker-compose-ids.yml up -d

# Check status
docker-compose -f docker-compose-ids.yml ps

# View logs
docker-compose -f docker-compose-ids.yml logs -f rustiflow-ids

# Stop environment
docker-compose -f docker-compose-ids.yml down
```

### Architecture

```yaml
Services:
  rustiflow-ids       - eBPF capture + feature extraction (host network)
  argus-server        - Flow monitoring (optional)
  ids-engine          - Python classification
  traffic-gen         - tcpreplay traffic sender
```

### Configuration

Edit `docker-compose-ids.yml` to customize:

```yaml
environment:
  RUST_LOG: info          # Log level
  NETWORK_INTERFACE: eth0 # Capture interface
  FEATURE_SET: cic        # Feature set to use
  EXPORT_PATH: /results/flows.csv
```

### Output

Results saved to `./results/`:
- `flows.csv` - Extracted features
- `argus.csv` - Argus flow records (if enabled)
- `predictions.csv` - IDS predictions (if enabled)

### Troubleshooting

**Problem**: Permission denied on /sys/kernel/debug
```bash
# Solution: Use --privileged flag (already in compose file)
docker-compose -f docker-compose-ids.yml up
```

**Problem**: No packets captured
```bash
# Check interface name
ip addr show

# Update docker-compose-ids.yml:
# NETWORK_INTERFACE: your_interface
```

## Vagrant Multi-VM Deployment

### Prerequisites

```bash
# Install Vagrant and VirtualBox
sudo apt-get install vagrant virtualbox

# Or on macOS
brew install vagrant virtualbox
```

### Quick Start

```bash
cd RustiFlow

# Boot environment
vagrant up

# SSH into DUT (Device Under Test)
vagrant ssh dut

# Inside DUT, start RustiFlow
sudo rustiflow realtime eth1 cic --export-path /results/flows.csv

# In another terminal, SSH into traffic generator
vagrant ssh traffic-gen

# Inside traffic-gen, send traffic
sudo tcpreplay --multiplier=1 --intf1=eth1 /data/traffic.pcap

# Shutdown
vagrant destroy -f
```

### Architecture

```
┌──────────────────────────────────────────────────┐
│ Host Machine                                      │
│                                                  │
│  ┌─────────────────────────────────────────┐   │
│  │ DUT VM (rustiflow-dut)                   │   │
│  │ • RustiFlow eBPF pipeline                │   │
│  │ • Argus flow monitoring                  │   │
│  │ • Python IDS analysis                    │   │
│  │ eth1: 192.168.100.2 (capture network)   │   │
│  └─────────────────────────────────────────┘   │
│                      ↑ eth1 (private)            │
│                                                  │
│  ┌─────────────────────────────────────────┐   │
│  │ Traffic Generator VM                     │   │
│  │ • tcpreplay, iperf, netcat                │   │
│  │ eth1: 192.168.100.3 (capture network)   │   │
│  └─────────────────────────────────────────┘   │
└──────────────────────────────────────────────────┘
```

### VM Management

```bash
# Status
vagrant status

# SSH into specific VM
vagrant ssh dut
vagrant ssh traffic-gen

# Suspend (faster than destroy)
vagrant suspend

# Resume
vagrant resume

# Destroy
vagrant destroy -f

# Rebuild
vagrant up --provision
```

### Configuration

Edit `Vagrantfile-ids` to customize:

```ruby
vb.memory = 4096         # RAM per VM
vb.cpus = 4              # CPUs per VM

dut.vm.network "private_network", ip: "192.168.56.10"
```

### Common Tasks

**Transfer data to DUT**
```bash
# Copy file to /vagrant (synced directory)
cp traffic.pcap RustiFlow/

# Access in VM at /vagrant/traffic.pcap
vagrant ssh dut
ls /vagrant/
```

**View results**
```bash
# Results are at /results in DUT
vagrant ssh dut
ls -la /results/

# Copy back to host
cp /vagrant/results/* ./results/
```

## LXD Container Deployment

### Prerequisites

```bash
# Install LXD
sudo snap install lxd

# Initialize LXD
lxd init --auto

# Create storage pool if needed
lxc storage create default btrfs source=/var/lib/lxd/disks/default.img
```

### Quick Start

```bash
# Create custom profile
lxc profile create ids-pipeline < lxd-profile-ids.yaml

# Launch container
lxc launch ubuntu:22.04 -p ids-pipeline rustiflow-ids

# Access container
lxc shell rustiflow-ids

# Inside container
rustiflow realtime eth1 cic --export-path /results/flows.csv

# View results from host
lxc file pull rustiflow-ids/results/flows.csv ./
```

### Profile Management

```bash
# List profiles
lxc profile list

# Show profile details
lxc profile show ids-pipeline

# Edit profile
lxc profile edit ids-pipeline

# Delete profile
lxc profile delete ids-pipeline
```

### Container Operations

```bash
# List containers
lxc list

# Stop container
lxc stop rustiflow-ids

# Start container
lxc start rustiflow-ids

# Delete container
lxc delete rustiflow-ids

# Execute command in container
lxc exec rustiflow-ids -- rustiflow --help

# File operations
lxc file push ./traffic.pcap rustiflow-ids/data/
lxc file pull rustiflow-ids/results/flows.csv ./
```

## Comparison

| Feature | veth | Docker | Vagrant | LXD |
|---------|------|--------|---------|-----|
| **Setup Time** | <1min | 5min | 15min | 5min |
| **Resource Usage** | Low | Medium | High | Medium |
| **Isolation** | Minimal | Good | Excellent | Good |
| **eBPF Support** | ✓ | ✓ | ✓ | ✓ |
| **Multi-Machine** | ✗ | ✗ | ✓ | ✗ |
| **Persistence** | Manual | Volumes | Synced | Mounts |
| **Best For** | Dev | CI/CD | Research | Testing |

## Automation Scripts

### Run Full Experiment

```bash
#!/bin/bash
# run-experiment.sh

TOPOLOGY=${1:-veth}
FEATURE_SET=${2:-cic}
TRAFFIC_FILE=${3:-data/traffic.pcap}
OUTPUT_DIR=${4:-results}

case $TOPOLOGY in
  veth)
    sudo bash scripts/setup-veth-testbed.sh start
    sudo rustiflow realtime veth-test-0 $FEATURE_SET \
      --export-path $OUTPUT_DIR/flows.csv &
    RUSTIFLOW_PID=$!
    
    sleep 2
    sudo tcpreplay --multiplier=1 --intf1=veth-test-0 $TRAFFIC_FILE
    
    wait $RUSTIFLOW_PID
    sudo bash scripts/setup-veth-testbed.sh stop
    ;;
  
  docker)
    docker-compose -f docker-compose-ids.yml down
    docker-compose -f docker-compose-ids.yml up -d
    docker-compose -f docker-compose-ids.yml logs -f rustiflow-ids
    ;;
  
  vagrant)
    vagrant up
    vagrant ssh dut -c "sudo rustiflow realtime eth1 $FEATURE_SET"
    ;;
esac

echo "Results saved to $OUTPUT_DIR"
```

## Related Documentation

- **EXPERIMENT_FRAMEWORK.md** - Experiment configuration
- **RESULT_TRACKING.md** - Result collection and analysis
- **BUILD.md** - Detailed build instructions
- **RESILIENCE.md** - Monitoring during experiments
