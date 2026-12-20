"""Run the real mock stdio server with a clock shared with the test process."""
import sys
from unittest.mock import patch

from stock_predict_mailer.agent_service.contracts import instant
from stock_predict_mailer.control.mock_services import build

if __name__ == "__main__":
    with patch("stock_predict_mailer.agent_service.adapters.utcnow", return_value=instant(sys.argv[1])):
        build().run(transport="stdio")
