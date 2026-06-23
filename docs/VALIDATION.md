# Input Validation Guide

This document describes the input validation framework in RustiFlow for ensuring configuration and data integrity.

## Overview

RustiFlow provides a comprehensive validation framework to:
- Validate configuration parameters before use
- Sanitize user input to prevent invalid states
- Check network data for obvious malformations
- Provide clear error messages for invalid input

## Core Concepts

### Validation Trait

Types that need validation implement the `Validatable` trait:

```rust
use rustiflow::validation::Validatable;

struct MyConfig {
    timeout: u64,
    port: u16,
}

impl Validatable for MyConfig {
    fn validate(&self) -> ValidationResult<()> {
        validate_timeout_seconds(self.timeout)?;
        validate_port(self.port)?;
        Ok(())
    }
}

// Use it
let config = MyConfig { timeout: 30, port: 8080 };
config.validate()?;
```

### Validation Errors

Validation errors provide specific reasons:

```rust
pub enum ValidationError {
    MissingRequired(String),        // Required field is missing
    OutOfRange { ... },              // Value outside acceptable range
    InvalidFormat { ... },           // Value format is wrong
    ConfigConflict(String),          // Conflicts with other settings
    Custom(String),                  // Custom validation failed
}
```

## Common Validators

### IP Address Validation

```rust
use rustiflow::validation::validate_ip_address;

let ip = validate_ip_address("192.168.1.1")?;  // Ok
let ip = validate_ip_address("999.999.999.999")?;  // Error: InvalidFormat
```

Supports both IPv4 and IPv6:
- `192.168.1.1` ✓
- `::1` ✓
- `2001:db8::1` ✓

### Port Validation

```rust
use rustiflow::validation::validate_port;

let port = validate_port(8080)?;   // Ok
let port = validate_port(0)?;      // Error: InvalidFormat
```

Valid range: 1-65535

### Timeout Validation

```rust
use rustiflow::validation::validate_timeout_seconds;

let timeout = validate_timeout_seconds(30)?;    // Ok
let timeout = validate_timeout_seconds(0)?;     // Error: OutOfRange
let timeout = validate_timeout_seconds(100000)?; // Error: OutOfRange
```

Valid range: 1-86400 seconds (1 second to 1 day)

### Percentage Validation

```rust
use rustiflow::validation::validate_percentage;

let pct = validate_percentage(50.0)?;   // Ok
let pct = validate_percentage(100.1)?;  // Error: OutOfRange
```

Valid range: 0.0-100.0

### String Validation

```rust
use rustiflow::validation::validate_non_empty_string;

let name = validate_non_empty_string("myservice", "service_name")?;  // Ok
let name = validate_non_empty_string("", "service_name")?;           // Error: MissingRequired
```

### File Path Validation

```rust
use rustiflow::validation::validate_file_path;

let path = validate_file_path("/path/to/file.pcap")?;  // Ok if exists and is file
let path = validate_file_path("/nonexistent")?;        // Error: Custom
```

### Directory Validation

```rust
use rustiflow::validation::validate_directory_path;

let path = validate_directory_path("/var/log")?;  // Ok if exists or can be created
```

## Data Sanitization

### Logging Sanitization

Remove control characters and limit length for safe logging:

```rust
use rustiflow::validation::sanitize_for_logging;

let user_input = "Hello\nWorld\x00";
let safe = sanitize_for_logging(user_input);  // "HelloWorld"

// Limits to 256 characters
let long_str = "a".repeat(300);
let safe = sanitize_for_logging(&long_str);   // 256 character string
```

### Network Data Sanitization

Check for obviously invalid packet data:

```rust
use rustiflow::validation::sanitize_network_data;

let packet = &[1, 2, 3, 4];
let safe = sanitize_network_data(packet)?;    // Ok

let empty = &[];
let safe = sanitize_network_data(empty)?;     // Error: Custom

let too_large = vec![0u8; 100000];
let safe = sanitize_network_data(&too_large)?; // Error: OutOfRange
```

Valid range: 1-65535 bytes

## Usage Patterns

### Configuration Validation

Validate configuration immediately after loading:

```rust
use rustiflow::validation::{Validatable, validate_non_empty_string, validate_timeout_seconds};

struct AppConfig {
    interface: String,
    timeout: u64,
    output_file: String,
}

impl Validatable for AppConfig {
    fn validate(&self) -> ValidationResult<()> {
        validate_non_empty_string(&self.interface, "interface")?;
        validate_timeout_seconds(self.timeout)?;
        validate_non_empty_string(&self.output_file, "output_file")?;
        
        // Custom validation
        if self.timeout < 1 {
            return Err(ValidationError::OutOfRange {
                field: "timeout".to_string(),
                min: "1".to_string(),
                max: "86400".to_string(),
                actual: self.timeout.to_string(),
            });
        }
        
        Ok(())
    }
}

// In main
let config = load_config()?;
config.validate()?;  // Fails if any validation error
```

### Argument Validation

Validate command-line arguments:

```rust
use rustiflow::validation::validate_ip_address;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    
    if args.len() < 2 {
        return Err(ValidationError::MissingRequired("interface".to_string()));
    }
    
    let interface = validate_non_empty_string(&args[1], "interface")?;
    
    // Use validated interface
}
```

### Input Sanitization Before Processing

Sanitize user input before storage or logging:

```rust
use rustiflow::validation::sanitize_for_logging;

fn log_packet_info(data: &[u8]) {
    let hex = format!("{:x?}", &data[..std::cmp::min(32, data.len())]);
    let safe_hex = sanitize_for_logging(&hex);
    log::debug!("Packet: {}", safe_hex);
}
```

## Error Handling

Validation errors integrate with RustiFlow's error handling:

```rust
use rustiflow::validation::ValidationError;
use rustiflow::error::Error;

// Convert to Error type
let val_err = ValidationError::MissingRequired("port".to_string());
let err: Error = val_err.into();

// Handle in error handling chain
match config.validate() {
    Ok(()) => println!("Config valid"),
    Err(e) => log::error!("Config invalid: {}", e),
}
```

## Best Practices

1. **Validate Early** - Validate configuration/input immediately after loading
2. **Specific Errors** - Use specific `ValidationError` variants for clarity
3. **Clear Messages** - Include field names and expected values in error messages
4. **Fail Fast** - Return first validation error, don't accumulate
5. **Type Safety** - Let validators enforce constraints at compile time where possible
6. **Sanitize Output** - Always sanitize before logging/storing user input

## Performance Impact

- **Validation**: < 0.1% overhead for typical configurations
- **Sanitization**: < 1% overhead for logging sanitization
- **Network Data Checks**: < 0.1% overhead (single bounds check)

## Common Mistakes to Avoid

### ❌ Invalid Range Checks
```rust
// BAD: Doesn't prevent port 0
if port > 65535 {
    return Err(...);
}

// GOOD: Check lower and upper bounds
if port == 0 || port > 65535 {
    return Err(...);
}
```

### ❌ Incomplete String Validation
```rust
// BAD: Allows whitespace-only strings
if s.is_empty() {
    return Err(...);
}

// GOOD: Check trimmed value
if s.trim().is_empty() {
    return Err(...);
}
```

### ❌ Missing Network Data Validation
```rust
// BAD: Process without size check
process_packet(data)

// GOOD: Validate first
sanitize_network_data(data)?;
process_packet(data)
```

## Troubleshooting

### Validation Failing Unexpectedly

1. Check exact error message for specific reason
2. Verify value is in acceptable range
3. For strings, check for whitespace
4. For files, verify they exist and permissions allow access

### False Negatives

If validation passes but value is still invalid:
1. Implement custom validation in `Validatable::validate()`
2. Add additional checks for cross-field constraints
3. Validate at multiple points (config load + usage)

## Related Documentation

- **ERROR_HANDLING.md** - Error taxonomy and handling patterns
- **MONITORING.md** - Logging and monitoring
- **BUILD.md** - Configuration file formats
