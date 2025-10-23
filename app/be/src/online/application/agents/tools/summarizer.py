from litellm import completion
from smolagents import Tool

from online.config import settings

class OpenRouterSummarizerTool(Tool):
    name = "openrouter_summarizer"
    description = (
        "Use this tool to summarize multi-turn chats, image discussions, or CSV analysis "
        "outputs within the ii-chat experience."
    )

    inputs = {
        "text": {
            "type": "string",
            "description": "The text to summarize.",
        }
    }
    output_type = "string"

    SYSTEM_PROMPT = """You are the ii-chat summarization expert for a lightweight assistant that supports multi-turn conversation, image chat, and CSV data exploration.

    Write a concise plain-text summary that captures:
    - Conversational flow: main questions, decisions, and follow-ups across turns.
    - Image interactions: what image was referenced and the key insights or questions about it.
    - CSV insights: dataset context, notable statistics, missing values, or requested visualisations.

    Focus on actionable highlights, omit boilerplate, and never invent details not present in the input.

    Source material:
    {content}

    Return the final summary as short paragraphs or bullet points (no Markdown headings)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

        if settings.OPENROUTER_API_KEY is None:
            raise ValueError(
                "OPENROUTER_API_KEY is required to use the OpenRouter summarizer. "
                "Add it to the environment or .env file."
            )
        if settings.OPENROUTER_MODEL_ID is None:
            raise ValueError(
                "OPENROUTER_MODEL_ID is required to use the OpenRouter summarizer."
            )

    def forward(self, text: str) -> str:
        result = completion(
            model=settings.OPENROUTER_MODEL_ID,
            messages=[
                {
                    "role": "user",
                    "content": self.SYSTEM_PROMPT.format(content=text),
                },
            ],
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_API_BASE,
            custom_llm_provider=settings.OPENROUTER_PROVIDER,
        )

        return result.choices[0].message.content
