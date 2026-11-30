import threading
import time

import httpx

from lead_finder.config import Settings
from lead_finder.providers.website_crawl import WebsiteCrawler

HOME = """
<html>
  <body>
    <a href="mailto:info@aquasvea.se">info@aquasvea.se</a>
    <a href="/om-oss">Om oss</a>
    <a href="/referenser">Referenser</a>
    <p>Välkommen till Aquasvea, din partner inom vatten och miljö.</p>
  </body>
</html>
"""
ABOUT = "<html><body><p>Om oss: VA-processteknik och projekt.</p></body></html>"
PROJECTS = "<html><body><p>Referenser: membranteknik i två vattenverk.</p></body></html>"


def _crawler() -> WebsiteCrawler:
    pages = {"/": HOME, "/om-oss": ABOUT, "/referenser": PROJECTS}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        html = pages.get(request.url.path)
        if html is None:
            return httpx.Response(404)
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return WebsiteCrawler(
        Settings(website_crawl_max_pages=4, website_crawl_host_gap_seconds=0),
        client=client,
    )


def test_crawls_om_oss_and_referenser() -> None:
    profile = _crawler().crawl("https://aquasvea.se/", source="google")
    assert profile.url == "https://aquasvea.se/"
    assert profile.suggested_recipient == "info@aquasvea.se"
    assert "vatten och miljö" in (profile.about_text or "")
    assert "VA-processteknik" in (profile.about_text or "")
    assert "membranteknik" in (profile.projects_text or "")
    assert "https://aquasvea.se/om-oss" in profile.pages_fetched
    assert "https://aquasvea.se/referenser" in profile.pages_fetched


def test_kontakt_page_is_checked_for_a_generic_email() -> None:
    home = """
    <html><body>
      <a href="/projekt">Projekt</a>
      <a href="/kontakt">Kontakta oss</a>
    </body></html>
    """
    contact = '<html><body><a href="mailto:info@arkitema.com">info</a></body></html>'
    project = "<html><body><p>Hotel Ottilia</p></body></html>"
    pages = {"/": home, "/kontakt": contact, "/projekt": project}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        html = pages.get(request.url.path)
        if html is None:
            return httpx.Response(404)
        return httpx.Response(200, text=html)

    crawler = WebsiteCrawler(
        Settings(website_crawl_max_pages=2, website_crawl_host_gap_seconds=0),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    profile = crawler.crawl("https://arkitema.se/")
    assert profile.suggested_recipient == "info@arkitema.com"
    assert "https://arkitema.se/kontakt" in profile.pages_fetched


def test_kontakt_page_fornamn_template_becomes_a_first_name_address() -> None:
    home = """
    <html><body>
      <a href="/kontakta-oss-2/">Kontakta oss</a>
    </body></html>
    """
    contact = """
    <html><body>
      <h3>Adesso Bygg AB</h3>
      <h4>Roger Andersen</h4>
      <p>E.post: förnamn@adessobygg.se</p>
      <h4>Nic Larson</h4>
      <p>E.post: förnamn@adessobygg.se</p>
    </body></html>
    """
    pages = {"/": home, "/kontakta-oss-2/": contact}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        html = pages.get(request.url.path)
        if html is None:
            return httpx.Response(404)
        return httpx.Response(200, text=html)

    crawler = WebsiteCrawler(
        Settings(website_crawl_max_pages=2, website_crawl_host_gap_seconds=0),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    profile = crawler.crawl("https://www.adessobygg.se/")
    assert profile.suggested_recipient == "roger@adessobygg.se"
    assert "https://www.adessobygg.se/kontakta-oss-2/" in profile.pages_fetched


def test_extra_pages_are_fetched_together() -> None:
    home = """
    <html><body>
      <a href="/om-oss">Om oss</a>
      <a href="/referenser">Referenser</a>
    </body></html>
    """
    in_flight = 0
    peak = 0
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        if request.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        if request.url.path in {"/om-oss", "/referenser"}:
            with lock:
                in_flight += 1
                peak = max(peak, in_flight)
            time.sleep(0.05)
            with lock:
                in_flight -= 1
        page = home if request.url.path == "/" else "<html><body><p>x</p></body></html>"
        return httpx.Response(200, text=page)

    crawler = WebsiteCrawler(
        Settings(
            website_crawl_max_pages=4,
            website_crawl_host_gap_seconds=0,
            website_crawl_per_host_in_flight=3,
        ),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    crawler.crawl("https://aquasvea.se/")
    assert peak == 2


def test_connect_timeout_is_shorter_than_the_read_timeout() -> None:
    crawler = WebsiteCrawler(Settings())
    try:
        timeout = crawler.client.timeout
        assert timeout.connect == 5
        assert timeout.read == 10
    finally:
        crawler.close()


def test_interesting_links_skip_fragment_and_slash_duplicates() -> None:
    from lead_finder.providers.website_crawl import interesting_links

    html = """
    <a href="/kontakta-oss/">Kontakt</a>
    <a href="/kontakta-oss/#content">Kontakt</a>
    <a href="/kontakta-oss">Kontakt</a>
    <a href="https://example.se/projekt/">Projekt</a>
    """
    links = interesting_links("https://example.se/kontakta-oss/", html)
    assert links == ["https://example.se/projekt/"]


def test_start_url_moves_contact_page_to_root() -> None:
    from lead_finder.providers.website_crawl import start_url

    assert start_url("https://kartverkstan.se/kontakta-oss/") == "https://kartverkstan.se/"
    assert start_url("https://structor.se/geoteknik/") == "https://structor.se/geoteknik/"
    assert start_url("https://example.se/#top") == "https://example.se/"


def _site(pages: dict[str, str]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        html = pages.get(request.url.path)
        return httpx.Response(404) if html is None else httpx.Response(200, text=html)

    return httpx.Client(transport=httpx.MockTransport(handler))


MENU = """
<div class="elementor-nav-menu"><a href="/om-oss">Om oss</a><a href="/projekt">Projekt</a>
<a href="/kontakt">Kontakt</a><a href="/medarbetare">Medarbetare</a></div>
"""


def test_crawl_keeps_info_and_finds_the_decision_maker() -> None:
    pages = {
        "/": f"<html><body>{MENU}<p>Vi mäter.</p><p>info@mattab.se</p></body></html>",
        "/kontakt": "<html><body><p>info@mattab.se</p></body></html>",
        "/medarbetare": """<html><body>
            <div><h4>Cilla Ek</h4><p>Ekonomi</p><p>cilla.ek@mattab.se</p></div>
            <div><h4>Bengt Berg</h4><p>Mätchef</p><p>bengt.berg@mattab.se</p></div>
            <div><h4>Anna Svensson</h4><p>VD</p><p>anna.svensson@mattab.se</p></div>
        </body></html>""",
        "/projekt": f"<html><body>{MENU}<p>SCA Ortviken CTMP-anläggning</p></body></html>",
        "/om-oss": f"<html><body>{MENU}<p>Grundat 1998 i Sundsvall.</p></body></html>",
    }
    crawler = WebsiteCrawler(
        Settings(website_crawl_max_pages=3, website_crawl_host_gap_seconds=0),
        client=_site(pages),
    )
    profile = crawler.crawl("https://mattab.se/")
    assert profile.suggested_recipient == "info@mattab.se"
    assert profile.decision_maker is not None
    assert profile.decision_maker.email == "anna.svensson@mattab.se"
    assert profile.decision_maker.name == "Anna Svensson"
    assert profile.decision_maker.title == "VD"
    assert "https://mattab.se/projekt" in profile.pages_fetched
    assert "https://mattab.se/om-oss" in profile.pages_fetched
    assert "SCA Ortviken" in (profile.projects_text or "")
    assert "Medarbetare" not in (profile.projects_text or "")
    assert "Cilla" not in (profile.about_text or "")


def test_contact_pages_do_not_use_the_content_budget() -> None:
    from lead_finder.providers.website_crawl import pick_links

    links = [
        "https://x.se/kontakt",
        "https://x.se/om-oss",
        "https://x.se/medarbetare",
        "https://x.se/referenser",
    ]
    assert pick_links(links, 1) == [
        "https://x.se/kontakt",
        "https://x.se/medarbetare",
        "https://x.se/referenser",
    ]


def test_repeated_short_blocks_are_dropped_across_pages() -> None:
    from lead_finder.providers.website_crawl import _texts_without_repeats

    about, projects = _texts_without_repeats(
        [
            ("home", ["Hem", "Tjänster", "Vi mäter byggnader."]),
            ("projects", ["Hem", "Tjänster", "Timrå badhus"]),
        ]
    )
    assert about == ["Hem Tjänster Vi mäter byggnader."]
    assert projects == ["Timrå badhus"]
