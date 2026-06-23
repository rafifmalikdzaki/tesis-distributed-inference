# Error Handling & Recovery Framework

Phase 1 introduces a unified error handling framework across all components. This document describes how to use and extend the framework.

**Audience:** Developers working on any component in tesis-research (Rust, C, C++, Python)

## Overview

### Design Principles

1. **Explicit Error Types** - All errors must be explicitly defined, not caught generically
2. **Result-Based Control Flow** - Use `Result<T>` instead of exceptions/null checks
3. **Recoverable by Default** - Distinguish between fatal and recoverable errors
4. **Propagation Clarity** - Clear error propagation paths using `?` operator (Rust) or explicit returns
5. **Logging at Error Boundaries** - Log errors where they occur, not in intermediate handlers

### Error Categories

```
System Errors
├── I/O Errors (file/network/device access)
├── Permission Errors (insufficient privileges)
├── Configuration Errors (invalid parameters)
├── Resource Exhaustion (memory, file descriptors)
└── Platform Errors (unsupported features)

Data Errors
├── Parsing Errors (invalid format)
├── Validation Errors (constraints violated)
├── State Errors (illegal state transitions)
└── Bounds Errors (out of range)

Operational Errors
├── Timeout Errors (operation took too long)
├── Unavailable Errors (service/resource down)
├── Concurrent Access Errors (lock contention)
└── IPC Errors (message queue, socket)
```

---

## Rust Error Handling

### Result Type

Standard `Result<T, E>` enum used throughout:

```rust
pub type Result<T> = std::result::Result<T, Error>;
```

### Define Custom Error Types

**Option 1: Using thiserror (Recommended)**

```rust
use thiserror::Error;

#[derive(Error, Debug)]
pub enum FlowTableError {
    #[error("Flow not found: {flow_id}")]
    FlowNotFound { flow_id: u64 },
    
    #[error("Invalid flow state: expected {expected}, got {actual}")]
    InvalidState { expected: String, actual: String },
    
    #[error("Memory allocation failed: {0}")]
    MemoryExhausted(#[from] std::alloc::AllocError),
    
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
}

// Use like:
impl FlowTable {
    fn get_flow(&self, flow_id: u64) -> Result<Flow> {
        self.flows
            .get(&flow_id)
            .ok_or_else(|| FlowTableError::FlowNotFound { flow_id })
    }
}
```

**Option 2: Using anyhow (for applications)**

```rust
use anyhow::{Result, Context};

fn process_packet(packet: &[u8]) -> Result<Flow> {
    let header = parse_header(packet)
        .context("Failed to parse packet header")?;
    
    let flow = Flow::from_header(&header)
        .context("Failed to create flow from header")?;
    
    Ok(flow)
}
```

### Error Propagation Patterns

**Pattern 1: Early Return with ?**

```rust
fn read_config(path: &str) -> Result<Config> {
    let content = std::fs::read_to_string(path)?;  // Automatically converts io::Error
    let config: Config = serde_json::from_str(&content)?;
    Ok(config)
}
```

**Pattern 2: Explicit Error Mapping**

```rust
fn load_bpf_program(path: &str) -> Result<Program> {
    std::fs::read(path)
        .map_err(|e| Error::BpfLoadFailed(format!("Cannot read {}: {}", path, e)))?
        .into()
}
```

**Pattern 3: Context Addition**

```rust
fn attach_xdp(interface: &str) -> Result<()> {
    xdp::attach(interface)
        .context(format!("Failed to attach XDP to {}", interface))?;
    Ok(())
}
```

### Error Recovery Examples

**Example 1: Retry Logic**

```rust
use std::time::Duration;

fn connect_with_retry(addr: &str, max_retries: u32) -> Result<Connection> {
    let mut last_error = None;
    
    for attempt in 0..max_retries {
        match Connection::open(addr) {
            Ok(conn) => {
                log::info!("Connected to {} on attempt {}", addr, attempt + 1);
                return Ok(conn);
            }
            Err(e) => {
                log::warn!("Connection attempt {} failed: {}", attempt + 1, e);
                last_error = Some(e);
                
                if attempt < max_retries - 1 {
                    std::thread::sleep(Duration::from_millis(100 * (attempt as u64 + 1)));
                }
            }
        }
    }
    
    Err(last_error.unwrap()).context("All connection attempts failed")
}
```

**Example 2: Graceful Degradation**

```rust
fn get_interface_speed(interface: &str) -> Result<u64> {
    ethtool::get_speed(interface)
        .or_else(|_| {
            // Fallback to default if ethtool fails
            log::warn!("Could not get {} speed, using default", interface);
            Ok(1_000_000_000)  // 1 Gbps default
        })
}
```

**Example 3: Partial Success**

```rust
fn process_flows(flows: Vec<Flow>) -> ProcessResult {
    let mut processed = Vec::new();
    let mut errors = Vec::new();
    
    for flow in flows {
        match process_single_flow(&flow) {
            Ok(result) => processed.push(result),
            Err(e) => {
                log::warn!("Failed to process flow {}: {}", flow.id, e);
                errors.push((flow.id, e));
            }
        }
    }
    
    ProcessResult {
        processed: processed.len(),
        failed: errors.len(),
        errors,
    }
}
```

### Testing Error Cases

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_invalid_config_fails() {
        let result = load_config("nonexistent.json");
        assert!(result.is_err());
        
        if let Err(e) = result {
            assert!(e.to_string().contains("nonexistent"));
        }
    }

    #[test]
    fn test_retry_succeeds_on_second_attempt() {
        // Setup: first call fails, second succeeds
        // (requires mock or test fixture)
        let result = connect_with_retry("127.0.0.1:5000", 3);
        assert!(result.is_ok());
    }
}
```

---

## C Error Handling

For C code in argus-tesis and related components.

### Error Return Codes

Establish consistent convention:

```c
typedef enum {
    ARG_OK = 0,
    ARG_ERROR = 1,
    ARG_ENOMEM = 2,         // Out of memory
    ARG_EINVAL = 3,         // Invalid argument
    ARG_ENODEV = 4,         // Device not found
    ARG_EACCES = 5,         // Permission denied
    ARG_ENOSYS = 6,         // Not implemented
} argus_status_t;

// Function signature
int argus_read_config(const char *path, config_t *out) {
    if (!path || !out) return ARG_EINVAL;
    
    FILE *f = fopen(path, "r");
    if (!f) {
        perror("fopen");
        return ARG_ENODEV;  // Or use errno
    }
    
    // ... process file ...
    
    fclose(f);
    return ARG_OK;
}
```

### Error Context in C

Since C has no exception handling, use wrapper structs:

```c
typedef struct {
    int status;
    char *message;
    char *context;
} argus_result_t;

argus_result_t parse_packet(const uint8_t *packet, size_t len) {
    argus_result_t result = {ARG_OK, NULL, NULL};
    
    if (len < MIN_PACKET_SIZE) {
        result.status = ARG_EINVAL;
        result.message = "Packet too small";
        return result;
    }
    
    // ... parse ...
    
    return result;
}

// Usage
argus_result_t res = parse_packet(data, data_len);
if (res.status != ARG_OK) {
    syslog(LOG_ERR, "[%s] %s", res.context, res.message);
    free(res.message);
    free(res.context);
}
```

### Error Propagation in C

Use goto for cleanup:

```c
int process_flows(const char *filename) {
    FILE *f = NULL;
    char *buffer = NULL;
    int status = ARG_OK;
    
    f = fopen(filename, "r");
    if (!f) {
        syslog(LOG_ERR, "Cannot open %s: %s", filename, strerror(errno));
        return ARG_ENODEV;
    }
    
    buffer = malloc(BUFFER_SIZE);
    if (!buffer) {
        status = ARG_ENOMEM;
        syslog(LOG_ERR, "Memory allocation failed");
        goto cleanup;
    }
    
    // Process buffer...
    
cleanup:
    if (buffer) free(buffer);
    if (f) fclose(f);
    return status;
}
```

---

## Python Error Handling

For Python components in ids-tesis and RustiFlow integrations.

### Define Custom Exceptions

```python
class TesisError(Exception):
    """Base exception for all tesis-research errors"""
    pass

class ConfigError(TesisError):
    """Invalid configuration"""
    pass

class FlowTableError(TesisError):
    """Flow table operation failed"""
    pass

class PacketError(TesisError):
    """Packet processing error"""
    pass

class TimeoutError(TesisError):
    """Operation timeout"""
    pass
```

### Error Recovery Patterns

**Pattern 1: Context Manager for Resource Cleanup**

```python
import contextlib
import logging

@contextlib.contextmanager
def open_pcap(filename):
    """Context manager for PCAP file handling"""
    pcap = None
    try:
        pcap = Pcap.open(filename)
        yield pcap
    except FileNotFoundError:
        logging.error(f"PCAP file not found: {filename}")
        raise
    except Exception as e:
        logging.error(f"Error opening PCAP: {e}")
        raise
    finally:
        if pcap:
            pcap.close()

# Usage
try:
    with open_pcap("traffic.pcap") as pcap:
        for packet in pcap:
            process_packet(packet)
except PacketError as e:
    logging.warning(f"Skipping invalid packet: {e}")
```

**Pattern 2: Retry with Exponential Backoff**

```python
import time
import random

def retry_with_backoff(func, max_retries=3, base_delay=0.1):
    """Retry function with exponential backoff"""
    last_error = None
    
    for attempt in range(max_retries):
        try:
            return func()
        except (ConnectionError, TimeoutError) as e:
            last_error = e
            if attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt)
                jitter = random.uniform(0, delay * 0.1)
                sleep_time = delay + jitter
                logging.warning(f"Attempt {attempt + 1} failed: {e}. Retrying in {sleep_time:.2f}s")
                time.sleep(sleep_time)
    
    raise last_error

# Usage
flows = retry_with_backoff(lambda: zmq_socket.recv_multipart())
```

**Pattern 3: Partial Success Handling**

```python
def process_flows_batch(flows):
    """Process batch of flows, collecting errors"""
    processed = []
    failed = []
    
    for flow in flows:
        try:
            result = classify_flow(flow)
            processed.append(result)
        except PacketError as e:
            logging.warning(f"Failed to classify flow {flow.id}: {e}")
            failed.append((flow.id, str(e)))
        except Exception as e:
            logging.error(f"Unexpected error for flow {flow.id}: {e}")
            failed.append((flow.id, f"Internal error: {e}"))
    
    return {
        'processed': processed,
        'failed': failed,
        'success_rate': len(processed) / len(flows) if flows else 0
    }
```

### Testing Error Cases

```python
import pytest

def test_config_error_on_missing_file():
    with pytest.raises(ConfigError) as exc_info:
        load_config("nonexistent.yaml")
    assert "nonexistent.yaml" in str(exc_info.value)

def test_retry_succeeds_on_second_attempt(mocker):
    """Test that retry succeeds after initial failure"""
    func = mocker.Mock(side_effect=[ConnectionError(), {"status": "ok"}])
    
    result = retry_with_backoff(func, max_retries=3)
    assert result == {"status": "ok"}
    assert func.call_count == 2
```

---

## Logging Best Practices

Complement error handling with proper logging.

### Logging Levels

- **FATAL/PANIC** (Rust): Unrecoverable, will exit
- **ERROR**: Operation failed, must handle immediately
- **WARNING**: Operation succeeded but with degradation
- **INFO**: Significant events (startup, major transitions)
- **DEBUG**: Detailed operational info
- **TRACE**: Frame-by-frame packet data (verbose)

### When to Log

1. **Log at error boundaries only** - Log where error is handled, not in every layer
2. **Include context** - What were you doing when the error occurred?
3. **Suppress duplicate logs** - Avoid log spam from retry loops
4. **Use structured logging when possible** - Easier for parsing

### Examples

**Good:**
```rust
// Only log at error boundary (where error is handled)
match read_config(path) {
    Ok(config) => log::info!("Loaded config from {}", path),
    Err(e) => log::error!("Failed to load config from {}: {}", path, e),
}
```

**Avoid:**
```rust
// Don't log at every level
fn read_config(path: &str) -> Result<Config> {
    let content = fs::read_to_string(path)
        .map_err(|e| {
            log::error!("fs::read_to_string failed: {}", e);  // Too verbose
            e
        })?;
    // ...
}
```

---

## Error Handling Checklist

Use this when implementing error handling in new code:

- [ ] Identified all possible failure modes
- [ ] Defined specific error types (not generic)
- [ ] Implemented recovery logic for recoverable errors
- [ ] Added logging at error boundaries only
- [ ] Tested error paths (not just happy path)
- [ ] Documented error behavior in function comments
- [ ] Added examples of error recovery in docstrings
- [ ] Considered partial success scenarios (for batch operations)

---

## See Also

- `BUILD.md` - Build and troubleshooting guide
- `CLAUDE.md` - Architecture and component overview
- `.github/copilot-instructions.md` - Development workflow and CI/CD
- Component-specific README files for language-specific patterns

