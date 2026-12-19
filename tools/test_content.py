#!/usr/bin/env python3
import importlib.util, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("refresh_videos", os.path.join(HERE, "refresh_videos.py"))
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)
lg = rv.lg
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


FEED = ("<feed><entry><yt:videoId>a1</yt:videoId><title>Genie Code in action</title></entry>"
        "<entry><yt:videoId>b2</yt:videoId><title>Investigating &amp; Resolving incidents with Genie ZeroOps</title></entry>"
        "<entry><title>no id</title></entry></feed>")
check("a feed yields id and unescaped title per entry", rv.parse_feed(FEED) ==
      [("a1", "Genie Code in action"), ("b2", "Investigating & Resolving incidents with Genie ZeroOps")], rv.parse_feed(FEED))
NAMES = ["Genie", "Genie Code", "Genie ZeroOps", "Unity Catalog", "Lakeflow Connect", "AI/BI"]
check("a title names the most specific box, not its prefix", rv.boxes_named("Genie Code in action", NAMES) == ["Genie Code"])
check("a title naming two boxes names both", rv.boxes_named("Unity Catalog meets Lakeflow Connect", NAMES) == ["Lakeflow Connect", "Unity Catalog"])
check("a box name matches as a whole phrase only", rv.boxes_named("Lakeflow Connectors overview", NAMES) == [])
check("punctuation in a box name still matches", rv.boxes_named("AI BI dashboards in five minutes", NAMES) == ["AI/BI"])

LINKS = {"Genie Code": {"doc": "genie-code/", "videos": [{"id": "x%d" % i, "t": "Genie Code %d" % i} for i in range(rv.CAP)]},
         "Genie ZeroOps": {"doc": "zeroops/"}, "Unity Catalog": {"doc": "uc/", "videos": [{"id": "u1", "t": "Unity Catalog Overview"}]},
         "Lakeflow Connect": {"doc": "lc/"}, "Competitor": {"site": "https://example.com"}}
feed = [("a1", "Genie Code in action"), ("b2", "Genie ZeroOps triage"), ("b2", "Genie ZeroOps triage"),
        ("u1", "Unity Catalog Overview"), ("s9", "Lakeflow Connect recap"), ("c3", "Competitor launch")]
BOXES = {"Genie", "Genie Code", "Genie ZeroOps", "Unity Catalog", "Lakeflow Connect", "Lakebase", "Teams", "Rival BI", "Competitor"}
add, full = rv.plan(LINKS, feed, BOXES, skip={"s9": "event recap"})
check("a new upload naming a box is planned once", add == [("Genie ZeroOps", "b2", "Genie ZeroOps triage")], add)
check("a box at the cap is reported, not filled", full == [("Genie Code", "a1", "Genie Code in action")], full)
check("an upload that is already linked, skipped or names no Databricks box is left alone",
      not any(v in ("u1", "s9", "c3") for _, v, _ in add + full))

BOX = {"Genie ZeroOps": {"blog": "https://www.databricks.com/blog/genie-zeroops", "note": "x"},
       "Rival BI": {"site": "https://rival.example.com"}, "Teams": {"doc": "teams/"}, "Lakebase": {"doc": "lakebase/"}}
check("an undocumented Databricks box is a candidate, a competitor and an everyday word are not",
      sorted(rv.box_names(BOX, BOXES)) == ["Genie ZeroOps", "Lakebase"], sorted(rv.box_names(BOX, BOXES)))
check("a title about Genie ZeroOps goes to Genie ZeroOps, not to Genie",
      rv.plan({"Genie": {"doc": "genie/"}, **BOX}, [("z1", "Resolving incidents with Genie ZeroOps")], BOXES)[0] == [("Genie ZeroOps", "z1", "Resolving incidents with Genie ZeroOps")])
check("an everyday word in a title links nothing", rv.plan(BOX, [("t1", "Governing Cyber Agent Teams")], BOXES) == ([], []))
check("a recent upload that names no box is listed for a decision, once, unless it is linked or skipped",
      rv.unnamed(LINKS, feed + [("v1", "Vibe Data Modeling: AI Data Models That Match Your Business"), ("v1", "Vibe Data Modeling: AI Data Models That Match Your Business")],
                 BOXES, skip={"s9": "event recap"}) == [("c3", "Competitor launch"), ("v1", "Vibe Data Modeling: AI Data Models That Match Your Business")],
      rv.unnamed(LINKS, feed, BOXES, skip={"s9": "event recap"}))
CHIP = {"Agent memory": {"doc": "agents/custom-agents/stateful-agents"}, "Agent Runtime and Memory": {"doc": "agents/deploy/agent-runtime"}}
check("a documented entry that is no box on any board is not a candidate, so its videos could light no dot",
      rv.box_names(CHIP, {"Agent Runtime and Memory"}) == ["Agent Runtime and Memory"], rv.box_names(CHIP, {"Agent Runtime and Memory"}))
check("a title that names only such an entry is listed for a decision instead of linked",
      rv.plan(CHIP, [("m1", "Introducing Agent memory on Databricks")], {"Agent Runtime and Memory"}) == ([], [])
      and rv.unnamed(CHIP, [("m1", "Introducing Agent memory on Databricks")], {"Agent Runtime and Memory"}) == [("m1", "Introducing Agent memory on Databricks")])
REAL = lg.board_names()
check("board names cover platform boxes, industry tiles and heads, and alias targets, not capability-only entries",
      {"Agent Runtime and Memory", "The Trade Desk", "Ad Platforms & DSP", "Customer 360"} <= REAL and "Agent memory" not in REAL,
      sorted(n for n in ("Agent Runtime and Memory", "The Trade Desk", "Ad Platforms & DSP", "Customer 360", "Agent memory") if n in REAL))
L2 = {"Unity Catalog": {"videos": [{"id": "u1", "t": "Old title", "a": "UC"}, {"id": "u2", "t": "Gone"}]}, "Lakebase": {"videos": [{"id": "g", "t": "x"}]}}
out = rv.apply(L2, [("Unity Catalog", "u1", "New title")], [("Unity Catalog", "u2", "HTTP Error 404"), ("Lakebase", "g", "HTTP Error 401")],
               [("Unity Catalog", "n1", "Unity Catalog deep dive")])
check("a changed title is followed and the alias kept", out["Unity Catalog"]["videos"][0] == {"id": "u1", "t": "New title", "a": "UC"}, out)
check("a gone video is dropped and a new upload appended", [v["id"] for v in out["Unity Catalog"]["videos"]] == ["u1", "n1"], out)
check("an entry whose only video is gone loses its video list", "videos" not in out["Lakebase"], out)
check("404 and 401 read as gone; a channel or title failure does not",
      bool(rv.GONE.search("oembed error HTTP Error 404: Not Found")) and bool(rv.GONE.search("oembed http 401"))
      and not rv.GONE.search("channel 'X' not official Databricks") and not rv.GONE.search("title lacks feature/alias 'A'"))
check("the official channels include Databricks Events", lg.OFFICIAL_YT >= set(rv.CHANNELS))

URLS = {"c": {"banking:cite"}, "s": {"LINKS[Rival].site"}, "d": {"LINKS[Unity Catalog].doc/aws"},
        "m": {"banking:cite", "banking:uc:Real-Time Fraud"}, "v": {"LINKS[Genie].demos/tour"},
        "https://www.databricks.com/blog/jumpstart": {"LINKS[Medallion Architecture].also"},
        "https://databricks-industry-solutions.github.io/lakehouse-industry-data-models/": {"LINKS[Medallion Architecture].also"},
        "https://rival.example.com/docs": {"LINKS[Rival].also"}}
check("the highlights scope keeps Databricks links in any field and drops third-party citations and competitor sites",
      sorted(lg.highlight_urls(URLS)) == ["d", "https://databricks-industry-solutions.github.io/lakehouse-industry-data-models/",
                                         "https://www.databricks.com/blog/jumpstart", "m", "v"], sorted(lg.highlight_urls(URLS)))

import refresh_content as rc
with tempfile.TemporaryDirectory() as tmp:
    stamp, now = os.path.join(tmp, "stamp"), 1_800_000_000
    check("no recorded refresh has no age, so the refresh runs", rc.hours_since(stamp, now) is None and not rc.fresh(None, 72))
    rc.record(stamp, now)
    check("a recorded refresh reads back its age in hours", rc.hours_since(stamp, now + 3 * 3600) == 3, rc.hours_since(stamp, now + 3 * 3600))
    check("the record carries a readable UTC time", open(stamp).read().split()[1] == "2027-01-15T08:00:00Z", open(stamp).read())
    check("a refresh 10 hours old is fresh within 72 hours", rc.fresh(rc.hours_since(stamp, now + 10 * 3600), 72))
    check("a refresh exactly 72 hours old is no longer fresh", not rc.fresh(rc.hours_since(stamp, now + 72 * 3600), 72))
    check("a refresh 80 hours old runs again", not rc.fresh(rc.hours_since(stamp, now + 80 * 3600), 72))
    check("a record from the future does not skip the refresh", not rc.fresh(rc.hours_since(stamp, now - 3600), 72))
    open(stamp, "w").write("yesterday\n")
    check("an unreadable record has no age, so the refresh runs", rc.hours_since(stamp, now) is None)
    open(stamp, "w").write("")
    check("an empty record has no age, so the refresh runs", rc.hours_since(stamp, now) is None)
check("the record lives beside the tools and git ignores it",
      rc.STAMP == os.path.join(HERE, ".content_refresh") and "tools/.content_refresh" in open(os.path.join(HERE, "..", ".gitignore")).read().split())

import json, refresh_links as rl
DBC = "https://www.databricks.com/customers/"
SQL, LAKE = "https://www.databricks.com/product/databricks-sql", "https://www.databricks.com/product/databricks-lakehouse"
verdict = lambda u, final, hops=(301,), code=200: rl.judge(u, code, final, list(hops))[0]
check("a page renamed for good on the same site is a move",
      verdict(DBC + "volvo/lakeflow-declarative-pipelines", DBC + "volvo/spark-declarative-pipelines") == "moved")
check("a story that now lands on the customers listing is gone, though the listing answers 200",
      verdict(DBC + "jbhunt", DBC[:-1]) == "gone" and verdict(DBC + "orizon/mosaic-ai", DBC[:-1], (301, 308)) == "gone")
check("a locale prefix, a trailing slash, https and www are the same page",
      verdict("https://learn.microsoft.com/azure/databricks/ldp/", "https://learn.microsoft.com/en-us/azure/databricks/ldp") == "ok"
      and verdict("http://databricks.com/blog/x", "https://www.databricks.com/blog/x/") == "ok")
check("an entry page that forwards to a child page and a temporary redirect stay as written",
      verdict("https://www.mismo.org/", "https://www.mismo.org/home", (302,)) == "ok"
      and verdict("https://docs.databricks.com/aws/en/structured-streaming/", "https://docs.databricks.com/aws/en/structured-streaming/concepts") == "ok"
      and verdict("https://modelcontextprotocol.io/specification/latest", "https://modelcontextprotocol.io/specification/2026-07-28", (307,)) == "ok")
VV = "https://www.veeva.com/"
check("a page that kept its name in a new section, or its section under a new name, is a move",
      [verdict("https://www.ogc.org/standard/waterml/", "https://www.ogc.org/standards/waterml/"),
       verdict("https://www.oracle.com/industries/utilities/", "https://www.oracle.com/utilities/"),
       verdict(VV + "products/vault-safety/", VV + "products/veeva-safety/")] == ["moved"] * 3)
check("another site, a best-guess page elsewhere on the site, a renamed top-level page and an added query wait for a person",
      [verdict("https://www.ledger.com/enterprise", "https://enterprise.ledger.com/"),
       verdict("https://hxlstandard.org/", "https://centre.humdata.org/retiring-hxl-services/"),
       verdict("https://www.manh.com/solutions/warehouse-management", "https://www.manh.com/product"),
       verdict(VV + "products/ctms/", VV + "veeva-events/ctms-change-management-tips/"),
       verdict("https://www.shopify.com/plus", "https://www.shopify.com/enterprise"),
       verdict("https://www.esri.com/en-us/arcgis/about-arcgis/overview", "https://www.esri.com/en-us/arcgis/geospatial-platform/overview?rsource=x")] == ["review"] * 6)
check("a file extension and a port do not make a page another page",
      verdict("https://www.sap.com/products/spend-management/ariba.html", "https://www.sap.com/products/spend-management.html") == "gone"
      and verdict("https://www.wgsn.com/", "https://www.wgsn.com:443/en") == "ok")
check("only 404 and 410 read as gone; a refusal, a server error and no answer cannot be told",
      [rl.judge("https://x.org/a", c, "https://x.org/a", [])[0] for c in (404, 410, 403, 429, 500, 0)] == ["gone", "gone"] + ["unknown"] * 4)
check("a new address that JSON or YAML could not hold waits for a person", verdict("https://x.org/a/b", 'https://x.org/a/"c') == "review")

AWS, AZ, GCP = (lg.DOC_HOSTS[c] for c in ("aws", "azure", "gcp"))
ALL, OLD, NEW, KIN, OK = set(lg.DOC_HOSTS), "integrations/excel-setup/", "integrations/excel/connect", "connect/streaming/kinesis/", ("ok", "", "")
check("a Databricks docs redirect is followed where the same change on another site would wait",
      rl.judge(AWS + "volumes/content-search", 200, AWS + "genie-agents/volumes", [301], True)[0] == "moved"
      and verdict("https://x.org/aws/en/volumes/content-search", "https://x.org/aws/en/genie-agents/volumes") == "review"
      and rl.DOCS == tuple(lg.DOC_HOSTS.values()))
SEEN = {AWS + OLD: ("moved", "", AWS + NEW), GCP + OLD: ("moved", "", GCP + NEW), AZ + OLD: OK, AWS + NEW: OK, GCP + NEW: OK, AZ + NEW: OK}
check("a docs path two clouds have moved is rewritten once the new path answers on every cloud that shows it",
      rl.moved_to(OLD, ALL, SEEN) == {NEW} and rl.path_verdict(OLD, ALL, {NEW}, SEEN) == ("moved", "", NEW), rl.path_verdict(OLD, ALL, {NEW}, SEEN))
check("the new path is read past the locale Microsoft Learn adds",
      rl.moved_to(OLD, {"azure"}, {AZ + OLD: ("moved", "", "https://learn.microsoft.com/en-us/azure/databricks/" + NEW)}) == {NEW})
check("a docs path waits for a person while one cloud lacks the new path",
      rl.path_verdict(OLD, ALL, {NEW}, dict(SEEN, **{AZ + NEW: ("gone", "HTTP 404", "")})) == ("review", "new path %s not confirmed on azure" % NEW, None))
check("a docs page missing on a cloud that shows it is gone there",
      rl.path_verdict(KIN, ALL, set(), {AWS + KIN: OK, AZ + KIN: ("gone", "HTTP 404", ""), GCP + KIN: ("gone", "HTTP 404", "")}) == ("gone", "HTTP 404 on azure, gcp", None))
check("a rewrite replaces a whole link, never the start of a longer one",
      rl.swap("url: %sorizon\nurl: %sorizon/mosaic-ai\n" % (DBC, DBC), DBC + "orizon", DBC + "orizon-saude") == ("url: %sorizon-saude\nurl: %sorizon/mosaic-ai\n" % (DBC, DBC), 1))
check("a docs path is rewritten only where it is a path",
      rl.swap('{"doc": "volumes/x", "note": "volumes/x", "p": "volumes/x", "dbx": "volumes/x/y"}', "volumes/x", "genie/volumes")
      == ('{"doc": "genie/volumes", "note": "volumes/x", "p": "genie/volumes", "dbx": "volumes/x/y"}', 2))

with tempfile.TemporaryDirectory() as root:
    def put(rel, text):
        os.makedirs(os.path.dirname(os.path.join(root, "app", rel)), exist_ok=True)
        open(os.path.join(root, "app", rel), "w", encoding="utf-8").write(text)
    put("resources/links.json", json.dumps({
        "Excel Add-in": {"dbx": OLD, "site": SQL, "url": "https://rival.example.com/excel"}, "Amazon S3": {"dbx": "connect/s3/"},
        "Amazon Kinesis / MSK": {"dbx": KIN},
        "Ingest": {"doc": "ingestion/", "docClouds": ["aws", "azure"], "seealso": ["Amazon Kinesis / MSK"],
                   "demos": [{"u": "https://www.databricks.com/resources/demos/tours/x"}], "videos": [{"id": "v1"}]}}))
    put("resources/accelerators.json", json.dumps({"Real-Time Fraud": {"u": "https://github.com/databricks-industry-solutions/fraud"}}))
    put("resources/platform_docs.json", json.dumps({"connectors": [{"n": "Aha!", "p": "ingestion/lakeflow-connect/aha"}], "ldp": [{"n": "Overview", "p": "ldp/"}],
                                                    "academy_gov": [{"t": "Admin", "u": "https://customer-academy.databricks.com/c/1"}]}))
    for c in lg.DOC_HOSTS:
        put("resources/logos/%s.json" % c, json.dumps({"tiles": {"Amazon S3": 1, "Amazon Kinesis / MSK": 1} if c == "aws" else {}}))
    put("index.html", 'x = "https://www.youtube.com/watch?v=" + id; ns = "http://www.w3.org/2000/svg";\n{"u":"%sjbhunt"}\n' % DBC)
    put("architectures/bank.yaml", "sources:\n  - spec_url: https://www.iso20022.org/\nagent_usecases:\n  - url: %sjbhunt\n"
                                   "citation_index:\n  a:\n    url: https://rival.example.com/core\n" % DBC)
    urls, paths = rl.inventory(root)
    check("a docs path is read on the clouds that show it: its tile's own cloud, every cloud for a shared box or a See also target, and docClouds",
          {p: sorted(on) for p, (on, _) in paths.items()} == {OLD: sorted(ALL), "connect/s3/": ["aws"], KIN: sorted(ALL), "ingestion/": ["aws", "azure"], "ldp/": sorted(ALL)},
          {p: sorted(on) for p, (on, _) in paths.items()})
    check("demos, videos, connectors, address prefixes and XML namespaces belong to other tools or are no links",
          sorted(urls) == sorted([SQL, "https://rival.example.com/excel", "https://github.com/databricks-industry-solutions/fraud", "https://customer-academy.databricks.com/c/1",
                                  DBC + "jbhunt", "https://www.iso20022.org/", "https://rival.example.com/core"]), sorted(urls))
    check("a link is kept with every place that holds it", urls[DBC + "jbhunt"] == [("app/index.html:2", True), ("app/architectures/bank.yaml:4", True)], urls[DBC + "jbhunt"])
    check("a reader can click Databricks links and a standard's own page, not a citation or a competitor site",
          sorted(u for u, w in urls.items() if not any(s for _, s in w)) == ["https://rival.example.com/core", "https://rival.example.com/excel"])
    table = {DBC + "jbhunt": ("gone", "redirects to a parent page", DBC[:-1]), SQL: ("moved", "", LAKE), AWS + OLD: ("moved", "", AWS + NEW), GCP + OLD: ("moved", "", GCP + NEW)}
    rows = {r[0]: r[1:4] for r in rl.survey(urls, paths, lambda targets: {u: table.get(u, ("ok", "", u)) for u in targets})}
    check("a survey moves the link and the docs path and reports the gone story",
          (rows[SQL], rows[OLD], rows[DBC + "jbhunt"][0], rows["ldp/"][0]) == (("moved", "", LAKE), ("moved", "", NEW), "gone", "ok"), rows)
    before = {f: open(f, encoding="utf-8").read() for f in rl.sources(root)}
    changed, lost = rl.rewrite([(OLD, NEW), (SQL, LAKE), ("https://nowhere.example.com/a", "https://nowhere.example.com/b")], root)
    after = json.load(open(rl.sources(root)[0], encoding="utf-8"))
    check("a rewrite touches only the files that hold the link and names a link it could not find",
          changed == ["app/resources/links.json"] and lost == ["https://nowhere.example.com/a"]
          and (after["Excel Add-in"]["dbx"], after["Excel Add-in"]["site"]) == (NEW, LAKE)
          and all(open(f, encoding="utf-8").read() == before[f] for f in rl.sources(root)[1:]), (changed, lost))

import build_demos as bd
TOUR = "https://www.databricks.com/resources/demos/tours/platform/serverless-egress-control"
check("a demo takes the title its page gives, keeps the one it had when the page cannot be read, and only then reads its path",
      [bd.title_of(TOUR, {TOUR: "Read"}, {TOUR: "Had"}), bd.title_of(TOUR, {TOUR: ""}, {TOUR: "Had"}), bd.title_of(TOUR, {}, {})]
      == ["Read", "Had", "Serverless Egress Control"])

failed = [r for r in results if not r[1]]
for name, ok, detail in results:
    if not ok:
        print("FAIL  %s  %s" % (name, str(detail)[:300]))
print("%s %d/%d" % ("PASS" if not failed else "FAIL", len(results) - len(failed), len(results)))
sys.exit(1 if failed else 0)
