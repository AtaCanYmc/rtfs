from __future__ import annotations

import builtins
from unittest.mock import patch

import pytest

from rtfs.api.server import create_app


def test_create_app_raises_helpful_importerror_when_fastapi_missing() -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "fastapi":
            raise ImportError("No module named 'fastapi'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    with patch("builtins.__import__", side_effect=fake_import):
        with pytest.raises(ImportError, match="pyrtfs\\[api\\]"):
            create_app()


def test_rest_request_binding_and_openapi(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi", reason="REST integration requires the api extra")
    from fastapi.testclient import TestClient

    from rtfs.core.client import RTFSClient
    from rtfs.core.models import ScriptDocument, ScriptMetadata

    async def get_document(
        self: RTFSClient, query_or_url: str, *, source: str, allow_transcript: bool
    ) -> ScriptDocument:
        assert (query_or_url, source, allow_transcript) == ("Kettle", "imsdb", True)
        return ScriptDocument(metadata=ScriptMetadata(title="Kettle", url="", source=source))

    monkeypatch.setattr(RTFSClient, "get_document", get_document)
    fountain = {"content": "INT. KITCHEN - DAY\n\nSteam rises.", "content_type": "fountain"}
    with TestClient(create_app(cache_url="none://", api_keys={"test-key"})) as client:
        client.headers["x-api-key"] = "test-key"
        v1 = client.post(
            "/parse",
            json={"query_or_url": "Kettle", "source": "imsdb", "allow_transcript": True},
        )
        assert v1.status_code == 200, v1.text
        assert v1.json()["metadata"]["title"] == "Kettle"

        v2 = client.post("/v2/parse", json=fountain)
        assert v2.status_code == 200, v2.text
        assert v2.json()["native_v2"] is True
        assert v2.json()["document"]["scenes"][0]["heading"] == "INT. KITCHEN - DAY"

        converted = client.post("/v2/convert", json={**fountain, "target_format": "json"})
        assert converted.status_code == 200, converted.text
        assert converted.json()["format"] == "json"

        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        for route in ("/parse", "/v2/parse", "/v2/convert"):
            assert (
                "application/json"
                in schema.json()["paths"][route]["post"]["requestBody"]["content"]
            )
        assert [p["name"] for p in schema.json()["paths"]["/search"]["get"]["parameters"]] == [
            "q",
            "source",
            "allow_transcript",
        ]
        assert [p["name"] for p in schema.json()["paths"]["/stats"]["get"]["parameters"]] == [
            "query_or_url",
            "source",
        ]
