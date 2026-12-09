#!/usr/bin/env python3
import argparse, collections, concurrent.futures as cf, glob, json, os, re, sys, urllib.error, urllib.request
from urllib.parse import urlsplit
import linkgate as lg

URL = re.compile(r"https?://[^\s\"'<>`\\]+")
END = r"(?![^\s\"'<>`\\])"
PATH_KEY = r'("(?:doc|dbx|p)":\s*")'
NOT_LINKS = re.compile(r"=$|[${]|//(schemas\.|www\.w3\.org|purl\.org|i\.ytimg\.com|gc\.zgo\.at|\w+\.goatcounter\.com)"
                       r"|databricks-reference-architecture")
HAND_DOCS = ("ldp", "ingestion", "protocols", "apps", "governance")
LOCALE = re.compile(r"[a-z]{2}(-[a-z]{2,4})?")
BASE = {c: urlsplit(h).path for c, h in lg.DOC_HOSTS.items()}
DOCS = tuple(lg.DOC_HOSTS.values())
HEADERS = {"User-Agent": lg.UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
LABEL = {"moved": "moved", "gone": "gone", "review": "needs a look"}


def read(f):
    with open(f, encoding="utf-8") as fh:
        return fh.read()


def sources(root=lg.ROOT):
    app = os.path.join(root, "app")
    return ([os.path.join(app, "resources", n) for n in ("links.json", "accelerators.json", "platform_docs.json")]
            + [os.path.join(app, "index.html")] + sorted(glob.glob(os.path.join(app, "architectures", "*.yaml"))))


def doc_url(cloud, path):
    return lg.DOC_HOSTS[cloud] + str(path).lstrip("/")


def inventory(root=lg.ROOT):
    links_f, accel_f, docs_f, html_f, *yamls = sources(root)
    urls, paths = {}, {}

    def add(u, place, shown=False):
        if isinstance(u, str) and u.startswith("http"):
            urls.setdefault(u, []).append((place, shown or bool(lg.DATABRICKS_URL.match(u))))

    def add_path(p, clouds, place):
        on, places = paths.setdefault(p, (set(), []))
        on.update(clouds)
        places.append(place)

    links = json.loads(read(links_f))
    home = {}
    for c in lg.DOC_HOSTS:
        for n in json.loads(read(os.path.join(root, "app", "resources", "logos", c + ".json")))["tiles"]:
            home.setdefault(n, set()).add(c)
    linked = {n for L in links.values() if isinstance(L, dict) for n in L.get("seealso") or []}
    for name, L in links.items():
        if not isinstance(L, dict):
            continue
        doc_on = set(L.get("docClouds") or lg.DOC_HOSTS) if L.get("doc") else set()
        if doc_on:
            add_path(L["doc"], doc_on, "links.json[%s].doc" % name)
        if L.get("dbx"):
            reach = set(lg.DOC_HOSTS) - doc_on if name in linked else set()
            add_path(L["dbx"], home.get(name, set(lg.DOC_HOSTS)) | reach, "links.json[%s].dbx" % name)
        for k in ("site", "blog", "url"):
            add(L.get(k), "links.json[%s].%s" % (name, k))
        for pair in L.get("also") or []:
            add(pair[-1], "links.json[%s].also" % name)
    for name, a in json.loads(read(accel_f)).items():
        add(a.get("u"), "accelerators.json[%s]" % name)
    docs = json.loads(read(docs_f))
    for sec in HAND_DOCS:
        for e in docs.get(sec) or []:
            add_path(e["p"], lg.DOC_HOSTS, "platform_docs.json[%s] %s" % (sec, e["n"]))
    for e in docs.get("academy_gov") or []:
        add(e.get("u"), "platform_docs.json[academy_gov] %s" % e.get("t"))
    for f in [html_f] + yamls:
        for i, line in enumerate(read(f).split("\n"), 1):
            for u in URL.findall(line):
                if not NOT_LINKS.search(u):
                    add(u, "%s:%d" % (os.path.relpath(f, root), i), f == html_f or "spec_url:" in line)
    return urls, paths


def trace(u):
    hops = []

    class Follow(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            hops.append(code)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    code, final = 0, u
    for method in ("HEAD", "GET"):
        del hops[:]
        try:
            req = urllib.request.Request(u.split("#")[0], method=method, headers=HEADERS)
            with urllib.request.build_opener(Follow).open(req, timeout=25) as r:
                return r.status, r.geturl(), list(hops)
        except urllib.error.HTTPError as e:
            code, final = e.code, e.url or u
        except Exception:
            code, final = 0, u
    return code, final, list(hops)


def where(u):
    s = urlsplit(u)
    segs = [re.sub(r"\.html?$", "", x) for x in s.path.lower().split("/") if x]
    return re.sub(r"^www\.", "", s.hostname or ""), segs[1:] if segs and LOCALE.fullmatch(segs[0]) else segs


def judge(u, code, final, hops, curated=False):
    if code in (404, 410):
        return "gone", "HTTP %d" % code
    if not 200 <= code < 300:
        return "unknown", "HTTP %d" % code if code else "no answer"
    (was, old), (now, new) = where(u), where(final)
    if was != now:
        return "review", "now on another site"
    if new[:len(old)] == old:
        return "ok", ""
    if old[:len(new)] == new:
        return "gone", "redirects to a parent page"
    if set(hops) - {301, 308}:
        return "ok", ""
    same_page = curated or old[-1] == new[-1] or (len(old) > 1 and old[:-1] == new[:-1])
    if same_page and urlsplit(u).query == urlsplit(final).query and URL.fullmatch(final):
        return "moved", ""
    return "review", "lands on a different page"


def look(u):
    code, final, hops = trace(u)
    return judge(u, code, final, hops, u.startswith(DOCS)) + (final,)


def check(targets):
    targets = sorted(targets)
    with cf.ThreadPoolExecutor(24) as ex:
        return dict(zip(targets, ex.map(look, targets)))


def moved_to(path, clouds, seen):
    return {urlsplit(seen[doc_url(c, path)][2]).path.split(BASE[c], 1)[-1]
            for c in clouds if seen[doc_url(c, path)][0] == "moved"}


def path_verdict(path, clouds, new, seen):
    got = {c: seen[doc_url(c, path)] for c in sorted(clouds)}
    for v in ("gone", "review"):
        on = [c for c in got if got[c][0] == v]
        if on:
            return v, "%s on %s" % (got[on[0]][1], ", ".join(on)), None
    if len(new) > 1:
        return "review", "clouds disagree on the new path: " + ", ".join(sorted(new)), None
    for to in new:
        off = [c for c in got if seen[doc_url(c, to)][0] != "ok"]
        return ("review", "new path %s not confirmed on %s" % (to, ", ".join(off)), None) if off else ("moved", "", to)
    on = [c for c in got if got[c][0] == "unknown"]
    return ("unknown", got[on[0]][1], None) if on else ("ok", "", None)


def swap(text, old, new):
    pattern = re.escape(old) + END if old.startswith("http") else PATH_KEY + re.escape(old) + '(?=")'
    return re.subn(pattern, lambda m: (m.group(1) if m.lastindex else "") + new, text)


def rewrite(moves, root=lg.ROOT):
    done, changed = collections.Counter(), []
    for f in sources(root):
        text = new = read(f)
        for old, to in moves:
            if old in new:
                new, n = swap(new, old, to)
                done[old] += n
        if new != text:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(new)
            changed.append(os.path.relpath(f, root))
    return changed, [old for old, _ in moves if not done[old]]


def survey(urls, paths, probe=check):
    seen = probe(set(urls) | {doc_url(c, p) for p, (on, _) in paths.items() for c in on})
    new = {p: moved_to(p, on, seen) for p, (on, _) in paths.items()}
    seen.update(probe({doc_url(c, to) for p, tos in new.items() if len(tos) == 1 for to in tos for c in paths[p][0]} - set(seen)))
    rows = [(u, seen[u][0], seen[u][1], seen[u][2] + u[len(u.split("#")[0]):], [p for p, _ in w]) for u, w in urls.items()]
    return rows + [(p,) + path_verdict(p, on, new[p], seen) + (places,) for p, (on, places) in paths.items()]


def main():
    ap = argparse.ArgumentParser(description="Keep the board's hand-kept links alive. Follows every link in links.json, "
                                             "accelerators.json, the doc catalogs in platform_docs.json, app/index.html "
                                             "and the industry YAML files, rewrites each one its site has moved for good "
                                             "when the page kept its name or its section, and lists every link that is "
                                             "gone or needs a person. A docs path moves only once the new path answers "
                                             "on every cloud that shows it.")
    ap.add_argument("--check", action="store_true",
                    help="report without writing; exit 1 on a moved link, a gone link or one that needs a look")
    ap.add_argument("--scope", choices=["all", "highlights"], default="all",
                    help="'highlights' reads only the links a reader can click and skips third-party citations "
                         "and competitor sites")
    args = ap.parse_args()
    urls, paths = inventory()
    if args.scope == "highlights":
        urls = {u: w for u, w in urls.items() if any(shown for _, shown in w)}
    rows = survey(urls, paths)
    print("links read: %d and %d docs paths (%s)" % (len(urls), len(paths), args.scope))
    for v in LABEL:
        for old, _, why, new, places in sorted(r for r in rows if r[1] == v):
            print("  %s: %s%s%s  <- %s%s" % (LABEL[v], old, " -> " + new if new and new != old else "", ": " + why if why else "",
                                           ", ".join(places[:3]), " +%d more" % (len(places) - 3) if len(places) > 3 else ""))
    blind = collections.Counter(r[2] for r in rows if r[1] == "unknown")
    if blind:
        print("could not be checked: %d (%s)" % (sum(blind.values()), ", ".join("%s: %d" % x for x in blind.most_common())))
    moves = [(r[0], r[3]) for r in rows if r[1] == "moved"]
    lost = []
    if moves and not args.check:
        changed, lost = rewrite(moves)
        print("rewrote %d links in %d files" % (len(moves) - len(lost), len(changed)))
        for old in lost:
            print("  not rewritten, fix by hand: " + old)
        if any(not f.endswith(".json") for f in changed):
            print("board content changed: bump SCHEMA in app/index.html before the PR")
    sys.exit(1 if lost or (args.check and moves) or any(r[1] in ("gone", "review") for r in rows) else 0)


if __name__ == "__main__":
    main()
