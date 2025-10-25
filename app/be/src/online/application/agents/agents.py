from typing import Any

from loguru import logger
from smolagents import LiteLLMModel, MessageRole, MultiStepAgent, ToolCallingAgent
from smolagents.default_tools import DuckDuckGoSearchTool

from online.config import settings

def get_agent() -> "AgentWrapper":
    agent = AgentWrapper.build_from_smolagents()

    return agent


class AgentWrapper:
    def __init__(self, agent: MultiStepAgent) -> None:
        self.__agent = agent

    @property
    def input_messages(self) -> list[dict]:
        if hasattr(self.__agent, "write_memory_to_messages"):
            return self.__agent.write_memory_to_messages()
        # Fallback or error if method not found; for now, assume it exists based on smolagents docs
        # Or you might need to parse self.__agent.memory.steps manually if this method is unavailable
        # in your specific smolagents version or agent type.
        logger.warning(
            "Agent does not have 'write_memory_to_messages' method. Returning empty message list."
        )
        return []

    @property
    def name(self) -> str:
        return self.__agent.name

    @property
    def max_steps(self) -> str:
        return self.__agent.max_steps

    @classmethod
    def build_from_smolagents(cls) -> "AgentWrapper":
        if settings.OPENROUTER_API_KEY is None:
            raise ValueError(
                "OPENROUTER_API_KEY is required to initialize the agent with OpenRouter."
            )
        if settings.OPENROUTER_MODEL_ID is None:
            raise ValueError(
                "OPENROUTER_MODEL_ID is required to initialize the agent with OpenRouter."
            )

        tools = [DuckDuckGoSearchTool()]
        logger.info("Using OpenRouter model with optional DuckDuckGo web search fallback.")

        model = LiteLLMModel(
            model_id=settings.OPENROUTER_PROVIDER + "/" + settings.OPENROUTER_MODEL_ID,
            api_key=settings.OPENROUTER_API_KEY,
            api_base=settings.OPENROUTER_API_BASE,
        )

        instructions = (
            "Answer the user's request directly using your own knowledge and reasoning first. "
            "Only call the web_search tool when you genuinely need fresh information beyond your training data. "
            "If you already know the answer, respond immediately via the final_answer tool without redundant tool calls. "
            "Always format final answers in Markdown so tables, lists, and links render cleanly."
        )

        agent = ToolCallingAgent(
            tools=tools,
            model=model,
            max_steps=3,
            verbosity_level=2,
            # planning_interval=2,
            add_base_tools=False,
            instructions=instructions,
        )

        return cls(agent)

    def run(self, task: str, **kwargs) -> Any:
        result = self.__agent.run(task, **kwargs)
        return result


def extract_tool_responses(
    agent_wrapper: "AgentWrapper",
) -> str:
    """
    Extracts and concatenates all tool response contents with numbered observation delimiters.

    Args:
        agent_wrapper (AgentWrapper): The agent wrapper containing message dictionaries with 'role' and 'content' keys

    Returns:
        str: Tool response contents separated by numbered observation delimiters

    Example:
        >>> messages = [
        ...     {"role": MessageRole.TOOL_RESPONSE, "content": "First response"},
        ...     {"role": MessageRole.USER, "content": "Question"},
        ...     {"role": MessageRole.TOOL_RESPONSE, "content": "Second response"}
        ... ]
        >>> extract_tool_responses(messages)
        "-------- OBSERVATION 1 --------\nFirst response\n-------- OBSERVATION 2 --------\nSecond response"
    """

    all_messages = agent_wrapper.input_messages

    tool_responses = [
        msg["content"]
        for msg in all_messages
        if msg.get("role") == MessageRole.TOOL_RESPONSE.value
    ]

    return "\n".join(
        f"-------- OBSERVATION {i + 1} --------\n{response}"
        for i, response in enumerate(tool_responses)
    )
