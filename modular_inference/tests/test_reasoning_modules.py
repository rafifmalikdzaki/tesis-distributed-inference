"""Tests for reasoning modules."""

import pytest
from modular_inference.reasoning import NoOpReasoningModule, CBRModule, RulesModule
from modular_inference.metrics.schema import ReasoningAction


class TestCBRModule:
    """Tests for Case-Based Reasoning module."""
    
    def test_cbr_module_init(self):
        """Test CBR module initialization."""
        cbr = CBRModule()
        assert len(cbr.case_base) > 0
        assert cbr.case_base[0]["name"] == "port_scan"
    
    def test_cbr_module_basic_flow(self):
        """Test that normal flow passes through."""
        cbr = CBRModule()
        flow = {
            "src_ip": "192.168.1.1",
            "dst_ip": "10.0.0.1",
            "protocol": "TCP",
            "packets_sent": 10,
            "packets_received": 10,
            "bytes_sent": 5000,
            "bytes_received": 5000
        }
        result = cbr.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence >= 0.0
        assert result.confidence <= 1.0
        assert result.reasoning_trace is not None
    
    def test_cbr_module_detect_ddos_pattern(self):
        """Test CBR detection of DDoS pattern."""
        cbr = CBRModule()
        flow = {
            "packets_sent": 200,
            "packets_received": 0,
            "bytes_sent": 500,
            "bytes_received": 0,
        }
        result = cbr.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence >= 0.5
    
    def test_cbr_module_port_scan_pattern(self):
        """Test CBR detection of port scan pattern."""
        cbr = CBRModule()
        flow = {
            "protocol": "TCP",
            "packets_sent": 100,
            "packets_received": 10,
            "bytes_sent": 100,
            "bytes_received": 5000,
        }
        result = cbr.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.reasoning_trace is not None
    
    def test_cbr_module_high_bytes(self):
        """Test CBR detection of data exfiltration pattern."""
        cbr = CBRModule()
        flow = {
            "dst_port": 9999,
            "bytes_sent": 2000000,
            "bytes_received": 1000,
            "packets_sent": 500,
            "packets_received": 50,
        }
        result = cbr.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence >= 0.5
    
    def test_cbr_module_confidence_score(self):
        """Test CBR module returns valid confidence scores."""
        cbr = CBRModule()
        flow = {"src_ip": "8.8.8.8"}
        result = cbr.reason(flow)
        assert 0.0 <= result.confidence <= 1.0
    
    def test_cbr_module_custom_config(self):
        """Test CBR module with custom configuration."""
        config = {"threshold": 0.8}
        cbr = CBRModule(config=config)
        assert cbr.config["threshold"] == 0.8
    
    def test_cbr_module_empty_flow(self):
        """Test CBR module with empty flow."""
        cbr = CBRModule()
        flow = {}
        result = cbr.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence >= 0.0


class TestRulesModule:
    """Tests for Rule-Based reasoning module."""
    
    def test_rules_module_init(self):
        """Test rules module initialization."""
        rules = RulesModule()
        assert len(rules.rules) > 0
        assert rules.rules[0]["name"] == "blacklist_port"
    
    def test_rules_module_blacklist_port(self):
        """Test rules module port blacklist."""
        rules = RulesModule()
        flow = {
            "src_ip": "192.168.1.1",
            "dst_ip": "10.0.0.1",
            "dst_port": 4444
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.BLOCK
        assert result.confidence == 0.9
        assert "blacklist_port" in result.reasoning_trace
    
    def test_rules_module_blacklist_port_5555(self):
        """Test blacklist port 5555."""
        rules = RulesModule()
        flow = {
            "src_ip": "8.8.8.8",
            "dst_ip": "1.1.1.1",
            "dst_port": 5555
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.BLOCK
    
    def test_rules_module_blacklist_port_9999(self):
        """Test blacklist port 9999."""
        rules = RulesModule()
        flow = {
            "src_ip": "8.8.8.8",
            "dst_ip": "1.1.1.1",
            "dst_port": 9999
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.BLOCK
    
    def test_rules_module_private_to_private(self):
        """Test private IP to private IP rule."""
        rules = RulesModule()
        flow = {
            "src_ip": "192.168.1.1",
            "dst_ip": "192.168.1.100",
            "duration": 1.0,
            "packets_sent": 10,
            "packets_received": 10
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert "private_to_private" in result.reasoning_trace
    
    def test_rules_module_private_10_range(self):
        """Test 10.0.0.0/8 private range."""
        rules = RulesModule()
        flow = {
            "src_ip": "10.0.0.1",
            "dst_ip": "10.0.0.2",
            "duration": 1.0,
            "packets_sent": 10,
            "packets_received": 10
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
    
    def test_rules_module_private_172_range(self):
        """Test 172.16.0.0/12 private range."""
        rules = RulesModule()
        flow = {
            "src_ip": "172.16.0.1",
            "dst_ip": "172.20.0.1",
            "duration": 1.0,
            "packets_sent": 10,
            "packets_received": 10
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
    
    def test_rules_module_private_127_loopback(self):
        """Test 127.0.0.0/8 loopback range."""
        rules = RulesModule()
        flow = {
            "src_ip": "127.0.0.1",
            "dst_ip": "127.0.0.2",
            "duration": 1.0,
            "packets_sent": 10,
            "packets_received": 10
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
    
    def test_rules_module_high_velocity(self):
        """Test high velocity flow rule."""
        rules = RulesModule()
        flow = {
            "src_ip": "8.8.8.8",
            "dst_ip": "1.1.1.1",
            "duration": 0.05,
            "packets_sent": 150,
            "packets_received": 50,
            "dst_port": 80
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence == 0.7
        assert "high_velocity" in result.reasoning_trace
    
    def test_rules_module_no_match(self):
        """Test when no rule matches."""
        rules = RulesModule()
        flow = {
            "src_ip": "8.8.8.8",
            "dst_ip": "1.1.1.1",
            "dst_port": 80,
            "duration": 5.0,
            "packets_sent": 10,
            "packets_received": 10
        }
        result = rules.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert "no match" in result.reasoning_trace
    
    def test_rules_module_custom_rules(self):
        """Test rules module with custom rules."""
        custom_rules = [
            {
                "name": "test_rule",
                "condition": "test",
                "action": ReasoningAction.ALLOW,
                "confidence": 0.95
            }
        ]
        rules = RulesModule(rules=custom_rules)
        assert len(rules.rules) == 1
        assert rules.rules[0]["name"] == "test_rule"
    
    def test_rules_private_ip_detection(self):
        """Test private IP detection helper."""
        rules = RulesModule()
        assert rules._is_private_ip("192.168.1.1") is True
        assert rules._is_private_ip("10.0.0.1") is True
        assert rules._is_private_ip("172.16.0.1") is True
        assert rules._is_private_ip("127.0.0.1") is True
        assert rules._is_private_ip("8.8.8.8") is False
        assert rules._is_private_ip("1.1.1.1") is False
    
    def test_rules_private_ip_edge_cases(self):
        """Test private IP detection edge cases."""
        rules = RulesModule()
        assert rules._is_private_ip("172.15.0.1") is False  # Just outside range
        assert rules._is_private_ip("172.32.0.1") is False  # Just outside range
        assert rules._is_private_ip("172.20.0.1") is True   # Inside range


class TestNoOpReasoningModule:
    """Tests for NoOp reasoning module."""
    
    def test_noop_module_basic(self):
        """Test NoOp module always passes to inference."""
        noop = NoOpReasoningModule()
        flow = {"src_ip": "192.168.1.1"}
        result = noop.reason(flow)
        assert result.action == ReasoningAction.PASS_TO_INFERENCE
        assert result.confidence == 1.0
    
    def test_noop_module_any_flow(self):
        """Test NoOp module with various flows."""
        noop = NoOpReasoningModule()
        flows = [
            {"src_ip": "8.8.8.8", "dst_ip": "1.1.1.1", "dst_port": 4444},
            {"packets_sent": 10000, "bytes_sent": 100000000},
            {},
        ]
        for flow in flows:
            result = noop.reason(flow)
            assert result.action == ReasoningAction.PASS_TO_INFERENCE
            assert result.confidence == 1.0


class TestReasoningOutputFormat:
    """Tests for ReasoningOutput format consistency."""
    
    def test_reasoning_output_has_required_fields(self):
        """Test that all modules return complete ReasoningOutput."""
        modules = [
            NoOpReasoningModule(),
            CBRModule(),
            RulesModule()
        ]
        flow = {
            "src_ip": "192.168.1.1",
            "dst_ip": "10.0.0.1",
            "dst_port": 443,
            "protocol": "TCP"
        }
        
        for module in modules:
            result = module.reason(flow)
            assert hasattr(result, 'action')
            assert hasattr(result, 'confidence')
            assert hasattr(result, 'reasoning_trace')
            assert isinstance(result.action, ReasoningAction)
            assert isinstance(result.confidence, float)
            assert 0.0 <= result.confidence <= 1.0
    
    def test_reasoning_trace_messages(self):
        """Test that reasoning trace messages are meaningful."""
        modules = [
            NoOpReasoningModule(),
            CBRModule(),
            RulesModule()
        ]
        flow = {"src_ip": "192.168.1.1"}
        
        for module in modules:
            result = module.reason(flow)
            assert result.reasoning_trace is not None
            assert len(result.reasoning_trace) > 0
            assert isinstance(result.reasoning_trace, str)
