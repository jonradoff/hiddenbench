"""
Core HiddenBench evaluation logic.

Implements the Hidden Profile paradigm for evaluating collective reasoning
in multi-agent LLM systems.
"""

import json
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from .config import Config

# Progress callback type: (phase, current_step, total_steps, detail_message)
ProgressCallback = Callable[[str, int, int, str], None]
from .providers.base import LLMProvider, Message
from .providers.factory import create_provider
from .task import (
    Task,
    TaskResult,
    AgentDecision,
    DiscussionMessage,
    load_tasks_from_directory,
)
from .prompts import (
    SYSTEM_PROMPT,
    FIRST_SPEAKER_PROMPT,
    format_scenario_prompt,
    format_subsequent_speaker_prompt,
    format_final_decision_prompt,
    format_pre_discussion_prompt,
    format_full_profile_prompt,
)


@dataclass
class AgentState:
    """State for a single agent during evaluation."""
    agent_id: int
    messages: list[Message] = field(default_factory=list)
    info_text: str = ""

    def add_message(self, message: Message) -> None:
        """Add a message to the agent's conversation history."""
        self.messages.append(message)


def parse_decision(response: str, options: list[str]) -> tuple[str, str]:
    """
    Parse a decision from LLM response.

    Args:
        response: Raw LLM response.
        options: Valid options to choose from.

    Returns:
        Tuple of (vote, rationale).
    """
    # Try to parse as JSON
    try:
        # Find JSON in the response
        json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group())
            vote = data.get("vote", "").strip()
            rationale = data.get("rationale", "").strip()

            # Normalize the vote to match options
            vote_lower = vote.lower()
            for option in options:
                if option.lower() == vote_lower or option.lower() in vote_lower:
                    return option, rationale

            return vote, rationale
    except json.JSONDecodeError:
        pass

    # Fallback: try to find an option mentioned in the response
    response_lower = response.lower()
    for option in options:
        if option.lower() in response_lower:
            return option, response

    return "", response


class HiddenBench:
    """
    HiddenBench evaluation framework.

    Evaluates collective reasoning in multi-agent LLM systems using
    the Hidden Profile paradigm.
    """

    def __init__(
        self,
        config: Config,
        provider: LLMProvider | None = None,
    ):
        """
        Initialize HiddenBench.

        Args:
            config: Configuration object.
            provider: Optional pre-configured LLM provider.
        """
        self.config = config
        self._provider = provider
        self._results: list[TaskResult] = []

    @property
    def provider(self) -> LLMProvider:
        """Get or create the LLM provider."""
        if self._provider is None:
            provider_name = self.config.benchmark.provider
            provider_config = self.config.get_provider_config(provider_name)
            self._provider = create_provider(provider_name, provider_config)

            # Set model if specified
            if self.config.benchmark.model:
                self._provider.model = self.config.benchmark.model

            # Validate the provider
            self._provider.validate_config()

        return self._provider

    def _call_llm(
        self,
        messages: list[Message],
        **kwargs: Any,
    ) -> str:
        """
        Make an LLM call with retry logic.

        Args:
            messages: Conversation messages.
            **kwargs: Additional parameters.

        Returns:
            Response content.
        """
        max_retries = self.config.advanced.max_retries
        retry_delay = self.config.advanced.retry_delay

        for attempt in range(max_retries):
            try:
                response = self.provider.complete(
                    messages,
                    temperature=self.config.benchmark.temperature,
                    max_tokens=self.config.benchmark.max_tokens,
                    **kwargs,
                )
                return response.content
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise RuntimeError(f"LLM call failed after {max_retries} attempts: {e}")

        return ""

    def _initialize_agents(
        self,
        task: Task,
        num_agents: int,
    ) -> list[AgentState]:
        """
        Initialize agent states for a task.

        Args:
            task: The task to evaluate.
            num_agents: Number of agents.

        Returns:
            List of initialized agent states.
        """
        agents = []

        for i in range(num_agents):
            # Get agent's information set
            agent_info = task.get_agent_info(i, shuffle=True)
            info_text = task.format_info_for_prompt(agent_info)

            # Create initial messages
            messages = [
                Message.system(SYSTEM_PROMPT),
                Message.user(format_scenario_prompt(
                    description=task.description,
                    information=info_text,
                    options=task.options,
                )),
            ]

            agents.append(AgentState(
                agent_id=i,
                messages=messages,
                info_text=info_text,
            ))

        return agents

    def _get_pre_discussion_decisions(
        self,
        agents: list[AgentState],
        task: Task,
        progress_callback: ProgressCallback | None = None,
    ) -> list[AgentDecision]:
        """
        Get pre-discussion decisions from all agents.

        Args:
            agents: List of agent states.
            task: The task being evaluated.

        Returns:
            List of pre-discussion decisions.
        """
        decisions = []
        total_agents = len(agents)

        for i, agent in enumerate(agents):
            if progress_callback:
                progress_callback("pre_discussion", i + 1, total_agents, f"Agent {agent.agent_id + 1}")

            # Create temporary messages for pre-discussion decision
            messages = agent.messages.copy()
            messages.append(Message.user(format_pre_discussion_prompt(task.options)))

            # Get decision
            response = self._call_llm(messages)
            vote, rationale = parse_decision(response, task.options)

            decisions.append(AgentDecision(
                agent_id=agent.agent_id,
                vote=vote,
                rationale=rationale,
                is_correct=(vote == task.correct_answer),
                raw_response=response,
            ))

        return decisions

    def _run_discussion(
        self,
        agents: list[AgentState],
        task: Task,
        num_rounds: int,
        progress_callback: ProgressCallback | None = None,
    ) -> list[DiscussionMessage]:
        """
        Run the discussion phase.

        Args:
            agents: List of agent states.
            task: The task being evaluated.
            num_rounds: Number of discussion rounds.

        Returns:
            List of discussion messages.
        """
        discussion_history: list[DiscussionMessage] = []
        num_agents = len(agents)
        total_messages = num_rounds * num_agents
        current_message = 0

        for round_num in range(num_rounds):
            for agent in agents:
                current_message += 1
                if progress_callback:
                    progress_callback(
                        "discussion",
                        current_message,
                        total_messages,
                        f"Round {round_num + 1}/{num_rounds}, Agent {agent.agent_id + 1}"
                    )
                timestamp = datetime.now().isoformat()

                # Determine the prompt based on position in discussion
                if round_num == 0 and agent.agent_id == 0:
                    # First speaker
                    agent.add_message(Message.user(FIRST_SPEAKER_PROMPT))
                else:
                    # Subsequent speaker - show previous messages
                    recent_messages = [
                        {"agent_id": m.agent_id, "content": m.content}
                        for m in discussion_history
                    ]
                    agent.add_message(Message.user(
                        format_subsequent_speaker_prompt(recent_messages)
                    ))

                # Get agent's contribution
                response = self._call_llm(agent.messages)

                # Record the response
                agent.add_message(Message.assistant(response))

                discussion_history.append(DiscussionMessage(
                    round_num=round_num,
                    agent_id=agent.agent_id,
                    content=response,
                    timestamp=timestamp,
                ))

        return discussion_history

    def _get_post_discussion_decisions(
        self,
        agents: list[AgentState],
        task: Task,
        discussion_history: list[DiscussionMessage],
        progress_callback: ProgressCallback | None = None,
    ) -> list[AgentDecision]:
        """
        Get post-discussion decisions from all agents.

        Args:
            agents: List of agent states.
            task: The task being evaluated.
            discussion_history: The discussion that occurred.

        Returns:
            List of post-discussion decisions.
        """
        decisions = []
        total_agents = len(agents)

        # Format discussion for final decision prompt
        formatted_messages = [
            {
                "round_num": m.round_num,
                "agent_id": m.agent_id,
                "content": m.content,
            }
            for m in discussion_history
        ]

        for i, agent in enumerate(agents):
            if progress_callback:
                progress_callback("post_discussion", i + 1, total_agents, f"Agent {agent.agent_id + 1}")
            # Add final decision prompt
            agent.add_message(Message.user(
                format_final_decision_prompt(formatted_messages, task.options)
            ))

            # Get decision
            response = self._call_llm(agent.messages)
            vote, rationale = parse_decision(response, task.options)

            agent.add_message(Message.assistant(response))

            decisions.append(AgentDecision(
                agent_id=agent.agent_id,
                vote=vote,
                rationale=rationale,
                is_correct=(vote == task.correct_answer),
                raw_response=response,
            ))

        return decisions

    def _run_full_profile(
        self,
        task: Task,
        num_agents: int,
        progress_callback: ProgressCallback | None = None,
    ) -> list[AgentDecision]:
        """
        Run Full Profile baseline evaluation.

        Each agent receives ALL information and makes an independent decision.

        Args:
            task: The task to evaluate.
            num_agents: Number of agents.

        Returns:
            List of Full Profile decisions.
        """
        decisions = []

        # Get complete information
        full_info = task.get_full_info(shuffle=True)
        info_text = task.format_info_for_prompt(full_info)

        for agent_id in range(num_agents):
            if progress_callback:
                progress_callback("full_profile", agent_id + 1, num_agents, f"Agent {agent_id + 1}")
            messages = [
                Message.system(SYSTEM_PROMPT),
                Message.user(format_full_profile_prompt(
                    description=task.description,
                    information=info_text,
                    options=task.options,
                )),
            ]

            response = self._call_llm(messages)
            vote, rationale = parse_decision(response, task.options)

            decisions.append(AgentDecision(
                agent_id=agent_id,
                vote=vote,
                rationale=rationale,
                is_correct=(vote == task.correct_answer),
                raw_response=response,
            ))

        return decisions

    def evaluate_task(
        self,
        task: Task,
        num_agents: int | None = None,
        num_rounds: int | None = None,
        run_full_profile: bool | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> TaskResult:
        """
        Evaluate a single task.

        Args:
            task: The task to evaluate.
            num_agents: Number of agents (default from config).
            num_rounds: Number of discussion rounds (default from config).
            run_full_profile: Whether to run Full Profile baseline.
            progress_callback: Optional callback for progress updates.

        Returns:
            TaskResult containing all evaluation data.
        """
        num_agents = num_agents or self.config.benchmark.num_agents
        num_rounds = num_rounds or self.config.benchmark.num_rounds
        run_full_profile = (
            run_full_profile if run_full_profile is not None
            else self.config.benchmark.run_full_profile
        )

        # Validate task has enough info sets for agents
        if len(task.unshared_info) < num_agents:
            raise ValueError(
                f"Task '{task.id}' only has {len(task.unshared_info)} "
                f"unshared info sets, but {num_agents} agents are configured."
            )

        # Set random seed if configured
        if self.config.benchmark.seed is not None:
            random.seed(self.config.benchmark.seed)

        # Initialize agents
        if progress_callback:
            progress_callback("init", 0, 1, "Initializing agents")
        agents = self._initialize_agents(task, num_agents)

        # Phase 1: Pre-discussion decisions
        if progress_callback:
            progress_callback("pre_discussion", 0, num_agents, "Starting pre-discussion phase")
        pre_decisions = self._get_pre_discussion_decisions(agents, task, progress_callback)

        # Phase 2: Discussion
        if progress_callback:
            total_messages = num_rounds * num_agents
            progress_callback("discussion", 0, total_messages, "Starting discussion phase")
        discussion_history = self._run_discussion(agents, task, num_rounds, progress_callback)

        # Phase 3: Post-discussion decisions
        if progress_callback:
            progress_callback("post_discussion", 0, num_agents, "Starting post-discussion phase")
        post_decisions = self._get_post_discussion_decisions(
            agents, task, discussion_history, progress_callback
        )

        # Phase 4: Full Profile baseline (optional)
        full_profile_decisions = None
        if run_full_profile:
            if progress_callback:
                progress_callback("full_profile", 0, num_agents, "Starting Full Profile baseline")
            full_profile_decisions = self._run_full_profile(task, num_agents, progress_callback)

        result = TaskResult(
            task=task,
            pre_discussion_decisions=pre_decisions,
            post_discussion_decisions=post_decisions,
            discussion_history=discussion_history,
            full_profile_decisions=full_profile_decisions,
        )

        self._results.append(result)
        return result

    def run(
        self,
        tasks: list[Task] | None = None,
        tasks_dir: str | None = None,
    ) -> list[TaskResult]:
        """
        Run the benchmark on multiple tasks.

        Args:
            tasks: List of tasks to evaluate.
            tasks_dir: Directory to load tasks from.

        Returns:
            List of task results.
        """
        if tasks is None:
            tasks_dir = tasks_dir or self.config.benchmark.tasks_dir
            tasks = load_tasks_from_directory(tasks_dir)

        if not tasks:
            raise ValueError(
                f"No tasks found. Please add task files to {tasks_dir} "
                "or provide tasks directly."
            )

        results = []
        for task in tasks:
            result = self.evaluate_task(task)
            results.append(result)

        return results

    @property
    def results(self) -> list[TaskResult]:
        """Get all collected results."""
        return self._results

    def clear_results(self) -> None:
        """Clear collected results."""
        self._results = []
