"""Publish the next approved saying to Instagram + Facebook Page.

Env: IG_USER_ID, IG_TOKEN, FB_PAGE_ID, FB_PAGE_TOKEN, GITHUB_REPOSITORY (owner/repo)
Optional: DRY_RUN=1 (render only), FORCE_ID=<id>, GRAPH_VERSION (default v27.0)
"""
import csv, os, sys, time, subprocess, datetime, pathlib, zoneinfo
import requests
from render import render

ROOT = pathlib.Path(__file__).parent
CSV = ROOT / "sayings.csv"
V = os.environ.get("GRAPH_VERSION", "v27.0")
DRY = os.environ.get("DRY_RUN") == "1"
BRANCH = os.environ.get("GITHUB_REF_NAME", "main")


def env(k):
    v = os.environ.get(k)
    if not v and not DRY:
        sys.exit(f"missing secret/env: {k}")
    return v


def read_rows():
    with open(CSV, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def write_rows(fields, rows):
    with open(CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def git(*a):
    subprocess.run(["git", *a], check=True, cwd=ROOT)


def pick(rows):
    today = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Dubai")).date().isoformat()
    fid = os.environ.get("FORCE_ID")
    if fid:
        return next(r for r in rows if r["id"] == fid)
    due = [r for r in rows if r["status"].strip() == "approved" and r["publish_date"] <= today]
    return min(due, key=lambda r: (r["publish_date"], int(r["id"]))) if due else None


def check(resp, what):
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text[:300]}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", data)
        # never print tokens
        raise RuntimeError(f"{what} failed: {resp.status_code} {str(err)[:400]}")
    return data


def wait_url(url, tries=24):
    for _ in range(tries):
        if requests.get(url, timeout=30).status_code == 200:
            return
        time.sleep(5)
    raise RuntimeError("image URL not reachable: " + url)


def ig_publish(image_url, caption):
    tok = env("IG_TOKEN")
    host = "graph.instagram.com" if tok.startswith("IG") else "graph.facebook.com"
    uid = env("IG_USER_ID")
    c = check(requests.post(f"https://{host}/{V}/{uid}/media",
                            data=dict(image_url=image_url, caption=caption, access_token=tok), timeout=60),
              "IG create container")
    cid = c["id"]
    for _ in range(20):
        s = check(requests.get(f"https://{host}/{V}/{cid}",
                               params=dict(fields="status_code", access_token=tok), timeout=30), "IG status")
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError("IG container status ERROR")
        time.sleep(3)
    p = check(requests.post(f"https://{host}/{V}/{uid}/media_publish",
                            data=dict(creation_id=cid, access_token=tok), timeout=60), "IG publish")
    return p["id"]


def fb_publish(image_url, caption):
    pid = env("FB_PAGE_ID")
    r = check(requests.post(f"https://graph.facebook.com/{V}/{pid}/photos",
                            data=dict(url=image_url, message=caption, published="true",
                                      access_token=env("FB_PAGE_TOKEN")), timeout=90), "FB photo")
    return r.get("post_id") or r["id"]


def main():
    fields, rows = read_rows()
    row = pick(rows)
    if not row:
        print("nothing due today (no approved row with publish_date <= today)")
        return
    n = int(row["id"])
    rel = f"media/post_{n:02d}.jpg"
    out = ROOT / rel
    out.parent.mkdir(exist_ok=True)
    render(row["text"], row["source"], out, require_fonts=True)
    print("rendered", rel)
    if DRY:
        print("DRY_RUN: not publishing")
        return

    repo = os.environ["GITHUB_REPOSITORY"]
    url = f"https://raw.githubusercontent.com/{repo}/{BRANCH}/{rel}"
    git("add", rel)
    git("commit", "-m", f"media: post {n}")
    git("push", "origin", f"HEAD:{BRANCH}")
    wait_url(url)

    caption = row["caption"].replace("
", "
").replace("
", "
")
    errors = []
    if not row["ig_post_id"]:
        try:
            row["ig_post_id"] = ig_publish(url, caption)
            print("Instagram OK", row["ig_post_id"])
        except Exception as e:
            errors.append(str(e))
    if not row["fb_post_id"]:
        try:
            row["fb_post_id"] = fb_publish(url, caption)
            print("Facebook OK", row["fb_post_id"])
        except Exception as e:
            errors.append(str(e))
    if row["ig_post_id"] and row["fb_post_id"]:
        row["status"] = "published"
    write_rows(fields, rows)
    git("add", "sayings.csv")
    git("commit", "-m", f"status: saying {n} -> {row['status']}")
    git("push", "origin", f"HEAD:{BRANCH}")
    if errors:
        sys.exit("\n".join(errors))


if __name__ == "__main__":
    main()
