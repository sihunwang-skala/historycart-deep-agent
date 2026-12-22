"""Chat model factory. The model is configuration, never business logic."""
import os

from .. import env  # noqa: F401  (loads .env)
from ..models import model_for_worker


def provider():
    # OpenAI unless another provider is asked for by name, as in the rest of the server.
    return 'anthropic' if os.environ.get('AI_PROVIDER') in ('anthropic', 'claude') else 'openai'


def model_name():
    if os.environ.get('MODEL_NAME'):
        return os.environ['MODEL_NAME']
    return model_for_worker('claude' if provider() == 'anthropic' else 'openai', 'team-coordinator')['model']


def has_key():
    return bool(os.environ.get('ANTHROPIC_API_KEY' if provider() == 'anthropic' else 'OPENAI_API_KEY'))


def build_model():
    if provider() == 'openai':
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=model_name(), use_responses_api=True, reasoning_effort=os.environ.get('MODEL_REASONING', 'low'),
                          timeout=float(os.environ.get('MODEL_TIMEOUT_S', 90)), max_retries=1)
    from langchain.chat_models import init_chat_model
    return init_chat_model(model_name(), model_provider='anthropic', timeout=90, max_retries=1)
