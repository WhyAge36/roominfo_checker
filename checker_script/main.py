import datetime, locale, logging, json, os, sys, time

import requests

OUTPUT_PATH = os.environ.get("ROOMINFO_OUTPUT", "docs/data/data.json")
# Room list + room group membership rarely change, so they are cached on disk
# and only refreshed when older than this many days.
CACHE_PATH = os.environ.get("ROOMINFO_CACHE", "roominfo_cache.json")
CACHE_MAX_AGE_DAYS = float(os.environ.get("ROOMINFO_CACHE_MAX_AGE_DAYS", "7"))
REQUEST_DELAY = float(os.environ.get("ROOMINFO_REQUEST_DELAY", "0.5"))

if os.environ.get("ROOMINFO_LOG_FILE", "1") == "1":
    logging.basicConfig(filename="roominfo.log", level=logging.INFO)
    logging.getLogger().addHandler(logging.StreamHandler())
else:
    logging.basicConfig(level=logging.INFO)

strnow = lambda: datetime.datetime.now().isoformat()

API_URL = "https://ethz.ch/bin/ethz/roominfo"
session = requests.Session()
session.headers["User-Agent"] = "Mozilla/5.0"
request_count = 0


def roominfo_request(path, extra_params={}):
    global request_count
    if request_count > 0:
        time.sleep(REQUEST_DELAY)
    request_count += 1
    params = "&".join([f"path={path}"] + [f"{k}={v}" for k, v in extra_params.items()])
    logging.info(strnow() + f"\tRequesting {API_URL}?{params}")
    response = session.get(f"{API_URL}?{params}", timeout=30)
    response.raise_for_status()
    return response.json()


def get_availability(allocation_data):
    # Mo-Fr 08:00-20:00
    availability_trimmed = [[1] * 12 * 4 for _ in range(5)]
    for allocation_block in allocation_data:
        start = datetime.datetime.fromisoformat(allocation_block["date_from"])
        end = datetime.datetime.fromisoformat(allocation_block["date_to"])
        if start.weekday() >= 5:
            continue
        start_index = start.hour * 4 + start.minute // 15 - (8 * 4)
        end_index = end.hour * 4 + end.minute // 15 - (8 * 4)
        for i in range(start_index, end_index):
            if i < 0 or i >= 12 * 4:
                continue
            availability_trimmed[start.weekday()][i] = 0
    return availability_trimmed


def load_cache():
    try:
        with open(CACHE_PATH) as file:
            cache = json.load(file)
        age = time.time() - cache["fetched_at"]
        if age < CACHE_MAX_AGE_DAYS * 86400:
            logging.info(
                strnow() + f"\tUsing cached room list ({age / 3600:.1f}h old)"
            )
            return cache["rooms"]
    except (OSError, ValueError, KeyError):
        pass
    return None


def fetch_rooms():
    """Return the teaching rooms to track as [building, floor, room] triples."""
    candidates = [
        r
        for r in roominfo_request("/rooms")
        if r["orgunit"][0]["orgunit"] == "09188"  # "Unterrichtsräume Rektorat"
        and r["typecode"] in ["3430", "3420"]  # Lecture halls, seminar/course rooms
    ]
    rooms = []
    for r in candidates:
        b, f, n = r["building"], r["floor"], r["room"]
        try:
            groups = roominfo_request("/roomgroup", {"building": b, "floor": f, "room": n})
        except Exception as e:
            logging.info(strnow() + f"\tCould not get room group for {b} {f} {n}: {e}")
            continue
        if 114 in groups["roomGroups"]:
            rooms.append([b, f, n])
        else:
            logging.info(strnow() + f"\tSkipping room {b} {f} {n}")

    tmp_path = CACHE_PATH + ".tmp"
    with open(tmp_path, "w") as file:
        json.dump({"fetched_at": time.time(), "rooms": rooms}, file)
    os.replace(tmp_path, CACHE_PATH)
    return rooms


def load_previous_output():
    """Previous data.json, used to keep a room's data if this run fails for it."""
    try:
        with open(OUTPUT_PATH) as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def update_json():
    logging.info(strnow() + "\tUpdating json")

    rooms = load_cache() or fetch_rooms()

    today = datetime.datetime.now()
    today = today.replace(hour=0, minute=0, second=0, microsecond=0)
    monday_thisweek = today - datetime.timedelta(days=today.weekday())
    mondays = [monday_thisweek + datetime.timedelta(weeks=i) for i in range(3)]

    jsonData = {
        "datetime_thisweek": mondays[0].isoformat(),
        "datetime_nextweek": mondays[1].isoformat(),
        "datetime_now": strnow(),
        "buildings": {},
    }

    previous = load_previous_output()
    previous_rooms = {}
    if previous and previous.get("datetime_thisweek") == jsonData["datetime_thisweek"]:
        for building, entries in previous.get("buildings", {}).items():
            for entry in entries:
                previous_rooms[f"{building} {entry['name']}"] = entry

    failed = 0
    for r_building, r_floor, r_room in rooms:
        room_name = f"{r_building} {r_floor} {r_room}"
        try:
            # One request covers both weeks; split the result afterwards.
            allocation_data = roominfo_request(
                f"/rooms/{room_name}/allocations",
                {"from": mondays[0].date().isoformat(), "to": mondays[2].date().isoformat()},
            )
            weeks = [[], []]
            for block in allocation_data:
                start = datetime.datetime.fromisoformat(block["date_from"])
                if mondays[0] <= start < mondays[1]:
                    weeks[0].append(block)
                elif mondays[1] <= start < mondays[2]:
                    weeks[1].append(block)
            entry = {
                "name": f"{r_floor} {r_room}",
                "availability_thisweek": get_availability(weeks[0]),
                "availability_nextweek": get_availability(weeks[1]),
            }
            logging.info(strnow() + "\tAdded room " + room_name)
        except Exception as e:
            failed += 1
            logging.info(
                strnow()
                + f"\tError occurred with room {room_name} on line {sys.exc_info()[-1].tb_lineno}:\n__ "
                + str(e)
            )
            entry = previous_rooms.get(room_name)
            if entry is None:
                logging.info("__ Therefore, skipping room " + room_name)
                continue
            logging.info("__ Keeping previous data for room " + room_name)

        jsonData["buildings"].setdefault(r_building, []).append(entry)

    # Write atomically so the web server never serves a half-written file
    tmp_path = OUTPUT_PATH + ".tmp"
    with open(tmp_path, "w") as file:
        json.dump(jsonData, file, ensure_ascii=False)
    os.replace(tmp_path, OUTPUT_PATH)
    logging.info(strnow() + f"\tSaved to path: {os.path.abspath(OUTPUT_PATH)}")
    logging.info(
        strnow()
        + f"\tUpdated json for {len(rooms)} rooms ({failed} failed) using {request_count} requests"
    )


try:
    locale.setlocale(locale.LC_ALL, "de_CH")
except locale.Error:
    pass  # locale is not actually needed for the output; minimal servers may lack it
update_json()
