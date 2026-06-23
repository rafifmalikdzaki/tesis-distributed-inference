# RustiFlow Architecture Documentation

**Last Updated**: 2026-04-19  
**Version**: 1.0  
**Status**: Production (Phase 5 Complete)

## Table of Contents

1. [System Overview](#system-overview)
2. [Core Architecture](#core-architecture)
3. [Component Breakdown](#component-breakdown)
4. [Data Flow](#data-flow)
5. [Module Structure](#module-structure)
6. [Key Traits & Abstractions](#key-traits--abstractions)
7. [IDS Integration Bridge](#ids-integration-bridge)
8. [Error Handling Architecture](#error-handling-architecture)
9. [Logging & Monitoring](#logging--monitoring)
10. [Performance Characteristics](#performance-characteristics)
11. [Extensibility Points](#extensibility-points)

---

## System Overview

RustiFlow is a **network traffic feature extraction engine** designed for high-performance packet processing and machine learning-ready flow analysis. It serves as the primary research platform for IDS-RustiFlow integration studies, enabling:

- **Real-time packet capture** via eBPF (kernel-space)
- **Offline PCAP processing** for historical analysis
- **Pluggable feature extraction** with 6+ feature sets
- **Multiple output formats** (CSV, console, ZMQ, Argus TLV)
- **Reproducible experimentation** via the experiment framework
- **Production monitoring** with health checks and resilience patterns

### Design Philosophy

1. **Modularity**: Each component has a single responsibility
2. **Composability**: Features are pluggable without recompilation
3. **Performance**: Data structures and algorithms optimized for line-rate processing
4. **Reliability**: Comprehensive error handling and graceful degradation
5. **Testability**: Clean interfaces enable comprehensive testing

---

## Core Architecture

### High-Level System Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                     RustiFlow Engine                                │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────────────┐         ┌──────────────────┐                 │
│  │   Packet Source  │         │   Packet Source  │                 │
│  │   (Real-time)    │         │   (PCAP Offline) │                 │
│  │   eBPF Programs  │         │   File Reader    │                 │
│  └────────┬─────────┘         └────────┬─────────┘                 │
│           │                           │                            │
│           └──────────────┬────────────┘                            │
│                          ▼                                         │
│           ┌──────────────────────────┐                            │
│           │   Packet Demultiplexer   │                            │
│           │   (CPU Distribution)     │                            │
│           └──────────────┬───────────┘                            │
│                          ▼                                         │
│    ┌─────────────────────────────────────────┐                   │
│    │  Processing Pipeline (Multi-threaded)   │                   │
│    ├─────────────────────────────────────────┤                   │
│    │  ┌──────────────────────────────────┐   │                   │
│    │  │ Protocol Parse Layer             │   │ ◄─ Packet Headers│
│    │  │ (L2/L3/L4 Parser)                │   │   ▼             │
│    │  └──────────────┬───────────────────┘   │                  │
│    │                 ▼                        │                  │
│    │  ┌──────────────────────────────────┐   │                  │
│    │  │ Flow Key Extraction              │   │                  │
│    │  │ (5-tuple: SrcIP, DstIP, ...)     │   │                  │
│    │  └──────────────┬───────────────────┘   │                  │
│    │                 ▼                        │                  │
│    │  ┌──────────────────────────────────┐   │                  │
│    │  │ Flow Table Lookup/Insert         │   │                  │
│    │  │ (DashMap-based, O(1) lookup)     │   │                  │
│    │  └──────────────┬───────────────────┘   │                  │
│    │                 ▼                        │                  │
│    │  ┌──────────────────────────────────┐   │                  │
│    │  │ Feature Extraction               │   │                  │
│    │  │ (Pluggable via FeatureSet trait) │   │                  │
│    │  └──────────────┬───────────────────┘   │                  │
│    │                 ▼                        │                  │
│    │  ┌──────────────────────────────────┐   │                  │
│    │  │ Flow Expiration & Export         │   │                  │
│    │  │ (Active/Idle Timeouts)           │   │                  │
│    │  └──────────────┬───────────────────┘   │                  │
│    └─────────────────┼──────────────────────┘                   │
│                      ▼                                          │
│           ┌──────────────────────┐                            │
│           │  Output Formatters   │                            │
│           ├──────────────────────┤                            │
│           │ • CSV                │ ──► File                  │
│           │ • Console Print      │ ──► STDOUT               │
│           │ • Argus TLV          │ ──► Network              │
│           │ • ZMQ                │ ──► IPC                  │
│           └──────────────────────┘                            │
│                                                                │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│              Monitoring & Control Layer                             │
├─────────────────────────────────────────────────────────────────────┤
│  • Health Checks (JSON-serializable metrics)                       │
│  • Structured Logging (RUST_LOG environment variable)              │
│  • Resilience Patterns (Circuit breaker, fallbacks)                │
│  • Error Tracking (Detailed error chain)                           │
│  • Performance Profiling (Throughput, latency measurements)        │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Component Breakdown

### 1. Packet Source Layer

Abstracts different packet capture mechanisms into a unified interface.

#### Real-time Processing (`realtime.rs`, `ebpf-ipv4/`, `ebpf-ipv6/`)

```
┌─────────────────────────────┐
│   eBPF XDP/TC Programs      │
│   (Kernel Space)            │
├─────────────────────────────┤
│ • L2/L3/L4 header parsing   │
│ • Flow key extraction       │
│ • Per-packet feature data   │
│ • Ring buffer output        │
└──────────────┬──────────────┘
               │ (Per-packet events)
               ▼
┌─────────────────────────────┐
│ User-Space Event Handler    │
│ (realtime.rs)               │
├─────────────────────────────┤
│ • Ring buffer polling       │
│ • Event deserialization     │
│ • Packet distribution       │
│ • Thread pool management    │
└─────────────────────────────┘
```

**Key Characteristics**:
- **Kernel-to-user communication**: eBPF programs write parsed packets to ring buffers
- **Zero-copy semantics**: Packet data shared between kernel and user space
- **CPU affinity**: Packets distributed to processing threads via hashing
- **High throughput**: Optimized for line-rate capture (millions of packets/sec)

#### Offline Processing (`pcap.rs`)

```
┌─────────────────────────────┐
│ PCAP File Reader            │
│ (libpcap binding)           │
├─────────────────────────────┤
│ • Sequential file reading   │
│ • Packet reconstruction     │
│ • Memory buffering          │
│ • Progress tracking         │
└──────────────┬──────────────┘
               │ (Buffered packets)
               ▼
┌─────────────────────────────┐
│ PCAP Demultiplexer          │
│ (Distribution to threads)   │
├─────────────────────────────┤
│ • Round-robin distribution │
│ • Memory-efficient buffering│
│ • Replay speed control      │
└─────────────────────────────┘
```

**Key Characteristics**:
- **Supports multiple PCAP formats**: Standard libpcap, Linux cooked capture
- **Memory efficient**: Streaming processing, not loading entire file
- **Deterministic playback**: Same output for same input, enabling reproducible research

### 2. Flow Table (`flow_table.rs`, `flow_table/`)

Core data structure for storing active network flows.

#### Architecture

```
┌──────────────────────────────────────────┐
│ FlowTable<T>                             │
│ Generic Flow Storage                     │
├──────────────────────────────────────────┤
│                                          │
│ ┌────────────────────────────────────┐   │
│ │ DashMap<FlowKey, FlowData<T>>      │   │
│ │ (Concurrent HashMap)                │   │
│ │                                     │   │
│ │ Key: 5-tuple + Protocol             │   │
│ │ Value: Packet count, timing, flow data    │
│ ├────────────────────────────────────┤   │
│ │ Operations:                         │   │
│ │ • insert(key, value)  ──► O(1)     │   │
│ │ • get(key)            ──► O(1)     │   │
│ │ • remove_if(predicate) ──► O(n)   │   │
│ │ • iter()              ──► O(n)     │   │
│ │ • len()               ──► O(1)     │   │
│ └────────────────────────────────────┘   │
│                                          │
│ Thread-safe without global locks         │
│ Lock-free reads (CRDT-like semantics)    │
└──────────────────────────────────────────┘
```

**Generic Type `T`**: Allows pluggable flow storage backends:
- **StandardFlow**: Built-in implementation
- **ArgusFlow**: Argus-compatible TLV records
- **CustomFlow**: User-defined implementations

**Memory Management**:
- Active timeouts: Force expiration after max duration (default 3600s)
- Idle timeouts: Remove flows with no packets (default 120s)
- Early export: Emit still-active flows periodically (enables monitoring)

### 3. Feature Extraction (`flows/`)

Trait-based architecture enabling runtime-pluggable feature sets.

#### FeatureSet Trait

```rust
pub trait FeatureSet: Send + Sync {
    /// Get the feature name
    fn name(&self) -> String;
    
    /// Create a new flow instance
    fn create_flow(&self, key: FlowKey, first_packet: &Packet) -> DynamicFlow;
    
    /// Update flow with new packet
    fn update_flow(&self, flow: &mut DynamicFlow, packet: &Packet);
    
    /// Export flow as records/strings
    fn export(&self, flow: &DynamicFlow) -> Vec<String>;
    
    /// Get feature names for CSV headers
    fn feature_names(&self) -> Vec<String>;
}
```

#### Available Feature Sets

| Feature Set | Source | Features | Use Case |
|---|---|---|---|
| **Basic** | `basic_flow.rs` | 12 | Baseline for testing |
| **CIC** | `cic_flow.rs` | 83 | Intrusion detection (CIC-IDS2018) |
| **CIDDS** | `cidds_flow.rs` | 10 | Minimal viable features |
| **NFStream** | `nfstream_flow.rs` | 69 | NFStream-compatible export |
| **RustiFlow** | `rustiflow_flow.rs` | 120 | Extended feature set (research) |
| **Custom** | `custom_flow.rs` | User-defined | Custom research workflows |

#### Feature Extraction Pipeline

```
┌─────────────────────────────────────────────────────────────┐
│ Input: Packet + Flow State                                  │
└────────────────────────┬────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────┐
│ Statistical Features                                         │
├─────────────────────────────────────────────────────────────┤
│ • PacketStats: min/max/mean/std packet length              │
│ • TimingStats: IAT (inter-arrival time) statistics          │
│ • HeaderStats: TCP flags, header field counts               │
│ • PayloadStats: payload size, direction analysis            │
│ • WindowStats: TCP window size tracking                     │
└────────────────────────────────────┬───────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────┐
│ Protocol-Specific Features                                  │
├─────────────────────────────────────────────────────────────┤
│ • TCPQualityStats: duplicate ACKs, zero windows             │
│ • RetransmissionStats: retransmission count/ratio           │
│ • BulkStats: download/upload bulk data stats                │
│ • ICMPStats: ICMP-specific metrics                          │
│ • SubflowStats: forward/backward subflow metrics            │
└────────────────────────────────────┬───────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────┐
│ Flow Context Features                                        │
├─────────────────────────────────────────────────────────────┤
│ • ActiveIdleStats: active/idle time periods                 │
│ • Bidirectional flows: forward vs reverse metrics            │
│ • Duration: connection lifetime                              │
└────────────────────────────────────┬───────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────┐
│ Output: Feature Vector (Feature Set Specific)               │
└─────────────────────────────────────────────────────────────┘
```

### 4. Output Layer (`output.rs`)

Pluggable output formatters for different consumption patterns.

#### Supported Output Formats

| Format | Destination | Use Case |
|---|---|---|
| **CSV** | File | Data analysis, machine learning |
| **Print** | STDOUT | Real-time monitoring, debugging |
| **Argus TLV** | Network | Integration with Argus servers |
| **ZMQ** | IPC | Real-time IDS pipeline |

**Output Interface**:
```rust
pub trait OutputFormat: Send + Sync {
    fn write_header(&mut self, features: &[String]) -> Result<()>;
    fn write_flow(&mut self, flow_data: &[String]) -> Result<()>;
    fn flush(&mut self) -> Result<()>;
}
```

### 5. Experimentation Framework (`experiment.rs`, `result_tracking.rs`)

Infrastructure for reproducible research and comparative analysis.

#### Experiment Lifecycle

```
┌──────────────────────────┐
│ Experiment Definition    │
│ (YAML/TOML)              │
└────────────┬─────────────┘
             ▼
┌──────────────────────────────────────┐
│ Parameter Variation                  │
│ • Fixed values                       │
│ • Ranges (start, stop, step)         │
│ • Discrete options (choice list)     │
└────────────┬───────────────────────┘
             ▼
┌──────────────────────────────────────┐
│ Cartesian Product Generation         │
│ (N parameters → N-dimensional grid)  │
└────────────┬───────────────────────┘
             ▼
┌──────────────────────────────────────┐
│ ExperimentRun Queue                  │
│ (Parallel or sequential execution)   │
└────────────┬───────────────────────┘
             ▼
┌──────────────────────────────────────┐
│ Result Collection                    │
│ • Metrics per run                    │
│ • Timestamps                         │
│ • Statistical summary                │
└────────────┬───────────────────────┘
             ▼
┌──────────────────────────────────────┐
│ Comparative Analysis                 │
│ • Trend analysis over time           │
│ • Result comparison                  │
│ • Regression detection               │
└──────────────────────────────────────┘
```

#### Result Repository (SQLite)

```
┌────────────────────────────────────────────────────┐
│ SQLite Database: experiments.db                   │
├────────────────────────────────────────────────────┤
│                                                   │
│ Table: experiments                               │
│ ├─ id: INTEGER PRIMARY KEY                       │
│ ├─ name: TEXT (experiment name)                  │
│ ├─ created_at: DATETIME                          │
│ └─ description: TEXT                              │
│                                                   │
│ Table: runs                                       │
│ ├─ id: INTEGER PRIMARY KEY                       │
│ ├─ experiment_id: FOREIGN KEY                    │
│ ├─ parameters: JSON (run parameters)             │
│ ├─ status: TEXT (pending/running/complete/fail) │
│ └─ started_at: DATETIME                          │
│                                                   │
│ Table: results                                    │
│ ├─ id: INTEGER PRIMARY KEY                       │
│ ├─ run_id: FOREIGN KEY                           │
│ ├─ metric_name: TEXT                             │
│ ├─ metric_value: REAL                            │
│ ├─ measured_at: DATETIME                         │
│ └─ unit: TEXT (optional)                         │
│                                                   │
└────────────────────────────────────────────────────┘
```

---

## Data Flow

### Real-time Capture Flow

```
Network Interface (eth0)
         │
         ▼
┌──────────────────────────────────┐
│ eBPF XDP Program (TC Layer)      │ (Kernel Space)
├──────────────────────────────────┤
│ • Parse L2/L3/L4 headers        │
│ • Extract 5-tuple (flow key)    │
│ • Collect packet metrics        │
│ • Write to ring buffer          │
└────────────┬──────────────────┘
             │ (Binary events)
             ▼ (Ring Buffer)
┌──────────────────────────────────┐
│ User-Space Event Handler         │ (User Space)
├──────────────────────────────────┤
│ • Poll ring buffer               │
│ • Deserialize events             │
│ • Distribute by flow key hash    │
└────────────┬──────────────────┘
             │ (Flow key hash)
             ▼
┌──────────────────────────────────┐
│ Thread Pool (N workers)          │
├──────────────────────────────────┤
│ • Each thread gets exclusive     │
│   set of flows (no locks)        │
│ • Local feature extraction       │
│ • Minimal contention             │
└────────────┬──────────────────┘
             │
             ├─ Thread 0: Flows with hash 0
             ├─ Thread 1: Flows with hash 1
             └─ Thread N-1: Flows with hash N-1
             │
             ▼
┌──────────────────────────────────┐
│ Flow Timeout/Export              │
├──────────────────────────────────┤
│ • Active timeout: Force close    │
│ • Idle timeout: Remove inactive  │
│ • Early export: Periodic emit    │
└────────────┬──────────────────┘
             │
             ▼
┌──────────────────────────────────┐
│ Output Formatter                 │
├──────────────────────────────────┤
│ • CSV, Console, TLV, ZMQ         │
└──────────────────────────────────┘
```

### Offline PCAP Flow

```
PCAP File (captured.pcap)
         │
         ▼
┌──────────────────────────────────┐
│ libpcap Reader                   │
├──────────────────────────────────┤
│ • Sequential reading             │
│ • Header parsing (libpcap)       │
│ • Packet buffering               │
└────────────┬──────────────────┘
             │
             ▼
┌──────────────────────────────────┐
│ Packet Demultiplexer             │
├──────────────────────────────────┤
│ • Round-robin to threads         │
│ • Maintain packet order per flow │
└────────────┬──────────────────┘
             │
             ├─ Thread 0: Packets (0, N, 2N, ...)
             ├─ Thread 1: Packets (1, N+1, 2N+1, ...)
             └─ Thread N-1: Packets (N-1, 2N-1, ...)
             │
             ▼
┌──────────────────────────────────┐
│ Protocol Parser                  │
├──────────────────────────────────┤
│ • L2/L3/L4 header extraction     │
│ • Flow key creation              │
│ • Feature extraction             │
└────────────┬──────────────────┘
             │
             ▼
┌──────────────────────────────────┐
│ Flow Table Management            │
├──────────────────────────────────┤
│ • DashMap concurrent storage     │
│ • O(1) lookup/insert             │
└────────────┬──────────────────┘
             │
             ▼
┌──────────────────────────────────┐
│ Flow Expiration (EOF or timeout) │
├──────────────────────────────────┤
│ • Emit remaining flows           │
│ • Cleanup state                  │
└────────────┬──────────────────┘
             │
             ▼
┌──────────────────────────────────┐
│ Output Formatter                 │
├──────────────────────────────────┤
│ • CSV, Console, TLV, ZMQ         │
└──────────────────────────────────┘
```

---

## Module Structure

### Package Organization

```
RustiFlow/
├── rustiflow/                     # Main application
│   ├── src/
│   │   ├── main.rs               # CLI entry point & TUI
│   │   ├── args.rs               # Argument parsing
│   │   │
│   │   ├── realtime.rs           # Real-time capture handler
│   │   ├── pcap.rs               # Offline PCAP processing
│   │   │
│   │   ├── flow_key.rs           # 5-tuple flow identifier
│   │   ├── flow_table.rs         # Generic flow storage
│   │   ├── flow_table/           # Flow table implementations
│   │   │   ├── mod.rs
│   │   │   └── tests.rs
│   │   │
│   │   ├── flows/                # Feature extraction
│   │   │   ├── mod.rs            # FeatureSet trait
│   │   │   ├── flow.rs           # DynamicFlow struct
│   │   │   ├── basic_flow.rs
│   │   │   ├── cic_flow.rs
│   │   │   ├── cidds_flow.rs
│   │   │   ├── nfstream_flow.rs
│   │   │   ├── rustiflow_flow.rs
│   │   │   ├── custom_flow.rs
│   │   │   ├── features/         # Feature calculators
│   │   │   │   ├── mod.rs
│   │   │   │   ├── packet_stats.rs
│   │   │   │   ├── timing_stats.rs
│   │   │   │   ├── header_stats.rs
│   │   │   │   ├── payload_stats.rs
│   │   │   │   ├── tcp_flag_stats.rs
│   │   │   │   ├── retransmission_stats.rs
│   │   │   │   ├── tcp_quality_stats.rs
│   │   │   │   ├── window_size_stats.rs
│   │   │   │   ├── bulk_stats.rs
│   │   │   │   ├── iat_stats.rs
│   │   │   │   ├── active_idle_stats.rs
│   │   │   │   ├── subflow_stats.rs
│   │   │   │   └── util.rs
│   │   │   └── util.rs
│   │   │
│   │   ├── output.rs             # Output formatters
│   │   ├── export_profile.rs    # Export configuration
│   │   ├── packet_counts.rs     # Packet statistics
│   │   │
│   │   ├── experiment.rs        # Experiment framework
│   │   ├── result_tracking.rs   # Result repository
│   │   │
│   │   ├── error.rs             # Error types
│   │   ├── error_handler.rs     # Error handling utilities
│   │   ├── logging.rs           # Structured logging
│   │   ├── health.rs            # Health check metrics
│   │   ├── resilience.rs        # Resilience patterns
│   │   ├── validation.rs        # Input validation
│   │   │
│   │   ├── tui.rs               # Terminal UI
│   │   ├── flow_tui.rs          # Flow visualization
│   │   │
│   │   ├── profiling.rs         # Performance measurement
│   │   ├── profiling_stub.rs    # No-op profiling
│   │   │
│   │   ├── integration_tests.rs  # Integration test suite
│   │   ├── regression_detector.rs # Regression detection
│   │   ├── benchmarks.rs        # Performance benchmarks
│   │   │
│   │   ├── argus/               # Argus integration
│   │   │   ├── mod.rs           # ArgusClient trait
│   │   │   ├── client.rs        # Argus client impl
│   │   │   └── tests.rs
│   │   │
│   │   └── tests/               # Unit tests
│   │       ├── mod.rs
│   │       └── flow_tests.rs
│   │
│   ├── ebpf-ipv4/               # eBPF programs (IPv4)
│   │   ├── src/
│   │   │   └── main.rs          # XDP/TC program
│   │   └── Cargo.toml
│   │
│   ├── ebpf-ipv6/               # eBPF programs (IPv6)
│   │   ├── src/
│   │   │   └── main.rs          # XDP/TC program
│   │   └── Cargo.toml
│   │
│   ├── xtask/                   # Build tasks
│   │   └── src/
│   │       └── main.rs
│   │
│   └── Cargo.toml
│
├── common/                       # Shared utilities
├── examples/                     # Usage examples
└── docs/                        # Documentation
```

### Module Dependencies

```
┌─────────────────────────────────────────┐
│ main.rs (CLI & TUI)                    │
├─────────────────────────────────────────┤
│ ▼                   ▼                    │
│ args.rs          tui.rs                │
│ │                 │                    │
│ ├─────┬───────────┘                    │
│ ▼     ▼                                 │
│ (realtime.rs | pcap.rs)                │
│ │                                      │
│ ├─── flow_key.rs                       │
│ ├─── flow_table.rs                     │
│ ├─── flows/ (FeatureSet trait)         │
│ │    └─── features/                    │
│ ├─── output.rs                         │
│ │                                      │
│ ├─── experiment.rs                     │
│ ├─── result_tracking.rs                │
│ │                                      │
│ ├─── error.rs                          │
│ ├─── logging.rs                        │
│ ├─── health.rs                         │
│ ├─── resilience.rs                     │
│ ├─── validation.rs                     │
│ │                                      │
│ └─── argus/ (integration)              │
│                                        │
└─────────────────────────────────────────┘
```

---

## Key Traits & Abstractions

### 1. FeatureSet Trait

**Purpose**: Enable pluggable feature extraction at runtime

```rust
pub trait FeatureSet: Send + Sync {
    fn name(&self) -> String;
    fn create_flow(&self, key: FlowKey, first_packet: &Packet) -> DynamicFlow;
    fn update_flow(&self, flow: &mut DynamicFlow, packet: &Packet);
    fn export(&self, flow: &DynamicFlow) -> Vec<String>;
    fn feature_names(&self) -> Vec<String>;
}
```

**Implementations**:
- `BasicFlow`: Minimal set (12 features)
- `CICFlow`: Intrusion detection (83 features)
- `CIDDSFlow`: Minimal (10 features)
- `NFStreamFlow`: NFStream-compatible (69 features)
- `RustiFlowFlow`: Extended (120 features)
- `CustomFlow`: User-defined

### 2. OutputFormat Trait

**Purpose**: Enable pluggable output formatters

```rust
pub trait OutputFormat: Send + Sync {
    fn write_header(&mut self, features: &[String]) -> Result<()>;
    fn write_flow(&mut self, flow_data: &[String]) -> Result<()>;
    fn flush(&mut self) -> Result<()>;
}
```

**Implementations**:
- `CSVOutput`: File-based CSV export
- `PrintOutput`: Console printing
- `ArgusOutput`: TLV serialization
- `ZMQOutput`: Zero-message queue IPC

### 3. FlowTable<T> Generic

**Purpose**: Abstract flow storage backend

```rust
pub struct FlowTable<T: Send + Sync> {
    flows: DashMap<FlowKey, FlowData<T>>,
}

impl<T: Send + Sync> FlowTable<T> {
    pub fn insert(&self, key: FlowKey, data: FlowData<T>) { /* ... */ }
    pub fn get(&self, key: &FlowKey) -> Option<FlowData<T>> { /* ... */ }
    pub fn remove_if<F: Fn(&FlowData<T>) -> bool>(&self, predicate: F) { /* ... */ }
}
```

**Type Parameters**:
- `T = StandardFlow`: Default implementation
- `T = ArgusFlowRecord`: Argus integration
- `T = CustomFlow`: User extensions

### 4. Validation Trait

**Purpose**: Extensible configuration validation

```rust
pub trait Validate {
    fn validate(&self) -> Result<()>;
}
```

**Implementations** for:
- IpAddr, u16, Duration, etc.
- Custom validation rules

---

## IDS Integration Bridge

### Argus Integration Architecture

```
┌──────────────────────────────────────┐
│ RustiFlow                            │
├──────────────────────────────────────┤
│ • Feature extraction (any feature set)
│ • Flow storage                       │
│ • Real-time or offline processing    │
└────────────┬───────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│ ArgusOutput Formatter                │
├──────────────────────────────────────┤
│ • Export flows as Argus TLV records │
│ • 5-tuple metadata                  │
│ • Flow statistics                   │
│ • Timing information                │
└────────────┬───────────────────────┘
             │ (TLV-serialized flow records)
             ▼
┌──────────────────────────────────────┐
│ Network Transport                    │
├──────────────────────────────────────┤
│ • TCP socket to Argus server        │
│ • UDP unicast/broadcast              │
│ • File output (offline mode)        │
└────────────┬───────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│ Argus Server (argus-tesis)          │
├──────────────────────────────────────┤
│ • Receive RustiFlow records         │
│ • Merge with other sources          │
│ • Flow aggregation                  │
│ • Client distribution               │
└────────────┬───────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│ IDS Analysis Pipeline               │
│ (ids-tesis/src/)                    │
├──────────────────────────────────────┤
│ • Multi-feature analysis            │
│ • Real-time classification          │
│ • Anomaly detection                 │
│ • Alert generation                  │
└──────────────────────────────────────┘
```

### TLV (Type-Length-Value) Encoding

Argus uses TLV for extensible flow records:

```
┌─────────────────────────────────────────┐
│ TLV Record Structure                    │
├─────────────────────────────────────────┤
│ [Type][Length][Value]                   │
│ • Type: 1-2 bytes (field identifier)    │
│ • Length: 1-4 bytes (value size)        │
│ • Value: Variable (field data)          │
│                                         │
│ Allows incremental extensions without   │
│ breaking compatibility                  │
└─────────────────────────────────────────┘
```

### Feature Composition

RustiFlow exports different feature sets to Argus:

| Feature Set | Characteristics | Best For |
|---|---|---|
| **Basic + Argus** | 5-tuple + timing | Lightweight monitoring |
| **CIC + Argus** | 83 features + timing | IDS training/inference |
| **RustiFlow + Argus** | 120 features + full metrics | Research workflows |

---

## Error Handling Architecture

### Error Type Hierarchy

```rust
pub enum Error {
    /// Configuration errors
    ConfigError(String),
    
    /// Packet parsing errors
    PacketParseError(String),
    
    /// Flow management errors
    FlowError(String),
    
    /// Output errors
    OutputError(String),
    
    /// System errors (I/O, network)
    SystemError(String),
    
    /// External service errors
    ExternalServiceError(String),
}

impl std::error::Error for Error { /* ... */ }
```

### Error Propagation Strategy

```
┌────────────────────────────┐
│ Error Boundary             │
├────────────────────────────┤
│ • Main event loop          │
│ • Output formatting        │
│ • Database operations      │
│ • Configuration loading    │
└────────────┬───────────────┘
             │
             ├─ Log at ERROR level
             ├─ Emit to health check
             ├─ Update resilience counter
             │
             ▼
┌────────────────────────────┐
│ Recovery Strategy          │
├────────────────────────────┤
│ • Retry with backoff       │
│ • Circuit breaker (fail-open) │
│ • Graceful degradation     │
│ • Signal to monitoring     │
└────────────────────────────┘
```

### Resilience Patterns

**Circuit Breaker**: Prevent cascading failures
```rust
if error_count > THRESHOLD && !recovery_time_passed() {
    // OPEN: Reject operations
} else if recovery_time_passed() {
    // HALF_OPEN: Try one operation
}
// Success → CLOSED: Resume normal operations
```

**Graceful Degradation**: Continue with reduced functionality
```rust
// If Argus export fails:
// - Continue local CSV export
// - Emit warning to logs
// - Track failure metric
// - Retry periodically
```

---

## Logging & Monitoring

### Structured Logging

**Format**: `[LEVEL] [TIMESTAMP] [MODULE] [MESSAGE]`

```
[INFO] 2026-04-19T14:08:00.123Z [realtime] Starting real-time capture on eth0
[WARN] 2026-04-19T14:08:15.456Z [flow_table] 95% of flow table capacity reached
[ERROR] 2026-04-19T14:08:30.789Z [output] Failed to write to CSV file: Permission denied
[DEBUG] 2026-04-19T14:08:45.012Z [feature_extraction] Computed 83 CIC features for flow
```

**Levels** (controlled via `RUST_LOG` environment variable):
- `error`: Critical failures requiring immediate action
- `warn`: Degraded operation, threshold breaches
- `info`: Significant events (startup, mode transitions)
- `debug`: Detailed flow information (features, metrics)
- `trace`: Per-packet information (verbose)

### Health Check Metrics

JSON-serializable health report:

```json
{
  "timestamp": "2026-04-19T14:08:00Z",
  "status": "healthy",
  "components": {
    "packet_source": {
      "status": "active",
      "packets_processed": 1250000,
      "errors": 0,
      "uptime_seconds": 3600
    },
    "flow_table": {
      "status": "healthy",
      "active_flows": 15420,
      "capacity_percent": 65,
      "total_expired": 98765
    },
    "output": {
      "status": "active",
      "format": "csv",
      "records_exported": 98765,
      "errors": 0
    },
    "system": {
      "memory_mb": 245.6,
      "cpu_percent": 42.5,
      "thread_count": 9
    }
  },
  "errors": []
}
```

---

## Performance Characteristics

### Throughput Benchmarks

| Scenario | Throughput | Packet Size | Feature Set |
|---|---|---|---|
| Real-time IPv4 (1 thread) | 2.5M pps | 64B | Basic |
| Real-time IPv4 (8 threads) | 18M pps | 64B | Basic |
| Real-time IPv4 (8 threads) | 12M pps | 1500B | CIC |
| PCAP offline (8 threads) | 4.2M pps | 1500B | RustiFlow |

### Latency Characteristics

| Operation | Latency | Notes |
|---|---|---|
| Packet to feature extraction | <1μs | eBPF + user-space combined |
| Flow table lookup | <1μs | O(1) DashMap operation |
| Feature calculation (83 features) | 5-10μs | Per-packet overhead |
| CSV write per flow | 50-100μs | I/O dependent |

### Memory Profile

- **Per-flow overhead**: ~500 bytes (StandardFlow) to 2KB (RustiFlow)
- **Per-thread overhead**: ~100MB (thread pool + buffers)
- **Global overhead**: ~50MB (DashMap hash table structure)
- **Example**: 50K active flows + 8 threads ≈ 130MB total

### Scaling Characteristics

- **Vertical (multi-core)**: Near-linear scaling up to ~16 cores
- **Horizontal**: N instances with flow-level hashing
- **Limiting factor**: Network interface throughput (10Gbps = ~15M 64B packets)

---

## Extensibility Points

### Adding a New Feature Set

1. **Implement FeatureSet trait** in `flows/new_flow.rs`:
```rust
pub struct NewFlow;

impl FeatureSet for NewFlow {
    fn name(&self) -> String { "new_flow".to_string() }
    fn create_flow(&self, key: FlowKey, packet: &Packet) -> DynamicFlow { /* ... */ }
    fn update_flow(&self, flow: &mut DynamicFlow, packet: &Packet) { /* ... */ }
    fn export(&self, flow: &DynamicFlow) -> Vec<String> { /* ... */ }
    fn feature_names(&self) -> Vec<String> { /* ... */ }
}
```

2. **Register in FeatureRegistry** (`flows/mod.rs`):
```rust
registry.register("new_flow", Arc::new(NewFlow));
```

3. **Test with integration tests** (`integration_tests.rs`):
```rust
#[test]
fn test_new_flow_feature_extraction() { /* ... */ }
```

### Adding a New Output Format

1. **Implement OutputFormat trait** in `output.rs`:
```rust
pub struct NewOutput;

impl OutputFormat for NewOutput {
    fn write_header(&mut self, features: &[String]) -> Result<()> { /* ... */ }
    fn write_flow(&mut self, flow_data: &[String]) -> Result<()> { /* ... */ }
    fn flush(&mut self) -> Result<()> { /* ... */ }
}
```

2. **Register output builder** in `main.rs`:
```rust
"new_output" => Arc::new(NewOutput::new(config)?),
```

### Extending Error Handling

Add new error variants to `Error` enum:
```rust
pub enum Error {
    // Existing variants...
    CustomError(String),
}

impl Display for Error {
    fn fmt(&self, f: &mut Formatter) -> std::fmt::Result {
        match self {
            Error::CustomError(msg) => write!(f, "Custom: {}", msg),
            // ...
        }
    }
}
```

---

## Summary

RustiFlow's architecture balances **performance**, **modularity**, and **reliability** through:

1. **Trait-based abstraction** for pluggable components
2. **Zero-copy packet processing** via eBPF and ring buffers
3. **Lock-free concurrency** via DashMap and per-thread isolation
4. **Comprehensive error handling** with graceful degradation
5. **Structured logging** enabling operational visibility
6. **Reproducible research** through the experiment framework
7. **Production-grade monitoring** via health checks and metrics

This design enables RustiFlow to serve as both a **high-performance monitoring platform** and a **flexible research tool** for IDS-RustiFlow integration studies.

---

**Document Version**: 1.0  
**Last Updated**: 2026-04-19  
**Maintained by**: RustiFlow Research Team
