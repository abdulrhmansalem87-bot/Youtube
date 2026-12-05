"""Read-only: download the three source renders from Drive and print frames (base64 jpg) at fixed seconds."""
import base64, subprocess
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import google.auth

JOBS = [("specscope", "1IO9MdpLxaD5oJjP0ZQYyqFmI6GOdGJfr"), ("cashcompass", "1CtN7hUFLgQNO3dZ-7l4E-6U_JoOM83tz"), ("craftbite", "1LrbvoX-VMlja9OJb_5b9JYhBxPa7eRY-")]
creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
svc = build("drive", "v3", credentials=creds, cache_discovery=False)
for name, fid in JOBS:
    path = "/tmp/%s.mp4" % name
    with open(path, "wb") as f:
        dl = MediaIoBaseDownload(f, svc.files().get_media(fileId=fid), chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = dl.next_chunk()
    for t in (1, 5, 9, 13, 20):
        out = "/tmp/%s_%d.jpg" % (name, t)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", path, "-frames:v", "1", "-vf", "scale=270:-2", "-q:v", "6", out], check=True)
        print("FRAME", name, t, base64.b64encode(open(out, "rb").read()).decode())
