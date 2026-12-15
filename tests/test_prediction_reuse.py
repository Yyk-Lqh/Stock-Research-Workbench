"""专业模式只复用当前用户可用的预测数据。"""
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import test_workflow_chat as chat
from test_workflow_chat import MODE


class ReusablePredictionTests(unittest.TestCase):
    setUp = chat.WorkflowChatTests.setUp
    tearDown = chat.WorkflowChatTests.tearDown
    access = chat.WorkflowChatTests.access
    save = chat.WorkflowChatTests.save
    payload = chat.WorkflowChatTests.payload
    submit = chat.WorkflowChatTests.submit
    terminal = chat.WorkflowChatTests.terminal

    def test_owner_mode_expiry_and_no_authorization_carryover(self):
        endpoint = "/api/workflows/predictions"
        self.access()
        flow = self.save("运行预测")
        tid = self.submit(flow, self.payload(flow))
        task = self.terminal(tid)
        self.assertEqual(task['status']['state'], 'completed', task['metadata'].get('error'))
        response = self.client.get(endpoint, headers=MODE)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"], [{
            "task_id": tid, "completed_at": task["status"]["timestamp"],
            "prediction": task["artifacts"][0]["parts"][0]["data"]["analysis"]["prediction"],
        }])
        self.assertEqual(self.client.get(endpoint, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        with patch("stock_predict_mailer.agent_service.contracts.utcnow", return_value=datetime.now(UTC) + timedelta(days=2)):
            self.assertEqual(self.client.get(endpoint, headers=MODE).json()["items"], [])
        self.access()
        self.assertEqual(self.client.get(endpoint, headers=MODE).json()["items"], [])
