from __future__ import annotations

import difflib
import math
import re
import textwrap
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from loguru import logger
from smolagents import CodeAgent, LiteLLMModel, LogLevel, Tool, ToolCallingAgent
from smolagents.memory import ActionStep

from online.config import settings
from online.application.storage import (
    generate_presigned_get_url,
    upload_bytes,
)

CSV_PREVIEW_MAX_ROWS = 5
CSV_PREVIEW_MAX_COLUMNS = 6
CSV_STATS_MAX_COLUMNS = 6
CSV_MISSING_MAX_COLUMNS = 10
CSV_HISTOGRAM_BINS = 10

_AUTHORIZED_IMPORTS = ["pandas", "numpy", "statistics", "math"]
_MAX_AGENT_STEPS = 6

_BASE_INSTRUCTIONS = textwrap.dedent(
    """
    You are ii-chat's resident data analyst. Use the pandas DataFrame `df` (and helper
    variables like `df_preview`, `column_dtypes`, `dataset_name`, `pd`, `np`) that are
    already available in the Python environment. Write short, safe Python snippets to
    inspect the dataset and answer the user's question.

    Operating guidelines:
    - Always confirm column existence with `df.columns` before using them.
    - Prefer vectorised pandas/numpy operations; avoid loops over rows.
    - When you display tabular data, limit the result to <= 15 rows and only the most
      relevant columns (use `head`, `sort_values`, `loc[:, [...]]`, etc.).
    - Never print the entire dataset. Work with filtered or aggregated views.
    - Round numeric results to a sensible precision (e.g. 2-4 decimals) for readability.
    - If the request is ambiguous or impossible with the available data, call
      `final_answer(...)` asking the user for clarification.

    When you are ready to respond, call `final_answer(markdown_string)` with a concise
    Markdown formatted answer that:
    - Starts with a short summary sentence.
    - Includes bullet points or small tables for key findings.
    - Mentions assumptions or follow-up suggestions when helpful.
    """
).strip()


def _build_model() -> LiteLLMModel:
    if settings.OPENROUTER_API_KEY is None:
        raise ValueError("OPENROUTER_API_KEY is required for CSV analysis agent.")
    if settings.OPENROUTER_MODEL_ID is None:
        raise ValueError("OPENROUTER_MODEL_ID is required for CSV analysis agent.")

    return LiteLLMModel(
        model_id=f"{settings.OPENROUTER_PROVIDER}/{settings.OPENROUTER_MODEL_ID}",
        api_key=settings.OPENROUTER_API_KEY,
        api_base=settings.OPENROUTER_API_BASE,
    )


def _build_code_agent() -> CodeAgent:
    return CodeAgent(
        tools=[],
        model=_build_model(),
        instructions=_BASE_INSTRUCTIONS,
        max_steps=_MAX_AGENT_STEPS,
        additional_authorized_imports=_AUTHORIZED_IMPORTS,
        verbosity_level=2,
        max_print_outputs_length=15_000,
        code_block_tags="markdown",
    )


def run_csv_agent_analysis(
    question: str,
    dataset_context: str,
    df: pd.DataFrame,
    dataset_name: str,
) -> str:
    """
    Execute a Python-capable smolagents.CodeAgent against the provided DataFrame.

    This function is exposed so other helpers (or tools) can delegate complex analysis
    to a dedicated Python execution environment.
    """
    agent = _build_code_agent()

    preview_rows = min(15, max(5, int(np.clip(len(df) * 0.01, 5, 15))))
    df_preview = df.head(preview_rows).copy()
    additional_args: Dict[str, Any] = {
        "df": df,
        "df_preview": df_preview,
        "dataset_name": dataset_name,
        "column_names": list(df.columns),
        "column_dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
        "row_count": len(df),
        "pd": pd,
        "np": np,
    }

    prompt = textwrap.dedent(
        f"""
        Dataset briefing:
        {dataset_context}

        User question:
        {question.strip() or 'Provide a helpful analysis of this dataset.'}

        Respond using the available Python environment and finish with `final_answer(...)`.
        """
    ).strip()

    try:
        result = agent.run(prompt, additional_args=additional_args, reset=True)
    except Exception:
        logger.opt(exception=True).error(
            "CSV analysis agent failed for dataset '%s'", dataset_name
        )
        raise
    finally:
        try:
            agent.cleanup()
        except Exception:
            logger.opt(exception=True).debug("CSV agent cleanup encountered an issue.")

    if isinstance(result, str) and result.strip():
        return result.strip()

    logger.warning(
        "CSV analysis agent returned empty result for dataset '%s'.", dataset_name
    )
    raise RuntimeError("CSV analysis agent produced no output.")


def _format_number(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (np.floating, float)):
        float_value = float(value)
        if not math.isfinite(float_value):
            return ""
        abs_value = abs(float_value)
        if abs_value >= 100000 or (0 < abs_value < 0.001):
            return f"{float_value:.2e}"
        if abs_value >= 1000:
            return f"{float_value:,.2f}"
        return f"{float_value:.4g}"
    if isinstance(value, (np.integer, int)):
        return f"{int(value):,}"
    if pd.isna(value):
        return ""
    value_str = str(value).replace("\r", " ").replace("\n", " ").strip()
    if len(value_str) > 60:
        value_str = value_str[:57] + "..."
    return value_str


def _escape_markdown_cell(text: str) -> str:
    return text.replace("|", "\\|").strip()


def _escape_markdown_alt_text(text: str) -> str:
    return text.replace("[", "\\[").replace("]", "\\]").strip()


def _format_markdown_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
) -> str:
    if not headers:
        return ""
    formatted_headers = [_escape_markdown_cell(str(header) or " ") for header in headers]
    lines = [
        "| " + " | ".join(formatted_headers) + " |",
        "| " + " | ".join(["---"] * len(formatted_headers)) + " |",
    ]
    for row in rows:
        formatted_row = [_escape_markdown_cell(str(cell) if cell is not None else "") for cell in row]
        lines.append("| " + " | ".join(formatted_row) + " |")
    if len(lines) == 2:
        lines.append("| " + " | ".join([" "] * len(formatted_headers)) + " |")
    return "\n".join(lines)


def _flatten_column_name(column: Any, position: int) -> str:
    if isinstance(column, tuple):
        parts = [str(part).strip() for part in column if part not in (None, "")]
        if parts:
            return " / ".join(parts)
    column_str = str(column).strip()
    if column_str:
        return column_str
    return f"Column {position + 1}"


def _dataframe_to_markdown_table(
    df: pd.DataFrame,
    max_rows: int,
    max_columns: int,
    *,
    include_index: bool = False,
    index_label: str = "Row",
) -> str:
    if df.empty:
        return "_No data available._"

    limited_df = df.copy()
    if include_index:
        limited_df = limited_df.reset_index(drop=False)
        if "index" in limited_df.columns and index_label:
            limited_df = limited_df.rename(columns={"index": index_label})

    column_limit = max_columns + (1 if include_index else 0)
    limited_df = limited_df.iloc[:max_rows, :column_limit]
    limited_df = limited_df.replace({np.nan: None})

    headers = [
        _flatten_column_name(column, position)
        for position, column in enumerate(limited_df.columns)
    ]
    rows = [
        [_format_number(value) for value in row]
        for row in limited_df.itertuples(index=False, name=None)
    ]
    return _format_markdown_table(headers, rows)


def _build_dataset_overview(
    df: pd.DataFrame,
    attachment: Dict[str, Any],
) -> str:
    dataset_name = attachment.get("file_name") or "CSV dataset"
    row_count = len(df)
    column_count = len(df.columns)

    overview_lines = [
        f"- **File**: {dataset_name}",
        f"- **Rows**: {row_count:,}",
        f"- **Columns**: {column_count:,}",
    ]
    source_url = attachment.get("source_url")
    if source_url:
        overview_lines.append(f"- **Source**: {source_url}")

    column_descriptions: List[str] = []
    for column in list(df.columns)[:8]:
        dtype = str(df[column].dtype)
        column_descriptions.append(f"{column} ({dtype})")
    if column_descriptions:
        if len(df.columns) > len(column_descriptions):
            column_descriptions.append("...")
        overview_lines.append("- **Column types**: " + ", ".join(column_descriptions))

    return "### Dataset Overview\n" + "\n".join(overview_lines)


def _build_sample_preview(df: pd.DataFrame) -> Optional[str]:
    if df.empty:
        return None
    preview_table = _dataframe_to_markdown_table(
        df,
        max_rows=CSV_PREVIEW_MAX_ROWS,
        max_columns=CSV_PREVIEW_MAX_COLUMNS,
        include_index=True,
        index_label="Row",
    )
    return "### Sample Rows\n" + preview_table


def _build_numeric_summary(df: pd.DataFrame) -> Optional[str]:
    numeric_df = df.select_dtypes(include=[np.number])
    if numeric_df.empty:
        return None
    stats_df = numeric_df.describe().transpose()
    stats_df = stats_df[["count", "mean", "std", "min", "max"]].rename(
        columns={
            "count": "Count",
            "mean": "Mean",
            "std": "Std Dev",
            "min": "Min",
            "max": "Max",
        }
    )
    stats_df = stats_df.iloc[:CSV_STATS_MAX_COLUMNS]
    stats_df.insert(0, "Column", stats_df.index.astype(str))
    stats_df = stats_df.reset_index(drop=True)
    formatted_table = _dataframe_to_markdown_table(
        stats_df,
        max_rows=CSV_STATS_MAX_COLUMNS,
        max_columns=len(stats_df.columns),
    )
    return "### Numeric Column Summary\n" + formatted_table


def _build_missing_values_summary(df: pd.DataFrame) -> Optional[str]:
    if df.empty:
        return None
    missing_counts = df.isna().sum()
    total_rows = len(df)
    missing_counts = missing_counts[missing_counts > 0]
    if missing_counts.empty:
        return "### Missing Values\nAll columns are complete with no missing values."
    percentages = (missing_counts / total_rows) * 100 if total_rows else 0
    summary_df = (
        pd.DataFrame(
            {
                "Missing": missing_counts,
                "Percent": percentages,
            }
        )
        .sort_values(by="Missing", ascending=False)
        .iloc[:CSV_MISSING_MAX_COLUMNS]
    )
    summary_df["Percent"] = summary_df["Percent"].map(lambda value: f"{value:.2f}%")
    formatted_table = _dataframe_to_markdown_table(
        summary_df,
        max_rows=CSV_MISSING_MAX_COLUMNS,
        max_columns=summary_df.shape[1],
    )
    return "### Missing Values\n" + formatted_table


def _match_column_from_question(
    question: str,
    columns: Sequence[str],
) -> Optional[str]:
    question_lower = question.lower()
    for column in columns:
        if column.lower() in question_lower:
            return column

    tokens = re.findall(r"[a-z0-9_]+", question_lower)
    if not tokens:
        return None

    column_lookup = {column.lower(): column for column in columns}
    matches = difflib.get_close_matches(
        tokens[-1],
        column_lookup.keys(),
        n=1,
        cutoff=0.7,
    )
    if matches:
        return column_lookup[matches[0]]
    return None


def _upload_histogram_plot(
    series: pd.Series,
    column_name: str,
    bin_edges: np.ndarray,
    dataset_name: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except Exception:
        logger.opt(exception=True).warning(
            "Matplotlib is unavailable; cannot render histogram for column '%s'.",
            column_name,
        )
        return None, "Matplotlib is not available in the environment."

    figure = Figure(figsize=(6, 4), tight_layout=True)
    axis = figure.add_subplot(1, 1, 1)
    axis.hist(
        series.to_numpy(),
        bins=bin_edges,
        color="#3B82F6",
        edgecolor="#1E3A8A",
        alpha=0.85,
    )
    axis.set_xlabel(column_name)
    axis.set_ylabel("Count")
    axis.set_title(f"Histogram of {column_name}")
    axis.grid(axis="y", alpha=0.2, linestyle="--", linewidth=0.6)

    buffer = BytesIO()
    try:
        FigureCanvasAgg(figure).print_png(buffer)
        image_bytes = buffer.getvalue()
    finally:
        buffer.close()

    metadata: Dict[str, str] = {"chart_type": "histogram"}
    if dataset_name:
        safe_dataset = dataset_name.encode("ascii", errors="ignore").decode("ascii")
        if safe_dataset:
            metadata["dataset"] = safe_dataset[:120]

    try:
        object_key = upload_bytes(
            image_bytes,
            content_type="image/png",
            metadata=metadata,
        )
        return generate_presigned_get_url(object_key), None
    except Exception:
        logger.opt(exception=True).warning(
            "Failed to upload histogram plot for column '%s'.",
            column_name,
        )
        return None, "Failed to upload the histogram image to storage."


def _build_histogram_summary(
    df: pd.DataFrame,
    column_name: str,
    dataset_name: Optional[str] = None,
) -> str:
    if not column_name:
        return "### Histogram Request\nPlease provide a column name for the histogram."
    if column_name not in df.columns:
        return f"### Histogram Request\nColumn **{column_name}** is not present in the dataset."

    series = df[column_name]
    if not pd.api.types.is_numeric_dtype(series):
        return f"### Histogram Request\nColumn **{column_name}** is not numeric, so a histogram cannot be generated."

    clean_series = series.dropna()
    if clean_series.empty:
        return f"### Histogram Request\nColumn **{column_name}** has no numeric values to plot."

    bin_count = min(CSV_HISTOGRAM_BINS, max(5, int(clean_series.nunique())))
    counts, bin_edges = np.histogram(clean_series, bins=bin_count)

    image_url, image_warning = _upload_histogram_plot(
        clean_series,
        column_name,
        bin_edges,
        dataset_name,
    )
    image_markdown = ""
    if image_url:
        alt_text = _escape_markdown_alt_text(f"Histogram of {column_name}")
        image_markdown = f"![{alt_text}]({image_url})"

    rows = []
    for index, count in enumerate(counts):
        start = _format_number(bin_edges[index])
        end = _format_number(bin_edges[index + 1])
        rows.append([f"{start} to {end}", _format_number(count)])

    histogram_table = _format_markdown_table(["Range", "Count"], rows)

    summary_lines = [
        f"- **Min**: {_format_number(clean_series.min())}",
        f"- **Median**: {_format_number(clean_series.median())}",
        f"- **Max**: {_format_number(clean_series.max())}",
    ]
    if image_url:
        summary_lines.append("- **Chart**: Histogram image shown above.")
        summary_lines.append(f"- **Link**: [Open histogram image]({image_url})")
    else:
        summary_lines.append("- **Chart**: Histogram image unavailable; showing bin counts instead.")
        if image_warning:
            summary_lines.append(f"- **Note**: {image_warning}")

    components: List[str] = [f"### Histogram: {column_name}"]
    if image_markdown:
        components.append(image_markdown)
    components.append(histogram_table)
    components.append("")
    components.extend(summary_lines)

    return "\n".join(component for component in components if component).strip()


def _infer_csv_intent(question: str) -> str:
    normalized = question.strip().lower()
    if not normalized:
        return "summary"
    if any(keyword in normalized for keyword in ["missing", "null", "na", "empty"]):
        return "missing"
    if any(keyword in normalized for keyword in ["histogram", "distribution", "plot", "chart"]):
        return "histogram"
    if any(keyword in normalized for keyword in ["stat", "average", "mean", "median", "describe"]):
        return "stats"
    if any(keyword in normalized for keyword in ["summarize", "overview", "summary", "info"]):
        return "summary"
    return "default"


class CSVContextTool(Tool):
    name = "csv_dataset_context"
    description = (
        "Return the precomputed dataset overview, sample rows, numeric stats, and "
        "missing value summary. Use this for broad questions like 'tell me about the dataset'."
    )

    inputs = {
        "question": {
            "type": "string",
            "description": "The user's question to keep in mind while reviewing the context.",
        }
    }
    output_type = "string"

    def __init__(self, context: str) -> None:
        super().__init__()
        self._context = context

    def forward(self, question: str) -> str:
        return self._context


class CSVMissingValuesTool(Tool):
    name = "csv_missing_overview"
    description = (
        "Return the table of missing values per column. Call this when the user asks "
        "about nulls, data quality issues, or incomplete columns."
    )

    inputs = {
        "question": {
            "type": "string",
            "description": "The user's question for reference.",
        }
    }
    output_type = "string"

    def __init__(self, summary: Optional[str]) -> None:
        super().__init__()
        self._summary = summary

    def forward(self, question: str) -> str:
        if self._summary:
            return self._summary
        return "### Missing Values\nAll columns are complete with no missing values."


class CSVHistogramTool(Tool):
    name = "csv_histogram"
    description = (
        "Generate a histogram summary for a numeric column and upload a chart image. "
        "Provide the exact column name via the 'column_name' argument. "
        "Use this for distribution, histogram, or spread questions."
    )

    inputs = {
        "column_name": {
            "type": "string",
            "description": "Exact name of the numeric column to analyse.",
        }
    }
    output_type = "string"

    def __init__(self, df: pd.DataFrame, dataset_name: Optional[str]) -> None:
        super().__init__()
        self._df = df
        self._dataset_name = dataset_name

    def forward(self, column_name: str) -> str:
        return _build_histogram_summary(
            self._df,
            column_name.strip(),
            dataset_name=self._dataset_name,
        )


class CSVPythonAnalysisTool(Tool):
    name = "csv_python_analysis"
    description = (
        "Execute custom pandas/numpy analysis using the live DataFrame. "
        "Use this for calculations, comparisons, correlations, filtering, or any task "
        "that goes beyond the precomputed summaries."
    )

    inputs = {
        "question": {
            "type": "string",
            "description": "The exact user question requiring computation.",
        }
    }
    output_type = "string"

    def __init__(
        self,
        df: pd.DataFrame,
        dataset_context: str,
        dataset_name: str,
    ) -> None:
        super().__init__()
        self._df = df
        self._dataset_context = dataset_context
        self._dataset_name = dataset_name

    def forward(self, question: str) -> str:
        return run_csv_agent_analysis(
            question=question,
            dataset_context=self._dataset_context or "No precomputed context available.",
            df=self._df,
            dataset_name=self._dataset_name,
        )


def _build_tool_instructions(df: pd.DataFrame, dataset_name: str) -> str:
    column_bullets = ", ".join(
        f"{col} ({dtype})" for col, dtype in zip(df.columns, map(str, df.dtypes))
    )
    if not column_bullets:
        column_bullets = "No columns detected."

    return textwrap.dedent(
        f"""
        You are ii-chat's CSV orchestration agent for dataset "{dataset_name}".
        The dataset has {len(df):,} rows and {len(df.columns):,} columns.
        Column details: {column_bullets}

        Available tools:
        - csv_dataset_context: get the overall dataset overview, preview rows, stats, and missing values.
        - csv_missing_overview: focus on null / missing value diagnostics.
        - csv_histogram: produce histogram stats and upload a chart image for one numeric column (pass column_name).
        - csv_python_analysis: run custom pandas/numpy code to answer analytical questions.

        Decide which tool best matches the user's request. If the request needs multiple
        insights, call tools sequentially but stay efficient. You must call at least one tool
        before responding. After the tool calls, use the final_answer tool to provide a concise
        Markdown response that summarises the findings, includes key numbers, and notes assumptions.
        """
    ).strip()


def _generate_csv_llm_response(
    question: str,
    df: pd.DataFrame,
    dataset_name: str,
    dataset_context: str,
    missing_summary: Optional[str],
) -> str:
    model = _build_model()

    tools: List[Tool] = []
    if dataset_context:
        tools.append(CSVContextTool(dataset_context))
    tools.append(CSVMissingValuesTool(missing_summary))
    tools.append(CSVHistogramTool(df, dataset_name))
    tools.append(CSVPythonAnalysisTool(df, dataset_context, dataset_name))

    agent = ToolCallingAgent(
        tools=tools,
        model=model,
        max_steps=4,
        instructions=_build_tool_instructions(df, dataset_name),
        verbosity_level=2,
    )

    task_prompt = textwrap.dedent(
        f"""
        User question about the dataset:
        {question.strip() or 'Provide a concise dataset summary.'}
        """
    ).strip()

    result = agent.run(task_prompt, reset=True)
    image_snippets: List[str] = []
    seen_urls: set[str] = set()
    for step in agent.memory.steps:
        if isinstance(step, ActionStep) and step.observations:
            for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", step.observations):
                snippet = match.group(0)
                url = match.group(1)
                if url not in seen_urls:
                    seen_urls.add(url)
                    image_snippets.append(snippet)

    if isinstance(result, str) and result.strip():
        final_result = result.strip()
        missing_snippets = [
            snippet for snippet in image_snippets if snippet not in final_result
        ]
        if missing_snippets:
            final_result = final_result.rstrip() + "\n\n" + "\n\n".join(missing_snippets)
        return final_result.strip()

    raise RuntimeError("CSV tool agent produced no output.")


def generate_csv_response(
    question: str,
    df: pd.DataFrame,
    attachment: Dict[str, Any],
) -> str:
    dataset_name = attachment.get("file_name") or "CSV dataset"

    overview_section = _build_dataset_overview(df, attachment)
    preview_section = _build_sample_preview(df)
    numeric_summary = _build_numeric_summary(df)
    missing_summary = _build_missing_values_summary(df)

    context_sections = [
        overview_section,
        preview_section,
        numeric_summary,
        missing_summary,
    ]
    dataset_context = "\n\n".join(section for section in context_sections if section).strip()
    if len(dataset_context) > 4000:
        dataset_context = dataset_context[:4000] + "\n\n... (context truncated) ..."

    try:
        return _generate_csv_llm_response(
            question=question,
            df=df,
            dataset_name=dataset_name,
            dataset_context=dataset_context or "No precomputed context available.",
            missing_summary=missing_summary,
        )
    except Exception:
        logger.opt(exception=True).warning(
            "Falling back to static CSV response for dataset '%s'.", dataset_name
        )
        return generate_csv_response_fallback(
            question=question,
            df=df,
            attachment=attachment,
            overview_section=overview_section,
            preview_section=preview_section,
            numeric_summary=numeric_summary,
            missing_summary=missing_summary,
            dataset_name=dataset_name,
        )


def generate_csv_response_fallback(
    question: str,
    df: pd.DataFrame,
    attachment: Dict[str, Any],
    overview_section: Optional[str] = None,
    preview_section: Optional[str] = None,
    numeric_summary: Optional[str] = None,
    missing_summary: Optional[str] = None,
    dataset_name: Optional[str] = None,
) -> str:
    dataset_name = dataset_name or attachment.get("file_name") or "CSV dataset"
    intent = _infer_csv_intent(question)
    sections: List[str] = []

    sections.append(overview_section or _build_dataset_overview(df, attachment))

    preview_section = preview_section or _build_sample_preview(df)
    if preview_section:
        sections.append(preview_section)

    numeric_summary = numeric_summary or _build_numeric_summary(df)
    missing_summary = missing_summary or _build_missing_values_summary(df)

    if intent == "summary":
        if numeric_summary:
            sections.append(numeric_summary)
        if missing_summary:
            sections.append(missing_summary)
    elif intent == "stats":
        sections.append(
            numeric_summary
            or "### Numeric Column Summary\nNo numeric columns detected."
        )
    elif intent == "missing":
        sections.append(
            missing_summary
            or "### Missing Values\nAll columns are complete with no missing values."
        )
    elif intent == "histogram":
        column_name = _match_column_from_question(question, df.columns)
        if column_name:
            sections.append(
                _build_histogram_summary(
                    df,
                    column_name,
                    dataset_name=dataset_name,
                )
            )
        else:
            numeric_columns = [
                column
                for column in df.columns
                if pd.api.types.is_numeric_dtype(df[column])
            ]
            if numeric_columns:
                suggestions = ", ".join(numeric_columns[:5])
                sections.append(
                    "### Histogram Request\n"
                    "I couldn't determine which column you want to visualize. "
                    f"Try asking for a histogram of one of: {suggestions}."
                )
            else:
                sections.append(
                    "### Histogram Request\nThis dataset does not contain numeric columns for histogramming."
                )
        if numeric_summary:
            sections.append(numeric_summary)
    else:
        if numeric_summary:
            sections.append(numeric_summary)
        if missing_summary:
            sections.append(missing_summary)
        sections.append(
            "### Next Suggestions\n"
            "- Ask for `basic stats` to see descriptive statistics.\n"
            "- Ask `which column has the most missing values?` to inspect data quality.\n"
            "- Ask for a `histogram of column_name` to explore distributions."
        )

    return "\n\n".join(section for section in sections if section).strip()


__all__ = [
    "generate_csv_response",
    "generate_csv_response_fallback",
    "run_csv_agent_analysis",
]
