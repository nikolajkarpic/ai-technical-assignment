"""The model chains (R12): one quick retry per model, then the next one, with a circuit breaker.

What happened is on the answer: `response.model_name` is the model that answered and
`response.failed_attempts` lists what failed before it (`kind` is "retry" or "fallback").
If every model failed, the `FallbackExceptionGroup` has the same list in `.attempts`.

Why our own wrapper and not `RetryOnModelErrors`: that capability works on the agent's model
request. Around a `FallbackModel` it sees only the group raised once every model has failed, so it
cannot retry one model before falling over. It does so only with the `ModelFallback` capability,
and `build_model` has to return a `Model`.
"""

import asyncio
import logging
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from genai_prices import Usage, calc_price
from pydantic_ai._model_request_attempts import carry_attempts  # private: check on upgrade
from pydantic_ai.exceptions import (
    FallbackExceptionGroup,
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelEmptyResponseError,
    ModelHTTPError,
    ModelNotFoundError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelServerError,
    ModelUnavailableError,
)
from pydantic_ai.messages import ModelRequestAttempt, TextPart, ToolCallPart
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.usage import RequestUsage

from assistant.config import Settings
from assistant.models import FailureReason

logger = logging.getLogger(__name__)

# name prefix: (Settings field, variable in .env, genai-prices provider)
_PROVIDERS = {
    "claude": ("anthropic_api_key", "ANTHROPIC_API_KEY", "anthropic"),
    "gemini": ("gemini_api_key", "GEMINI_API_KEY", "google"),
}
_TEMPORARY = (
    ModelRateLimitError,
    ModelUnavailableError,
    ModelServerError,
    ModelConnectionError,
    ModelEmptyResponseError,
)
_MAX_RETRY_AFTER_S = 2.0  # a provider asking for more is left for the next model
BREAKER_FAILURES = 3
BREAKER_SECONDS = 60.0
HANG_SECONDS = 300.0  # after a timeout: trying a hanging model again costs its whole time limit
_KEY_CHECK_S = 5

_clock = time.monotonic  # tests replace it
# model name: [failures in a row, skipped until]. No lock: nothing awaits between read and write.
_breakers: dict[str, list[float]] = {}


class NoModelAvailable(Exception):
    """None of the configured models can be used. `args` holds the reasons, in plain language."""


class _Skipped(ModelAPIError):
    """The circuit breaker is open for this model."""


def _provider(name: str) -> tuple[str, str, str]:
    for prefix, provider in _PROVIDERS.items():
        if name.startswith(prefix):
            return provider
    raise ValueError(f"Unknown model {name!r}: a model name must start with 'claude' or 'gemini'")


def usable_models(names: list[str], settings: Settings) -> list[str]:
    return [name for name in names if getattr(settings, _provider(name)[0]) is not None]


def _open(name: str) -> bool:
    return name in _breakers and _breakers[name][1] > _clock()


def _is_config_error(error: BaseException) -> bool:
    """A wrong key, model name or request: waiting will not fix it."""
    return isinstance(error, ModelRequestRejectedError) and not isinstance(error, ModelContextWindowExceededError)


def _may_retry(error: ModelAPIError) -> bool:
    if isinstance(error, ModelHTTPError) and error.provider_retry_hint is False:
        return False
    return isinstance(error, _TEMPORARY) and (error.retry_after or 0) <= _MAX_RETRY_AFTER_S


class _Guarded(WrapperModel):
    """One model of a chain: time limit, one retry and the circuit breaker.

    Only `request` is guarded: answers are never streamed.
    """

    def __init__(self, wrapped: Model, peers: list[str], timeout_s: float, retry_delay_s: float):
        super().__init__(wrapped)
        self.peers = peers
        self.timeout_s = timeout_s
        self.retry_delay_s = retry_delay_s

    async def request(self, messages, model_settings, model_request_parameters):
        name = self.model_name
        # With every model of the chain skipped, try them anyway.
        if _open(name) and not all(_open(peer) for peer in self.peers):
            raise _Skipped(name, "skipped by the circuit breaker")
        retries: list[ModelRequestAttempt] = []
        try:
            # One limit for the first attempt and the retry, so a hanging model costs it once.
            async with asyncio.timeout(self.timeout_s) as limit:
                while True:
                    started, began = datetime.now(UTC), time.monotonic()
                    try:
                        response = await self.wrapped.request(messages, model_settings, model_request_parameters)
                        if response.finish_reason == "error" and not any(
                            isinstance(part, ToolCallPart) or (isinstance(part, TextPart) and part.content)
                            for part in response.parts
                        ):
                            raise ModelEmptyResponseError(name, "empty response")
                        break
                    except ModelAPIError as error:
                        if retries or not _may_retry(error):
                            raise
                        retries.append(
                            ModelRequestAttempt(
                                model_name=name,
                                provider_name=self.system,
                                outcome="error",
                                error=type(error).__name__,  # str(error) may carry the response body
                                timestamp=started,
                                duration=timedelta(seconds=time.monotonic() - began),
                                kind="retry",
                                retry_after=error.retry_after,
                            )
                        )
                        logger.info("Retrying model %s after %s", name, type(error).__name__)
                        await asyncio.sleep(max(self.retry_delay_s, error.retry_after or 0))
        except TimeoutError:
            if not limit.expired():
                raise
            timeout = ModelRequestTimeout(name, self.timeout_s)
            self._failed(timeout, retries)
            raise timeout from None
        except ModelAPIError as error:
            self._failed(error, retries)
            raise
        _breakers.pop(name, None)
        if retries:
            response = replace(response, failed_attempts=[*retries, *(response.failed_attempts or [])])
        return response

    def _failed(self, error: ModelAPIError, retries: list[ModelRequestAttempt]) -> None:
        name = self.model_name
        carry_attempts(error, retries)
        if _is_config_error(error):
            # Never str(error): it holds the response body.
            logger.warning(
                "Model %s is not set up correctly: %s (status %s). Check its API key and name.",
                name,
                type(error).__name__,
                getattr(error, "status_code", "unknown"),
            )
        # A request that one model rejects as invalid says nothing about the model's health.
        if _is_config_error(error) and not isinstance(error, (ModelAuthenticationError, ModelNotFoundError)):
            return
        breaker = _breakers.setdefault(name, [0, 0.0])
        # A hanging model has already cost a whole time limit, and one question makes several requests.
        hangs = isinstance(error, ModelRequestTimeout)
        breaker[0] += BREAKER_FAILURES if hangs else 1
        if breaker[0] >= BREAKER_FAILURES:
            breaker[1] = _clock() + (HANG_SECONDS if hangs else BREAKER_SECONDS)
            logger.warning("Model %s hangs or keeps failing, skipping it for a while", name)


def _chain(models: list[Model], timeout_s: float, retry_delay_s: float = 1.0) -> Model:
    peers = [model.model_name for model in models]
    return FallbackModel(*(_Guarded(model, peers, timeout_s, retry_delay_s) for model in models))


def _connection(name: str, settings: Settings) -> tuple[type[Model], AnthropicProvider | GoogleProvider]:
    key_field, _, provider = _provider(name)
    key = getattr(settings, key_field).get_secret_value()
    if provider == "anthropic":
        return AnthropicModel, AnthropicProvider(api_key=key)
    return GoogleModel, GoogleProvider(api_key=key)


def build_model(names: list[str], settings: Settings, request_timeout_s: float) -> Model:
    usable = usable_models(names, settings)
    if not usable:
        variables = " or ".join(sorted({_provider(name)[1] for name in names}))
        raise NoModelAvailable(f"No AI model can be used. Set {variables} in the .env file.")
    # max_retries=0 switches off the SDKs' own retries, so waits do not multiply.
    model_settings = {"timeout": float(request_timeout_s), "max_retries": 0}
    models: list[Model] = []
    for name in usable:
        model_class, provider = _connection(name, settings)
        models.append(model_class(name, provider=provider, settings=model_settings))
    return _chain(models, request_timeout_s)


async def _find_problem(name: str, settings: Settings) -> str | None:
    """Look the model up at its provider. This generates nothing, so it uses no quota."""
    _, provider = _connection(name, settings)
    try:
        async with asyncio.timeout(_KEY_CHECK_S):
            if isinstance(provider, AnthropicProvider):
                await provider.client.models.retrieve(name)
            else:
                await provider.client.aio.models.get(model=name)
    except Exception as error:
        code = getattr(error, "status_code", None) or getattr(error, "code", None)
        # Never the error text: it may hold the key. Google reports a wrong key as a 400.
        if code in (401, 403) or (code == 400 and "API_KEY_INVALID" in str(error)):
            return f"The API key in {_provider(name)[1]} was not accepted. Correct it in the .env file."
        if code == 404:
            return f"The AI model {name!r} does not exist. Check MAIN_MODELS and GATE_MODELS in the .env file."
        logger.warning("Model %s could not be looked up: %s", name, type(error).__name__)  # not a wrong key
    return None


async def check_keys(settings: Settings) -> list[str]:
    """Rejected keys and unknown model names, in plain language. The models that are left are enough to work.

    Raises NoModelAvailable with the same texts if the main chain or the safety check has no usable model left.
    """
    chains = [usable_models(names, settings) for names in (settings.main_models, settings.gate_models)]
    names = list(dict.fromkeys(name for chain in chains for name in chain))
    found = await asyncio.gather(*(_find_problem(name, settings) for name in names))
    problems = {name: problem for name, problem in zip(names, found) if problem}
    texts = list(dict.fromkeys(problems.values()))
    if any(chain and problems.keys() >= set(chain) for chain in chains):
        raise NoModelAvailable(*texts)
    return texts


def classify_error(error: BaseException) -> FailureReason | None:
    if isinstance(error, NoModelAvailable):
        return FailureReason.internal_error
    if isinstance(error, FallbackExceptionGroup):
        reasons = {classify_error(inner) for inner in error.exceptions}
        # One model that was only busy is enough to call the service down.
        if FailureReason.model_down in reasons:
            return FailureReason.model_down
        return FailureReason.internal_error if FailureReason.internal_error in reasons else None
    if not isinstance(error, ModelAPIError):
        return None
    return FailureReason.internal_error if _is_config_error(error) else FailureReason.model_down


def estimate_cost(model_name: str, tokens: RequestUsage) -> float | None:
    """`input_tokens` includes the cached ones, which have their own prices."""
    names = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")
    usage = Usage(**{name: getattr(tokens, name) for name in names})
    try:
        provider = _provider(model_name)[2]
        return float(calc_price(usage, model_name, provider_id=provider).total_price)
    except (LookupError, ValueError):
        return None
