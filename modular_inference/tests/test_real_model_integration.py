"""Integration tests using the actual trained XGBoost model.

These tests load the real xgboost_cic.joblib from modular_inference/models/
to catch schema mismatches, version incompatibilities, and normalization bugs
that mock-based tests cannot detect.
"""

import json
import os
import pytest
from pathlib import Path

REAL_MODEL_PATH = Path(__file__).parent.parent / "models" / "xgboost_cic.joblib"
REAL_FEATURES_JSON = Path(__file__).parent.parent / "models" / "xgboost_cic.features.json"

pytestmark = pytest.mark.skipif(
    not REAL_MODEL_PATH.exists(),
    reason=f"Real model not found at {REAL_MODEL_PATH}"
)


def _load_feature_names():
    with open(REAL_FEATURES_JSON) as f:
        return json.load(f)["feature_columns"]


def _make_flow(keys_style="snake"):
    """Return a minimal flow dict.

    'snake'       — uses trained model's exact field names (src_ip, proto, etc.)
    'title_exact' — title-case variants that normalize to the model's names
                    (e.g. "Src IP" → src_ip, "Proto" → proto)
    'rustiflow'   — what RustiFlow actually emits ("Protocol" not "Proto");
                    the alias table maps "Protocol" → "proto", so this DOES
                    resolve to the model's canonical 5-tuple.
    """
    if keys_style == "snake":
        return {"src_ip": "192.168.1.1", "dst_ip": "10.0.0.1",
                "src_port": "12345", "dst_port": "80", "proto": "6"}
    elif keys_style == "title_exact":
        # Title-case that normalizes 1-to-1 to the model's snake_case names
        return {"Src Ip": "192.168.1.1", "Dst Ip": "10.0.0.1",
                "Src Port": "12345", "Dst Port": "80", "Proto": "6"}
    else:  # rustiflow
        # Actual RustiFlow CSV header names — "Protocol" ≠ "proto"
        return {"Src IP": "192.168.1.1", "Dst IP": "10.0.0.1",
                "Src Port": "12345", "Dst Port": "80", "Protocol": "6"}


class TestRealModelLoad:
    def test_model_loads_without_error(self):
        import joblib
        model = joblib.load(REAL_MODEL_PATH)
        assert model is not None

    def test_model_feature_names_match_features_json(self):
        import joblib
        model = joblib.load(REAL_MODEL_PATH)
        expected = _load_feature_names()
        actual = list(model.get_booster().feature_names)
        assert actual == expected, (
            f"Model feature names {actual} do not match features.json {expected}"
        )

    def test_features_json_uses_snake_case(self):
        names = _load_feature_names()
        for name in names:
            assert name == name.lower().replace(" ", "_"), (
                f"Feature '{name}' should be snake_case"
            )


class TestRealModelPrediction:
    @pytest.fixture
    def model(self):
        from modular_inference.inference_models.xgboost_model import XGBoostModel
        from modular_inference.metrics.schema import FeatureSchema
        feature_names = _load_feature_names()
        schema = FeatureSchema(
            feature_names=feature_names,
            feature_types={n: "float" for n in feature_names},
            required_features=feature_names,
            feature_set_name="cic",
        )
        m = XGBoostModel(schema)
        m.load_model(str(REAL_MODEL_PATH))
        return m

    def test_predict_returns_valid_batch(self, model):
        flows = [_make_flow("snake") for _ in range(5)]
        batch = model.predict(flows)
        assert batch.batch_size == 5
        assert len(batch.predicted_labels) == 5
        assert all(0.0 <= c <= 1.0 for c in batch.confidence_scores)

    def test_predictions_are_deterministic(self, model):
        flow = _make_flow("snake")
        b1 = model.predict([flow])
        b2 = model.predict([flow])
        assert b1.predicted_labels == b2.predicted_labels
        assert b1.confidence_scores == b2.confidence_scores

    def test_inference_time_is_reasonable(self, model):
        """Single-flow inference should complete in under 100ms."""
        flows = [_make_flow("snake")]
        batch = model.predict(flows)
        assert batch.inference_times_ms[0] < 100.0


class TestFieldNameNormalization:
    """Verify that the validator correctly normalizes title-case → snake_case."""

    # These tests exercise key-name normalization only (title-case → snake_case),
    # not 95-feature completeness (covered by TestRealModelLoad). The test flows
    # carry just the 5-tuple, so the schema requires exactly those fields.
    _FIVE_TUPLE = ["src_ip", "dst_ip", "src_port", "dst_port", "proto"]

    @pytest.fixture
    def validator(self):
        from modular_inference.preprocessors.validator import FeatureValidator
        from modular_inference.metrics.schema import FeatureSchema
        schema = FeatureSchema(
            feature_names=self._FIVE_TUPLE,
            feature_types={},  # no type constraints — this test validates name normalization only
            required_features=self._FIVE_TUPLE,
            feature_set_name="cic",
        )
        return FeatureValidator(schema)

    def test_snake_case_flow_passes_validation(self, validator):
        flow = _make_flow("snake")
        assert validator.validate(flow)

    def test_title_exact_flow_passes_validation(self, validator):
        # Title-case keys that normalize 1:1 to the schema names pass
        flow = _make_flow("title_exact")
        assert validator.validate(flow)

    def test_rustiflow_protocol_field_resolves_to_proto(self, validator):
        # RustiFlow emits "Protocol". The alias table maps "Protocol"→"proto",
        # so this now correctly validates against a schema requiring "proto".
        flow = _make_flow("rustiflow")
        assert validator.validate(flow), (
            "Expected 'Protocol' to resolve to canonical 'proto' via alias table"
        )

    def test_transform_does_not_mutate_original(self, validator):
        flow = _make_flow("title_exact")
        original_keys = set(flow.keys())
        validator.transform([flow])
        assert set(flow.keys()) == original_keys

    def test_transform_returns_snake_case_keys(self, validator):
        flow = _make_flow("title_exact")
        result = validator.transform([flow])
        assert len(result) == 1
        for key in result[0]:
            assert key == key.lower().replace(" ", "_"), (
                f"Transformed key '{key}' should be snake_case"
            )

    def test_flow_missing_required_field_is_filtered(self, validator):
        flow = {"src_ip": "1.2.3.4"}  # missing dst_ip, src_port, etc.
        result = validator.transform([flow])
        assert result == []


class TestCSVIngester:
    def test_csv_ingester_reads_rustiflow_header(self, tmp_path):
        from modular_inference.ingesters.csv_ingester import CSVIngester
        csv_file = tmp_path / "flows.csv"
        csv_file.write_text(
            "Src IP,Dst IP,Src Port,Dst Port,Protocol\n"
            "192.168.1.1,10.0.0.1,12345,80,6\n"
            "192.168.1.2,10.0.0.2,54321,443,6\n"
        )
        ingester = CSVIngester(str(csv_file), batch_size=10)
        ingester.connect()
        batch = ingester.get_batch()
        ingester.close()
        assert len(batch) == 2
        # Keys must be canonical: "Src IP"→"src_ip", "Protocol"→"proto"
        assert "src_ip" in batch[0]
        assert "dst_ip" in batch[0]
        assert "proto" in batch[0],  "Protocol should resolve to canonical 'proto'"
        assert "Src IP" not in batch[0]
        assert "Protocol" not in batch[0]

    def test_csv_ingester_normalizes_unsw_nb15_columns(self, tmp_path):
        """UNSW-NB15 uses 'srcip', 'dstip', 'sport', 'dsport', 'proto'."""
        from modular_inference.ingesters.csv_ingester import CSVIngester
        csv_file = tmp_path / "unsw.csv"
        csv_file.write_text(
            "srcip,dstip,sport,dsport,proto\n"
            "192.168.1.1,10.0.0.1,12345,80,tcp\n"
        )
        ingester = CSVIngester(str(csv_file), batch_size=10)
        ingester.connect()
        batch = ingester.get_batch()
        ingester.close()
        assert "src_ip" in batch[0]
        assert "dst_ip" in batch[0]
        assert "src_port" in batch[0]
        assert "dst_port" in batch[0]
        assert "proto" in batch[0]

    def test_csv_ingester_batches_correctly(self, tmp_path):
        from modular_inference.ingesters.csv_ingester import CSVIngester
        csv_file = tmp_path / "flows.csv"
        rows = ["a,b\n"] + [f"1,{i}\n" for i in range(10)]
        csv_file.write_text("".join(rows))
        ingester = CSVIngester(str(csv_file), batch_size=3)
        ingester.connect()
        b1 = ingester.get_batch()
        b2 = ingester.get_batch()
        b3 = ingester.get_batch()
        b4 = ingester.get_batch()
        ingester.close()
        assert len(b1) == 3
        assert len(b2) == 3
        assert len(b3) == 3
        assert len(b4) == 1
