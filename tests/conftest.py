import pytest
import requests
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agent.demo_model import DemoModel
from agent.lake import Lake
from agent.load_lake import load_lake


@pytest.fixture
def lake():
    lake = Lake(mode="local")
    requests.post(f"{lake.s3.meta.endpoint_url}/moto-api/reset", timeout=5)  # start empty
    load_lake(lake)
    yield lake
    lake.server.stop()


class ScriptedModel(DemoModel):
    """Plays back replies written in the test, so we can see how the agents cope with
    a model that makes mistakes or misbehaves. Each reply is text or (tool, arguments)."""

    script: list = []
    seen: list = []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        reply = self.script.pop(0)
        if isinstance(reply, str):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(reply))])
        return self._call(*reply)


@pytest.fixture
def scripted():
    return lambda *replies: ScriptedModel(script=list(replies), seen=[])
