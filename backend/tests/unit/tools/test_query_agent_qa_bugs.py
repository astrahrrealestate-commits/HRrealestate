"""QA bugs 12, 13 and 16 in what Astra's data answers look like: no raw `Result:` line, no email under a phone
heading, and the owner's language in the sentence around the number."""

import inspect
import re

import pytest

from app.tools.query_agent.agent import format_answer, run_query_agent, sanitize_rows_for_display
from app.tools.query_agent.prompt import QUERY_AGENT_SYSTEM_PROMPT


def test_bug_12_a_single_number_is_a_labelled_sentence_not_a_raw_result_line() -> None:
    answer = format_answer("How many drafts need my approval?", [{"pending_drafts_count": 378}], 1)
    assert "Result:" not in answer
    assert "378" in answer
    assert "(Pending Drafts Count)" not in answer  # the label leads; it is not a trailing aside


def test_bug_12_the_prompt_sends_the_model_to_the_view_never_the_blocked_table() -> None:
    """`approvals` is blocked for the query agent: telling the model to read its `status` column made it write SQL
    the validator refused, and each refusal was another full model round trip (the 70 s answer)."""
    assert "NEVER query `approvals` directly" in QUERY_AGENT_SYSTEM_PROMPT
    rule = next(line for line in QUERY_AGENT_SYSTEM_PROMPT.splitlines() if line.startswith("6. Remember"))
    assert "`approvals`" not in rule.split("NEVER query")[0]


def test_bug_12_a_refused_sql_costs_one_retry_not_three() -> None:
    assert inspect.signature(run_query_agent).parameters["max_retries"].default == 1


def test_bug_13_a_column_called_phone_that_holds_only_emails_is_labelled_email() -> None:
    cols, rows = sanitize_rows_for_display(
        [
            {"name": "Jan de Vries", "phone_number": "jan@example.test"},
            {"name": "Piet Bakker", "phone_number": "piet@example.test"},
        ]
    )
    assert cols == ["Name", "Email"]
    assert [r["Email"] for r in rows] == ["jan@example.test", "piet@example.test"]


def test_bug_13_an_email_never_shows_in_a_phone_column_next_to_real_numbers() -> None:
    _cols, rows = sanitize_rows_for_display(
        [
            {"name": "Jan", "phone_number": "jan@example.test"},
            {"name": "Piet", "phone_number": "+31612345678"},
        ]
    )
    assert [r["Phone Number"] for r in rows] == ["—", "+31612345678"]


def test_bug_13_the_prompt_tells_the_model_which_channel_holds_phones_and_which_emails() -> None:
    assert "channel = 'whatsapp' AND sender_identity NOT LIKE '%@%'" in QUERY_AGENT_SYSTEM_PROMPT
    assert "channel = 'gmail' AND sender_identity LIKE '%@%'" in QUERY_AGENT_SYSTEM_PROMPT


@pytest.mark.parametrize(
    ("question", "rows", "count", "expected"),
    [
        ("Hoeveel panden zijn leeg?", [], 0, "0 resultaten"),
        ("Toon alle huurders met een achterstand", [{"name": "Jan", "unit": "A1"}], 1, "1** resultaat gevonden"),
        (
            "Toon alle huurders met een achterstand",
            [{"name": "Jan", "unit": "A1"}, {"name": "Piet", "unit": "B2"}],
            2,
            "2** resultaten gevonden",
        ),
    ],
)
def test_bug_16_a_dutch_question_gets_a_dutch_data_answer(
    question: str, rows: list[dict[str, str]], count: int, expected: str
) -> None:
    answer = format_answer(question, rows, count)
    assert expected in answer
    assert not re.search(r"\b(Found|matching|records?|queried|your portfolio)\b", answer)


def test_bug_16_an_english_question_still_gets_english() -> None:
    answer = format_answer("List tenants with arrears", [{"name": "Jan"}, {"name": "Piet"}], 2)
    assert "Found **2** matching records" in answer


def test_bug_16_a_dutch_single_number_has_no_english_label() -> None:
    """`Pending Drafts Count` is the SQL alias in English: in a Dutch answer it must be a Dutch sentence."""
    answer = format_answer("Hoeveel concepten wachten op mijn goedkeuring?", [{"pending_drafts_count": 378}], 1)
    assert "378" in answer
    assert "Count" not in answer
    assert answer == "**Concepten die op goedkeuring wachten:** **378**"
