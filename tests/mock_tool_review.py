"""Discover and approve the exact local fixture contract, including its output paths."""
import asyncio

from stock_predict_mailer.control import analysis_tools, mock_services


def review_context(store, service):
    tools = asyncio.run(mock_services.build().list_tools())
    context = next(tool for tool in tools if tool.name == "get_context")
    token = analysis_tools.record_discovery(store, service, {"tools": [context.model_dump(mode="json", by_alias=True)]})
    analysis_tools.review(store, service["id"], {"tools": ["get_context"], "discovery_token": token})
