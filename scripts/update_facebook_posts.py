#!/usr/bin/env python3
"""Refresh the "Latest from Facebook" cards in index.html from the store's Facebook Page.

Run daily by .github/workflows/facebook-posts.yml. Needs FB_PAGE_TOKEN, a Page access
token for Bernard's Quik-Mart with pages_read_engagement. Uses only the standard library.

Photos are saved into images/fb/ so the site never links to Facebook's expiring image URLs.

Local test without a token: FB_SAMPLE=path/to/posts.json python3 scripts/update_facebook_posts.py
(the JSON has the same shape as the Graph API response).
"""

import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
IMG_DIR = ROOT / "images" / "fb"
POST_COUNT = 3
GRAPH_VERSION = os.environ.get("GRAPH_VERSION", "v23.0")
START = re.compile(r"(<!-- FB-POSTS:START[^>]*-->\n)(.*?)(\s*<!-- FB-POSTS:END -->)", re.S)
FIELDS = (
    "id,message,created_time,permalink_url,full_picture,"
    "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)"
)

FB_ICON = (
    '<svg class="fb-mark" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M24 12a12 12 0 1 0-13.9 '
    "11.9v-8.4h-3V12h3V9.4c0-3 1.8-4.7 4.5-4.7 1.3 0 2.7.2 2.7.2v3h-1.5c-1.5 0-2 .9-2 1.9V12h3.4l-.5 3.5h-2.9v8.4A12 "
    '12 0 0 0 24 12z"/></svg>'
)


def fetch_posts():
    sample = os.environ.get("FB_SAMPLE")
    if sample:
        return json.loads(Path(sample).read_text())["data"]
    token = os.environ.get("FB_PAGE_TOKEN")
    if not token:
        sys.exit("FB_PAGE_TOKEN is not set")
    query = urllib.parse.urlencode({"fields": FIELDS, "limit": 10, "access_token": token})
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/me/posts?{query}"
    try:
        with urllib.request.urlopen(url, timeout=30) as res:
            return json.load(res)["data"]
    except urllib.error.HTTPError as err:
        # Facebook explains token and permission problems in the body; show it without the token
        sys.exit(f"Facebook API error {err.code}: {err.read().decode(errors='replace')}")


def pick(posts):
    # Skip empty shares and "updated cover photo" style posts with nothing to show
    keep = [p for p in posts if p.get("message") or p.get("full_picture")]
    return keep[:POST_COUNT]


def save_image(post):
    url = post.get("full_picture")
    if not url:
        return None
    name = re.sub(r"[^0-9_]", "", post["id"]) + ".jpg"
    path = IMG_DIR / name
    if not path.exists():
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=30) as res:
            path.write_bytes(res.read())
    return f"images/fb/{name}"


def count(post, key):
    return ((post.get(key) or {}).get("summary") or {}).get("total_count", 0)


def short(text, limit=220):
    text = re.sub(r"\s+\n", "\n", text.strip())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:!") + "…"


def card(post, img):
    link = html.escape(post.get("permalink_url") or "https://www.facebook.com/311878102005105", quote=True)
    when = datetime.strptime(post["created_time"][:19], "%Y-%m-%dT%H:%M:%S")
    message = post.get("message", "")
    alt = html.escape(short(" ".join(message.split()), 90) or "Photo from Bernard's Quik-Mart", quote=True)
    body = html.escape(short(message)).replace("\n", "<br>")
    media = (
        f'\n          <a class="fb-media" href="{link}" target="_blank" rel="noopener" tabindex="-1">'
        f'<img src="{img}" alt="{alt}" loading="lazy"></a>'
        if img else ""
    )
    text = f"\n            <p>{body}</p>" if body else ""
    likes, comments = count(post, "reactions"), count(post, "comments")
    stats = f"{likes} like{'s' * (likes != 1)} · {comments} comment{'s' * (comments != 1)}"
    return f"""        <article class="fb-card fb-native">{media}
          <div class="fb-body">
            <header>
              <span class="fb-avatar" aria-hidden="true">B</span>
              <span><b>Bernard's Quik-Mart</b><time datetime="{post['created_time'][:10]}">{when:%b} {when.day}, {when.year}</time></span>
              {FB_ICON}
            </header>{text}
            <footer><span>{stats}</span><a href="{link}" target="_blank" rel="noopener">View on Facebook</a></footer>
          </div>
        </article>"""


def main():
    posts = pick(fetch_posts())
    if not posts:
        print("No posts returned; leaving the page as it is")
        return
    cards = [card(p, save_image(p)) for p in posts]

    page = INDEX.read_text()
    match = START.search(page)
    if not match:
        sys.exit("FB-POSTS markers not found in index.html")
    updated = page[: match.start(2)] + "\n".join(cards) + page[match.end(2) :]
    if updated != page:
        INDEX.write_text(updated)
        print(f"Updated {len(cards)} posts")
    else:
        print("Posts unchanged")

    # Drop photos of posts that have rolled off the page
    used = set(re.findall(r'src="images/fb/([^"]+)"', updated))
    for old in IMG_DIR.glob("*.jpg") if IMG_DIR.exists() else []:
        if old.name not in used:
            old.unlink()


if __name__ == "__main__":
    main()
