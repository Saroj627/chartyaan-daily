"""
Upload daily/out/<date>/ video to YouTube (+ thumbnail): private, and scheduled to go public the same day at
AUTO_PUBLIC_AT (IST, e.g. "17:00"; empty = stay private). Uses GitHub secrets:
YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (made once with scripts/youtube_auth.py).
Writes <outdir>/youtube.json with the video id + link. Missing secrets -> skip (exit 0).

  python scripts/youtube_upload.py daily/out/2026-12-04
"""
import datetime as dt, glob, json, os, sys

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
REVIEW_MIN = 15      # always leave the owner this long to look and stop it

def publish_time(day, at, now=None):
    """When the video should go public: today at `at`, or 15 min from now if that is later. None = stay private
    (auto-public off, or a video for another day, e.g. a re-run or test)."""
    now = now or dt.datetime.now(IST)
    if not at or day != now.date().isoformat():
        return None
    h, m = map(int, at.split(":"))
    return max(now.replace(hour=h, minute=m, second=0, microsecond=0),
               now.replace(second=0, microsecond=0) + dt.timedelta(minutes=REVIEW_MIN))

def main():
    outdir = sys.argv[1]
    cid, csec, rtok = (os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and csec and rtok):
        print("YouTube secrets abhi set nahi hain -> upload skip. (Video Actions artifact me hai.)")
        return
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=rtok, client_id=cid, client_secret=csec,
                        token_uri="https://oauth2.googleapis.com/token",
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    meta = json.load(open(os.path.join(outdir, "upload.json"), encoding="utf-8"))
    video = sorted(glob.glob(os.path.join(outdir, "*.mp4")))[0]
    body = {"snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                        "categoryId": meta.get("categoryId", "27"), "defaultLanguage": "hi", "defaultAudioLanguage": "hi"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    day = os.path.basename(os.path.normpath(outdir))
    at = publish_time(day, os.environ.get("AUTO_PUBLIC_AT", "").strip())
    if at:                             # YouTube makes it public itself at this time (privacyStatus must stay private)
        body["status"]["publishAt"] = at.isoformat()
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(video, mimetype="video/mp4", chunksize=16 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"upload {int(status.progress() * 100)}%")
    vid = resp["id"]
    # trust what YouTube stored, not what we asked for
    scheduled = resp.get("status", {}).get("publishAt")
    public_at = dt.datetime.fromisoformat(scheduled.replace("Z", "+00:00")).astimezone(IST).strftime("%I:%M %p").lstrip("0") if scheduled else None
    print("Uploaded (private):", f"https://youtu.be/{vid}", "| public at", public_at or "- (not scheduled)")
    thumb = os.path.join(outdir, "thumbnail.jpg")
    if os.path.exists(thumb):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb, mimetype="image/jpeg")).execute()
            print("thumbnail set")
        except Exception as e:   # needs a phone-verified channel
            print("thumbnail skip:", e)
    json.dump({"id": vid, "url": f"https://youtu.be/{vid}", "studio": f"https://studio.youtube.com/video/{vid}/edit",
               "title": meta["title"], "public_at": public_at}, open(os.path.join(outdir, "youtube.json"), "w", encoding="utf-8"), ensure_ascii=False)

if __name__ == "__main__":
    main()
