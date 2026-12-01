"""Seal the built Pages tree, check it before deployment and verify the published release.

seal    Give every HTML file in the built tree the release policy, then write a
        manifest of every other file as pages-release.json. Prints the SHA-256
        of that receipt: the build reference the later steps trust.
check   Fail, naming the path, if any built HTML file lacks exactly one policy,
        loads a third-party script, or if the tree, the manifest and the build
        reference disagree.
verify  Fetch the published receipt, compare it with the build reference, then
        fetch every listed file and compare its bytes.

The receipt cannot list its own digest. It is excluded from its file list and
verified through the build reference instead. A static host offers no listing,
so verify cannot see published files that the manifest does not name.
"""
import argparse
import base64
import hashlib
import http.client
import json
import re
import subprocess
import sys
import time
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

ORIGIN = "https://fbratten.github.io/"
RECEIPT = "pages-release.json"
# Seal covers .html. Other HTML suffixes would be served unsealed, so check refuses them.
UNSEALED_HTML = {".htm", ".xhtml"}
# A truncated response is not an OSError.
FETCH_ERRORS = (OSError, http.client.HTTPException)
# One pass over the published files may not outlast this many seconds.
PASS_LIMIT = 600

# Pages that keep a stricter policy than the common one. A value may only drop
# sources from the common directive; policy_for refuses anything else.
PAGE_TIGHTENING = {
    "harnessing/index.html": {
        "img-src": "data:", "font-src": "'none'", "connect-src": "'none'"},
    "labs/oceanien/index.html": {
        "style-src": "'self'", "img-src": "'self' data:", "font-src": "'self'",
        "connect-src": "'none'"},
}

# The default Jekyll theme ends every page it renders from Markdown with this
# pair. The release policy admits no third-party script, so the pair is removed
# rather than left to fail in the browser.
THEME_SCRIPTS = re.compile(
    r'[ \t]*<script src="https://cdnjs\.cloudflare\.com/ajax/libs/anchor-js/[^"]*"[^>]*></script>\s*'
    r'<script>anchors\.add\(\);</script>\n?')


class Page(HTMLParser):
    """Collect what the policy and the pre-deployment check need from one page."""

    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.inline = False
        self.in_head = False
        self.hashes = set()
        self.policies = []
        self.head_first = None
        self.foreign_scripts = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
            return
        policy = tag == "meta" and (attrs.get("http-equiv") or "").lower() == "content-security-policy"
        if self.in_head and self.head_first is None:
            self.head_first = "policy" if policy else tag
        if policy:
            self.policies.append(attrs.get("content") or "")
        if tag == "script":
            self.inline = "src" not in attrs and attrs.get("type", "") in {
                "", "module", "text/javascript", "application/javascript", "importmap"
            }
            host = urlsplit(attrs.get("src") or "").netloc
            if host and host != urlsplit(ORIGIN).netloc:
                self.foreign_scripts.append(attrs["src"])

    def handle_endtag(self, tag):
        if tag == "script":
            self.inline = False
        elif tag == "head":
            self.in_head = False

    def handle_data(self, data):
        if self.inline:
            digest = hashlib.sha256(data.encode()).digest()
            self.hashes.add("'sha256-" + base64.b64encode(digest).decode() + "'")


def policy_for(hashes, *, creative=False, tighten=None):
    directives = {
        "default-src": "'none'",
        "script-src": " ".join(["'self'", *sorted(hashes)]),
        "script-src-attr": "'none'",
        "style-src": "'self' 'unsafe-inline'",
        "img-src": "'self' data: blob: https://adaptivearts.ai https://rqparchqgvrfvbumvccl.supabase.co",
        "font-src": "'self' data:",
        "connect-src": "'self'",
        # Only Music & Film opts into media. Source audio stays same-origin;
        # the preserved review preview still uses its original data: WAV.
        "media-src": "'self' data:" if creative else "'none'",
        "frame-src": "https://www.youtube-nocookie.com https://suno.com" if creative else "'none'",
        "object-src": "'none'", "base-uri": "'none'", "form-action": "'none'",
    }
    for name, value in (tighten or {}).items():
        if name not in directives:
            raise ValueError(f"Unknown policy directive {name}")
        if value != "'none'" and not set(value.split()) <= set(directives[name].split()):
            raise ValueError(f"{name} {value} would widen the release policy")
        directives[name] = value
    return "; ".join(f"{name} {value}" for name, value in directives.items())


def add_policy(page, *, creative=False, tighten=None):
    html = page.read_text(encoding="utf-8")
    facts = Page(html)
    if facts.policies:
        raise ValueError(f"{page} already carries a Content-Security-Policy meta; "
                         "declare page-specific limits in PAGE_TIGHTENING")
    policy = policy_for(facts.hashes, creative=creative, tighten=tighten)
    meta = '<meta http-equiv="Content-Security-Policy" content="' + escape(policy, quote=True) + '">'
    result, count = re.subn(r'(<head(?:\s[^>]*)?>)', lambda m: m[0] + '\n' + meta,
                            html, count=1, flags=re.I)
    if count != 1:
        raise ValueError(f"Missing head in {page}")
    page.write_text(result, encoding="utf-8")


def git(*args):
    return subprocess.check_output(["git", *args]).decode().splitlines()


def files_in(output):
    return {path.relative_to(output).as_posix(): path
            for path in output.rglob("*") if path.is_file()}


def digest_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_tree(output, sha, tightening=PAGE_TIGHTENING):
    files = files_in(output)
    for name in tightening:
        if name not in files:
            raise ValueError(f"PAGE_TIGHTENING names a page that is not in the build: {name}")
    pages = sorted(name for name in files if name.endswith(".html"))
    themed = 0
    for name in pages:
        page = files[name]
        html, removed = THEME_SCRIPTS.subn("", page.read_text(encoding="utf-8"))
        if removed:
            page.write_text(html, encoding="utf-8")
            themed += 1
        add_policy(page, creative=name.split("/")[0] == "creative", tighten=tightening.get(name))
    manifest = {name: digest_of(files[name]) for name in sorted(files) if name != RECEIPT}
    receipt = (json.dumps({"commit": sha, "files": manifest}, separators=(",", ":")) + "\n").encode()
    (output / RECEIPT).write_bytes(receipt)
    print(f"Sealed {len(pages)} HTML files ({themed} rendered by the theme); "
          f"the manifest lists {len(manifest)} files.", file=sys.stderr)
    return hashlib.sha256(receipt).hexdigest()


def seal(output, sha):
    if git("rev-parse", "HEAD") != [sha]:
        raise ValueError("Checkout does not match the release SHA")
    return seal_tree(output, sha)


def check_tree(output, reference=None):
    files = files_in(output)
    pages = sorted(name for name in files if name.endswith(".html"))
    problems = [f"{name}: HTML that the seal does not cover; publish pages as .html"
                for name in sorted(files)
                if Path(name).suffix.lower() in UNSEALED_HTML | {".html"} and not name.endswith(".html")]
    for name in pages:
        facts = Page(files[name].read_text(encoding="utf-8"))
        if len(facts.policies) != 1:
            problems.append(f"{name}: {len(facts.policies)} Content-Security-Policy meta elements, expected exactly one")
        elif facts.head_first != "policy":
            problems.append(f"{name}: the Content-Security-Policy meta is not the first element in head")
        for source in facts.foreign_scripts:
            problems.append(f"{name}: third-party script {source}")
    if RECEIPT not in files:
        return problems + [f"{RECEIPT}: missing from the tree"], len(pages), 0
    if reference and digest_of(files[RECEIPT]) != reference:
        problems.append(f"{RECEIPT}: differs from build reference {reference}")
    listed = json.loads(files[RECEIPT].read_bytes())["files"]
    built = {name for name in files if name != RECEIPT}
    for name in sorted(listed.keys() - built):
        problems.append(f"{name}: listed in the manifest but missing from the tree")
    for name in sorted(built - listed.keys()):
        problems.append(f"{name}: in the tree but not in the manifest")
    for name in sorted(built & listed.keys()):
        if digest_of(files[name]) != listed[name]:
            problems.append(f"{name}: differs from the manifest")
    return problems, len(pages), len(listed)


def check(output, reference=None):
    problems, pages, listed = check_tree(output, reference)
    if problems:
        print("Release check failed:", file=sys.stderr)
        for problem in problems:
            print("  " + problem, file=sys.stderr)
        raise SystemExit(1)
    print(f"Checked {pages} HTML files, each with exactly one policy, and {listed} manifest files.")


def fetch(origin, path, release):
    url = origin + quote(path) + "?release=" + release
    with urlopen(Request(url, headers={"Cache-Control": "no-cache"}), timeout=15) as response:
        return response.read()


def compare(reference, origin, stop):
    """Return the commit, the number of listed files and one line per file that does not match."""
    try:
        published = fetch(origin, RECEIPT, reference)
    except FETCH_ERRORS as error:
        return None, 0, [f"{RECEIPT}: not retrievable ({error})"]
    found = hashlib.sha256(published).hexdigest()
    if found != reference:
        return None, 0, [f"{RECEIPT}: differs from the tested build (published {found})"]
    receipt = json.loads(published)
    problems = []
    for name, digest in receipt["files"].items():
        if time.monotonic() >= stop:
            problems.append(f"{name}: not fetched before the time limit")
            continue
        try:
            body = fetch(origin, name, receipt["commit"])
        except FETCH_ERRORS as error:
            problems.append(f"{name}: missing ({error})")
            continue
        if hashlib.sha256(body).hexdigest() != digest:
            problems.append(f"{name}: differs from the tested build")
    return receipt["commit"], len(receipt["files"]), problems


def verify(reference, origin=ORIGIN, deadline=600, pause=10):
    if not re.fullmatch(r"[0-9a-f]{64}", reference):
        raise ValueError("The build reference must be the SHA-256 that seal printed")
    origin = origin.rstrip("/") + "/"
    stop = time.monotonic() + deadline
    while True:
        commit, total, problems = compare(reference, origin, time.monotonic() + PASS_LIMIT)
        if not problems:
            print(f"Verified {commit}: {total} of {total} published files match the build manifest, "
                  f"and the receipt matches build reference {reference}.")
            return
        if total:
            summary = f"{total - len(problems)} of {total} published files match the build manifest"
        else:
            summary = problems.pop()
        if time.monotonic() >= stop:
            print(f"Published release does not match the tested build: {summary}.", file=sys.stderr)
            for problem in problems:
                print("  " + problem, file=sys.stderr)
            raise SystemExit(1)
        print(f"Waiting for release propagation: {summary}", flush=True)
        time.sleep(pause)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cmd = parser.add_subparsers(dest="command", required=True)
    build = cmd.add_parser("seal")
    build.add_argument("output", type=Path)
    build.add_argument("sha")
    tree = cmd.add_parser("check")
    tree.add_argument("output", type=Path)
    tree.add_argument("--reference")
    live = cmd.add_parser("verify")
    live.add_argument("reference")
    live.add_argument("--origin", default=ORIGIN)
    live.add_argument("--deadline", type=int, default=600)
    args = parser.parse_args()
    if args.command == "seal":
        print(seal(args.output, args.sha))
    elif args.command == "check":
        check(args.output, args.reference)
    else:
        verify(args.reference, args.origin, args.deadline)
