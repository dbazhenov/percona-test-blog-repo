#!/usr/bin/env python3
"""Publish posts from the built feed to WordPress through the REST API.

No WordPress plugin is needed. Run `make -C tools build` first.

Environment:
  WP_URL            https://example.com (site root, no /wp-json)
  WP_USER           WordPress user that owns the application password
  WP_APP_PASSWORD   application password (Users > Profile > Application Passwords)
  WP_DEFAULT_AUTHOR WordPress user id used when an author is not found (optional)
  WP_STATUS         publish (default) or draft: status for new posts
  WP_CREATE_AUTHORS 1 (default) creates missing authors (needs an administrator); 0 uses WP_DEFAULT_AUTHOR
  WP_AUTHOR_MAP     optional lines "slug=user-id" linking git authors to existing WordPress users
  POST_IDS          comma-separated post ids to sync; empty means every post in the feed
  DRY_RUN           1 (default) prints what would change; 0 writes to WordPress

Rules:
  - A post is matched by slug. Only posts that carry the git-sync marker are
    ever changed; an archive post with the same slug is reported, never touched.
  - The marker stores a hash of what the script last wrote. If the title,
    excerpt or body in WordPress no longer matches it, someone edited the post
    in WordPress, so the post is skipped (marketing edits are never overwritten).
  - draft: true in git moves a synced, unedited post to draft.
  - Categories must already exist in WordPress. Missing tags are created.
  - Images are uploaded to the Media Library once and linked from the body.
  - Every git author gets a WordPress profile (name, bio, one link, photo);
    the first author becomes the post author. A staff author is matched by
    first.last@percona.com before a new user is created.
  - The body is wrapped in a Custom HTML block so the block editor keeps it.
"""
import secrets
import base64
import hashlib
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "tools" / "public"
MARKER_RE = re.compile(r"<!-- git-sync:id=([^;]+);hash=([0-9a-f]{12}) -->\n?")
BLOCK_OPEN, BLOCK_CLOSE = "<!-- wp:html -->\n", "\n<!-- /wp:html -->"

WP_URL = os.environ.get("WP_URL", "").rstrip("/")
DRY = os.environ.get("DRY_RUN", "1") != "0"
STATUS_NEW = os.environ.get("WP_STATUS", "publish")
DEFAULT_AUTHOR = int(os.environ.get("WP_DEFAULT_AUTHOR") or 0)
CREATE_AUTHORS = os.environ.get("WP_CREATE_AUTHORS", "1") != "0"
AUTHOR_MAP = dict(
    (k.strip(), int(v)) for k, v in
    (line.split("=", 1) for line in os.environ.get("WP_AUTHOR_MAP", "").splitlines()
     if "=" in line and not line.strip().startswith("#"))
)
AUTH = "Basic " + base64.b64encode(
    f"{os.environ.get('WP_USER', '')}:{os.environ.get('WP_APP_PASSWORD', '')}".encode()
).decode()


class WPError(Exception):
    pass


def api(method, path, body=None, params=None, raw=None, headers=None):
    url = f"{WP_URL}/wp-json/wp/v2/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", AUTH)
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw_body = r.read()
            try:
                return json.loads(raw_body or b"null")
            except json.JSONDecodeError:
                snippet = re.sub(r"\s+", " ", raw_body[:400].decode(errors="replace"))
                raise WPError(f"{method} {path}: HTTP {r.status} {r.headers.get('Content-Type')} from {r.geturl()} is not JSON: {snippet}")
    except urllib.error.HTTPError as e:
        raise WPError(f"{method} {path}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")


def fingerprint(title, excerpt, content):
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip()
    return hashlib.sha256("\x1f".join(map(norm, (title, excerpt, content))).encode()).hexdigest()[:12]


def split_body(raw):
    """Return (git id, hash, body) from a post we wrote, or None for any other post."""
    m = MARKER_RE.search(raw)
    if not m or raw[:m.start()].strip() not in ("", BLOCK_OPEN.strip()):
        return None
    body = raw[m.end():]
    if body.endswith(BLOCK_CLOSE):
        body = body[: -len(BLOCK_CLOSE)]
    return m.group(1), m.group(2), body


def wrap_body(pid, h, html):
    return f"{BLOCK_OPEN}<!-- git-sync:id={pid};hash={h} -->\n{html}{BLOCK_CLOSE}"


def plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def slug_of(post_id):
    return re.sub(r"^\d{4}-\d{2}-\d{2}-", "", post_id)


class Lookup:
    def __init__(self):
        self.notes = []
        self.categories = {c["name"]: c["id"] for c in api("GET", "categories", params={"per_page": 100, "_fields": "id,name"})}
        self.tags, self.users, self.media = {}, {}, {}
        args = api("OPTIONS", "users").get("endpoints", [{}])
        self.avatar_field = any("simple_local_avatar" in e.get("args", {}) for e in args)

    def tag(self, name):
        if name not in self.tags:
            found = [t for t in api("GET", "tags", params={"search": name, "_fields": "id,name"}) if t["name"].lower() == name.lower()]
            if found:
                self.tags[name] = found[0]["id"]
            elif DRY:
                self.tags[name] = 0
            else:
                self.tags[name] = api("POST", "tags", {"name": name})["id"]
        return self.tags[name]

    def user(self, author):
        """Find or create the WordPress user for a git author and refresh the profile."""
        slug = author.get("slug", "")
        if slug in self.users:
            return self.users[slug]
        uid, note = AUTHOR_MAP.get(slug, 0), ""
        if not uid:
            hits = api("GET", "users", params={"slug": slug, "context": "edit", "_fields": "id"})
            uid = hits[0]["id"] if hits else 0
        if not uid and author.get("type") == "staff":
            email = slug.replace("-", ".") + "@percona.com"
            hits = [u for u in api("GET", "users", params={"search": email, "context": "edit", "_fields": "id,email"})
                    if u.get("email", "").lower() == email]
            uid = hits[0]["id"] if hits else 0
        name = author.get("name") or slug
        first, _, last = name.partition(" ")
        profile = {"name": name, "first_name": first, "last_name": last, "nickname": name}
        if plain(author.get("bio")):
            profile["description"] = plain(author["bio"])
        link = author.get("github") or author.get("linkedin")
        if link:
            profile["url"] = link
        if not uid:
            if not CREATE_AUTHORS:
                self.users[slug] = 0
                return 0
            if DRY:
                self.users[slug] = -1
                return -1
            uid = api("POST", "users", dict(profile, username=slug, slug=slug, roles=["author"],
                                            email=f"blog-author.{slug}@users.percona.invalid",
                                            password=secrets.token_urlsafe(24)))["id"]
            note = "created"
        if not DRY:
            if author.get("image") and self.avatar_field:
                try:
                    media_id = self.upload(f"author-{slug}", author["image"])[0]
                    # Simple Local Avatars only accepts an image uploaded by that user.
                    api("POST", f"media/{media_id}", {"author": uid})
                    profile["simple_local_avatar"] = {"media_id": media_id}
                except WPError:
                    pass
            api("POST", f"users/{uid}", profile)
        self.users[slug] = uid
        self.notes.append(f"author {slug} {note or 'updated'} (user {uid})")
        return uid

    def upload(self, post_id, web_path):
        if web_path in self.media:
            return self.media[web_path]
        local = PUBLIC / web_path.lstrip("/")
        if not local.is_file():
            raise WPError(f"image {web_path} not found in tools/public")
        name = f"{post_id}-{local.name}"
        media_slug = re.sub(r"[^a-z0-9-]", "-", Path(name).stem.lower())
        hits = api("GET", "media", params={"slug": media_slug, "_fields": "id,source_url"})
        if hits:
            result = hits[0]
        elif DRY:
            result = {"id": 0, "source_url": f"(upload {name})"}
        else:
            ctype = mimetypes.guess_type(local.name)[0] or "application/octet-stream"
            result = api("POST", "media", raw=local.read_bytes(), headers={
                "Content-Type": ctype, "Content-Disposition": f'attachment; filename="{name}"'})
        self.media[web_path] = (result["id"], result["source_url"])
        return self.media[web_path]


def find_existing(slug):
    # Find the id through the list, then read the single post: some plugins
    # (Crayon on goat) rewrite code blocks with random tokens in list responses,
    # which would make every post look edited in WordPress.
    hits = api("GET", "posts", params={"slug": slug, "status": "any", "_fields": "id"})
    if not hits:
        return None
    return api("GET", f"posts/{hits[0]['id']}", params={"context": "edit",
                                                     "_fields": "id,status,title,excerpt,content,link"})


def sync(post, lk):
    pid = post["id"]
    slug = post.get("slug") or slug_of(pid)
    existing = find_existing(slug)
    marker = split_body(existing["content"]["raw"]) if existing else None

    if existing and not marker:
        return "error", f"slug '{slug}' belongs to a WordPress post not created from git (id {existing['id']}); left untouched"
    if existing:
        git_id, old_hash, body_now = marker
        if git_id != pid:
            return "error", f"slug '{slug}' is synced from another git id ({git_id})"
        if fingerprint(existing["title"]["raw"], existing["excerpt"]["raw"], body_now) != old_hash:
            return "skipped", f"edited in WordPress (post {existing['id']}); git changes not applied"

    if post.get("status") == "draft":
        if not existing:
            return "skipped", "draft in git, not in WordPress"
        if existing["status"] == "draft":
            return "unchanged", "already draft"
        if not DRY:
            api("POST", f"posts/{existing['id']}", {"status": "draft"})
        return "unpublished", f"post {existing['id']} moved to draft"

    html = post["html"]
    for src in sorted(set(re.findall(r'src="(/[^"]+)"', html))):
        _, url = lk.upload(pid, src)
        html = html.replace(f'src="{src}"', f'src="{url}"')
    featured = lk.upload(pid, post["image"])[0] if post.get("image") else 0

    notes = []
    cats = []
    for c in post["categories"]:
        if c in lk.categories:
            cats.append(lk.categories[c])
        else:
            notes.append(f"category '{c}' missing in WordPress")
    tags = [lk.tag(t) for t in post.get("tags", [])]
    lk.notes = []
    user_ids = [lk.user(a) for a in post.get("authors", [])]
    notes += lk.notes
    author = user_ids[0] if user_ids and user_ids[0] != 0 else 0  # -1: would be created (dry run)
    if not author:
        if not DEFAULT_AUTHOR:
            return "error", f"author '{post['authors'][0]['slug']}' not found and WP_DEFAULT_AUTHOR not set"
        author = DEFAULT_AUTHOR
        notes.append(f"author '{post['authors'][0]['slug']}' not found, used default author")

    h = fingerprint(post["title"], post["excerpt"], html)
    payload = {
        "title": post["title"],
        "excerpt": post["excerpt"],
        "content": wrap_body(pid, h, html),
        "slug": slug,
        "categories": cats,
        "tags": [t for t in tags if t],
        "author": author,
    }
    if featured:
        payload["featured_media"] = featured

    if existing:
        if old_hash == h and existing["status"] != "draft":
            return "unchanged", f"post {existing['id']}"
        if existing["status"] == "draft":
            payload["status"] = STATUS_NEW
        if not DRY:
            api("POST", f"posts/{existing['id']}", payload)
        return "updated", f"post {existing['id']}" + ("; " + "; ".join(notes) if notes else "")

    payload["status"] = STATUS_NEW
    if DRY:
        return "created", "(dry run)" + ("; " + "; ".join(notes) if notes else "")
    created = api("POST", "posts", payload)
    return "created", f"post {created['id']} {created['link']}" + ("; " + "; ".join(notes) if notes else "")


def main():
    if not WP_URL:
        sys.exit("WP_URL is not set")
    feed = json.loads((PUBLIC / "wordpress.json").read_text())
    wanted = {i.strip() for i in os.environ.get("POST_IDS", "").split(",") if i.strip()}
    posts = [p for p in feed["posts"] if not wanted or p["id"] in wanted]
    if wanted - {p["id"] for p in posts}:
        print("not in feed:", ", ".join(sorted(wanted - {p["id"] for p in posts})))
    print(f"{'DRY RUN' if DRY else 'LIVE'}: {len(posts)} post(s) -> {WP_URL}")
    try:
        lk = Lookup()
    except WPError as e:
        sys.exit(f"cannot read WordPress: {e}")
    failed = False
    for p in posts:
        try:
            result, detail = sync(p, lk)
        except WPError as e:
            result, detail = "error", str(e)
        failed |= result == "error"
        print(f"{result:<11} {p['id']}: {detail}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
