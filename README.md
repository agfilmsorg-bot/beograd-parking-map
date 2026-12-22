# Stanarski parking Beograd

Unofficial map for holders of a Belgrade resident parking permit
(povlašćena parking-karta). You enter the address your permit was issued for,
the site finds your subzone, then shows on the map every street where that
permit lets you park for free, with "where am I" and a big can / can't status.

Street signs and markings on the spot always take priority.

## Data

- Street list per subzone: https://www.parking-servis.co.rs/lat/pretraga-ulica
- Which other subzones a permit covers: https://www.parking-servis.co.rs/lat/mape-podzona
- Street geometry and house numbers: © OpenStreetMap contributors, ODbL

## Layout

- `data/raw/` saved copies of the two Parking servis pages
- `data/osm/` OpenStreetMap streets and addresses for central Belgrade, Novi Beograd and Zemun
- `scripts/build.py` street list and permit rules -> `data/zones.json`, and writes `site/index.html`
- `scripts/build_geo.py` cuts OSM streets by the listed house numbers -> `data/geo.json` (needs shapely);
  `--basemap` also writes `data/basemap.json` (grey streets used when map tiles can't load)
- `scripts/make_icons.py` app icons
- `src/template.html`, `src/search_core.js` page source
- `site/` what Vercel serves (static, no backend)
- `.github/workflows/refresh.yml` weekly: downloads the Parking servis pages and rebuilds

## Build

    python3 scripts/build_geo.py --basemap   # only when OSM data changes
    python3 scripts/build.py --pwa           # add --fetch to download fresh Parking servis pages

## How streets are drawn

A street listed whole is drawn whole (clipped near the rest of its zone if it is very long).
A street with house numbers, like `(1-43 2-34)`, is cut between the first and last OSM
address in those ranges, plus 25 m. Streets listed by block (`blok 21`, Novi Beograd)
are not drawn yet. Status uses the nearest listed street within about 20 m.

## Deploy

Vercel: import the repo, Framework preset "Other", no build command.
`vercel.json` points Vercel at `site/`. Every push to `main` redeploys.
