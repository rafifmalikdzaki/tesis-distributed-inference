"""Tests for ZMQ ingester."""

import pytest
import json
import pickle
import threading
import time
import zmq

from modular_inference.ingesters.zmq_ingester import ZMQIngester


@pytest.fixture
def zmq_server():
    """Create a test ZMQ server that publishes messages."""
    context = zmq.Context()
    socket = context.socket(zmq.PUB)
    socket.bind("tcp://127.0.0.1:5556")
    
    # Give socket time to bind
    time.sleep(0.1)
    
    yield socket
    
    socket.close()
    context.term()


def test_zmq_ingester_connect():
    """Test ZMQ ingester connection."""
    ingester = ZMQIngester("tcp://127.0.0.1:15556")
    ingester.connect()
    assert ingester.socket is not None
    assert ingester.context is not None
    ingester.close()


def test_zmq_ingester_json_format(zmq_server):
    """Test receiving JSON-formatted messages."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", format="json", timeout_seconds=2.0)
    ingester.connect()
    
    # Give ingester time to subscribe
    time.sleep(0.1)
    
    # Send test message
    test_flow = {"flow_id": "test_001", "src_ip": "192.168.1.1"}
    zmq_server.send(json.dumps(test_flow).encode('utf-8'))
    
    # Receive batch
    batch = ingester.get_batch()
    ingester.close()
    
    assert len(batch) > 0
    assert batch[0]["flow_id"] == "test_001"
    assert batch[0]["src_ip"] == "192.168.1.1"


def test_zmq_ingester_pickle_format(zmq_server):
    """Test receiving pickle-formatted messages."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", format="pickle", timeout_seconds=2.0)
    ingester.connect()
    
    time.sleep(0.1)
    
    test_flow = {"flow_id": "test_002", "dst_ip": "10.0.0.1"}
    zmq_server.send(pickle.dumps(test_flow))
    
    batch = ingester.get_batch()
    ingester.close()
    
    assert len(batch) > 0
    assert batch[0]["flow_id"] == "test_002"
    assert batch[0]["dst_ip"] == "10.0.0.1"


def test_zmq_ingester_timeout():
    """Test timeout handling when no messages available."""
    ingester = ZMQIngester("tcp://127.0.0.1:15557", timeout_seconds=0.1)
    ingester.connect()
    
    # No messages sent - should timeout
    batch = ingester.get_batch()
    ingester.close()
    
    assert batch == []


def test_zmq_ingester_batch_size(zmq_server):
    """Test that batch size is respected."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", batch_size=3, timeout_seconds=2.0)
    ingester.connect()
    
    time.sleep(0.1)
    
    # Send 5 messages
    for i in range(5):
        test_flow = {"flow_id": f"test_{i:03d}"}
        zmq_server.send(json.dumps(test_flow).encode('utf-8'))
        time.sleep(0.01)  # Small delay between sends
    
    batch = ingester.get_batch()
    ingester.close()
    
    # Should get at most batch_size messages
    assert len(batch) <= 3


def test_zmq_ingester_metadata(zmq_server):
    """Test metadata reporting."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", format="json")
    ingester.connect()
    
    time.sleep(0.1)
    zmq_server.send(json.dumps({"test": "data"}).encode('utf-8'))
    
    batch = ingester.get_batch()
    metadata = ingester.get_metadata()
    ingester.close()
    
    assert metadata["type"] == "zmq"
    assert metadata["endpoint"] == "tcp://127.0.0.1:5556"
    assert metadata["format"] == "json"
    assert metadata["message_count"] == 1
    assert metadata["batch_size"] == 32


def test_zmq_ingester_no_socket_get_batch():
    """Test get_batch when socket is not connected."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556")
    # Don't call connect()
    
    batch = ingester.get_batch()
    assert batch == []


def test_zmq_ingester_multiple_batches(zmq_server):
    """Test receiving multiple batches sequentially."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", batch_size=2, format="json", timeout_seconds=2.0)
    ingester.connect()
    
    time.sleep(0.1)
    
    # Send 4 messages
    for i in range(4):
        test_flow = {"flow_id": f"batch_test_{i}"}
        zmq_server.send(json.dumps(test_flow).encode('utf-8'))
        time.sleep(0.01)
    
    # First batch
    batch1 = ingester.get_batch()
    assert len(batch1) <= 2
    
    # Second batch
    batch2 = ingester.get_batch()
    
    ingester.close()
    
    # Total messages should match
    assert ingester.message_count == 4


def test_zmq_ingester_invalid_format():
    """Test that invalid format returns None for messages."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", format="invalid")
    
    invalid_msg = b"some data"
    result = ingester._deserialize_message(invalid_msg)
    assert result is None


def test_zmq_ingester_malformed_json():
    """Test that malformed JSON returns None."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", format="json")
    
    bad_json = b"not valid json {"
    result = ingester._deserialize_message(bad_json)
    assert result is None


def test_zmq_ingester_metadata_before_connect():
    """Test metadata can be called before connect."""
    ingester = ZMQIngester("tcp://127.0.0.1:5556", batch_size=16, format="pickle")
    
    metadata = ingester.get_metadata()
    
    assert metadata["type"] == "zmq"
    assert metadata["endpoint"] == "tcp://127.0.0.1:5556"
    assert metadata["format"] == "pickle"
    assert metadata["batch_size"] == 16
    assert metadata["message_count"] == 0
