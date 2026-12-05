"""Read-only: print privacy and publishAt for a fixed list of videos with each channel's own token."""
import json, os, urllib.parse, urllib.request

JOBS = [
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "0_INnx0X_e8"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "euI4QBnIAl0"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "E2OL6aGr3J8"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "EpHhXiM9GU4"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "km0E7jCAEqE"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "bG1SzeHkWL0"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "Wd0EexHWc0I"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "qH9zpZC2xk0"),
]

for key, chan, vid in JOBS:
    form = urllib.parse.urlencode({"client_id": os.environ["CRED_%s_ID" % key], "client_secret": os.environ["CRED_%s_SECRET" % key],
                                   "refresh_token": os.environ["CRED_%s_REFRESH" % key], "grant_type": "refresh_token"}).encode()
    tok = json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)))["access_token"]
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=snippet,status&id=" + vid,
                                 headers={"Authorization": "Bearer " + tok})
    v = json.load(urllib.request.urlopen(req))["items"][0]
    print("VIDEO", vid, "channel", v["snippet"]["channelId"], "privacy", v["status"]["privacyStatus"],
          "publishAt", v["status"].get("publishAt"), "title", v["snippet"]["title"])
