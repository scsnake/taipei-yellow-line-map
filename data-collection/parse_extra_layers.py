"""Parse Taipei extended/shortened red-yellow PDF and store transcribed New Taipei night red-line JSON."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pdfplumber

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
PROCESSED_DIR = BASE_DIR / "processed"

# Transcribed verbatim from raw/ntpc_night_red.pdf (2 pages, 截至114.12.31已完工)
NTPC_NIGHT_RED_ROWS = [
    {"id": 1, "district": "三重區", "segment": "重新路3段單側(43號~7號)", "open_hours": "23-07"},
    {"id": 2, "district": "三重區", "segment": "三和路4段216號(三和國中前)", "open_hours": "22-07"},
    {"id": 3, "district": "三峽區", "segment": "復興路單側(166號~132巷)", "open_hours": "22-07"},
    {"id": 4, "district": "三峽區", "segment": "復興路(132巷~80巷)", "open_hours": "22-07"},
    {"id": 5, "district": "三峽區", "segment": "復興路單側(80巷~民生街)", "open_hours": "22-07"},
    {"id": 6, "district": "三峽區", "segment": "大學路單側(台北大學門口至公車站)", "open_hours": "22-07"},
    {"id": 7, "district": "三峽區", "segment": "介壽路1段170號至介壽路1段174號", "open_hours": "22-07"},
    {"id": 8, "district": "三峽區", "segment": "三樹路(60號~98巷)", "open_hours": "23-07"},
    {"id": 9, "district": "三峽區", "segment": "民生街1巷(河堤側)", "open_hours": "20-07"},
    {"id": 10, "district": "中和區", "segment": "中正路單側(755號~767號)", "open_hours": "20-06"},
    {"id": 11, "district": "中和區", "segment": "成功路(127巷~成功路2段)", "open_hours": "20-07"},
    {"id": 12, "district": "中和區", "segment": "成功路(秀朗路3段~175巷15弄)", "open_hours": "20-07"},
    {"id": 13, "district": "中和區", "segment": "景安路單號側(79巷至保健路)", "open_hours": "22-07"},
    {"id": 14, "district": "中和區", "segment": "景新街(469巷至安和路3段175巷)雙號側", "open_hours": "22-07"},
    {"id": 15, "district": "中和區", "segment": "景新街(469巷至新店交界)單號側", "open_hours": "22-07"},
    {"id": 16, "district": "五股區", "segment": "四維路185巷河堤單側(2號至34號對向)", "open_hours": "22-07"},
    {"id": 17, "district": "永和區", "segment": "仁愛路202巷16號至36號對側", "open_hours": "20-07"},
    {"id": 18, "district": "永和區", "segment": "永平路205號(永平高中)", "open_hours": "22-06"},
    {"id": 19, "district": "永和區", "segment": "安樂路(280號~298號)", "open_hours": "22-06"},
    {"id": 20, "district": "永和區", "segment": "民有街75巷10弄3號~47號", "open_hours": "20-07"},
    {"id": 21, "district": "永和區", "segment": "環河東路4段98號對向(往福和橋方向)", "open_hours": "20-07"},
    {"id": 22, "district": "永和區", "segment": "永亨路(永和國中)", "open_hours": "20-07"},
    {"id": 23, "district": "永和區", "segment": "永亨路105巷(國中路~永亨路)", "open_hours": "108-07"},
    {"id": 24, "district": "石門區", "segment": "中央路1-9號(石門國中圍牆側)", "open_hours": "周五108~周一~06"},
    {"id": 25, "district": "汐止區", "segment": "建成路57巷底~59巷底", "open_hours": "22-07"},
    {"id": 26, "district": "汐止區", "segment": "新興路(新興路62號至復興路53巷口)", "open_hours": "22-07"},
    {"id": 27, "district": "汐止區", "segment": "新台五路2段(往台北、福安街至秀峰路口)", "open_hours": "22-06"},
    {"id": 28, "district": "汐止區", "segment": "湖前街110巷", "open_hours": "周一~周五：106~10、周六~日"},
    {"id": 29, "district": "板橋區", "segment": "民生路3段單側(301號至307號)", "open_hours": "22-07"},
    {"id": 30, "district": "板橋區", "segment": "民生路3段單側(265號至275號)", "open_hours": "22-07"},
    {"id": 31, "district": "板橋區", "segment": "長江路1段411號", "open_hours": "20-23"},
    {"id": 32, "district": "板橋區", "segment": "文化路1段188巷56號(中山國中前)", "open_hours": "20-07"},
    {"id": 33, "district": "板橋區", "segment": "大華街居安巷20號旁防火巷", "open_hours": "19-07"},
    {"id": 34, "district": "板橋區", "segment": "中正路433巷", "open_hours": "20-07"},
    {"id": 35, "district": "板橋區", "segment": "民權路88號前", "open_hours": "19-07"},
    {"id": 36, "district": "板橋區", "segment": "大仁街110巷與大勇街口", "open_hours": "22-07"},
    {"id": 37, "district": "板橋區", "segment": "華江三路(華江123木頭公園側)", "open_hours": "22-07"},
    {"id": 38, "district": "板橋區", "segment": "華江二路(華江123木頭公園側)", "open_hours": "22-07"},
    {"id": 39, "district": "板橋區", "segment": "華江一路(華江123木頭公園側)", "open_hours": "22-07"},
    {"id": 40, "district": "板橋區", "segment": "忠孝路忠義巷(3弄~15弄)", "open_hours": "22-07"},
    {"id": 41, "district": "板橋區", "segment": "忠孝路忠義巷(8弄~16弄)", "open_hours": "22-07"},
    {"id": 42, "district": "林口區", "segment": "麗園一街6巷(公園旁)", "open_hours": "22-07"},
    {"id": 43, "district": "林口區", "segment": "麗園一街4巷(全家便利店對面)", "open_hours": "22-07"},
    {"id": 44, "district": "泰山區", "segment": "新北大道7段(120號~46號)", "open_hours": "22-07"},
    {"id": 45, "district": "泰山區", "segment": "新北大道6段(往桃園、泰山貴和站停車場旁)", "open_hours": "22-07"},
    {"id": 46, "district": "泰山區", "segment": "新北大道6段(往桃園、塭仔圳工地出入口旁~漢口街)", "open_hours": "22-07"},
    {"id": 47, "district": "泰山區", "segment": "新北大道6段(往桃園、漢口街~台麗街)", "open_hours": "22-07"},
    {"id": 48, "district": "泰山區", "segment": "新北大道6段(往桃園、新北大道台麗街口站)", "open_hours": "22-07"},
    {"id": 49, "district": "泰山區", "segment": "新北大道6段(往桃園、貴子路~原明志路3段145巷)", "open_hours": "22-07"},
    {"id": 50, "district": "泰山區", "segment": "新北大道6段(往台北、貴子路~原新北大道6段79巷)", "open_hours": "22-07"},
    {"id": 51, "district": "泰山區", "segment": "新北大道6段(往台北、原新北大道6段79巷~公車站)", "open_hours": "22-07"},
    {"id": 52, "district": "泰山區", "segment": "新北大道6段(往台北、台麗街~漢口街)", "open_hours": "22-07"},
    {"id": 53, "district": "泰山區", "segment": "新北大道6段(往台北、漢口街~新北大道6段291巷)", "open_hours": "22-07"},
    {"id": 54, "district": "泰山區", "segment": "新北大道6段往北(379號~381號)", "open_hours": "22-07"},
    {"id": 55, "district": "泰山區", "segment": "新北大道6段往北(385號~391號)", "open_hours": "22-07"},
    {"id": 56, "district": "泰山區", "segment": "新北大道7段往北(德安街~79號)", "open_hours": "22-07"},
    {"id": 57, "district": "淡水區", "segment": "中山北路1段(往三芝、水碓街~北新路)", "open_hours": "22-06"},
    {"id": 58, "district": "淡水區", "segment": "中山北路1段(往五股、水碓街~北新路)", "open_hours": "22-06"},
    {"id": 59, "district": "淡水區", "segment": "新民街19巷內(文強淡水新民停車場外)", "open_hours": "20-06"},
    {"id": 60, "district": "新店區", "segment": "民族路106號(大豐國小前)", "open_hours": "22-07"},
    {"id": 61, "district": "新店區", "segment": "中興路2段單側(204號~252號)", "open_hours": "22-07"},
    {"id": 62, "district": "新店區", "segment": "安康路1段單側(安康花市~安華路)", "open_hours": "22-07"},
    {"id": 63, "district": "新店區", "segment": "安祥路(安祥路110巷口至安祥路145巷口)", "open_hours": "21-06"},
    {"id": 64, "district": "新店區", "segment": "安康路3段352號~358號", "open_hours": "106:30-07"},
    {"id": 65, "district": "新店區", "segment": "如意街80號至92號對側", "open_hours": "20-08"},
    {"id": 66, "district": "新莊區", "segment": "中平路186號至202號", "open_hours": "21:30-07"},
    {"id": 67, "district": "新莊區", "segment": "中平路198巷9號至31號", "open_hours": "22-07"},
    {"id": 68, "district": "新莊區", "segment": "昌隆街84號至86號", "open_hours": "20-07"},
    {"id": 69, "district": "新莊區", "segment": "中環路2段(領航路~汽車格)", "open_hours": "22-07"},
    {"id": 70, "district": "新莊區", "segment": "中環路2段(新泰路357巷對面~汽車格)", "open_hours": "22-07"},
    {"id": 71, "district": "瑞芳區", "segment": "三爪子坑路1號(爪峰1號抽水站)至國中新村18號", "open_hours": "22-07"},
    {"id": 72, "district": "瑞芳區", "segment": "一坑路單行道之單側路段(停車場~往平交道方向)", "open_hours": "22-07"},
    {"id": 73, "district": "瑞芳區", "segment": "中央路48巷單側(56號~4號吉祥園對面的橋)", "open_hours": "19-08"},
    {"id": 74, "district": "樹林區", "segment": "中正路(724號至214號)", "open_hours": "19-07"},
    {"id": 75, "district": "樹林區", "segment": "中正路(859號至347號)", "open_hours": "19-07"},
]


def clean(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", val)).strip()


def parse_taipei_extend_shorten(pdf_path: Path) -> list[dict]:
    rows: list[dict] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                for raw in table:
                    cells = [clean(c) for c in raw if c is not None and clean(c) != ""]
                    if not cells or cells[0] == "編號" or not cells[0].isdigit():
                        continue
                    row_id = int(cells[0])
                    district = cells[1]
                    road = cells[2]
                    direction = cells[3]
                    if len(cells) == 8:
                        start_ref, end_ref, hours, note = cells[4], cells[5], cells[6], cells[7]
                    elif len(cells) == 7:
                        # Either start/end merged (rows 8, 24) OR hours/note merged (rows 17, 18)
                        if cells[6] in ("禁停黃線", "禁停紅線"):
                            start_ref, end_ref, hours, note = cells[4], cells[4], cells[5], cells[6]
                        else:
                            start_ref, end_ref, hours, note = cells[4], cells[5], cells[6], "禁停紅黃線"
                    else:
                        raise ValueError(f"Unexpected column count {len(cells)} in row {row_id}: {cells}")
                    rows.append(
                        {
                            "id": row_id,
                            "page": page_idx,
                            "district": district,
                            "road": road,
                            "direction": direction,
                            "start_ref": start_ref,
                            "end_ref": end_ref,
                            "restrict_hours": hours,
                            "note": note,
                        }
                    )
    return rows


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    ext_rows = parse_taipei_extend_shorten(RAW_DIR / "taipei_extend_shorten.pdf")
    (PROCESSED_DIR / "taipei_extend_shorten.json").write_text(
        json.dumps(ext_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (PROCESSED_DIR / "ntpc_night_red.json").write_text(
        json.dumps(NTPC_NIGHT_RED_ROWS, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"taipei_extend_shorten: {len(ext_rows)} rows (ids {ext_rows[0]['id']}..{ext_rows[-1]['id']})")
    print(f"ntpc_night_red: {len(NTPC_NIGHT_RED_ROWS)} rows")


if __name__ == "__main__":
    main()
