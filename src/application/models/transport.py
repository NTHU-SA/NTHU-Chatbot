"""Transport identifiers shared by LINE actions, API queries and translated labels."""

from datetime import timedelta, timezone

TZ = timezone(timedelta(hours=8))

CAMPUS_STOPS = {
    "north": ("北校門口", "North Gate"),
    "general2": ("綜二館", "General Building II"),
    "maple": ("楓林小徑", "Maple Trail"),
    "humanities": ("人社院&生科館", "Humanities & Life Sciences"),
    "tsmc": ("台積館", "TSMC Building"),
    "parking": ("奕園停車場", "Yiyuan Parking"),
    "south": ("教育學院大樓&南門停車場", "South Gate"),
    "nanda": ("南大校區校門口右側(食品路校牆邊)", "Nanda Campus"),
}


CITY_STOPS = {
    "nanda": (("清大南大校區",), "Nanda Campus"),
    "north": (("北校門", "北校門口"), "NTHU North Gate"),
    "nthu": (("清華大學",), "NTHU"),
    "station": (("新竹轉運站",), "Hsinchu Bus Station"),
}
