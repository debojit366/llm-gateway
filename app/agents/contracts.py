from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


OrderId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
TrackingNumber = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
TicketReason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class OrderArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShippingArguments(OrderArguments):
    tracking_number: TrackingNumber


class TicketArguments(OrderArguments):
    reason: TicketReason


TOOL_ARGUMENTS = {
    "get_order": OrderArguments,
    "get_shipping_status": ShippingArguments,
    "create_support_ticket": TicketArguments,
}

TOOL_DESCRIPTIONS = {
    "get_order": "Look up the order attached to this run. Returns its tracking number when available.",
    "get_shipping_status": "Obtain carrier status using the tracking number returned by get_order.",
    "create_support_ticket": "Request owner approval to create a support ticket for this order.",
}


def tool_definitions(names: list[str]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": TOOL_DESCRIPTIONS[name],
                "parameters": TOOL_ARGUMENTS[name].model_json_schema(),
            },
        }
        for name in names
    ]
