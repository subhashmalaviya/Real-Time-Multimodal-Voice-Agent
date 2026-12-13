from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app.main import app, sessions


def test_health_ui_and_origin_restriction():
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert "Multimodal voice lab" in client.get("/").text
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"Origin": "https://untrusted.example"}):
                pass


def test_transport_streaming_cancel_and_cleanup():
    with TestClient(app) as client:
        with client.websocket_connect("/ws?mode=mock") as ws:
            assert ws.receive_json()["type"] == "ready"
            ws.send_json({"type": "text", "text": "Describe the scene"})
            event = ws.receive_json()
            while event["type"] != "audio":
                event = ws.receive_json()
            epoch = event["epoch"]
            ws.send_json({"type": "interrupt", "epoch": epoch, "request_id": "test"})
            while ws.receive_json()["type"] != "interrupted":
                pass
            ack = ws.receive_json()
            assert ack["type"] == "cancel_ack"
            assert ack["request_id"] == "test"
        assert not sessions


def test_bad_packet_closes_cleanly():
    with TestClient(app) as client:
        with client.websocket_connect("/ws?mode=mock") as ws:
            ws.receive_json()
            ws.send_bytes(b"invalid")
            assert ws.receive_json()["type"] == "error"
        assert not sessions
