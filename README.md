# Taipei & New Taipei Yellow/Red Line Parking Map

Live map: **https://scsnake.github.io/taipei-yellow-line-map/**

> **Disclaimer**: 本表僅供參考，實際開放與管制範圍仍以現場標誌附牌為準。 Always check the physical street sign (`標誌附牌`) before parking.

## Features

- **Taipei holiday yellow-line allowed segments (`115` segments)**: Parsed from Taipei BOTE `表二十三 假日開放黃線停車路段表`.
- **New Taipei night red-line allowed segments (`75` segments)**: Transcribed from New Taipei `新北市夜間開放紅線停車路段統計表`.
- **Taipei extended/shortened ban warning layer (`29` segments, off by default)**: Parsed from `禁停紅黃線延長（或縮短）管制路段彙整表`.
- **Dynamic current-time highlight**: Evaluates Taipei time (`UTC+8`) and Taiwan DGPA holidays (`2026–2027`). Open segments show bright on top; off-hours segments show semi-transparent. Includes preview presets (`平日今晚 22:00`, `假日白天 10:00`, `平日下午 14:00`, `全部亮起`).
- **Curb-side offsets & badges**: Offsets one-side segments (`南往北`, `北側`, etc.) onto the legal curb with direction arrows at street zoom (`>= 15`), draws double lines for `雙向`, and marks `單號側` / `雙號側` / `單側` warning pills.
- **Verbatim official text & Street View**: Hover or tap any segment to view the exact official table row and open Google Street View (`查看街景附牌`).

## Local run

```bash
./run.sh
```

Then open `http://127.0.0.1:18765/`.

## Refresh official data (`uv`)

```bash
cd data-collection
uv sync
uv run python check_official_updates.py
```

A weekly GitHub Actions workflow (`check-official-updates.yml`) runs every Monday at 10:00 UTC+8 and opens a Pull Request when official pages change.

## Data sources and license

- Code in this repository is licensed under the [MIT License](LICENSE).
- Official parking tables come from Taipei City Traffic Engineering Office (`bote.gov.taipei`) and New Taipei City Transportation Department (`traffic.ntpc.gov.tw`).
- Street centerlines use OpenStreetMap (`ODbL`).
- Taiwan national holidays use the DGPA calendar mirror (`ruyut/TaiwanCalendar`).
