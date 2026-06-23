# Resilience & Graceful Degradation Guide

This document describes how RustiFlow handles failures gracefully and maintains service availability under adverse conditions.

## Circuit Breaker Pattern

The circuit breaker pattern prevents cascading failures by implementing fast-fail behavior when services are unavailable.

### States

A circuit breaker has three states:

```
Closed -> (failures >= threshold) -> Open -> (timeout) -> HalfOpen -> (success >= threshold) -> Closed
                                              ^                             |
                                              \_________(failure)_________/
```

- **Closed** - Normal operation, requests flow through
- **Open** - Service unavailable, requests fail immediately (fast-fail)
- **Half-Open** - Testing if service recovered, limited requests allowed

### Using Circuit Breakers

```rust
use rustiflow::resilience::CircuitBreaker;
use std::time::Duration;

// Create with default configuration
let cb = CircuitBreaker::new("packet-capture".to_string());

// Or with custom configuration
let cb = CircuitBreaker::with_config(CircuitBreakerConfig {
    failure_threshold: 5,           // Open after 5 failures
    open_timeout: Duration::from_secs(30),  // Try recovering after 30s
    success_threshold: 2,           // Close after 2 successes in half-open
    name: "export".to_string(),
});

// Before attempting an operation
match cb.check() {
    Ok(()) => {
        // Attempt operation
        match perform_operation() {
            Ok(result) => {
                cb.record_success();
                // Use result
            }
            Err(e) => {
                cb.record_failure();
                // Handle error
            }
        }
    }
    Err(_) => {
        // Circuit is open, fail fast
        use_fallback_or_queue_retry();
    }
}
```

## Graceful Degradation

When services are degraded, RustiFlow can reduce features or quality to maintain availability.

### Implementing Degradable Operations

```rust
use rustiflow::resilience::Degradable;
use rustiflow::error::Error;

struct MyComponent;

impl Degradable for MyComponent {
    /// Full-featured operation with all features
    fn full_operation(&mut self) -> Result<String, Error> {
        // Extract all 83 CIC features
        extract_cic_features()
    }

    /// Degraded operation with minimal features
    fn degraded_operation(&mut self) -> String {
        // Extract only basic features when under load
        extract_basic_features().unwrap_or_default()
    }
}
```

### Using Degradation Manager

```rust
use rustiflow::resilience::DegradationManager;

let component = MyComponent;
let mut manager = DegradationManager::new(component, "feature-extraction".to_string());

// Automatically degrades on repeated failures
let result = manager.execute();

// Access underlying circuit breaker for monitoring
let circuit = manager.circuit_breaker();
println!("Circuit state: {}", circuit.state());
```

## Operational Patterns

### Pattern 1: Fast-Fail with Retry Queue

When a service is unavailable (circuit open), queue the request for retry:

```rust
let cb = CircuitBreaker::new("export".to_string());

match cb.check() {
    Ok(()) => export_flow(flow),
    Err(_) => {
        // Circuit open, queue for later retry
        retry_queue.push(flow);
    }
}
```

### Pattern 2: Degraded Mode for High Load

When feature extraction is slow, switch to faster (fewer) features:

```rust
let mut manager = DegradationManager::new(
    FeatureExtractor::new(),
    "feature-extraction".to_string()
);

// Automatically tries full CIC features, falls back to basic on repeated slowness
let features = manager.execute();
```

### Pattern 3: Monitoring Health During Degradation

```rust
let monitor = HealthMonitor::new();

// Register circuit breaker health checks
monitor.register_check(Box::new(CircuitBreakerHealth {
    circuit: circuit_breaker.clone(),
}));

// Get status including degradation state
let report = monitor.run_checks();
```

## Configuration Guidelines

### Failure Threshold

- **5** (default) - Typical for network operations
- **3** - Aggressive, fail fast
- **10+** - Conservative, tolerate more failures

```rust
// Network packets - fail fast
failure_threshold: 3,

// Storage operations - more tolerant
failure_threshold: 8,
```

### Open Timeout

- **30 seconds** (default) - For network services
- **5 seconds** - For local operations
- **60+ seconds** - For slow services

```rust
// Database connection failures
open_timeout: Duration::from_secs(60),

// Packet capture timeout
open_timeout: Duration::from_secs(10),
```

### Success Threshold

- **2** (default) - Requires 2 successful tests before closing
- **1** - Immediate recovery
- **3+** - Conservative, require more proof of recovery

## Performance Impact

- **Closed state**: < 1% overhead (single lock check)
- **Open state**: < 0.1% overhead (fast-fail)
- **Half-open state**: Depends on operation, monitors transition

## Troubleshooting

### Circuit keeps opening

1. Check failure threshold is reasonable
2. Verify underlying service is actually available
3. Review application logs for repeated error patterns
4. Consider increasing open_timeout if recovery takes time

### Service stays degraded

1. Ensure success_threshold is reachable
2. Check that the operation can actually succeed
3. Monitor circuit transitions with logging
4. Consider manual reset for testing: `cb.reset()`

### High failure rates

1. Enable DEBUG logging: `RUST_LOG=debug`
2. Monitor circuit state changes
3. Check underlying service health
4. Consider adjusting thresholds

## Monitoring Circuit Breakers

### Logging

Enable DEBUG logging to see circuit state changes:

```bash
RUST_LOG=debug rustiflow --realtime eth0 cic
```

Look for these log lines:
- `circuit opened after X failures`
- `circuit half-open for testing`
- `circuit closed after recovery`
- `circuit reopened after failure in half-open state`

### Health Checks

Circuit breaker state is reported in health checks:

```rust
let report = monitor.run_checks();
// Includes circuit state in JSON report
println!("{}", report.to_json_string());
```

## Best Practices

1. **Name Circuits Clearly** - Use descriptive names like "packet-capture", "export", "flow-table"
2. **Monitor State Transitions** - Log circuit state changes for visibility
3. **Set Appropriate Thresholds** - Test with realistic load to find right values
4. **Use Degradation** - Don't just fail, provide reduced functionality
5. **Test Recovery** - Verify half-open state successfully triggers recovery
6. **Avoid Cascading** - Stop at circuit boundary, don't propagate failures upstream

## Integration with Error Handling

Circuit breakers work with the unified error handling framework:

```rust
use rustiflow::error::Error;
use rustiflow::error_handler::ExponentialBackoffPolicy;

// Circuit breaker detects repeated failures
cb.record_failure();

// Then retry with exponential backoff
let policy = ExponentialBackoffPolicy::default();
error_handler::execute_with_retry(&policy, || {
    // Retry operation with backoff
})
```

## Related Documentation

- **ERROR_HANDLING.md** - Error taxonomy and handling patterns
- **MONITORING.md** - Health checks and logging
- **BUILD.md** - Build and runtime configuration
