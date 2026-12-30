"""The router: reads each message and picks the one agent that should handle it."""

from typing import Literal

from langchain_core.messages import SystemMessage
from pydantic import BaseModel, Field

PROMPT = """You are the router for a delivery company's data lake. Pick who handles the last message.

- insights_analyst: questions answered from the company's own data on orders, deliveries,
  lateness, shipping methods, regions, sales, products or customers.
- datalake_dev: jobs on the storage itself, such as creating or deleting buckets, and
  listing, saving, reading or deleting files.
- web_researcher: questions about the outside world that need a web search.
- none: greetings, thanks, or anything the three agents can't do.

If the last message is a follow-up, use the earlier messages to work out what it means."""


class Route(BaseModel):
    """Which agent should handle the message."""

    agent: Literal["insights_analyst", "datalake_dev", "web_researcher", "none"]
    reason: str = Field(description="One short sentence saying why")


def choose_agent(model, messages):
    route = model.with_structured_output(Route).invoke([SystemMessage(PROMPT), *messages])
    if route is None:  # the model replied without choosing
        return Route(agent="none", reason="The model did not choose an agent.")
    return route
