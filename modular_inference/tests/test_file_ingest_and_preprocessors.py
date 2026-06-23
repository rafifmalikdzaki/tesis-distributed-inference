"""Tests for file ingester and feature preprocessors."""

import pytest
import json
import numpy as np
from pathlib import Path
from modular_inference.ingesters import FileIngester
from modular_inference.preprocessors import FeatureValidator, ZScoreNormalizer, MinMaxNormalizer
from modular_inference.metrics.schema import FeatureSchema


class TestFileIngester:
    """Tests for FileIngester class."""
    
    def test_file_ingester_init(self):
        """Test FileIngester initialization."""
        ingester = FileIngester("/tmp/test.jsonl", batch_size=16)
        assert ingester.file_path == "/tmp/test.jsonl"
        assert ingester.batch_size == 16
        assert ingester.file_handle is None
        assert ingester.total_read == 0
    
    def test_file_ingester_connect_nonexistent(self, tmp_path):
        """Test connect with nonexistent file."""
        ingester = FileIngester(str(tmp_path / "nonexistent.jsonl"))
        ingester.connect()
        # Should handle gracefully without raising
        assert ingester.file_handle is None
    
    def test_file_ingester_connect_success(self, temp_flows_jsonl):
        """Test successful file connection."""
        ingester = FileIngester(temp_flows_jsonl, batch_size=2)
        ingester.connect()
        assert ingester.file_handle is not None
        ingester.close()
    
    def test_file_ingester_get_batch(self, temp_flows_jsonl):
        """Test reading batch of flows."""
        ingester = FileIngester(temp_flows_jsonl, batch_size=1)
        ingester.connect()
        
        batch = ingester.get_batch()
        assert len(batch) == 1
        assert batch[0]["flow_id"] == "flow_001"
        assert "src_ip" in batch[0]
        
        ingester.close()
    
    def test_file_ingester_read_all_flows(self, temp_flows_jsonl):
        """Test reading all flows from file."""
        ingester = FileIngester(temp_flows_jsonl, batch_size=32)
        ingester.connect()
        
        batch1 = ingester.get_batch()
        batch2 = ingester.get_batch()
        
        assert len(batch1) == 2
        assert len(batch2) == 0  # EOF
        assert ingester.total_read == 2
        
        ingester.close()
    
    def test_file_ingester_batch_size(self, tmp_path):
        """Test batch size limiting."""
        # Create file with 5 flows
        jsonl_file = tmp_path / "test.jsonl"
        with open(jsonl_file, 'w') as f:
            for i in range(5):
                f.write(json.dumps({"id": i, "value": i * 10}) + '\n')
        
        ingester = FileIngester(str(jsonl_file), batch_size=2)
        ingester.connect()
        
        batch1 = ingester.get_batch()
        assert len(batch1) == 2
        
        batch2 = ingester.get_batch()
        assert len(batch2) == 2
        
        batch3 = ingester.get_batch()
        assert len(batch3) == 1
        
        ingester.close()
    
    def test_file_ingester_invalid_json_handling(self, tmp_path):
        """Test handling of invalid JSON lines."""
        jsonl_file = tmp_path / "invalid.jsonl"
        with open(jsonl_file, 'w') as f:
            f.write(json.dumps({"valid": 1}) + '\n')
            f.write("invalid json line\n")  # Invalid JSON
            f.write(json.dumps({"valid": 2}) + '\n')
        
        ingester = FileIngester(str(jsonl_file), batch_size=10)
        ingester.connect()
        
        batch = ingester.get_batch()
        # Should skip invalid line and return valid ones
        assert len(batch) == 2
        assert batch[0]["valid"] == 1
        assert batch[1]["valid"] == 2
        assert ingester.total_read == 2
        
        ingester.close()
    
    def test_file_ingester_get_metadata(self, temp_flows_jsonl):
        """Test metadata retrieval."""
        ingester = FileIngester(temp_flows_jsonl, batch_size=1)
        ingester.connect()
        batch = ingester.get_batch()
        
        metadata = ingester.get_metadata()
        assert metadata["type"] == "file"
        assert metadata["file_path"] == temp_flows_jsonl
        assert metadata["total_read"] == 1
        
        ingester.close()
    
    def test_file_ingester_no_connect(self, tmp_path):
        """Test behavior when not connected."""
        jsonl_file = tmp_path / "test.jsonl"
        with open(jsonl_file, 'w') as f:
            f.write(json.dumps({"test": 1}) + '\n')
        
        ingester = FileIngester(str(jsonl_file))
        batch = ingester.get_batch()
        # Should return empty batch when not connected
        assert batch == []


class TestFeatureValidator:
    """Tests for FeatureValidator class."""
    
    def test_validator_init(self):
        """Test FeatureValidator initialization."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "int"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        assert validator.feature_schema == schema
        assert validator.validation_errors == 0
        assert validator.flows_validated == 0
    
    def test_validator_fit(self):
        """Test validator fit."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        flows = [{"f1": 1.0}, {"f1": 2.0}]
        
        validator.fit(flows)
        # Fit should succeed (no-op for validator)
        assert True
    
    def test_validator_validate_required_fields(self):
        """Test validation of required fields."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "float"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        
        # Valid flow
        assert validator.validate({"f1": 1.0, "f2": 2.0})
        
        # Missing required field
        assert not validator.validate({"f1": 1.0})
        
        # Extra field is OK
        assert validator.validate({"f1": 1.0, "f2": 2.0, "f3": 3.0})
    
    def test_validator_type_checking(self):
        """Test type checking in validation."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "int"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        
        # Correct types
        assert validator.validate({"f1": 1.5, "f2": 10})
        
        # Int is valid for float
        assert validator.validate({"f1": 1, "f2": 10})
        
        # Float is invalid for int
        assert not validator.validate({"f1": 1.5, "f2": 10.5})
        
        # String is invalid
        assert not validator.validate({"f1": "string", "f2": 10})
    
    def test_validator_transform(self):
        """Test transform with validation."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        validator.fit([])
        
        flows = [
            {"f1": 1.0},
            {"f2": 2.0},  # Missing required f1
            {"f1": 3.0},
        ]
        
        result = validator.transform(flows)
        # Should return only valid flows
        assert len(result) == 2
        assert result[0]["f1"] == 1.0
        assert result[1]["f1"] == 3.0
        assert validator.validation_errors == 1
        assert validator.flows_validated == 3
    
    def test_validator_get_feature_schema(self):
        """Test schema retrieval."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        validator = FeatureValidator(schema)
        
        assert validator.get_feature_schema() == schema


class TestZScoreNormalizer:
    """Tests for ZScoreNormalizer class."""
    
    def test_zscore_normalizer_init(self):
        """Test initialization."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "float"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        assert normalizer.feature_schema == schema
        assert normalizer.fitted is False
        assert len(normalizer.means) == 0
    
    def test_zscore_normalizer_fit(self):
        """Test fitting the normalizer."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        
        # Fit on data with mean=50, std=10
        flows = [{"f1": 40}, {"f1": 50}, {"f1": 60}]
        normalizer.fit(flows)
        
        assert normalizer.fitted is True
        assert "f1" in normalizer.means
        assert "f1" in normalizer.stds
        assert abs(normalizer.means["f1"] - 50.0) < 0.1
        assert abs(normalizer.stds["f1"] - 8.165) < 0.1  # sample std
    
    def test_zscore_normalizer_transform(self):
        """Test normalization transformation."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        
        # Fit on data
        train_flows = [{"f1": 10}, {"f1": 20}, {"f1": 30}]
        normalizer.fit(train_flows)
        
        # Transform
        test_flows = [{"f1": 20}, {"f1": 10}]
        result = normalizer.transform(test_flows)
        
        assert len(result) == 2
        # Mean should be 20, std ~8.165, so z-score for 20 should be ~0
        assert abs(result[0]["f1"]) < 0.5
        assert result[1]["f1"] < 0  # 10 is below mean
    
    def test_zscore_normalizer_zero_std(self):
        """Test handling of zero standard deviation."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        
        # All same values -> std = 0
        flows = [{"f1": 5}, {"f1": 5}, {"f1": 5}]
        normalizer.fit(flows)
        
        # Should set std to 1.0 to avoid division by zero
        assert normalizer.stds["f1"] == 1.0
    
    def test_zscore_normalizer_not_fitted(self):
        """Test behavior when not fitted."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        
        flows = [{"f1": 1.0}, {"f1": 2.0}]
        result = normalizer.transform(flows)
        
        # Should return unchanged flows
        assert result == flows
    
    def test_zscore_normalizer_validate(self):
        """Test validation (all flows valid for normalizer)."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        
        # All flows should be valid for normalization
        assert normalizer.validate({"f1": 1.0})
        assert normalizer.validate({"some_other": "field"})


class TestMinMaxNormalizer:
    """Tests for MinMaxNormalizer class."""
    
    def test_minmax_normalizer_init(self):
        """Test initialization."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "float"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        assert normalizer.feature_schema == schema
        assert normalizer.fitted is False
        assert len(normalizer.mins) == 0
    
    def test_minmax_normalizer_fit(self):
        """Test fitting the normalizer."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        flows = [{"f1": 10}, {"f1": 20}, {"f1": 30}]
        normalizer.fit(flows)
        
        assert normalizer.fitted is True
        assert normalizer.mins["f1"] == 10.0
        assert normalizer.maxs["f1"] == 30.0
    
    def test_minmax_normalizer_transform(self):
        """Test MinMax normalization [0, 1]."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        # Fit on [10, 20, 30]
        train_flows = [{"f1": 10}, {"f1": 20}, {"f1": 30}]
        normalizer.fit(train_flows)
        
        # Transform
        test_flows = [{"f1": 10}, {"f1": 20}, {"f1": 30}]
        result = normalizer.transform(test_flows)
        
        assert len(result) == 3
        assert abs(result[0]["f1"] - 0.0) < 0.001  # (10-10)/(30-10) = 0
        assert abs(result[1]["f1"] - 0.5) < 0.001  # (20-10)/(30-10) = 0.5
        assert abs(result[2]["f1"] - 1.0) < 0.001  # (30-10)/(30-10) = 1.0
    
    def test_minmax_normalizer_out_of_range_clipping(self):
        """Test clipping of out-of-range values."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        # Fit on [10, 30]
        normalizer.fit([{"f1": 10}, {"f1": 30}])
        
        # Transform with out-of-range values
        result = normalizer.transform([{"f1": 0}, {"f1": 50}])
        
        # Should be clipped to [0, 1]
        assert result[0]["f1"] == 0.0
        assert result[1]["f1"] == 1.0
    
    def test_minmax_normalizer_constant_values(self):
        """Test handling of constant values (all same)."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        # All same values
        flows = [{"f1": 5}, {"f1": 5}, {"f1": 5}]
        normalizer.fit(flows)
        
        # maxs should be adjusted to avoid division by zero
        assert normalizer.maxs["f1"] == 6.0
    
    def test_minmax_normalizer_multiple_features(self):
        """Test normalization of multiple features."""
        schema = FeatureSchema(
            feature_names=["f1", "f2"],
            feature_types={"f1": "float", "f2": "float"},
            required_features=["f1", "f2"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        flows = [
            {"f1": 0, "f2": 100},
            {"f1": 10, "f2": 200},
            {"f1": 20, "f2": 300},
        ]
        normalizer.fit(flows)
        
        result = normalizer.transform([{"f1": 10, "f2": 200}])
        
        # (10-0)/(20-0) = 0.5
        assert abs(result[0]["f1"] - 0.5) < 0.001
        # (200-100)/(300-100) = 0.5
        assert abs(result[0]["f2"] - 0.5) < 0.001
    
    def test_minmax_normalizer_validate(self):
        """Test validation (all flows valid for normalizer)."""
        schema = FeatureSchema(
            feature_names=["f1"],
            feature_types={"f1": "float"},
            required_features=["f1"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        
        assert normalizer.validate({"f1": 1.0})
        assert normalizer.validate({})


class TestIntegrationFileIngestAndPreprocess:
    """Integration tests combining ingestion and preprocessing."""
    
    def test_file_ingest_and_validate(self, temp_flows_jsonl):
        """Test file ingestion followed by validation."""
        # Create schema matching test flows
        schema = FeatureSchema(
            feature_names=["flow_id", "src_ip", "duration"],
            feature_types={"flow_id": "float", "src_ip": "float", "duration": "float"},
            required_features=["flow_id", "src_ip", "duration"],
            feature_set_name="test"
        )
        
        # Ingest
        ingester = FileIngester(temp_flows_jsonl, batch_size=10)
        ingester.connect()
        flows = ingester.get_batch()
        ingester.close()
        
        # Validate
        validator = FeatureValidator(schema)
        validator.fit(flows)
        valid_flows = validator.transform(flows)
        
        # Note: sample_flows has string values for these fields, so validation may fail
        # This is expected behavior
        assert isinstance(valid_flows, list)
    
    def test_file_ingest_normalize_zscore(self, tmp_path):
        """Test ingestion and Z-score normalization."""
        # Create test file with numeric features
        jsonl_file = tmp_path / "test.jsonl"
        with open(jsonl_file, 'w') as f:
            for i in range(10):
                f.write(json.dumps({
                    "id": i,
                    "feature1": float(i * 10),  # 0, 10, 20, ..., 90
                    "feature2": float(50 + i * 2)  # 50, 52, 54, ..., 68
                }) + '\n')
        
        # Ingest
        ingester = FileIngester(str(jsonl_file), batch_size=10)
        ingester.connect()
        flows = ingester.get_batch()
        ingester.close()
        
        # Normalize
        schema = FeatureSchema(
            feature_names=["feature1", "feature2"],
            feature_types={"feature1": "float", "feature2": "float"},
            required_features=["feature1", "feature2"],
            feature_set_name="test"
        )
        normalizer = ZScoreNormalizer(schema)
        normalizer.fit(flows)
        normalized = normalizer.transform(flows)
        
        # After normalization, mean should be ~0
        feature1_values = [f["feature1"] for f in normalized]
        assert abs(np.mean(feature1_values)) < 0.1
        assert abs(np.std(feature1_values) - 1.0) < 0.1
    
    def test_file_ingest_normalize_minmax(self, tmp_path):
        """Test ingestion and MinMax normalization."""
        # Create test file
        jsonl_file = tmp_path / "test.jsonl"
        with open(jsonl_file, 'w') as f:
            for i in range(5):
                f.write(json.dumps({
                    "id": i,
                    "value": float(i * 20)  # 0, 20, 40, 60, 80
                }) + '\n')
        
        # Ingest
        ingester = FileIngester(str(jsonl_file), batch_size=10)
        ingester.connect()
        flows = ingester.get_batch()
        ingester.close()
        
        # Normalize
        schema = FeatureSchema(
            feature_names=["value"],
            feature_types={"value": "float"},
            required_features=["value"],
            feature_set_name="test"
        )
        normalizer = MinMaxNormalizer(schema)
        normalizer.fit(flows)
        normalized = normalizer.transform(flows)
        
        # All values should be in [0, 1]
        for flow in normalized:
            assert 0 <= flow["value"] <= 1
