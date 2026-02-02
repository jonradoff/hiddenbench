"""
Configuration management for HiddenBench.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ProviderConfig:
    """Configuration for an LLM provider."""
    api_key: str = ""
    default_model: str = ""
    base_url: str | None = None
    timeout: float | None = None
    # Token estimation parameters for this provider
    # These help estimate total token usage before running the benchmark
    est_base_input_tokens: int = 800  # Base input tokens per call (scenario + prompt)
    est_output_tokens: int = 250  # Average output tokens per response
    est_context_growth: int = 300  # Tokens added to context per discussion message
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for provider initialization."""
        d = {"api_key": self.api_key}
        if self.default_model:
            d["default_model"] = self.default_model
        if self.base_url:
            d["base_url"] = self.base_url
        if self.timeout:
            d["timeout"] = self.timeout
        d.update(self.extra)
        return d


def _get_default_data_dir() -> str:
    """Get the default data directory (relative to package location)."""
    # Try to find the package's data directory
    package_dir = Path(__file__).parent.parent.parent
    data_dir = package_dir / "data" / "hiddenbench_official"
    if data_dir.exists():
        return str(data_dir)
    # Fallback to current directory's data folder
    return "./data/hiddenbench_official"


@dataclass
class BenchmarkConfig:
    """Configuration for benchmark execution."""
    provider: str = "anthropic"
    model: str | None = None
    num_agents: int = 4
    num_rounds: int = 15
    temperature: float = 0.7
    max_tokens: int = 500
    # Primary data source - official HiddenBench data
    data_dir: str = field(default_factory=_get_default_data_dir)
    # Additional custom tasks directory
    tasks_dir: str = "./tasks"
    reports_dir: str = "./reports"
    run_full_profile: bool = True
    seed: int | None = None
    # Which data sources to use
    use_official_data: bool = True
    use_custom_tasks: bool = True


@dataclass
class AdvancedConfig:
    """Advanced configuration options."""
    max_retries: int = 3
    retry_delay: float = 1.0
    rate_limit: int = 0
    log_level: str = "INFO"
    save_intermediate: bool = True
    parallel_tasks: int = 1


@dataclass
class Config:
    """
    Main configuration class for HiddenBench.

    Loads configuration from YAML files and environment variables.
    """
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    benchmark: BenchmarkConfig = field(default_factory=BenchmarkConfig)
    advanced: AdvancedConfig = field(default_factory=AdvancedConfig)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        """
        Load configuration from file and/or environment.

        Priority (highest to lowest):
        1. Environment variables
        2. Config file
        3. Default values

        Args:
            path: Path to config file. If None, looks for config.yaml
                  in current directory.

        Returns:
            Loaded configuration.
        """
        config = cls()

        # Try to load from file
        if path:
            config._load_from_file(Path(path))
        else:
            # Look for config in common locations
            for check_path in ["config.yaml", "config.yml", "config.json"]:
                if Path(check_path).exists():
                    config._load_from_file(Path(check_path))
                    break

        # Override with environment variables
        config._load_from_env()

        return config

    def _load_from_file(self, path: Path) -> None:
        """Load configuration from a file."""
        if not path.exists():
            raise FileNotFoundError(f"Configuration file not found: {path}")

        with open(path, "r") as f:
            if path.suffix == ".json":
                import json
                data = json.load(f)
            else:
                data = yaml.safe_load(f)

        if not data:
            return

        # Load provider configs
        if "providers" in data:
            for name, pconfig in data["providers"].items():
                if pconfig:
                    # Known fields that shouldn't go into extra
                    known_fields = {
                        "api_key", "default_model", "base_url", "timeout",
                        "est_base_input_tokens", "est_output_tokens", "est_context_growth"
                    }
                    self.providers[name] = ProviderConfig(
                        api_key=pconfig.get("api_key", ""),
                        default_model=pconfig.get("default_model", ""),
                        base_url=pconfig.get("base_url"),
                        timeout=pconfig.get("timeout"),
                        est_base_input_tokens=pconfig.get("est_base_input_tokens", 800),
                        est_output_tokens=pconfig.get("est_output_tokens", 250),
                        est_context_growth=pconfig.get("est_context_growth", 300),
                        extra={
                            k: v for k, v in pconfig.items()
                            if k not in known_fields
                        },
                    )

        # Load benchmark config
        if "benchmark" in data:
            bconfig = data["benchmark"]
            self.benchmark = BenchmarkConfig(
                provider=bconfig.get("provider", self.benchmark.provider),
                model=bconfig.get("model"),
                num_agents=bconfig.get("num_agents", self.benchmark.num_agents),
                num_rounds=bconfig.get("num_rounds", self.benchmark.num_rounds),
                temperature=bconfig.get("temperature", self.benchmark.temperature),
                max_tokens=bconfig.get("max_tokens", self.benchmark.max_tokens),
                data_dir=bconfig.get("data_dir", self.benchmark.data_dir),
                tasks_dir=bconfig.get("tasks_dir", self.benchmark.tasks_dir),
                reports_dir=bconfig.get("reports_dir", self.benchmark.reports_dir),
                run_full_profile=bconfig.get("run_full_profile", self.benchmark.run_full_profile),
                seed=bconfig.get("seed"),
                use_official_data=bconfig.get("use_official_data", self.benchmark.use_official_data),
                use_custom_tasks=bconfig.get("use_custom_tasks", self.benchmark.use_custom_tasks),
            )

        # Load advanced config
        if "advanced" in data:
            aconfig = data["advanced"]
            self.advanced = AdvancedConfig(
                max_retries=aconfig.get("max_retries", self.advanced.max_retries),
                retry_delay=aconfig.get("retry_delay", self.advanced.retry_delay),
                rate_limit=aconfig.get("rate_limit", self.advanced.rate_limit),
                log_level=aconfig.get("log_level", self.advanced.log_level),
                save_intermediate=aconfig.get("save_intermediate", self.advanced.save_intermediate),
                parallel_tasks=aconfig.get("parallel_tasks", self.advanced.parallel_tasks),
            )

    def _load_from_env(self) -> None:
        """Load configuration from environment variables."""
        # Provider API keys from environment
        env_mappings = {
            "ANTHROPIC_API_KEY": ("anthropic", "api_key"),
            "OPENAI_API_KEY": ("openai", "api_key"),
            "GROK_API_KEY": ("grok", "api_key"),
            "XAI_API_KEY": ("grok", "api_key"),
        }

        for env_var, (provider, key) in env_mappings.items():
            value = os.environ.get(env_var)
            if value:
                if provider not in self.providers:
                    self.providers[provider] = ProviderConfig()
                setattr(self.providers[provider], key, value)

        # Benchmark settings from environment
        if os.environ.get("HIDDENBENCH_PROVIDER"):
            self.benchmark.provider = os.environ["HIDDENBENCH_PROVIDER"]
        if os.environ.get("HIDDENBENCH_MODEL"):
            self.benchmark.model = os.environ["HIDDENBENCH_MODEL"]

    def get_provider_config(self, provider_name: str) -> dict[str, Any]:
        """
        Get configuration dictionary for a provider.

        Args:
            provider_name: Name of the provider.

        Returns:
            Configuration dictionary.

        Raises:
            ValueError: If provider is not configured.
        """
        if provider_name not in self.providers:
            raise ValueError(
                f"Provider '{provider_name}' not configured. "
                f"Please add configuration for this provider in config.yaml"
            )

        return self.providers[provider_name].to_dict()

    def get_token_estimation_params(self, provider_name: str | None = None) -> dict[str, int]:
        """
        Get token estimation parameters for a provider.

        Args:
            provider_name: Name of the provider. If None, uses benchmark provider.

        Returns:
            Dictionary with est_base_input_tokens, est_output_tokens, est_context_growth.
        """
        provider_name = provider_name or self.benchmark.provider

        # Default values (conservative estimates)
        defaults = {
            "est_base_input_tokens": 800,
            "est_output_tokens": 250,
            "est_context_growth": 300,
        }

        if provider_name in self.providers:
            pconfig = self.providers[provider_name]
            return {
                "est_base_input_tokens": pconfig.est_base_input_tokens,
                "est_output_tokens": pconfig.est_output_tokens,
                "est_context_growth": pconfig.est_context_growth,
            }

        return defaults

    def validate(self) -> bool:
        """
        Validate the configuration.

        Returns:
            True if valid.

        Raises:
            ValueError: If configuration is invalid.
        """
        # Check that the configured provider exists
        provider = self.benchmark.provider
        if provider not in self.providers:
            raise ValueError(
                f"Benchmark provider '{provider}' not configured. "
                f"Add its configuration under 'providers:' in config.yaml"
            )

        # Check that provider has API key (except for local)
        if provider != "local":
            pconfig = self.providers[provider]
            if not pconfig.api_key or pconfig.api_key.startswith("your-"):
                raise ValueError(
                    f"Provider '{provider}' requires a valid API key. "
                    f"Set it in config.yaml or via environment variable."
                )

        return True
