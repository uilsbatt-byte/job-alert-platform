from app.main import Listing, format_message


def test_message_with_reasons():
    msg = format_message(Listing(id="x", title="Cafe barista", company="Bean", location="Mapo",
                                 hourly_wage=11000, url="http://x", reasons=["english", "외국인"]))
    assert msg.splitlines() == [
        "New job: Cafe barista",
        "Bean | Mapo | 11,000 KRW/hour",
        "Why it matched: english, 외국인",
        "http://x",
    ]


def test_message_without_wage_or_reasons():
    msg = format_message(Listing(id="x", title="Tutor", url="http://x"))
    assert "wage not listed" in msg
    assert "Why it matched" not in msg
