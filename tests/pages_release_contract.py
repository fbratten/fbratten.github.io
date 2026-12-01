#!/usr/bin/env python3
"""Check the release seal: one policy on every built page, a full manifest and a byte-exact verify."""
import contextlib
import functools
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import tempfile
import threading
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('release', ROOT / 'scripts/pages_release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

SHA = 'a' * 40
POLICY_META = re.compile(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n?')
# What the default Jekyll theme renders from a Markdown file.
THEMED = ('<!DOCTYPE html>\n<html lang="en-US">\n  <head>\n    <meta charset="UTF-8">\n'
          '    <link rel="stylesheet" href="/assets/css/style.css?v=1">\n  </head>\n  <body>\n'
          '    <h1 id="note">Note</h1>\n'
          '    <script src="https://cdnjs.cloudflare.com/ajax/libs/anchor-js/4.1.0/anchor.min.js" '
          'integrity="sha256-lZaRhKri35AyJSypXXs4o6OPFTbTmUoltBbDCbdzegg=" crossorigin="anonymous"></script>\n'
          '    <script>anchors.add();</script>\n  </body>\n</html>\n')
PAGES = {
    'index.html': '<!doctype html><html><head><title>Home</title></head><body>'
                  '<script>window.ready=true;</script></body></html>',
    'creative/index.html': '<!doctype html><html><head></head><body></body></html>',
    'build-log/note.html': THEMED,
    'harnessing/index.html': (ROOT / 'harnessing/index.html').read_text(encoding='utf-8'),
    'labs/oceanien/index.html': (ROOT / 'labs/oceanien/index.html').read_text(encoding='utf-8'),
}
OTHERS = {'assets/site.js': 'console.log(1)\n', 'build-log/note.md': '# Note\n', 'bilder/blå.txt': 'blå\n'}
EVERY = sorted({**PAGES, **OTHERS})


class Policies(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.found = []
        self.feed(page.read_text(encoding='utf-8'))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('http-equiv') == 'Content-Security-Policy':
            self.found.append({part.split()[0]: part.split()[1:] for part in attrs['content'].split('; ')})


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def build(site):
    for name, text in {**PAGES, **OTHERS}.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(text, encoding='utf-8')


def without_policy(page):
    text, count = POLICY_META.subn('', page.read_text(encoding='utf-8'))
    assert count == 1
    page.write_text(text, encoding='utf-8')


def failing(action, *args, **kwargs):
    """Run a command that must stop with exit status 1 and return what it reported."""
    report = io.StringIO()
    with contextlib.redirect_stderr(report), contextlib.redirect_stdout(io.StringIO()):
        try:
            action(*args, **kwargs)
        except SystemExit as stop:
            assert stop.code == 1
            return report.getvalue()
    raise AssertionError(f'{action.__name__} accepted a tree it must reject')


def refuses(expected, action, *args, **kwargs):
    try:
        action(*args, **kwargs)
    except ValueError as error:
        assert expected in str(error), error
        return
    raise AssertionError(f'{action.__name__} did not refuse: {expected}')


with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)
    site = temp / 'site'
    build(site)
    with contextlib.redirect_stderr(io.StringIO()):
        reference = release.seal_tree(site, SHA)

    # The manifest names every built file. The receipt is not in its own list:
    # the build reference is its digest.
    receipt = json.loads((site / release.RECEIPT).read_bytes())
    assert reference == hashlib.sha256((site / release.RECEIPT).read_bytes()).hexdigest()
    assert receipt['commit'] == SHA
    assert sorted(receipt['files']) == EVERY and release.RECEIPT not in receipt['files']
    for name in EVERY:
        assert receipt['files'][name] == hashlib.sha256((site / name).read_bytes()).hexdigest(), name

    # Every HTML file has exactly one policy, the page rendered from Markdown included.
    policies = {name: Policies(site / name).found for name in PAGES}
    assert all(len(found) == 1 for found in policies.values()), policies
    generated = (site / 'build-log/note.html').read_text(encoding='utf-8')
    assert 'cdnjs' not in generated and 'anchors.add' not in generated
    assert generated.index('Content-Security-Policy') < generated.index('<meta charset')
    assert policies['build-log/note.html'][0]['script-src'] == ["'self'"]
    assert policies['build-log/note.html'][0]['media-src'] == ["'none'"]
    assert len(policies['index.html'][0]['script-src']) == 2
    assert policies['creative/index.html'][0]['media-src'] == ["'self'", 'data:']

    # The two pages that used to carry a second, page-authored policy keep its
    # stricter limits inside their single policy.
    harnessing, oceanien = policies['harnessing/index.html'][0], policies['labs/oceanien/index.html'][0]
    assert harnessing['img-src'] == ['data:'] and harnessing['font-src'] == ["'none'"]
    assert harnessing['connect-src'] == ["'none'"] and harnessing['base-uri'] == ["'none'"]
    assert harnessing['script-src'][0] == "'self'" and len(harnessing['script-src']) > 1
    assert all(source.startswith("'sha256-") for source in harnessing['script-src'][1:])
    assert oceanien['script-src'] == ["'self'"] and oceanien['style-src'] == ["'self'"]
    assert oceanien['img-src'] == ["'self'", 'data:'] and oceanien['font-src'] == ["'self'"]
    assert oceanien['connect-src'] == ["'none'"] and oceanien['media-src'] == ["'none'"]
    for policy in (harnessing, oceanien):
        assert policy['default-src'] == policy['object-src'] == policy['form-action'] == ["'none'"]
        assert policy['script-src-attr'] == policy['frame-src'] == ["'none'"]

    # The normal build passes the pre-deployment check, which also ties the
    # receipt in the tree to the build reference.
    assert release.check_tree(site) == ([], len(PAGES), len(EVERY))
    assert release.check_tree(site, reference) == ([], len(PAGES), len(EVERY))
    assert release.check_tree(site, 'f' * 64)[0] == [
        f'{release.RECEIPT}: differs from build reference {"f" * 64}']

    # A missing policy stops the check and names the exact path.
    broken = temp / 'missing-policy'
    shutil.copytree(site, broken)
    without_policy(broken / 'build-log/note.html')
    assert release.check_tree(broken)[0] == [
        'build-log/note.html: 0 Content-Security-Policy meta elements, expected exactly one',
        'build-log/note.html: differs from the manifest']
    assert 'build-log/note.html: 0 Content-Security-Policy meta elements' in failing(release.check, broken)

    # So do a second policy, a policy that is not first in head and a third-party script.
    broken = temp / 'other-page-faults'
    shutil.copytree(site, broken)
    page = broken / 'index.html'
    page.write_text(page.read_text(encoding='utf-8').replace(
        '<title>', '<meta http-equiv="content-security-policy" content="default-src *"><title>'), encoding='utf-8')
    page = broken / 'creative/index.html'
    meta = POLICY_META.search(page.read_text(encoding='utf-8'))[0]
    without_policy(page)
    page.write_text(page.read_text(encoding='utf-8').replace(
        '</head>', '<title>Late</title>' + meta + '</head>'), encoding='utf-8')
    (broken / 'build-log/note.html').write_text(generated.replace(
        '</body>', '<script src="https://cdn.example/app.js"></script></body>'), encoding='utf-8')
    faults = release.check_tree(broken)[0]
    assert 'index.html: 2 Content-Security-Policy meta elements, expected exactly one' in faults
    assert 'creative/index.html: the Content-Security-Policy meta is not the first element in head' in faults
    assert 'build-log/note.html: third-party script https://cdn.example/app.js' in faults

    # The tree and the manifest must agree in both directions.
    broken = temp / 'manifest-faults'
    shutil.copytree(site, broken)
    (broken / 'assets/site.js').write_text('console.log(2)\n', encoding='utf-8')
    (broken / 'build-log/note.md').unlink()
    (broken / 'late.txt').write_text('late\n', encoding='utf-8')
    assert release.check_tree(broken)[0] == [
        'build-log/note.md: listed in the manifest but missing from the tree',
        'late.txt: in the tree but not in the manifest',
        'assets/site.js: differs from the manifest']
    (broken / release.RECEIPT).unlink()
    assert release.check_tree(broken)[0] == [f'{release.RECEIPT}: missing from the tree']

    # HTML under a suffix the seal does not cover is refused rather than published unsealed.
    broken = temp / 'other-suffix'
    shutil.copytree(site, broken)
    (broken / 'old.htm').write_text(PAGES['index.html'], encoding='utf-8')
    (broken / 'LOUD.HTML').write_text(PAGES['index.html'], encoding='utf-8')
    faults = release.check_tree(broken)[0]
    assert 'old.htm: HTML that the seal does not cover; publish pages as .html' in faults
    assert 'LOUD.HTML: HTML that the seal does not cover; publish pages as .html' in faults

    # Sealing refuses what would leave a page with two policies or a wider one.
    refuses('already carries a Content-Security-Policy meta', release.seal_tree, site, SHA)
    fresh = temp / 'fresh'
    build(fresh)
    refuses('would widen the release policy', release.seal_tree, fresh, SHA,
            {'index.html': {'connect-src': "'self' https://example.org"}})
    refuses('Unknown policy directive', release.policy_for, set(), tighten={'worker-src': "'none'"})
    refuses('names a page that is not in the build', release.seal_tree, fresh, SHA,
            {'removed/index.html': {'connect-src': "'none'"}})

    # A published copy that equals the build verifies in full, with a file count
    # taken from the manifest.
    os.environ['no_proxy'] = os.environ['NO_PROXY'] = '127.0.0.1'
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(temp)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    try:
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            release.verify(reference, origin + 'site', deadline=0)
        assert f'{len(EVERY)} of {len(EVERY)} published files match the build manifest' in report.getvalue()
        assert SHA in report.getvalue() and reference in report.getvalue()

        # Changed and missing files are counted and named.
        published = temp / 'published'
        shutil.copytree(site, published)
        (published / 'assets/site.js').write_text('console.log(2)\n', encoding='utf-8')
        (published / 'bilder/blå.txt').unlink()
        report = failing(release.verify, reference, origin + 'published', deadline=0)
        assert f'{len(EVERY) - 2} of {len(EVERY)} published files match the build manifest' in report
        assert 'assets/site.js: differs from the tested build' in report
        assert 'bilder/blå.txt: missing (HTTP Error 404' in report
        assert report.count('\n  ') == 2

        # A receipt that is not the one the build produced fails before any file is trusted.
        (published / release.RECEIPT).write_text(
            (published / release.RECEIPT).read_text().replace(SHA, 'b' * 40))
        report = failing(release.verify, reference, origin + 'published', deadline=0)
        assert f'{release.RECEIPT}: differs from the tested build' in report
        (published / release.RECEIPT).unlink()
        assert f'{release.RECEIPT}: not retrievable' in failing(release.verify, reference, origin + 'published', deadline=0)
        refuses('must be the SHA-256 that seal printed', release.verify, 'main', origin + 'site', deadline=0)

        # A pass that runs out of time says which files it never fetched.
        release.PASS_LIMIT = 0
        report = failing(release.verify, reference, origin + 'site', deadline=0)
        assert f'0 of {len(EVERY)} published files match the build manifest' in report
        assert report.count(': not fetched before the time limit') == len(EVERY)
    finally:
        server.shutdown()
        server.server_close()

print(f'PASS: one policy on each of {len(PAGES)} built pages including a Markdown-rendered one, tightened pages, '
      f'pre-deployment faults named by path, full manifest of {len(EVERY)} files and byte-exact verify.')
