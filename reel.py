"""Build a 9:16 Reel (calm zoom + text fade-in + generated music) and publish it.

Env: IG_USER_ID, IG_TOKEN, FB_PAGE_ID, FB_PAGE_TOKEN, GITHUB_REPOSITORY
Optional: DRY_RUN=1, FORCE_ID=<id>, GRAPH_VERSION
"""
import csv, os, sys, time, subprocess, datetime, pathlib, tempfile, zoneinfo
import requests
from PIL import Image
import music
from render import render_image
import post as P  # reuse helpers (env, check, git, csv io)

ROOT = pathlib.Path(__file__).parent
V = P.V
DRY = P.DRY
DUR = 11


def build_video(text, source, out_mp4, require_fonts=True):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        for name, bare in (("bare", True), ("text", False)):
            im = render_image(text, source, require_fonts, bare=bare)
            canvas = Image.new("RGB", (1080, 1920), (16, 16, 16))
            canvas.paste(im, (0, 285))
            canvas.save(d / f"{name}.png")
        music.make(d / "music.wav", DUR)
        vf = (
            "[1:v]format=yuva420p,fade=t=in:st=1.2:d=1.8:alpha=1[t];"
            "[0:v][t]overlay=format=auto,format=yuv420p,scale=1620:2880,"
            "zoompan=z='1+0.00045*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,"
            f"fade=t=in:st=0:d=0.8,fade=t=out:st={DUR-1}:d=1[v]"
        )
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-framerate", "30", "-loop", "1", "-t", str(DUR), "-i", str(d / "bare.png"),
               "-framerate", "30", "-loop", "1", "-t", str(DUR), "-i", str(d / "text.png"),
               "-i", str(d / "music.wav"),
               "-filter_complex", vf, "-map", "[v]", "-map", "2:a",
               "-af", f"afade=t=in:d=1,afade=t=out:st={DUR-1.5}:d=1.5",
               "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-t", str(DUR), "-movflags", "+faststart", str(out_mp4)]
        subprocess.run(cmd, check=True)
    return out_mp4


def ig_reel(video_url, caption):
    tok = P.env("IG_TOKEN")
    host = "graph.instagram.com" if tok.startswith("IG") else "graph.facebook.com"
    uid = P.env("IG_USER_ID")
    c = P.check(requests.post(f"https://{host}/{V}/{uid}/media",
                              data=dict(media_type="REELS", video_url=video_url, caption=caption,
                                        share_to_feed="false", access_token=tok), timeout=90),
                "IG reel container")
    cid = c["id"]
    for _ in range(60):  # up to ~5 min
        s = P.check(requests.get(f"https://{host}/{V}/{cid}",
                                 params=dict(fields="status_code", access_token=tok), timeout=30), "IG reel status")
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError("IG reel container status " + s["status_code"])
        time.sleep(5)
    else:
        raise RuntimeError("IG reel processing timeout")
    p = P.check(requests.post(f"https://{host}/{V}/{uid}/media_publish",
                              data=dict(creation_id=cid, access_token=tok), timeout=60), "IG reel publish")
    return p["id"]


def fb_reel(video_url, caption):
    pid, tok = P.env("FB_PAGE_ID"), P.env("FB_PAGE_TOKEN")
    base = f"https://graph.facebook.com/{V}/{pid}/video_reels"
    try:
        st = P.check(requests.post(base, data=dict(upload_phase="start", access_token=tok), timeout=60), "FB reel start")
        vid = st["video_id"]
        up = requests.post(st["upload_url"], headers={"Authorization": f"OAuth {tok}", "file_url": video_url}, timeout=180)
        P.check(up, "FB reel upload")
        fin = P.check(requests.post(base, data=dict(upload_phase="finish", video_id=vid, video_state="PUBLISHED",
                                                    description=caption, access_token=tok), timeout=90), "FB reel finish")
        return vid
    except Exception as e:
        print("FB reels API failed, falling back to /videos:", str(e)[:300])
        r = P.check(requests.post(f"https://graph.facebook.com/{V}/{pid}/videos",
                                  data=dict(file_url=video_url, description=caption, access_token=tok), timeout=300),
                    "FB video")
        return r["id"]


def pick(rows):
    today = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Dubai")).date().isoformat()
    fid = os.environ.get("FORCE_ID")
    if fid:
        return next(r for r in rows if r["id"] == fid)
    due = [r for r in rows if r["status"].strip() == "published" and r["publish_date"] <= today
           and not r.get("reel_ig_id") and not r.get("reel_fb_id")]
    return min(due, key=lambda r: (r["publish_date"], int(r["id"]))) if due else None


def main():
    fields, rows = P.read_rows()
    for extra in ("reel_ig_id", "reel_fb_id"):
        if extra not in fields:
            fields.append(extra)
    for r in rows:
        for extra in ("reel_ig_id", "reel_fb_id"):
            r.setdefault(extra, "")
    row = pick(rows)
    if not row:
        print("no reel due (needs a published image post without a reel)")
        return
    n = int(row["id"])
    rel = f"media/reel_{n:02d}.mp4"
    out = ROOT / rel
    out.parent.mkdir(exist_ok=True)
    build_video(row["text"], row["source"], out, require_fonts=True)
    print("built", rel, out.stat().st_size, "bytes")
    if DRY:
        print("DRY_RUN: not publishing")
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    url = f"https://raw.githubusercontent.com/{repo}/{P.BRANCH}/{rel}"
    P.git("add", rel)
    P.git("commit", "-m", f"media: reel {n}")
    P.git("pull", "--rebase", "origin", P.BRANCH)
    P.git("push", "origin", f"HEAD:{P.BRANCH}")
    P.wait_url(url)
    caption = chr(10).join(row["caption"].splitlines())
    errors = []
    if not row["reel_ig_id"]:
        try:
            row["reel_ig_id"] = ig_reel(url, caption); print("Instagram Reel OK", row["reel_ig_id"])
        except Exception as e:
            errors.append(str(e))
    if not row["reel_fb_id"]:
        try:
            row["reel_fb_id"] = fb_reel(url, caption); print("Facebook Reel OK", row["reel_fb_id"])
        except Exception as e:
            errors.append(str(e))
    P.write_rows(fields, rows)
    P.git("add", "sayings.csv")
    P.git("commit", "-m", f"status: reel {n}")
    P.git("pull", "--rebase", "origin", P.BRANCH)
    P.git("push", "origin", f"HEAD:{P.BRANCH}")
    if errors:
        sys.exit("\n".join(errors))


if __name__ == "__main__":
    main()
