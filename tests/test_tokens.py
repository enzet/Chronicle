"""Tests for splitting commands into tokens."""

import pytest

from chronicle.errors import ChronicleValueError
from chronicle.tokens import (
    Quoted,
    is_continued,
    is_plain_token,
    join_lines,
    join_tokens,
    quote,
    tokenize,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def test_split_by_spaces() -> None:
    """Test splitting by spaces, ignoring repeated spaces."""
    assert tokenize("text1  text2 text3") == (["text1", "text2", "text3"], None)


def test_quotes() -> None:
    """Test that quoted text is one literal token."""
    tokens, _ = tokenize('watch "Back to the Future" .en')
    assert tokens == ["watch", "Back to the Future", ".en"]
    assert isinstance(tokens[1], Quoted)
    assert not isinstance(tokens[0], Quoted)


def test_quoted_single_word() -> None:
    """Test that a quoted single word is still a literal token."""
    tokens, _ = tokenize('eat "250g"')
    assert tokens == ["eat", "250g"]
    assert isinstance(tokens[1], Quoted)


def test_escaped_quotes() -> None:
    """Test escaped quotation marks and backslashes inside quotes."""
    tokens, _ = tokenize(r'read "The \"Book\" \\ 2"')
    assert tokens == ["read", 'The "Book" \\ 2']


def test_quotes_inside_token() -> None:
    """Test that quotes inside a token keep it together as is."""
    tokens, _ = tokenize('person @mama = ru"Марина Квасникова" 1959-08-08')
    assert tokens == [
        "person",
        "@mama",
        "=",
        'ru"Марина Квасникова"',
        "1959-08-08",
    ]
    assert not isinstance(tokens[3], Quoted)

    tokens, _ = tokenize('do move @bkk/"Salaya One Hotel"')
    assert tokens == ["do", "move", '@bkk/"Salaya One Hotel"']


def test_comment() -> None:
    """Test that `--` outside quotes starts a comment."""
    assert tokenize('eat pasta -- meal: ["a b", "c"]') == (
        ["eat", "pasta"],
        'meal: ["a b", "c"]',
    )
    assert tokenize("eat pasta --") == (["eat", "pasta"], None)


def test_comment_mark_in_quotes() -> None:
    """Test that `--` inside quotes is a part of the value."""
    assert tokenize('do "a -- b"') == (["do", "a -- b"], None)


def test_unterminated_quote() -> None:
    """Test that unterminated quote is an error."""
    with pytest.raises(ChronicleValueError):
        tokenize('watch "Back to the Future .en')


def test_quote() -> None:
    """Test quoting values."""
    assert quote("Back to the Future") == '"Back to the Future"'
    assert quote('The "Book"') == r'"The \"Book\""'


def test_is_plain_token() -> None:
    """Test checking whether value can be written without quotes."""
    assert is_plain_token("Terminator")
    assert is_plain_token('ru"Марина Квасникова"')
    assert not is_plain_token("Back to the Future")
    assert not is_plain_token('"Terminator"')
    assert not is_plain_token("--")
    assert not is_plain_token("")


def test_join_tokens() -> None:
    """Test joining tokens back into a command."""
    tokens, _ = tokenize('watch "Back to the Future" .en')
    assert join_tokens(tokens) == 'watch "Back to the Future" .en'


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("eat banana \\", True),
        ("eat banana\\", True),
        ("eat banana \\   ", True),
        ("eat banana", False),
        ('eat "banana \\\\"', False),
        ("eat banana -- comment \\", False),
        ("-- comment \\", False),
        ("\\", True),
    ],
)
def test_is_continued(line: str, *, expected: bool) -> None:
    r"""Only `\` outside quotes and comments continues the line."""
    assert is_continued(line) is expected


def test_join_lines() -> None:
    """Continued lines are joined into one record with its first line."""
    lines: list[str] = [
        "2026-01-01\n",
        "\n",
        "eat banana \\\n",
        "    carbs: 34 \\\r\n",
        "    protein: 2 -- tasty\n",
        "walk",
    ]
    assert list(join_lines(lines)) == [
        (0, "2026-01-01"),
        (1, ""),
        (2, "eat banana carbs: 34 protein: 2 -- tasty"),
        (5, "walk"),
    ]


def test_join_lines_empty_line_after_continuation() -> None:
    r"""Empty line after `\` is an error, not the end of the record."""
    with pytest.raises(ChronicleValueError, match="Line 1 "):
        list(join_lines(["eat banana \\", "", "walk"]))


def test_join_lines_continuation_at_end() -> None:
    r"""`\` on the last line is an error."""
    with pytest.raises(ChronicleValueError, match="Line 2 "):
        list(join_lines(["walk", "eat banana \\"]))
