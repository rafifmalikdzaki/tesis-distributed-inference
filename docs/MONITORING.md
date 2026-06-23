# Monitoring and Health Checks Guide

This document describes the monitoring and health check capabilities in RustiFlow, designed to support operational visibility and diagnostics.

## Overview

RustiFlow provides:
- **Structured Logging** - Consistent, parseable log output with timestamps and levels
- **Health Checks** - Real-time component status monitoring
- **Diagnostic Reports** - JSON-formatted health reports for integration with monitoring systems

## Structured Logging

### Initialization

Initialize logging at startup with your desired default level:

```rust
use rustiflow::logging;
use log::Level;

fn main() {
    // Initialize with Info level (can be overridden by RUST_LOG env var)
    logging::init_logging(Level::Info);
    log::info!("RustiFlow starting");
}
```

### Environment Variables

Control logging level with the `RUST_LOG` environment variable:

```bash
# Debug level logging
RUST_LOG=debug cargo run

# Info level (default)
RUST_LOG=info cargo run

# Only errors
RUST_LOG=error cargo run

# Trace level (verbose)
RUST_LOG=trace cargo run
```

### Log Levels

- **ERROR** - Operation failed, immediate attention needed
- **WARN** - Operation succeeded with degradation or unexpected conditions
- **INFO** - Significant state changes (startup, transitions, major events)
- **DEBUG** - Detailed operational flow (packet counts, flow timeouts)
- **TRACE** - Very detailed trace information (individual packet processing)

### Logging Best Practices

1. **Log at Error Boundaries** - Only log at the point where an error is handled, not at every layer
2. **Include Context** - Add relevant flow keys, packet counts, or identifiers
3. **Avoid Secrets** - Never log passwords, tokens, or sensitive data
4. **Use Appropriate Levels** - Don't over-use DEBUG for high-frequency events

Example:

```rust
// GOOD: Log at error boundary
match process_packet(&pkt) {
    Ok(flow_id) => log::debug!("Processed packet for flow {}", flow_id),
    Err(e) => log::error!("Packet processing failed: {}", e),
}

// AVOID: Logging at every function call
fn parse_packet(data: &[u8]) -> Result<Packet> {
    log::debug!("parse_packet called");  // Too verbose
    let pkt = Packet::from_bytes(data)?;
    log::debug!("parse_packet returning");  // Too verbose
    Ok(pkt)
}
```

## Health Checks

### Using Health Checks

RustiFlow provides real-time component health monitoring:

```rust
use rustiflow::health::{HealthMonitor, HealthCheckable};

let monitor = HealthMonitor::new();

// Register components
monitor.register_check(Box::new(my_component));

// Run all registered checks
let report = monitor.run_checks();

println!("System Status: {}", report.overall_status);
for result in report.components {
    println!("  {}: {} ({}ms)", 
        result.component, 
        result.status, 
        result.check_duration_ms);
}
```

### Health Status Levels

- **Healthy** - Component is operating normally
- **Degraded** - Component is operational but with reduced capability (e.g., packet loss, high latency)
- **Unhealthy** - Component is not operational and should not be used

### Implementing Health Checks

Implement the `HealthCheckable` trait for your components:

```rust
use rustiflow::health::{HealthCheckable, HealthCheckResult};

struct MyComponent {
    state: State,
}

impl HealthCheckable for MyComponent {
    fn health_check(&self) -> HealthCheckResult {
        // Check should complete quickly (< 100ms)
        let start = std::time::Instant::now();
        
        let status = if self.state.is_operational() {
            rustiflow::health::HealthStatus::Healthy
        } else if self.state.has_errors() {
            rustiflow::health::HealthStatus::Degraded
        } else {
            rustiflow::health::HealthStatus::Unhealthy
        };
        
        let duration_ms = start.elapsed().as_millis();
        
        HealthCheckResult {
            component: "my-component".to_string(),
            status,
            message: format!("Processed {} flows", self.state.flow_count()),
            timestamp: chrono::Local::now(),
            check_duration_ms: duration_ms,
        }
    }

    fn component_name(&self) -> &str {
        "my-component"
    }
}
```

### Health Check Guidelines

1. **Quick Checks** - Health checks should complete in < 100ms
2. **No Side Effects** - Checks should not modify component state
3. **Useful Messages** - Include specific information (e.g., connection status, buffer usage)
4. **Error Handling** - Failed checks should report degraded/unhealthy, not panic

## Health Reports

Health reports provide a JSON-compatible format for external systems:

```json
{
  "status": "Degraded",
  "uptime_secs": 3600,
  "timestamp": "2024-04-19T13:00:00+07:00",
  "components": [
    {
      "component": "packet-capture",
      "status": "Healthy",
      "message": "Capturing at 10Gbps",
      "timestamp": "2024-04-19T13:00:00+07:00",
      "check_duration_ms": 15
    },
    {
      "component": "flow-table",
      "status": "Degraded",
      "message": "Memory usage 85% (1.7GB/2GB)",
      "timestamp": "2024-04-19T13:00:00+07:00",
      "check_duration_ms": 5
    }
  ]
}
```

### Integrating with Monitoring Systems

Export health reports to your monitoring system:

```rust
let report = monitor.run_checks();
let json = report.to_json_string();

// Send to Prometheus, CloudWatch, DataDog, etc.
send_to_monitoring_system(&json);
```

## Operational Considerations

### Log Rotation

For production deployments, rotate logs to prevent disk space exhaustion:

```bash
# Using logrotate
/var/log/rustiflow.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
}
```

### Performance Impact

- Logging adds < 1% overhead at INFO level
- DEBUG/TRACE levels can add 5-10% overhead on high packet rates
- Health checks add < 1% overhead when run every 30 seconds

### Debugging Tips

Enable DEBUG logging to troubleshoot issues:

```bash
RUST_LOG=rustiflow=debug cargo run
```

Look for these key log lines:
- `Starting ...` - Operation beginning
- `Completed ...` - Operation success
- `Failed ...` - Operation failure

### High-Performance Modes

For maximum throughput, use INFO level logging and run health checks every 60 seconds:

```bash
RUST_LOG=info rustiflow --realtime eth0
```

## Metrics to Monitor

Key metrics to watch in a production system:

- **Packet Capture Rate** - Packets/sec processed
- **Flow Table Size** - Active flows in memory
- **Memory Usage** - Heap usage percentage
- **Export Latency** - Time from packet capture to flow export
- **Error Rates** - Failed operations per minute
- **CPU Usage** - Per-core and system average

## Troubleshooting

### No logs appearing

1. Check `RUST_LOG` is set correctly
2. Verify logging::init_logging() is called at startup
3. Check stderr redirection is not suppressed

### Health checks failing

1. Verify components implement HealthCheckable correctly
2. Check for panics in health_check() implementation
3. Ensure checks complete in < 100ms

### High log volume

1. Reduce log level from DEBUG to INFO
2. Disable high-frequency debug logs
3. Consider log sampling for high-rate events

## Related Documentation

- **BUILD.md** - Build and run instructions
- **ERROR_HANDLING.md** - Error handling patterns
- **CLAUDE.md** - Architecture overview
