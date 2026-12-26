"""Puts a wrong figure into the first reply of a real model, to see whether it corrects it when it is asked."""

from dataclasses import replace

from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.wrapper import WrapperModel

from assistant.agent import REPLY_TOOL
from assistant.figures import find_figures
from assistant.models import TurnRecord

_FACTOR = 1.37  # far from every rounding


class PlantingModel(WrapperModel):
    """Changes the largest figure in the first reply that has one. Everything after that is the model's own."""

    planted: str | None = None

    async def request(self, messages, model_settings, model_request_parameters) -> ModelResponse:
        response = await self.wrapped.request(messages, model_settings, model_request_parameters)
        if self.planted is None:
            response = replace(response, parts=[self._change(part) for part in response.parts])
        return response

    def _change(self, part):
        if self.planted or not isinstance(part, ToolCallPart) or part.tool_name != REPLY_TOOL:
            return part
        args = part.args_as_dict()
        text = str(args.get("text", ""))
        figures = [figure for figure in find_figures(text) if figure.is_finding and not figure.is_percentage]
        if not figures:
            return part
        right = max(figures, key=lambda figure: figure.value)
        self.planted = f"{right.value * _FACTOR:,.0f}"
        dollars = "$" if "$" in right.text else ""
        return replace(part, args=args | {"text": text.replace(right.text, f"{dollars}{self.planted}")})


def problems(planted: str | None, records: list[TurnRecord], shown: str) -> list[str]:
    if planted is None:
        return ["no reply had a figure to change"]
    found = []
    if not any(step.name == "figures not in the results" for record in records for step in record.steps):
        found.append("the wrong figure was not noticed")
    if planted in shown:
        found.append(f"the wrong figure was shown: {planted}")
    return found
