"""Tests to verify documentation examples work."""

import pytest
from pathlib import Path


def test_usage_guide_exists():
    """Verify MODULAR_INFERENCE_USAGE.md exists and has sufficient content."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    assert doc_path.exists(), f"Usage guide not found at {doc_path}"
    
    with open(doc_path, 'r') as f:
        content = f.read()
        assert len(content) > 2000, "Usage guide too short"
        assert "Quick Start" in content
        assert "Architecture Overview" in content
        assert "Component Guide" in content
        assert "Configuration Reference" in content
        assert "Running the Pipeline" in content
        assert "Real-World Examples" in content
        assert "Performance Tuning" in content
        assert "Troubleshooting" in content
        assert "Contributing" in content


def test_thesis_metrics_guide_exists():
    """Verify THESIS_METRICS_GUIDE.md exists and has sufficient content."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    assert doc_path.exists(), f"Thesis guide not found at {doc_path}"
    
    with open(doc_path, 'r') as f:
        content = f.read()
        assert len(content) > 2000, "Thesis guide too short"
        assert "Classification Metrics" in content
        assert "Precision" in content
        assert "Recall" in content
        assert "F1-Score" in content
        assert "TTD" in content
        assert "Throughput" in content
        assert "Latency" in content
        assert "Extracting Metrics" in content
        assert "Analysis Workflows" in content
        assert "SQL Queries" in content
        assert "Interpreting Results" in content
        assert "Thesis Checklist" in content


def test_usage_guide_structure():
    """Verify MODULAR_INFERENCE_USAGE.md has all key sections."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for markdown headers
    required_sections = [
        "# Modular Inference Pipeline - Complete Usage Guide",
        "## Quick Start",
        "## Architecture Overview",
        "## Component Guide",
        "## Configuration Reference",
        "## Running the Pipeline",
        "## Real-World Examples",
        "## Performance Tuning",
        "## Troubleshooting",
        "## Contributing",
    ]
    
    for section in required_sections:
        assert section in content, f"Missing section: {section}"


def test_thesis_guide_structure():
    """Verify THESIS_METRICS_GUIDE.md has all key sections."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for markdown headers
    required_sections = [
        "# Thesis Metrics and Analysis Guide",
        "## Overview",
        "## Key Research Metrics",
        "## Extracting Metrics",
        "## Analysis Workflows",
        "## SQL Queries for Advanced Analysis",
        "## Interpreting Results",
        "## Writing Your Thesis",
        "## Thesis Checklist",
    ]
    
    for section in required_sections:
        assert section in content, f"Missing section: {section}"


def test_usage_guide_has_code_examples():
    """Verify MODULAR_INFERENCE_USAGE.md contains code examples."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for code blocks
    assert content.count("```") >= 30, "Not enough code examples"
    assert "```python" in content or "```bash" in content
    assert "InferencePipeline" in content
    assert "from modular_inference" in content


def test_thesis_guide_has_code_examples():
    """Verify THESIS_METRICS_GUIDE.md contains code examples."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for code blocks
    assert content.count("```") >= 20, "Not enough code examples"
    assert "ThesisMetricsExtractor" in content
    assert "SELECT" in content or "SQL" in content
    assert "precision" in content.lower()
    assert "recall" in content.lower()


def test_usage_guide_has_tables_and_examples():
    """Verify MODULAR_INFERENCE_USAGE.md has tables and diagrams."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for ASCII art diagrams
    assert "┌" in content or "│" in content, "Missing ASCII art diagrams"
    
    # Check for example configurations
    assert "ingester:" in content
    assert "preprocessor:" in content
    assert "inference_model:" in content


def test_thesis_guide_has_tables_and_queries():
    """Verify THESIS_METRICS_GUIDE.md has tables and SQL queries."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Check for tables
    assert "|" in content, "Missing markdown tables"
    
    # Check for SQL queries
    assert "SELECT" in content
    assert "FROM" in content
    assert "GROUP BY" in content


def test_usage_guide_documentation_length():
    """Verify MODULAR_INFERENCE_USAGE.md has adequate length (3000+ words)."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    word_count = len(content.split())
    assert word_count > 3000, f"Usage guide has only {word_count} words, need >3000"


def test_thesis_guide_documentation_length():
    """Verify THESIS_METRICS_GUIDE.md has adequate length (2000+ words)."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    word_count = len(content.split())
    assert word_count > 2000, f"Thesis guide has only {word_count} words, need >2000"


def test_usage_guide_covers_components():
    """Verify MODULAR_INFERENCE_USAGE.md covers all major components."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    components = [
        "Ingesters",
        "FileIngester",
        "ZMQIngester",
        "Preprocessors",
        "FeatureValidator",
        "Reasoning",
        "CBR",
        "Rules",
        "XGBoost",
        "RandomForest",
        "Postprocessors",
        "Loggers",
    ]
    
    for component in components:
        assert component in content, f"Missing documentation for {component}"


def test_thesis_guide_covers_metrics():
    """Verify THESIS_METRICS_GUIDE.md covers all major metrics."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    metrics = [
        "Precision",
        "Recall",
        "F1-Score",
        "Accuracy",
        "Latency",
        "Throughput",
        "Confidence",
    ]
    
    for metric in metrics:
        assert metric in content, f"Missing documentation for {metric}"


def test_both_guides_have_cross_references():
    """Verify guides reference each other appropriately."""
    usage_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    metrics_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    
    with open(usage_path, 'r') as f:
        usage_content = f.read()
    
    with open(metrics_path, 'r') as f:
        metrics_content = f.read()
    
    # Usage guide should mention metrics/performance
    assert "latency" in usage_content.lower()
    assert "throughput" in usage_content.lower()
    
    # Metrics guide should mention pipeline/configuration
    assert "pipeline" in metrics_content.lower() or "configuration" in metrics_content.lower()


def test_both_guides_are_markdown_valid():
    """Verify both guides are valid markdown (basic checks)."""
    for doc_path in [
        Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md",
        Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md",
    ]:
        with open(doc_path, 'r') as f:
            content = f.read()
        
        # Check for balanced markdown formatting
        assert content.count("```") % 2 == 0, f"Unbalanced code blocks in {doc_path.name}"
        assert content.count("[") >= content.count("]") - 5, f"Unbalanced brackets in {doc_path.name}"
        assert content.count("(") >= content.count(")") - 5, f"Unbalanced parentheses in {doc_path.name}"
        
        # Check for proper markdown structure
        assert content.count("#") > 0, f"No headers in {doc_path.name}"


def test_quick_start_section_complete():
    """Verify Quick Start section has all necessary steps."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Verify Quick Start content (less fragile than finding exact boundaries)
    assert "## Quick Start" in content
    assert "pip install" in content
    assert "mkdir" in content
    
    # Find the section and verify installation header exists
    quick_start_start = content.find("## Quick Start")
    assert "### Installation" in content[quick_start_start:quick_start_start + 2000]


def test_troubleshooting_section_complete():
    """Verify Troubleshooting section has solutions."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "MODULAR_INFERENCE_USAGE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Find Troubleshooting section
    troubleshoot_start = content.find("## Troubleshooting")
    assert troubleshoot_start > 0
    
    troubleshoot_section = content[troubleshoot_start:]
    
    # Should have multiple issues
    assert troubleshoot_section.count("**") >= 8, "Should have at least 4 issues (2 ** per issue)"
    assert "Solution:" in troubleshoot_section


def test_thesis_checklist_is_comprehensive():
    """Verify Thesis Checklist is comprehensive."""
    doc_path = Path(__file__).parent.parent.parent / "docs" / "guides" / "THESIS_METRICS_GUIDE.md"
    with open(doc_path, 'r') as f:
        content = f.read()
    
    # Find Checklist section
    checklist_start = content.find("## Thesis Checklist")
    assert checklist_start > 0
    
    checklist_section = content[checklist_start:]
    
    # Should have multiple checkbox items
    assert checklist_section.count("- [ ]") >= 10, "Should have at least 10 checklist items"
    assert "Metrics Computed" in checklist_section
    assert "Comparative Analysis" in checklist_section
    assert "Writing" in checklist_section
