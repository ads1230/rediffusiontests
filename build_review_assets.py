#!/usr/bin/env python3
"""Builds the App Review test playlist, its matching XMLTV guide and a VOD playlist.

Streams are Apple's public HLS examples, BBC R&D's public test card simulcast
and Blender Foundation open movies (CC BY 3.0) from their publishers' test
CDNs — no broadcaster channels, nothing copyrighted beyond the open licences
(policy 2026-11-06). They are presented as thirteen invented channels, and the
guide is filled from catalogue.json: 54 invented series and 36 invented films,
each with its own artwork in art/.
review-library.m3u offers the same 90 titles on demand.
The epg.pw path stays in the code for any channel given an (epg country, epg
channel id) source.

Run it from a cron job on the host that serves the files so dead streams are
dropped promptly.

    python3 build_review_assets.py [--out DIR] [--days 2] [--cache DIR]
"""
import argparse
import collections
import datetime as dt
import functools
import itertools
import json
import os
import re
import sys
import urllib.request
import xml.sax.saxutils as sx

EPG_BASE = "https://epg.pw/xmltv/epg_{country}.xml"
USER_AGENT = "Mozilla/5.0 (reDiffusion review-assets builder)"

# number, tvg-id, display name, stream URL, category, logo, (epg country, epg channel id) or None
# Content policy (2026-11-06): ONLY Apple's own HLS example streams, BBC R&D's
# public test card simulcast (a real live HLS stream, rdmedia.bbc.co.uk) and
# Blender Foundation open movies (Big Buck Bunny, Tears of Steel — CC BY 3.0)
# served from their publishers' public test CDNs (Apple, Mux, Unified
# Streaming). BBC R&D's Big Buck Bunny / Elephants Dream are DASH-only, which
# the app does not play, so they are not listed. No broadcaster channels: even
# free-to-view news feeds are copyrighted programming and the review playlist
# must not look like a channel aggregator (the earlier list — France 24, Al
# Jazeera, DW, NHK World, Bloomberg, TRT World, Arirang, Red Bull TV — was
# dropped for that reason). Apple's sample loop is channel 1.
# The generator re-verifies master → variant → segment on every run and drops
# anything that no longer plays (see stream_is_alive).
# The channels are invented and share nine test streams. The ids name the stream behind each
# one; keep them, because devices store their guide matches and favourites by id, and a
# device that has the new guide but not yet the new playlist still finds its streams.
# Numbers go out as tvg-chno and as <lcn>, which the app reads although it is not in the
# XMLTV DTD; without them it numbers the guide by channel name. Names must differ by more
# than a quality marker (HEVC, HD, 4K…): the app merges names that don't.
# "Movies" is a safe category for an address ending in a real file name: the app files an
# .m3u8 entry with a tvg-id and no duration as live whatever its group
# (LiveTVM3UParser.isVODEntry). UNIFIED_TOS ends in "/.m3u8", which it does not recognise,
# so that stream must stay off the Movies channels or the channel lands in the library.
# Logos are names in art/channels: PNG, because the app does not draw SVG.
APPLE_EXAMPLES = "https://devstreaming-cdn.apple.com/videos/streaming/examples/"
APPLE_TS = APPLE_EXAMPLES + "img_bipbop_adv_example_ts/master.m3u8"
APPLE_FMP4 = APPLE_EXAMPLES + "img_bipbop_adv_example_fmp4/master.m3u8"
APPLE_16X9 = APPLE_EXAMPLES + "bipbop_16x9/bipbop_16x9_variant.m3u8"
APPLE_4X3 = APPLE_EXAMPLES + "bipbop_4x3/bipbop_4x3_variant.m3u8"
# The two BBC R&D streams are live (not VOD): they exercise the live pipeline.
BBC_AVC = "https://rdmedia.bbc.co.uk/testcard/simulcast/manifests/avc-full.m3u8"
BBC_HEVC = "https://rdmedia.bbc.co.uk/testcard/simulcast/manifests/hevc-ctv.m3u8"
MUX_BBB = "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8"
MUX_TOS = "https://test-streams.mux.dev/tos_ismc/main.m3u8"
UNIFIED_TOS = ("https://demo.unified-streaming.com/k8s/features/stable/video/tears-of-steel/"
               "tears-of-steel.ism/.m3u8")
CHANNELS = [
    (1, "apple.bipbop", "Beaver One", APPLE_TS, "Entertainment", "beaver-one", None),
    (2, "bbc.rd.testcard", "Beaver Two", BBC_AVC, "Documentaries & Factual", "beaver-two", None),
    (3, "apple.bipbop.fmp4", "Emerald Entertainment", APPLE_FMP4, "Entertainment", "emerald-entertainment", None),
    (4, "apple.bipbop.4x3", "Spark", APPLE_4X3, "Entertainment", "spark", None),
    (5, "bbc.rd.testcard.hevc", "Platinum Sports", BBC_HEVC, "Sports", "platinum-sports", None),
    (6, "apple.bipbop.16x9", "News 24", APPLE_16X9, "News", "news-24", None),
    (7, "mux.bbb", "Splat!", MUX_BBB, "Kids", "splat", None),
    (8, "mux.tos", "Popcorn Films", MUX_TOS, "Movies", "popcorn-films", None),
    (9, "bbc.rd.testcard.2", "Hummingbird News", BBC_AVC, "News", "hummingbird-news", None),
    (10, "bbc.rd.testcard.hevc.2", "Platinum Sports 2", BBC_HEVC, "Sports", "platinum-sports-2", None),
    (21, "unified.tos", "Explore", UNIFIED_TOS, "Documentaries & Factual", "explore", None),
    (22, "mux.bbb.2", "Jellybox", MUX_BBB, "Kids", "jellybox", None),
    (23, "mux.tos.2", "Big Screen 1", MUX_TOS, "Movies", "big-screen-1", None),
]
# Landscape film frames from Wikimedia Commons, for the slots that list the film a channel
# really plays. (Apple TV draws no hero picture from a portrait poster.)
COMMONS = "https://upload.wikimedia.org/wikipedia/commons/"
BBB_STILL = COMMONS + "5/5f/BBB-Bunny.png"
TOS_STILL = COMMONS + "thumb/4/4b/Tears_of_Steel_frame_08_4a.jpg/1280px-Tears_of_Steel_frame_08_4a.jpg"
TOS_STILL_2 = COMMONS + "thumb/1/18/Tears_of_Steel_frame_01_2a.jpg/1280px-Tears_of_Steel_frame_01_2a.jpg"

# Fallback blocks that pad an epg.pw channel once its public listings run out.
# Entries are (title, minutes, [XMLTV categories]) — the categories are what the
# app's classifier keys on (EPGModels.keywordsByGenre).
TEST_SLOTS = [
    ("Test News", 30, ["News"]),
    ("Test Comedy", 30, ["Comedy", "Entertainment"]),
    ("Test Sport", 60, ["Sport"]),
    ("Test Drama", 45, ["Drama"]),
    ("Test Kids", 30, ["Children"]),
    ("Test Documentary", 60, ["Documentary"]),
    ("Test Music", 30, ["Music"]),
    ("Test Movie", 90, ["Movie", "Film"]),
    ("Test Game Show", 30, ["Game Show", "Entertainment"]),
    ("Test Weather", 15, ["Weather", "News"]),
]
# Closes every invented listing. The catalogue asks for Buried Britain to be shown
# as fictional archaeology, and nobody should take the test stream for a fault.
FICTION_NOTE = "Fictional programme. This channel plays a test stream."

# What each channel shows, in order, then round again. A string is a catalogue id:
# a series airs its next episode each time its turn comes ("021+66" starts 66 episodes
# in, so the two channels with Buried Britain show different series, and their cycles
# are staggered so it is never on both at once). The two children's cycles are the same
# length for the same reason: both show Big Buck Bunny. A tuple is a fixed slot
# (title, minutes, [categories], description, picture: a URL or a name in art/stills).
# The catalogue has no news and little sport, so those channels use the sample programme
# names the app's Up Next widget already shows for them. The channels on the open-movie
# streams list the film that really plays. Between them they show every genre colour the
# app draws.
CATALOGUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogue.json")


def news(title, minutes, description, *more):
    return (title, minutes, ["News", *more], f"{description}\n{FICTION_NOTE}", "test-news")


def sport(title, minutes, description, picture):
    return (title, minutes, ["Sport"], f"{description}\n{FICTION_NOTE}", picture)


BRIEFING = news("The Briefing", 30, "The day's main stories, explained.")
HEADLINES = news("Headlines", 30, "The latest news, sport and weather.")
BUSINESS = news("Business Live", 30, "Markets, money and the companies making the news.", "Business")
LATE_EDITION = news("Late Edition", 60, "Tomorrow's papers.")
HUMMINGBIRD = news("Hummingbird News", 60, "News from home and around the world.")
HUMMINGBIRD_WEATHER = news("Hummingbird Weather", 15, "The forecast for the day ahead.", "Weather")
TRACK_DAY = sport("Track Day Live", 120, "Round nine of the season, with every lap.", "sport-track")
MOTOR_WEEKLY = sport("Motor Weekly", 30, "Road tests, rebuilds and the week in motoring.", "sport-track")
RINGSIDE = sport("Ringside Classics", 60, "Great bouts from the archive.", "sport-ring")
BBB = ("Big Buck Bunny", 60, ["Animation", "Children"],
       "A gentle giant of a rabbit turns the tables on three bullying rodents. Open movie by the "
       "Blender Foundation (CC BY 3.0), and what this channel really plays.", BBB_STILL)
TOS = ("Tears of Steel", 60, ["Sci-Fi", "Movie"],
       "Years after a break-up on a bridge, a crew in Amsterdam restages it to stop a robot uprising. "
       "Open movie by the Blender Foundation (CC BY 3.0), and what this channel really plays.", TOS_STILL)
LINEUPS = {
    "Beaver One": ["011", "042", "036", "049", "025", "028", "044", "038", "016", "045", "032", "010"],
    "Beaver Two": ["012", "050", "021+66", "054", "014"],
    "Emerald Entertainment": ["024", "035", "046", "033", "015", "040", "026", "009", "048", "034", "023", "037",
                              "027", "017"],
    "Spark": ["007", "039", "008", "047", "041", "018", "043", "006", "019"],
    "Platinum Sports": [TRACK_DAY, MOTOR_WEEKLY, "022", "022"],
    "News 24": [BRIEFING, HEADLINES, BUSINESS, HEADLINES, BRIEFING, LATE_EDITION],
    "Splat!": [BBB, "031", "005", "030", "004", "003"],
    "Popcorn Films": [TOS, "F022", "F027", "F004", "F028", "F023", "F008", "F026", "F005", "F016", "F029", "F024",
                      "F003", "F010", "F030", "F002", "F006", "F025", "F007"],
    "Hummingbird News": [HUMMINGBIRD, HUMMINGBIRD_WEATHER],
    "Platinum Sports 2": ["020", RINGSIDE, "020"],
    "Explore": ["021", "053", "013", "052", "051", "053"],
    "Jellybox": ["001", "002", "029", "002", "001", "029", BBB, "002"],
    "Big Screen 1": ["F013", "F012", "F031", "F017", "F014", "F001", "F034", "F020", TOS[:4] + (TOS_STILL_2,), "F018",
                     "F032", "F011", "F035", "F021", "F015", "F019", "F033", "F009", "F036"],
}
# Slots are counted from this fixed moment, so what airs when depends only on the
# line-up and the clock: tomorrow's rebuild agrees with the guide already on a device.
SCHEDULE_EPOCH = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)

# GitHub Pages, not raw.githubusercontent.com: raw is rate limited per IP address and
# starts answering 429 when a guide pulls a few dozen pictures through it.
ART_URL = "https://ads1230.github.io/rediffusiontests/art/"

# review-library.m3u. The app files an .m3u8 entry with a tvg-id under VOD only when its
# duration is positive (LiveTVM3UParser.isVODEntry), and it has no season grouping for
# playlists, so a series is one title here rather than a wall of identical posters.
# Shelves are tagged [EN] because the app's default Library language is English and it
# otherwise reads "Cold Turkey" as Turkish; the tag is not shown in the app.
# Same content policy as the channels: lighter titles play Big Buck Bunny, the rest
# Tears of Steel, and the Unified copy (stream details burnt into the picture) stands
# in only when neither answers. (stream URL, seconds)
VOD_BBB = (MUX_BBB, 635)
VOD_TOS = (MUX_TOS, 734)
VOD_TOS_SPARE = (UNIFIED_TOS, 734)
LIGHT_CATEGORIES = {"Children", "Comedy", "Sitcom", "Entertainment"}


@functools.lru_cache(maxsize=None)  # channels share streams; check each one once
def stream_is_alive(url, timeout=20):
    """Master → first variant → last segment (ranged GET). A 200 on the master
    alone proved worthless: dead channels keep serving a master for months."""
    import urllib.parse

    def fetch(u, rng=None):
        headers = {"User-Agent": "AppleCoreMedia/1.0.0 (iPhone; U; CPU OS 27_1 like Mac OS X)"}
        if rng:
            headers["Range"] = rng
        req = urllib.request.Request(u, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.geturl()

    try:
        body, final = fetch(url)
        text = body.decode("utf-8", "replace")
        if not text.lstrip().startswith("#EXTM3U"):
            return False, "master is not an M3U8"
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if "#EXT-X-STREAM-INF" in text:
            variant = urllib.parse.urljoin(final, next(l for l in lines if not l.startswith("#")))
            body, final = fetch(variant)
            text = body.decode("utf-8", "replace")
            if not text.lstrip().startswith("#EXTM3U"):
                return False, "variant is not an M3U8"
            lines = [l.strip() for l in text.splitlines() if l.strip()]
        segments = [l for l in lines if not l.startswith("#")]
        if not segments:
            return False, "media playlist has no segments"
        fetch(urllib.parse.urljoin(final, segments[-1]), "bytes=0-65535")
        return True, "live" if "#EXT-X-ENDLIST" not in text else "vod"
    except Exception as exc:  # any HTTP/network failure means a reviewer would see a spinner
        return False, f"{type(exc).__name__}: {str(exc)[:80]}"


def fetch_epg(country, cache_dir):
    path = os.path.join(cache_dir, f"epg_{country}.xml") if cache_dir else None
    if path and os.path.exists(path) and (dt.datetime.now().timestamp() - os.path.getmtime(path)) < 6 * 3600:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    req = urllib.request.Request(EPG_BASE.format(country=country), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = resp.read()
    if path:
        os.makedirs(cache_dir, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    return data.decode("utf-8", "replace")


PROGRAMME_RE = re.compile(r'<programme\b([^>]*)>(.*?)</programme>', re.S)
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.S)

# Programme categories (user request 2026-10-24: "for the example EPG can we
# have categories … for the programs"). The public listings carry none, so
# they are inferred from the title with the channel's playlist group as the
# fallback. Vocabulary matches the app's genre classifier (EPGModels
# EPGProgrammeGenre: sports / documentary / music / entertainment / movies /
# news / kids) so every row gets a genre colour. First matching rule wins;
# specific genres sit above the broad ones, as in the app.
CATEGORY_RULES = [
    (["Children", "Education"], ["little charo", "kids", "children", "cartoon"]),
    (["Sport"], ["sport", "scoreline", "football", "racing", "red bull", "cycling", "motor"]),
    (["Music"], ["k-pop", "music", "concert", "vibe in action"]),
    (["Film", "Animation"], ["big buck bunny", "cinema", "movie", " film"]),
    (["Business", "News"], ["money", "business", "biz", "profit", "wall street", "market", "bloomberg", "the deal",
                            "economy", "primer", "rubenstein", "the circuit", "accelerators"]),
    (["Arts", "Culture"], ["arts24", "paris des arts", "the art of", "k-culture", "kabuki", "culture", "manga",
                           "mitateru", "classical japanese", "beauty", "design", "short cuts", "storyteller"]),
    (["Travel", "Documentary"], ["trip in", "somewhere street", "across africa", "countryside", "journey", "travel",
                                 "escape", "time-lapse"]),
    (["Technology", "Science"], ["tech", "science", "digital"]),
    (["Lifestyle", "Culture"], ["fashion", "food", "cooking", "pairing"]),
    (["Documentary"], ["documentary", "japanology", "samurai", "behind the scenes", "zero waste", "degrees",
                       "history", "nature", "wildlife", "life", "360", "witness", "101 east", "fault lines",
                       "investigates", "revisited", "listening post", "explains"]),
    (["Current Affairs", "News"], ["inside story", "focus", "observers", "reporters", "newsmakers", "talking europe",
                                   "roundtable", "debrief", "the 51 percent", "french connections", "world this week",
                                   "nexus", "debate", "people and", "moo no plan", "strait", "head to head",
                                   "counting the cost"]),
    (["Talk Show", "Entertainment"], ["show", "tete a tete", "entre nous", "guest of the day", "laugh", "interview",
                                      "talk", "wakey", "i'm live"]),
    (["News"], ["news", "newshour", "newsline", "newsfeed", "live", "weather"]),
]
GROUP_CATEGORIES = {"News": ["News"], "Sport": ["Sport"], "Test": ["Entertainment"]}


def categories_for(title, group):
    lowered = title.lower()
    for categories, keywords in CATEGORY_RULES:
        if any(k in lowered for k in keywords):
            return categories
    return GROUP_CATEGORIES.get(group, ["Entertainment"])


def category_xml(categories):
    return "".join(f'\n    <category lang="en">{sx.escape(c)}</category>' for c in categories)


def extract_programmes(xml_text, source_id, new_id, group="News", icon_url=None):
    """Return the programme elements for one channel, re-keyed to new_id.
    Programmes without their own <icon> get the channel logo as their image;
    programmes without their own <category> get inferred ones."""
    out = []
    for m in PROGRAMME_RE.finditer(xml_text):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        if attrs.get("channel") != source_id:
            continue
        attrs["channel"] = new_id
        attr_text = " ".join(f'{k}="{sx.escape(v, {chr(34): "&quot;"})}"' for k, v in attrs.items())
        body = m.group(2)
        # Drop empty <desc /> and the epg.pw audio block; keep title/desc/category/date.
        body = re.sub(r'\s*<desc\s*/>', "", body)
        body = re.sub(r'\s*<audio>.*?</audio>', "", body, flags=re.S)
        # epg.pw tags English-language listings "zh" on some feeds; these channels are English.
        body = body.replace(' lang="zh"', ' lang="en"')
        if "<category" not in body:
            title_match = TITLE_RE.search(body)
            title = sx.unescape(title_match.group(1)) if title_match else ""
            body = body.rstrip() + category_xml(categories_for(title, group))
        if icon_url and "<icon" not in body:
            body = body.rstrip() + f'\n    <icon src="{sx.escape(icon_url, {chr(34): "&quot;"})}" />'
        body = body.rstrip() + "\n  "
        out.append((attrs.get("start", ""), f"  <programme {attr_text}>{body}</programme>"))
    out.sort()
    return [p for _, p in out]


def synthetic_programmes(new_id, blocks, days, start=None, icon_url=None, group="News", offset=0):
    """Generic programme slots. `blocks` entries are (title, minutes) or
    (title, minutes, [categories]); `offset` rotates the starting slot so
    neighbouring channels do not show identical columns."""
    out = []
    icon = f'\n    <icon src="{sx.escape(icon_url, {chr(34): "&quot;"})}" />' if icon_url else ""
    if start is None:
        start = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=6)
    end = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0) + dt.timedelta(days=days)
    i = offset
    t = start
    while t < end:
        block = blocks[i % len(blocks)]
        title, minutes = block[0], block[1]
        categories = list(block[2]) if len(block) > 2 else categories_for(title, group)
        stop = t + dt.timedelta(minutes=minutes)
        out.append(
            f'  <programme start="{t:%Y%m%d%H%M%S} +0000" stop="{stop:%Y%m%d%H%M%S} +0000" channel="{new_id}">\n'
            f'    <title lang="en">{sx.escape(title)}</title>\n'
            f'    <desc lang="en">Test programme slot ({sx.escape(", ".join(categories))}) for the review playlist. The stream is a test loop; this title only exercises the guide.</desc>'
            f'{category_xml(categories)}{icon}\n'
            f'  </programme>'
        )
        t = stop
        i += 1
    return out


def load_catalogue():
    """catalogue.json keyed by the short id the line-ups use ("001", "F013")."""
    with open(CATALOGUE, encoding="utf-8") as f:
        return {show["id"].split("-")[0]: show for show in json.load(f)}


def catalogue_programmes(tvg_id, lineup, catalogue, days, art_url):
    """The channel's line-up as programme elements, from six hours ago to `days` ahead."""
    hour = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    window_start, window_end = hour - dt.timedelta(hours=6), hour + dt.timedelta(days=days)
    out = []
    aired = collections.Counter()
    start = SCHEDULE_EPOCH
    for slot in itertools.cycle(lineup):
        if start >= window_end:
            return out
        episode = {}
        if isinstance(slot, str):
            show_id, _, skip = slot.partition("+")
            show = catalogue[show_id]
            if show.get("episodes"):
                episode = show["episodes"][(aired[slot] + int(skip or 0)) % len(show["episodes"])]
                aired[slot] += 1
            title, categories = show["title"], show["categories"]
            minutes = episode.get("minutes", show["minutes"])
            description = f'{episode.get("summary") or show["summary"]}\n{FICTION_NOTE}'
            picture = show["id"]
        else:
            title, minutes, categories, description, picture = slot
        # Quarter-hour slots, as a schedule with breaks would have them.
        stop = start + dt.timedelta(minutes=-(-minutes // 15) * 15)
        if stop > window_start:
            subtitle = f'\n    <sub-title lang="en">{sx.escape(episode["title"])}</sub-title>' if episode else ""
            number = ""
            if "season" in episode:
                season, part = episode["season"], episode["episode"]
                number = (f'\n    <episode-num system="xmltv_ns">{season - 1}.{part - 1}.</episode-num>'
                          f'\n    <episode-num system="onscreen">S{season:02}E{part:02}</episode-num>')
            image = picture if "://" in picture else f"{art_url}stills/{picture}.jpg"
            out.append(
                f'  <programme start="{start:%Y%m%d%H%M%S} +0000" stop="{stop:%Y%m%d%H%M%S} +0000" channel="{tvg_id}">\n'
                f'    <title lang="en">{sx.escape(title)}</title>{subtitle}\n'
                f'    <desc lang="en">{sx.escape(description)}</desc>'
                f'{category_xml(categories)}\n    <icon src="{sx.escape(image, {chr(34): "&quot;"})}" />{number}\n'
                f'  </programme>'
            )
        start = stop


def library_entries(show):
    """(tvg-id, name) for each playlist entry of a title: one for a film, one per episode for a
    series. The app groups "Show S01E02 - Title" entries into a single series with seasons.
    Episodes without a number (feature-length specials) follow the last season."""
    episodes = show.get("episodes") or []
    if not episodes:
        return [(show["id"], show["title"])]
    numbered = [(e["season"], e["episode"], e) for e in episodes if "season" in e]
    after = max((season for season, _, _ in numbered), default=0) + 1
    numbered += [(after, n, e) for n, e in enumerate((e for e in episodes if "season" not in e), 1)]
    entries = []
    for season, number, episode in numbered:
        code = f"S{season:02d}E{number:02d}"
        entries.append((f'{show["id"]}-{code.lower()}', f'{show["title"]} {code} - {episode["title"]}'))
    return entries


def library_lines(catalogue, playable, art_url, lettered=False):
    """The on-demand entries for every catalogue title, or none when no VOD stream answers."""
    lines = []
    for show in catalogue.values():
        light = LIGHT_CATEGORIES & set(show["categories"])
        order = (VOD_BBB, VOD_TOS, VOD_TOS_SPARE) if light else (VOD_TOS, VOD_BBB, VOD_TOS_SPARE)
        stream = next((s for s in order if s[0] in playable), None)
        if stream is None:
            return []
        url, seconds = stream
        # The app prints the title on its cards, so a lettered poster gives way to its plain cut.
        plain = os.path.exists(os.path.join(os.path.dirname(CATALOGUE), "art", "posters-plain", show["id"] + ".jpg"))
        # Apple TV cards carry no name, so its playlist (lettered=True) keeps the lettered posters.
        folder = "posters-plain" if plain and not lettered else "posters"
        for tvg_id, name in library_entries(show):
            quoted = name.replace('"', "'")
            lines.append(f'#EXTINF:{seconds} tvg-id="{tvg_id}" tvg-name="{quoted}" '
                         f'tvg-logo="{art_url}{folder}/{show["id"]}.jpg" group-title="{show["shelf"]} [EN]",{name}')
            lines.append(url)
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--days", type=int, default=2, help="span of synthetic listings")
    ap.add_argument("--cache", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".epg-cache"))
    ap.add_argument("--epg-url", default="review-epg.xml",
                    help="value for the playlist's x-tvg-url (use the absolute hosted URL when publishing)")
    ap.add_argument("--art-url", default=ART_URL, help="where the art/ folder is served")
    ap.add_argument("--keep-dead", action="store_true",
                    help="publish channels even when their stream fails the end-to-end check")
    args = ap.parse_args()

    catalogue = load_catalogue()
    epg_cache = {}
    channel_xml = []
    programme_xml = []
    report = []
    published = []
    for index, (number, tvg_id, name, url, group, logo, source) in enumerate(CHANNELS):
        logo = f"{args.art_url}channels/{logo}.png"
        alive, detail = stream_is_alive(url)
        if not alive and not args.keep_dead:
            report.append(f"{name}: DROPPED, stream failed ({detail})")
            continue
        if not alive:
            report.append(f"{name}: WARNING stream failed ({detail}) but kept")
        published.append((number, tvg_id, name, url, group, logo))
        icon = f'\n    <icon src="{sx.escape(logo)}" />' if logo else ""
        channel_xml.append(f'  <channel id="{tvg_id}">\n    <display-name lang="en">{sx.escape(name)}</display-name>{icon}\n'
                           f'    <lcn>{number}</lcn>\n  </channel>')
        progs = []
        if source:
            country, source_id = source
            try:
                if country not in epg_cache:
                    epg_cache[country] = fetch_epg(country, args.cache)
                progs = extract_programmes(epg_cache[country], source_id, tvg_id, group=group, icon_url=logo or None)
            except Exception as exc:  # network trouble: fall back to generic blocks
                report.append(f"{name}: epg.pw {country} unavailable ({exc}); using generic blocks")
        if not progs and name in LINEUPS:
            progs = catalogue_programmes(tvg_id, LINEUPS[name], catalogue, args.days, args.art_url)
            report.append(f"{name}: {len(progs)} catalogue programmes")
        elif not progs:
            progs = synthetic_programmes(tvg_id, TEST_SLOTS, args.days,
                                         icon_url=logo or None, group=group, offset=index)
            report.append(f"{name}: {len(progs)} generic blocks")
        else:
            starts = re.findall(r'start="(\d{8})(\d{4})', "\n".join(progs))
            report.append(f"{name}: {len(progs)} listings {starts[0][0]} {starts[0][1]} to {starts[-1][0]} {starts[-1][1]} UTC")
            # Public listings can stop a few hours out (DW covered 7 h on 2026-10-24):
            # pad past the last real stop with generic blocks so the grid never
            # goes blank before the next daily rebuild.
            last_stop = max(re.findall(r'stop="(\d{14})', "\n".join(progs)))
            resume = dt.datetime.strptime(last_stop, "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc)
            padding = synthetic_programmes(tvg_id, TEST_SLOTS, args.days, start=resume, icon_url=logo or None, group=group, offset=index)
            if padding:
                report[-1] += f" (+{len(padding)} generic blocks to fill the horizon)"
            progs.extend(padding)
        programme_xml.extend(progs)

    now = dt.datetime.now(dt.timezone.utc)
    xmltv = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<!DOCTYPE tv SYSTEM \"xmltv.dtd\">\n"
        f'<tv date="{now:%Y%m%d%H%M%S} +0000" generator-info-name="reDiffusion review assets" '
        'source-info-name="Fictional TV and film catalogue">\n'
        + "\n".join(channel_xml) + "\n" + "\n".join(programme_xml) + "\n</tv>\n"
    )
    m3u_lines = [f'#EXTM3U x-tvg-url="{args.epg_url}"']
    for number, tvg_id, name, url, group, logo in published:
        logo_attr = f' tvg-logo="{logo}"' if logo else ""
        m3u_lines.append(f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-chno="{number}" tvg-name="{name}"{logo_attr} group-title="{group}",{name}')
        m3u_lines.append(url)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "review-epg.xml"), "w", encoding="utf-8") as f:
        f.write(xmltv)
    with open(os.path.join(args.out, "review-channels.m3u"), "w", encoding="utf-8") as f:
        f.write("\n".join(m3u_lines) + "\n")
    library = library_lines(catalogue, {channel[3] for channel in published}, args.art_url)
    if library:
        with open(os.path.join(args.out, "review-library.m3u"), "w", encoding="utf-8") as f:
            f.write("\n".join(["#EXTM3U"] + library) + "\n")
        lettered = library_lines(catalogue, {channel[3] for channel in published}, args.art_url, lettered=True)
        with open(os.path.join(args.out, "review-library-tv.m3u"), "w", encoding="utf-8") as f:
            f.write("\n".join(["#EXTM3U"] + lettered) + "\n")
        report.append(f"review-library.m3u: {len(library) // 2} titles")
    else:
        report.append("review-library.m3u: NOT rewritten, no VOD stream answered")
    print("\n".join(report))
    print(f"wrote {os.path.join(args.out, 'review-channels.m3u')} and review-epg.xml "
          f"({len(channel_xml)} channels, {len(programme_xml)} programmes)")
    # Fail the run (and the Actions job) if the list has thinned out badly.
    return 0 if len(published) >= 5 else 1


if __name__ == "__main__":
    sys.exit(main())
