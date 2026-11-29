import pytest

from app.services.safety import looks_off_platform


@pytest.mark.parametrize(
    "text",
    [
        "Call me on 08031234567",
        "my number is 0803 123 4567",
        "+234 803-123-4567 is mine",
        "o8031234567 or 0 8 0 3 1 2 3 4 5 6 7",
        "Pay me directly, it's cheaper",
        "send the money to my account",
        "transfer to this account",
        "0123456789 GTBank",
        "Opay: 8123456789",
        "let's do this outside the app",
        "chat me on WhatsApp",
        "Abeg pay into my account",
    ],
)
def test_flags_attempts_to_pay_off_platform(text: str) -> None:
    assert looks_off_platform(text), text


@pytest.mark.parametrize(
    "text",
    [
        "Is the blue one available?",
        "I can pay ₦1,500,000 for it",
        "How much for 2? 28000 or 25000?",
        "Last price na 585000",
        "The model number is 1234567890",  # ten digits, no bank mentioned
        "Do you have size 42? My order was 3 days ago",
        "I'll pay through the app",
        "Is the account section working?",
        "",
    ],
)
def test_ignores_normal_shopping_talk(text: str) -> None:
    assert not looks_off_platform(text), text
