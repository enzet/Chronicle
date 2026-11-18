"""Tests for splitting commands into tokens."""

import pytest

from chronicle.errors import ChronicleValueError
from chronicle.tokens import (
    Quoted,
    is_plain_token,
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
