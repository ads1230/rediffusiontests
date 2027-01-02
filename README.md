# App Review test assets

Files a reviewer can paste into reDiffusion to see a populated guide and library and
play something, without owning a tuner.

- `review-channels.m3u` — thirteen invented channels (listed below). They share nine test
  streams: Apple's public HLS examples, BBC R&D's public test card simulcast, and two
  Blender Foundation open movies from Mux's and Unified Streaming's public test CDNs. No
  real broadcaster's channels.
- `review-epg.xml` — XMLTV for exactly those channels. None of this content has public
  listings, so the guide is filled with invented programmes: episode titles, numbers,
  descriptions, genres and a picture each. Between them the channels cover every genre
  colour the app draws, and every invented listing ends by saying it is fictional.
- `review-library.m3u` — the same 90 titles on demand, with posters, on ten shelves of nine.
  Each one plays Big Buck Bunny or Tears of Steel. The app does not group a playlist's
  episodes into seasons, so a series is a single title.
- `catalogue.json` — the 54 series (1,142 episodes and two specials) and 36 films behind
  both files. Edit it, or `LINEUPS` in the generator, to change what is on.
- `art/stills/` — 16:9 guide pictures with no lettering, because the app crops the middle
  out of them on iPhone and fades the left edge on Mac and Apple TV. `art/posters/` — 2:3
  library posters. `art/logos/` — programme logos on transparent backgrounds.
  File names are the catalogue ids. `art/channels/` — channel logos.
- `build_review_assets.py` — regenerates the three playlist and guide files. Before
  writing, it plays each stream end to end (master, variant, a segment) and drops any that
  fail, because a master playlist can keep answering for months after a stream dies. The
  guide covers two days, so run it daily where the files are hosted:

  ```sh
  python3 build_review_assets.py --out /var/www/review
  ```

## Channels

| No. | Channel | Category | What's on | `tvg-id` |
| --- | --- | --- | --- | --- |
| 1 | Beaver One | Entertainment | The Quiet Carriage, The Chrononaut, One Night Band, Scattered Showers | `apple.bipbop` |
| 2 | Beaver Two | Documentaries & Factual | The Living Ocean, Buried Britain, Life in Thin Air | `bbc.rd.testcard` |
| 3 | Emerald Entertainment | Entertainment | Slack Water, Lantern Quay, Turnkey, A Question of Gravity | `apple.bipbop.fmp4` |
| 4 | Spark | Entertainment | Father Frank, Carousel Three, The Big Topple, Junkyard Genius | `apple.bipbop.4x3` |
| 5 | Platinum Sports | Sports | Track Day Live, Motor Weekly, Motor Mayhem | `bbc.rd.testcard.hevc` |
| 6 | News 24 | News | The Briefing, Headlines, Business Live, Late Edition | `apple.bipbop.16x9` |
| 7 | Splat! | Kids | Bed, Breakfast and Dragon, Payback Playground, Big Buck Bunny | `mux.bbb` |
| 8 | Popcorn Films | Movies | Tears of Steel, comedy and romance films | `mux.tos` |
| 9 | Hummingbird News | News | News bulletins and the weather | `bbc.rd.testcard.2` |
| 10 | Platinum Sports 2 | Sports | Metal Mayhem, Ringside Classics | `bbc.rd.testcard.hevc.2` |
| 21 | Explore | Documentaries & Factual | Eight Worlds, Six Months of Night, When Giants Roamed | `unified.tos` |
| 22 | Jellybox | Kids | The Wishing Button, The Midnight Postbox, Big Buck Bunny | `mux.bbb.2` |
| 23 | Big Screen 1 | Movies | Drama and science fiction films, Tears of Steel | `mux.tos.2` |

To rename or renumber a channel, change it in `CHANNELS` and leave its id alone: devices
store guide matches and favourites by id. The number goes into both files (`tvg-chno` and
`<lcn>`); the app reads `<lcn>`, although it is not part of the XMLTV DTD.

## Hosted copy

This repository is the hosted copy. The files are served over HTTPS at:

- Playlist: https://raw.githubusercontent.com/ads1230/rediffusiontests/main/review-channels.m3u
- Guide: https://raw.githubusercontent.com/ads1230/rediffusiontests/main/review-epg.xml
- Library: https://raw.githubusercontent.com/ads1230/rediffusiontests/main/review-library.m3u
- Library on Apple TV: https://raw.githubusercontent.com/ads1230/rediffusiontests/main/review-library-tv.m3u

The pictures come from GitHub Pages (https://ads1230.github.io/rediffusiontests/art/),
because raw.githubusercontent.com rate-limits hot-linked images. To host everything
elsewhere, upload `art/` too and pass its address as `--art-url`.

A GitHub Actions workflow (`.github/workflows/refresh-epg.yml`) rebuilds the files every
day and commits them when they change.

## Library: series, logos and descriptions

`review-library.m3u` lists each series one entry per episode ("Show S01E02 - Title"); the app
groups them into one series with seasons. Films are one entry each.

`catalogue/` is a static stand-in for the Media Catalogue. With the app's catalogue address
set to `https://ads1230.github.io/rediffusiontests/catalogue`, every title shows its own
title logo (`art/logos`), banner (`art/stills`), poster and description, and episodes show
their titles and descriptions. Rebuild it with `python3 build_library_catalogue.py` after
`catalogue.json`, `library_descriptions.json` (the series descriptions) or `art/` change.

The app prints the title on its poster cards, so the 44 lettered posters have a plain cut in
`art/posters-plain`, taken from the wide still (`swiftc plain_posters.swift`, then
`./plain_posters art/stills art/posters-plain poster_crops.json`; the numbers in
`poster_crops.json` say where across the still to cut). The playlist and the catalogue both
use the plain cut where there is one.

Apple TV cards carry no name, so Apple TV has its own pair that keeps the lettered posters:
`review-library-tv.m3u` and `catalogue-tv/`
(`https://ads1230.github.io/rediffusiontests/catalogue-tv`).

## Refreshing after stream changes

Test CDNs retire paths occasionally. The generator's own check reports
`DROPPED, stream failed (...)` for each one; when that happens, pick another of Apple's
example streams (developer.apple.com/streaming/examples), BBC R&D's HLS test streams
(rdmedia.bbc.co.uk) or another open-licence Blender movie on a publisher's test CDN, and
update `CHANNELS` or the `VOD_` streams. The run exits non-zero if fewer than five channels
survive, which fails the Actions job.

## Credits

Big Buck Bunny: (c) copyright Blender Foundation | www.bigbuckbunny.org. Tears of Steel:
(CC) Blender Foundation | mango.blender.org. Both CC BY 3.0. The series and films in
`catalogue.json` are invented. The pictures for series 029 to 054 and films
F017 to F036, the sport and news pictures and the channel logos were drawn in code for
this guide. The logos for series 029 to 054 and films F017 to F036 were too, in typefaces
under the SIL Open Font and Apache licences. The other 44 logos were supplied.
