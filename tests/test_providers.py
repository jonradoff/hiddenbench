"""
Tests for LLM providers.
"""

import pytest

from hiddenbench.providers.base import LLMProvider, Message, Response, Role
from hiddenbench.providers.factory import (
    create_provider,
    get_available_providers,
    PROVIDER_REGISTRY,
)


def test_message_creation():
    """Test Message creation helpers."""
    system_msg = Message.system("System prompt")
    assert system_msg.role == Role.SYSTEM
    assert system_msg.content == "System prompt"

    user_msg = Message.user("User message")
    assert user_msg.role == Role.USER

    assistant_msg = Message.assistant("Assistant response")
    assert assistant_msg.role == Role.ASSISTANT


def test_message_to_dict():
    """Test Message serialization."""
    msg = Message.user("Hello", custom_field="value")
    d = msg.to_dict()

    assert d["role"] == "user"
    assert d["content"] == "Hello"
    assert d["metadata"]["custom_field"] == "value"


def test_response_properties():
    """Test Response token counting."""
    response = Response(
        content="Test response",
        model="test-model",
        usage={"input_tokens": 10, "output_tokens": 20},
    )

    assert response.input_tokens == 10
    assert response.output_tokens == 20
    assert response.total_tokens == 30


def test_get_available_providers():
    """Test listing available providers."""
    providers = get_available_providers()

    assert "anthropic" in providers
    assert "openai" in providers
    assert "grok" in providers
    assert "local" in providers


def test_create_provider_anthropic():
    """Test creating Anthropic provider."""
    config = {"api_key": "test-key"}
    provider = create_provider("anthropic", config)

    assert provider.name == "anthropic"


def test_create_provider_openai():
    """Test creating OpenAI provider."""
    config = {"api_key": "test-key"}
    provider = create_provider("openai", config)

    assert provider.name == "openai"


def test_create_provider_grok():
    """Test creating Grok provider."""
    config = {"api_key": "test-key"}
    provider = create_provider("grok", config)

    assert provider.name == "grok"


def test_create_provider_invalid():
    """Test creating unknown provider raises error."""
    with pytest.raises(ValueError, match="Unknown provider"):
        create_provider("unknown_provider", {})


def test_provider_validate_config_missing_key():
    """Test provider validation with missing API key."""
    from hiddenbench.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider({})
    with pytest.raises(ValueError, match="requires 'api_key'"):
        provider.validate_config()


def test_provider_validate_config_placeholder_key():
    """Test provider validation with placeholder API key."""
    from hiddenbench.providers.openai import OpenAIProvider

    provider = OpenAIProvider({"api_key": "your-openai-api-key-here"})
    with pytest.raises(ValueError, match="valid"):
        provider.validate_config()
