"""Exercise the system graph with one local, reviewed, read-only synthetic context tool."""
import sys
from unittest.mock import patch

import browser_console_fixture as console
from mock_tool_review import review_context
from stock_predict_mailer.control.server import make_server


def fixture(root, port, *args, **kwargs):
    if port != 20438 or not root.name.startswith("console-browser-"):
        raise RuntimeError("Expected a disposable professional prediction fixture")
    server = make_server(root, port, *args, **kwargs)
    service = server.store.put("mcp", {"name": "本机合成资料", "transport": "stdio", "command": sys.executable,
                                       "args": ["-m", "stock_predict_mailer.control.mock_services"],
                                       "allowed_tools": ["get_context"], "effects": {"get_context": "read"}})
    review_context(server.store, service)
    settings = server.store.settings()
    settings["agents"]["main"]["tools"] = [service["id"] + ":get_context"]
    server.store.save_settings(settings)
    return server


if __name__ == "__main__":
    with patch.object(console, "make_server", fixture):
        console.main()
