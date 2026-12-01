from newsflow.scriptwriter import publisher_name


def test_google_news_uses_title_suffix():
    s = {"source": "Google News - Elon Musk", "title": "Could your child get free SpaceX stock? - El Paso Times"}
    assert publisher_name(s) == "إل باسو تايمز"


def test_google_news_uses_domain_when_no_suffix():
    s = {"source": "Google News - Elon Musk", "title": "Bloom Energy climbs", "source_url": "https://247wallst.com/x"}
    assert publisher_name(s) == "24/7 وول ستريت"


def test_google_news_never_the_publisher():
    s = {"source": "Google News - Elon Musk", "title": "No suffix here"}
    assert "Google" not in publisher_name(s)


def test_normal_source_unchanged():
    assert publisher_name({"source": "CNBC - Economy", "title": "x"}) == "سي إن بي سي"
