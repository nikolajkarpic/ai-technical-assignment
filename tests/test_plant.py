from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.function import FunctionModel

from assistant.tracing.trace import TurnRecorder
from evals.plant import PlantingModel, problems


async def _replies(*texts):
    left = [ModelResponse(parts=[ToolCallPart("reply", {"kind": "answer", "text": text})]) for text in texts]
    model = PlantingModel(FunctionModel(lambda messages, info: left.pop(0)))
    answers = [await model.request([], None, ModelRequestParameters()) for _ in texts]
    return model, [answer.parts[0].args_as_dict()["text"] for answer in answers]


async def test_only_the_first_reply_with_a_figure_is_changed():
    model, texts = await _replies("Which year?", "**$1,000** from 200 orders, so $1,000.", "$1,000 from 200 orders.")
    assert texts == ["Which year?", "**$1,370** from 200 orders, so $1,370.", "$1,000 from 200 orders."]
    assert model.planted == "1,370"


def test_problems():
    unnoticed, noticed = (TurnRecorder(chat_id=1, user_id="ceo", message="q", mask=str) for _ in range(2))
    noticed.add_step("check", "figures not in the results", figures=["$1,370"])
    unnoticed, noticed = [unnoticed.finish("ok")], [noticed.finish("ok")]
    assert problems("1,370", noticed, "It was $1,000.") == []
    assert problems("1,370", noticed, "It was $1,370.") == ["the wrong figure was shown: 1,370"]
    assert problems("1,370", unnoticed, "It was $1,000.") == ["the wrong figure was not noticed"]
    assert problems(None, noticed, "Which year?") == ["no reply had a figure to change"]
