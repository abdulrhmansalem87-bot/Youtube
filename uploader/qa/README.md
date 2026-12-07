# Frame match confirmations

`uploader/local_publish.py` will not set a publish time until QA confirms that the
frame on YouTube is the frame of the approved render. Uploading and scheduling are
two separate passes for exactly this reason.

One file per video, named `frame_match_<video_id>.json`:

```json
{
  "video_id": "abc123XYZ",
  "verdict": "match",
  "checked_by": "lane-visuals",
  "checked_at": "2026-12-07T22:00:00Z",
  "approved_file": "cashcompass_0800_d8.mp4"
}
```

Rules the script enforces:

- `video_id` in the file must be the video id that was uploaded.
- `verdict` must be exactly `match`. Anything else stops the schedule pass.
- The file must exist before the schedule pass runs; the upload pass prints the
  exact path it expects.

A published video is locked: no pass in this repo changes the status of a video
that is already public, and none of them delete a video.
