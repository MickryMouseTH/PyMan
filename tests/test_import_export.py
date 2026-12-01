"""Independent spec tests for PyMan's Postman/PyMan import converter and save_json.

Run from the project dir:
    .venv-build/bin/python -m unittest tests.test_import_export -v
or directly:
    .venv-build/bin/python tests/test_import_export.py -v

Importing pyman writes config/logs under ~/.pyman, so HOME is pointed at a
temporary directory *before* pyman is imported. No display is needed.
"""
import atexit
import copy
import inspect
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

# ---------------------------------------------------------------------------
# Isolate ~/.pyman before importing pyman
# ---------------------------------------------------------------------------
_TMP_HOME = tempfile.mkdtemp(prefix="pyman-test-home-")
os.environ["HOME"] = _TMP_HOME
os.environ["USERPROFILE"] = _TMP_HOME
atexit.register(shutil.rmtree, _TMP_HOME, ignore_errors=True)

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

if "pyman" in sys.modules:
    raise RuntimeError("pyman was imported before HOME was redirected; "
                       "run this test module on its own")

import pyman  # noqa: E402

if not os.path.realpath(pyman.APP_DIR).startswith(os.path.realpath(_TMP_HOME)):
    raise RuntimeError(f"pyman.APP_DIR is not isolated: {pyman.APP_DIR}")

# ---------------------------------------------------------------------------
# Option strings taken from pyman's existing UI code
# ---------------------------------------------------------------------------
AUTH_NONE = "No Auth"
AUTH_BEARER = "Bearer Token"
AUTH_BASIC = "Basic Auth"
AUTH_APIKEY = "API Key"
APIKEY_HEADER = "Header"
APIKEY_QUERY = "Query Params"

BODY_NONE = "none"
BODY_JSON = "raw (JSON)"
BODY_XML = "raw (XML)"
BODY_TEXT = "raw (Text)"
BODY_GRAPHQL = "GraphQL"
BODY_FORMDATA = "form-data"
BODY_URLENC = "x-www-form-urlencoded"

FORMATS = {"pyman", "postman_collection", "postman_environment", "postman_dump", "unknown"}

SCHEMA_21 = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
SCHEMA_20 = "https://schema.getpostman.com/json/collection/v2.0.0/collection.json"

THAI_JSON = '{\n  "ชื่อ": "สมชาย ใจดี",\n  "ทะเบียน": "กข 1234 กรุงเทพมหานคร"\n}'


def detect(data):
    return pyman.detect_import_format(data)


def convert(data):
    return pyman.convert_import(copy.deepcopy(data))


def migrate(data):
    """Call _migrate_collections whether it is module-level, a staticmethod or a method."""
    fn = getattr(pyman, "_migrate_collections", None)
    if callable(fn):
        return fn(data)
    raw = inspect.getattr_static(pyman.PyManApp, "_migrate_collections")
    if isinstance(raw, staticmethod):
        return pyman.PyManApp._migrate_collections(data)
    if isinstance(raw, classmethod):
        return pyman.PyManApp._migrate_collections(data)
    dummy = types.SimpleNamespace()
    return pyman.PyManApp._migrate_collections(dummy, data)


def coll(items, name="Test API", auth=None, variable=None, event=None, schema=SCHEMA_21):
    c = {"info": {"_postman_id": "00000000-0000-0000-0000-000000000000",
                  "name": name, "schema": schema},
         "item": items}
    if auth is not None:
        c["auth"] = auth
    if variable is not None:
        c["variable"] = variable
    if event is not None:
        c["event"] = event
    return c


def req_item(name, method="GET", url="https://api.example.com/x", **extra):
    r = {"method": method, "url": url}
    r.update(extra)
    return {"name": name, "request": r}


def all_requests(result):
    return [r for c in result["collections"] for r in c["requests"]]


def only_request(result):
    reqs = all_requests(result)
    assert len(reqs) == 1, f"expected exactly 1 request, got {len(reqs)}"
    return reqs[0]


def by_name(result):
    return {r["name"]: r for r in all_requests(result)}


class Base(unittest.TestCase):
    REQUIRED = ("detect_import_format", "convert_import")

    def setUp(self):
        missing = [n for n in self.REQUIRED if not callable(getattr(pyman, n, None))]
        if missing:
            self.fail(f"pyman is missing required function(s): {', '.join(missing)}")

    # --- structural invariants -------------------------------------------
    def assertPairList(self, pairs, where):
        self.assertIsInstance(pairs, list, f"{where} must be a list")
        for p in pairs:
            self.assertIsInstance(p, dict, f"{where} entry must be a dict: {p!r}")
            for k in ("key", "value", "enabled"):
                self.assertIn(k, p, f"{where} entry missing {k!r}: {p!r}")
            self.assertIsInstance(p["key"], str, f"{where} key must be str: {p!r}")
            self.assertIsInstance(p["value"], str, f"{where} value must be str: {p!r}")
            self.assertIsInstance(p["enabled"], bool, f"{where} enabled must be bool: {p!r}")

    def assertValidRequest(self, r):
        self.assertIsInstance(r, dict, f"request must be a dict: {r!r}")
        for k in ("name", "method", "url"):
            self.assertIsInstance(r.get(k), str, f"request {k!r} must be str: {r!r}")
        try:
            json.dumps(r, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            self.fail(f"request is not JSON-serialisable: {e}: {r!r}")
        for k in ("params", "headers", "body_form"):
            if k in r:
                self.assertPairList(r[k], k)
        if "auth" in r:
            self.assertIsInstance(r["auth"], dict)
            for k, v in r["auth"].items():
                self.assertIsInstance(k, str)
                self.assertIsInstance(v, str, f"auth[{k!r}] must be str")
        for k in ("auth_type", "body_type", "body_raw", "pre_script", "test_script"):
            if k in r:
                self.assertIsInstance(r[k], str, f"{k} must be str")

    def assertValidResult(self, res, fmt=None):
        self.assertIsInstance(res, dict)
        for k in ("format", "collections", "environments", "notes"):
            self.assertIn(k, res)
        self.assertIn(res["format"], FORMATS)
        if fmt is not None:
            self.assertEqual(res["format"], fmt)
        self.assertIsInstance(res["collections"], list)
        for c in res["collections"]:
            self.assertIsInstance(c, dict)
            self.assertIsInstance(c.get("name"), str)
            self.assertIsInstance(c.get("requests"), list)
            for r in c["requests"]:
                self.assertValidRequest(r)
        self.assertIsInstance(res["environments"], dict)
        for en, ev in res["environments"].items():
            self.assertIsInstance(en, str)
            self.assertIsInstance(ev, dict)
            for k, v in ev.items():
                self.assertIsInstance(k, str)
                self.assertIsInstance(v, str, f"env {en}.{k} must be str")
        self.assertIsInstance(res["notes"], list)
        for n in res["notes"]:
            self.assertIsInstance(n, str)
        json.dumps(res, ensure_ascii=False)

    def run_convert(self, data, fmt=None):
        res = convert(data)
        self.assertValidResult(res, fmt)
        return res


# ===========================================================================
# detect_import_format
# ===========================================================================
class TestDetect(Base):
    def test_postman_collection_v21(self):
        self.assertEqual(detect(coll([req_item("a")])), "postman_collection")

    def test_postman_collection_v20(self):
        self.assertEqual(detect(coll([req_item("a")], schema=SCHEMA_20)), "postman_collection")

    def test_postman_collection_empty_items(self):
        self.assertEqual(detect(coll([])), "postman_collection")

    def test_postman_environment(self):
        env = {"id": "e1", "name": "Dev", "values": [{"key": "host", "value": "x", "enabled": True}],
               "_postman_variable_scope": "environment"}
        self.assertEqual(detect(env), "postman_environment")

    def test_environment_with_item_is_not_environment(self):
        d = {"name": "x", "values": [], "item": []}
        self.assertNotEqual(detect(d), "postman_environment")

    def test_postman_dump_with_env_list(self):
        self.assertEqual(detect({"version": 1, "collections": [],
                                 "environments": [{"name": "Dev", "values": []}]}), "postman_dump")

    def test_postman_dump_with_v2_collection_entries(self):
        self.assertEqual(detect({"collections": [coll([req_item("a")])]}), "postman_dump")

    def test_postman_dump_with_legacy_v1_entries(self):
        self.assertEqual(detect({"collections": [{"id": "c1", "name": "Old", "order": ["r1"],
                                                  "requests": [{"id": "r1", "url": "u"}]}]}),
                         "postman_dump")

    def test_pyman_export(self):
        d = {"collections": [{"name": "C", "requests": [{"name": "r", "method": "GET", "url": "u"}]}],
             "environments": {"active": "Dev", "envs": {"Dev": {"host": "x"}}}}
        self.assertEqual(detect(d), "pyman")

    def test_pyman_only_environments(self):
        self.assertEqual(detect({"environments": {"active": "No Environment",
                                                 "envs": {"Dev": {"a": "1"}}}}), "pyman")

    def test_pyman_only_collections(self):
        self.assertEqual(detect({"collections": [{"name": "C", "requests": []}]}), "pyman")

    def test_pyman_old_flat_list(self):
        self.assertEqual(detect({"collections": [{"method": "GET", "url": "u"}]}), "pyman")

    def test_unknown_values(self):
        for v in (None, {}, [], [1, 2], "string", "", 0, 3.5, True,
                  {"foo": "bar"}, {"info": {"name": "x"}}, {"item": []},
                  {"info": "x", "item": []}, {"info": {}, "item": "x"},
                  {"name": "x"}, {"values": []}, [{"name": "C", "requests": []}]):
            with self.subTest(v=v):
                self.assertEqual(detect(copy.deepcopy(v)), "unknown")

    def test_detect_never_raises_and_returns_known(self):
        for v in (object(), {"collections": None}, {"collections": "x"}, {"environments": None},
                  {"environments": 5}, {"collections": [None, 1]}, {"info": None, "item": None},
                  {1: 2}, {"name": None, "values": None}):
            with self.subTest(v=v):
                self.assertIn(detect(v), FORMATS)


# ===========================================================================
# Postman collection: structure, names, method, URL
# ===========================================================================
class TestPostmanStructure(Base):
    def test_one_collection_named_after_info_name(self):
        res = self.run_convert(coll([req_item("a"), req_item("b")], name="ระบบ ALPR"),
                               "postman_collection")
        self.assertEqual(len(res["collections"]), 1)
        self.assertEqual(res["collections"][0]["name"], "ระบบ ALPR")
        self.assertEqual(len(res["collections"][0]["requests"]), 2)

    def test_v20_collection_converts(self):
        res = self.run_convert(coll([req_item("a", "post", "https://e.com/a")], schema=SCHEMA_20),
                               "postman_collection")
        r = only_request(res)
        self.assertEqual(r["method"], "POST")
        self.assertEqual(r["url"], "https://e.com/a")

    def test_folders_flattened_with_path_names_in_document_order(self):
        items = [
            req_item("Root First", url="https://e.com/0"),
            {"name": "Folder A", "item": [
                req_item("Health", url="https://e.com/1"),
                {"name": "Sub", "item": [
                    req_item("Login", "POST", "https://e.com/2"),
                    req_item("Logout", "POST", "https://e.com/3"),
                ]},
                req_item("After Sub", url="https://e.com/4"),
            ]},
            {"name": "Empty Folder", "item": []},
            req_item("Root Last", url="https://e.com/5"),
        ]
        res = self.run_convert(coll(items))
        names = [r["name"] for r in all_requests(res)]
        self.assertEqual(names, ["Root First", "Folder A / Health", "Folder A / Sub / Login",
                                 "Folder A / Sub / Logout", "Folder A / After Sub", "Root Last"])
        self.assertEqual([r["url"] for r in all_requests(res)],
                         [f"https://e.com/{i}" for i in range(6)])

    def test_request_as_bare_string(self):
        res = self.run_convert(coll([{"name": "s", "request": "https://e.com/plain?x=1"}]))
        r = only_request(res)
        self.assertEqual(r["method"], "GET")
        self.assertEqual(r["url"], "https://e.com/plain?x=1")

    def test_method_uppercased_and_default_get(self):
        res = self.run_convert(coll([
            req_item("lower", "patch"),
            {"name": "nomethod", "request": {"url": "https://e.com/n"}},
        ]))
        d = by_name(res)
        self.assertEqual(d["lower"]["method"], "PATCH")
        self.assertEqual(d["nomethod"]["method"], "GET")

    def test_string_url_unchanged_empty_params(self):
        u = "https://e.com/search?q={{term}}&page=2"
        r = only_request(self.run_convert(coll([req_item("a", url=u)])))
        self.assertEqual(r["url"], u)
        self.assertEqual(r.get("params", []), [])

    def test_object_url_with_query_splits_into_params(self):
        url = {"raw": "{{baseUrl}}/users?page=1&limit=10&debug=true",
               "host": ["{{baseUrl}}"], "path": ["users"],
               "query": [{"key": "page", "value": "1"},
                         {"key": "limit", "value": "10"},
                         {"key": "debug", "value": "true", "disabled": True}]}
        r = only_request(self.run_convert(coll([req_item("a", url=url)])))
        self.assertEqual(r["url"], "{{baseUrl}}/users")
        self.assertNotIn("?", r["url"])
        self.assertPairList(r["params"], "params")
        self.assertEqual([(p["key"], p["value"], p["enabled"]) for p in r["params"]],
                         [("page", "1", True), ("limit", "10", True), ("debug", "true", False)])

    def test_object_url_query_with_null_value(self):
        url = {"raw": "https://e.com/a?flag", "query": [{"key": "flag", "value": None}]}
        r = only_request(self.run_convert(coll([req_item("a", url=url)])))
        self.assertEqual(r["url"], "https://e.com/a")
        self.assertEqual(len(r["params"]), 1)
        self.assertEqual(r["params"][0]["key"], "flag")
        self.assertEqual(r["params"][0]["value"], "")

    def test_object_url_without_query_uses_raw_unchanged(self):
        url = {"raw": "https://e.com/a/{{id}}", "host": ["e", "com"], "path": ["a", "{{id}}"]}
        r = only_request(self.run_convert(coll([req_item("a", url=url)])))
        self.assertEqual(r["url"], "https://e.com/a/{{id}}")
        self.assertEqual(r.get("params", []), [])

    def test_url_missing_gives_empty_string(self):
        res = self.run_convert(coll([{"name": "nourl", "request": {"method": "GET"}}]))
        for r in all_requests(res):
            self.assertIsInstance(r["url"], str)

    def test_headers_with_disabled(self):
        r = only_request(self.run_convert(coll([req_item("a", header=[
            {"key": "Content-Type", "value": "application/json"},
            {"key": "X-Trace", "value": "1", "disabled": True},
            {"key": "Accept-Language", "value": "th-TH"},
        ])])))
        self.assertPairList(r["headers"], "headers")
        self.assertEqual([(h["key"], h["value"], h["enabled"]) for h in r["headers"]],
                         [("Content-Type", "application/json", True), ("X-Trace", "1", False),
                          ("Accept-Language", "th-TH", True)])


# ===========================================================================
# Auth
# ===========================================================================
class TestAuth(Base):
    def _auth_of(self, auth_v21=None, auth_v20=None, schema=SCHEMA_21):
        a = auth_v21 if schema == SCHEMA_21 else auth_v20
        return only_request(self.run_convert(coll([req_item("a", auth=a)], schema=schema)))

    def test_bearer_v21_and_v20(self):
        r21 = self._auth_of({"type": "bearer", "bearer": [{"key": "token", "value": "{{tok}}",
                                                            "type": "string"}]})
        r20 = self._auth_of(auth_v20={"type": "bearer", "bearer": {"token": "{{tok}}"}},
                            schema=SCHEMA_20)
        for r in (r21, r20):
            self.assertEqual(r["auth_type"], AUTH_BEARER)
            self.assertEqual(r["auth"].get("token"), "{{tok}}")

    def test_basic_v21_and_v20(self):
        r21 = self._auth_of({"type": "basic", "basic": [{"key": "password", "value": "รหัส"},
                                                         {"key": "username", "value": "admin"}]})
        r20 = self._auth_of(auth_v20={"type": "basic",
                                      "basic": {"username": "admin", "password": "รหัส"}},
                            schema=SCHEMA_20)
        for r in (r21, r20):
            self.assertEqual(r["auth_type"], AUTH_BASIC)
            self.assertEqual(r["auth"].get("username"), "admin")
            self.assertEqual(r["auth"].get("password"), "รหัส")

    def test_apikey_header(self):
        r = self._auth_of({"type": "apikey", "apikey": [{"key": "key", "value": "X-API-Key"},
                                                         {"key": "value", "value": "s3cret"},
                                                         {"key": "in", "value": "header"}]})
        self.assertEqual(r["auth_type"], AUTH_APIKEY)
        self.assertEqual(r["auth"].get("key"), "X-API-Key")
        self.assertEqual(r["auth"].get("value"), "s3cret")
        self.assertEqual(r["auth"].get("add_to"), APIKEY_HEADER)

    def test_apikey_query_v21_and_v20(self):
        r21 = self._auth_of({"type": "apikey", "apikey": [{"key": "in", "value": "query"},
                                                           {"key": "key", "value": "api_key"},
                                                           {"key": "value", "value": "abc"}]})
        r20 = self._auth_of(auth_v20={"type": "apikey",
                                      "apikey": {"key": "api_key", "value": "abc", "in": "query"}},
                            schema=SCHEMA_20)
        for r in (r21, r20):
            self.assertEqual(r["auth_type"], AUTH_APIKEY)
            self.assertEqual(r["auth"].get("key"), "api_key")
            self.assertEqual(r["auth"].get("value"), "abc")
            self.assertEqual(r["auth"].get("add_to"), APIKEY_QUERY)

    def test_noauth(self):
        r = self._auth_of({"type": "noauth"})
        self.assertEqual(r["auth_type"], AUTH_NONE)

    def test_no_auth_anywhere_is_no_auth(self):
        r = only_request(self.run_convert(coll([req_item("a")])))
        self.assertEqual(r.get("auth_type", AUTH_NONE), AUTH_NONE)

    def test_unsupported_auth_becomes_no_auth_with_note(self):
        clean = self.run_convert(coll([req_item("a")]))
        for typ, body in (("oauth2", [{"key": "accessToken", "value": "x"}]),
                          ("digest", [{"key": "username", "value": "u"}])):
            with self.subTest(typ=typ):
                res = self.run_convert(coll([req_item("a", auth={"type": typ, typ: body})]))
                r = only_request(res)
                self.assertEqual(r["auth_type"], AUTH_NONE)
                self.assertGreater(len(res["notes"]), len(clean["notes"]))
                self.assertTrue(any(typ in n.lower() for n in res["notes"]),
                                f"no note mentions {typ}: {res['notes']}")

    def test_inheritance_request_folder_collection(self):
        coll_auth = {"type": "bearer", "bearer": [{"key": "token", "value": "COLL"}]}
        folder_auth = {"type": "basic", "basic": [{"key": "username", "value": "FOLDER"},
                                                   {"key": "password", "value": "p"}]}
        own_auth = {"type": "apikey", "apikey": [{"key": "key", "value": "K"},
                                                  {"key": "value", "value": "OWN"}]}
        items = [
            req_item("top"),
            {"name": "F", "auth": folder_auth, "item": [
                req_item("in folder"),
                req_item("own", auth=own_auth),
                req_item("own noauth", auth={"type": "noauth"}),
                {"name": "Inner", "item": [req_item("deep")]},
                {"name": "Inner2", "auth": {"type": "bearer",
                                            "bearer": [{"key": "token", "value": "INNER"}]},
                 "item": [req_item("deep2")]},
            ]},
        ]
        d = by_name(self.run_convert(coll(items, auth=coll_auth)))
        self.assertEqual(d["top"]["auth_type"], AUTH_BEARER)
        self.assertEqual(d["top"]["auth"]["token"], "COLL")
        self.assertEqual(d["F / in folder"]["auth_type"], AUTH_BASIC)
        self.assertEqual(d["F / in folder"]["auth"]["username"], "FOLDER")
        self.assertEqual(d["F / own"]["auth_type"], AUTH_APIKEY)
        self.assertEqual(d["F / own"]["auth"]["value"], "OWN")
        self.assertEqual(d["F / own noauth"]["auth_type"], AUTH_NONE)
        self.assertEqual(d["F / Inner / deep"]["auth_type"], AUTH_BASIC)
        self.assertEqual(d["F / Inner / deep"]["auth"]["username"], "FOLDER")
        self.assertEqual(d["F / Inner2 / deep2"]["auth_type"], AUTH_BEARER)
        self.assertEqual(d["F / Inner2 / deep2"]["auth"]["token"], "INNER")

    def test_weird_auth_shapes_do_not_raise(self):
        for a in ("bearer", 5, None, [], {"type": None}, {"type": "bearer"},
                  {"type": "bearer", "bearer": "weird"}, {"type": "bearer", "bearer": [None, 1, "x"]},
                  {"type": "basic", "basic": [{"value": "nokey"}]}, {"type": ["x"]},
                  {"type": "apikey", "apikey": {"in": None}}):
            with self.subTest(a=a):
                res = self.run_convert(coll([req_item("a", auth=a)], auth=a))
                for r in all_requests(res):
                    self.assertIn(r.get("auth_type", AUTH_NONE),
                                  (AUTH_NONE, AUTH_BEARER, AUTH_BASIC, AUTH_APIKEY))


# ===========================================================================
# Body
# ===========================================================================
class TestBody(Base):
    def _body(self, body):
        return only_request(self.run_convert(coll([req_item("a", "POST", body=body)])))

    def test_raw_json_thai_preserved(self):
        r = self._body({"mode": "raw", "raw": THAI_JSON,
                        "options": {"raw": {"language": "json"}}})
        self.assertEqual(r["body_type"], BODY_JSON)
        self.assertEqual(r["body_raw"], THAI_JSON)

    def test_raw_xml(self):
        x = '<?xml version="1.0"?>\n<ผู้ใช้><ชื่อ>สมหญิง</ชื่อ></ผู้ใช้>'
        r = self._body({"mode": "raw", "raw": x, "options": {"raw": {"language": "xml"}}})
        self.assertEqual(r["body_type"], BODY_XML)
        self.assertEqual(r["body_raw"], x)

    def test_raw_text(self):
        t = "สวัสดีครับ\nplain text"
        r = self._body({"mode": "raw", "raw": t, "options": {"raw": {"language": "text"}}})
        self.assertEqual(r["body_type"], BODY_TEXT)
        self.assertEqual(r["body_raw"], t)

    def test_raw_without_language_keeps_text(self):
        r = self._body({"mode": "raw", "raw": "abc"})
        self.assertIn(r["body_type"], (BODY_JSON, BODY_XML, BODY_TEXT))
        self.assertEqual(r["body_raw"], "abc")

    def test_urlencoded(self):
        r = self._body({"mode": "urlencoded", "urlencoded": [
            {"key": "grant_type", "value": "password"},
            {"key": "scope", "value": "x", "disabled": True},
            {"key": "ชื่อ", "value": "ทดสอบ"}]})
        self.assertEqual(r["body_type"], BODY_URLENC)
        self.assertPairList(r["body_form"], "body_form")
        self.assertEqual([(f["key"], f["value"], f["enabled"]) for f in r["body_form"]],
                         [("grant_type", "password", True), ("scope", "x", False),
                          ("ชื่อ", "ทดสอบ", True)])

    def test_formdata_skips_files_with_note(self):
        clean = self.run_convert(coll([req_item("a", "POST", body={
            "mode": "formdata", "formdata": [{"key": "name", "value": "x", "type": "text"}]})]))
        res = self.run_convert(coll([req_item("a", "POST", body={
            "mode": "formdata", "formdata": [
                {"key": "name", "value": "x", "type": "text"},
                {"key": "upload", "src": "/home/someone/file.png", "type": "file"},
                {"key": "flag", "value": "1", "type": "text", "disabled": True}]})]))
        r = only_request(res)
        self.assertEqual(r["body_type"], BODY_FORMDATA)
        self.assertPairList(r["body_form"], "body_form")
        self.assertEqual([(f["key"], f["value"], f["enabled"]) for f in r["body_form"]],
                         [("name", "x", True), ("flag", "1", False)])
        self.assertGreater(len(res["notes"]), len(clean["notes"]))

    def test_graphql(self):
        q = "query { user(id: 1) { name } }"
        r = self._body({"mode": "graphql", "graphql": {"query": q, "variables": '{"id": 1}'}})
        self.assertEqual(r["body_type"], BODY_GRAPHQL)
        self.assertEqual(r["body_raw"], q)

    def test_file_mode_no_body_with_note(self):
        clean = self.run_convert(coll([req_item("a", "POST")]))
        res = self.run_convert(coll([req_item("a", "POST", body={"mode": "file",
                                                                 "file": {"src": "/x/y.bin"}})]))
        r = only_request(res)
        self.assertEqual(r.get("body_type", BODY_NONE), BODY_NONE)
        self.assertGreater(len(res["notes"]), len(clean["notes"]))

    def test_no_body(self):
        r = only_request(self.run_convert(coll([req_item("a")])))
        self.assertEqual(r.get("body_type", BODY_NONE), BODY_NONE)


# ===========================================================================
# Scripts (JavaScript must never become executable Python)
# ===========================================================================
class TestScripts(Base):
    JS_PRE = ["// set a timestamp",
              "pm.environment.set(\"ts\", Date.now());",
              "x = 1",
              "PWNED = 'pre'",
              "import os"]
    JS_TEST = "pm.test(\"Status 200\", function () {\n    pm.response.to.have.status(200);\n});\nPWNED = 'test'"

    def _assert_inert(self, script, original_lines):
        self.assertIsInstance(script, str)
        for line in script.splitlines():
            if line.strip():
                self.assertTrue(line.lstrip().startswith("#"),
                                f"non-comment line in converted script: {line!r}")
        for orig in original_lines:
            if orig.strip():
                self.assertTrue(any(orig.strip() in l and l.lstrip().startswith("#")
                                    for l in script.splitlines()),
                                f"original line not kept as comment: {orig!r}")
        code = compile(script, "<converted>", "exec")
        ns = {"__builtins__": {}}
        exec(code, ns)
        self.assertEqual(set(ns), {"__builtins__"}, "executing converted script had an effect")

    def test_scripts_are_comment_only_and_inert(self):
        clean = self.run_convert(coll([req_item("a")]))
        item = req_item("a")
        item["event"] = [
            {"listen": "prerequest", "script": {"type": "text/javascript", "exec": self.JS_PRE}},
            {"listen": "test", "script": {"type": "text/javascript", "exec": self.JS_TEST}},
        ]
        res = self.run_convert(coll([item]))
        r = only_request(res)
        self._assert_inert(r["pre_script"], self.JS_PRE)
        self._assert_inert(r["test_script"], self.JS_TEST.split("\n"))
        self.assertGreater(len(res["notes"]), len(clean["notes"]))

    def test_embedded_newlines_and_carriage_returns_stay_commented(self):
        # Python's compiler treats a lone \r as a line break, so "a\rPWNED=1"
        # behind a single "#" would execute PWNED=1.
        tricky = ["ok();\nPWNED = 'lf'", "a\rPWNED = 'cr'", "b\r\nPWNED = 'crlf'", ""]
        item = req_item("a")
        item["event"] = [{"listen": "test", "script": {"exec": tricky}},
                         {"listen": "prerequest", "script": {"exec": "x\rPWNED = 'cr2'"}}]
        r = only_request(self.run_convert(coll([item])))
        for key in ("test_script", "pre_script"):
            s = r[key]
            ns = {"__builtins__": {}}
            exec(compile(s, "<converted>", "exec"), ns)
            self.assertNotIn("PWNED", ns, f"{key} executed injected code: {s!r}")

    def test_empty_scripts_stay_empty(self):
        item = req_item("a")
        item["event"] = [{"listen": "prerequest", "script": {"exec": [""]}},
                         {"listen": "test", "script": {"exec": []}}]
        r = only_request(self.run_convert(coll([item])))
        self.assertEqual(r.get("pre_script", ""), "")
        self.assertEqual(r.get("test_script", ""), "")

    def test_no_events_gives_empty_scripts(self):
        r = only_request(self.run_convert(coll([req_item("a")])))
        self.assertEqual(r.get("pre_script", ""), "")
        self.assertEqual(r.get("test_script", ""), "")

    def test_collection_level_events_never_executable(self):
        ev = [{"listen": "prerequest", "script": {"exec": ["PWNED = 1"]}}]
        res = self.run_convert(coll([req_item("a")], event=ev))
        for r in all_requests(res):
            for key in ("pre_script", "test_script"):
                s = r.get(key, "")
                ns = {"__builtins__": {}}
                exec(compile(s, "<c>", "exec"), ns)
                self.assertNotIn("PWNED", ns)

    def test_weird_event_shapes(self):
        item = req_item("a")
        item["event"] = [None, 1, "x", {"listen": "test"}, {"listen": "test", "script": None},
                         {"listen": "test", "script": {"exec": None}},
                         {"listen": "test", "script": {"exec": [None, 5, "ok"]}}]
        res = self.run_convert(coll([item]))
        for r in all_requests(res):
            for key in ("pre_script", "test_script"):
                compile(r.get(key, ""), "<c>", "exec")


# ===========================================================================
# Variables and environments
# ===========================================================================
class TestEnvironments(Base):
    def test_collection_variables_become_environment(self):
        res = self.run_convert(coll([req_item("a")], name="Shop API", variable=[
            {"key": "baseUrl", "value": "https://shop.example.com"},
            {"key": "retries", "value": 3},
            {"key": "debug", "value": True},
            {"key": "off", "value": "x", "disabled": True},
            {"key": "ชื่อร้าน", "value": "ร้านทดสอบ"},
        ]))
        self.assertIn("Shop API", res["environments"])
        env = res["environments"]["Shop API"]
        self.assertEqual(env.get("baseUrl"), "https://shop.example.com")
        self.assertEqual(env.get("retries"), "3")
        self.assertIsInstance(env.get("debug"), str)
        self.assertNotIn("off", env)
        self.assertEqual(env.get("ชื่อร้าน"), "ร้านทดสอบ")

    def test_no_variables_no_environment_from_collection(self):
        res = self.run_convert(coll([req_item("a")], name="NoVars"))
        self.assertNotIn("NoVars", res["environments"])

    def test_postman_environment(self):
        env = {"id": "e1", "name": "Staging", "values": [
            {"key": "host", "value": "stg.example.com", "enabled": True},
            {"key": "port", "value": 8443, "enabled": True},
            {"key": "disabledVar", "value": "x", "enabled": False},
            {"value": "no key", "enabled": True},
            {"key": "", "value": "empty key", "enabled": True},
            {"key": "nothing", "value": None},
            {"key": "secret", "value": "s", "type": "secret"},
            "junk", None, 7,
        ]}
        res = self.run_convert(env, "postman_environment")
        self.assertEqual(res["collections"], [])
        self.assertEqual(res["environments"], {"Staging": {
            "host": "stg.example.com", "port": "8443", "nothing": "", "secret": "s"}})


# ===========================================================================
# Postman data dump
# ===========================================================================
class TestDump(Base):
    def test_dump(self):
        v2 = coll([req_item("ping", url="https://e.com/ping")], name="Modern")
        v1 = {"id": "c-old", "name": "LegacyOnly", "order": ["r1"],
              "requests": [{"id": "r1", "name": "legacyReq", "method": "GET",
                            "url": "https://legacy.example.com/x"}]}
        dump = {"version": 1, "collections": [v2, v1],
                "environments": [{"id": "e", "name": "Prod",
                                  "values": [{"key": "k", "value": "v", "enabled": True}]}]}
        clean = self.run_convert({"version": 1, "collections": [v2],
                                  "environments": dump["environments"]}, "postman_dump")
        res = self.run_convert(dump, "postman_dump")
        names = [c["name"] for c in res["collections"]]
        self.assertEqual(names, ["Modern"])
        self.assertEqual([r["name"] for r in all_requests(res)], ["ping"])
        self.assertNotIn("legacy.example.com", json.dumps(res["collections"]))
        self.assertEqual(res["environments"].get("Prod"), {"k": "v"})
        self.assertGreater(len(res["notes"]), len(clean["notes"]))

    def test_dump_with_junk_entries(self):
        dump = {"collections": [None, 1, "x", {}, coll([req_item("a")], name="Good")],
                "environments": [None, "x", {"name": "E", "values": None}, {"values": []}]}
        res = self.run_convert(dump)
        self.assertIn("Good", [c["name"] for c in res["collections"]])


# ===========================================================================
# PyMan native format
# ===========================================================================
class TestPyManFormat(Base):
    REQ = {"name": "สร้างลูกค้า", "method": "POST", "url": "{{host}}/customers",
           "params": [{"key": "a", "value": "1", "enabled": True}],
           "headers": [{"key": "X", "value": "y", "enabled": False}],
           "auth_type": AUTH_BEARER, "auth": {"token": "t"},
           "body_type": BODY_JSON, "body_raw": THAI_JSON, "body_form": [],
           "pre_script": "pm.environment.set('a', 1)", "test_script": "pm.test('ok', True)"}

    def test_round_trip(self):
        data = {"collections": [{"name": "ลูกค้า", "requests": [self.REQ]},
                                {"name": "Empty", "requests": []}],
                "environments": {"active": "Dev",
                                 "envs": {"Dev": {"host": "http://localhost:8080"}, "Empty": {}}}}
        res = self.run_convert(data, "pyman")
        self.assertEqual([c["name"] for c in res["collections"]], ["ลูกค้า", "Empty"])
        out = res["collections"][0]["requests"]
        self.assertEqual(len(out), 1)
        for k, v in self.REQ.items():
            self.assertEqual(out[0].get(k), v, f"field {k!r} changed on round-trip")
        self.assertEqual(res["collections"][1]["requests"], [])
        # PyMan stores {"active", "envs": {name: {k: v}}}; the result carries just the envs
        self.assertEqual(res["environments"], data["environments"]["envs"])

    def test_pyman_scripts_are_kept_as_python(self):
        res = self.run_convert({"collections": [{"name": "C", "requests": [self.REQ]}]}, "pyman")
        r = only_request(res)
        self.assertEqual(r["pre_script"], self.REQ["pre_script"])

    def test_old_flat_list_migrated(self):
        data = {"collections": [{"name": "r1", "method": "GET", "url": "https://e.com/1"},
                                {"name": "r2", "method": "DELETE", "url": "https://e.com/2"}]}
        res = self.run_convert(data, "pyman")
        self.assertEqual(len(res["collections"]), 1)
        self.assertEqual(res["collections"][0]["name"], "My Collection")
        self.assertEqual([r["url"] for r in res["collections"][0]["requests"]],
                         ["https://e.com/1", "https://e.com/2"])

    def test_pyman_with_non_dict_requests(self):
        data = {"collections": [{"name": "C", "requests": [None, "x", 5, {"url": "u"}]}],
                "environments": {"active": "Dev", "envs": {"Dev": {"a": "1"}}}}
        res = self.run_convert(data)
        for r in all_requests(res):
            self.assertIsInstance(r, dict)

    def test_pyman_flat_list_with_junk(self):
        res = self.run_convert({"collections": [{"method": "GET", "url": "u"}, None, "junk", 3]})
        for r in all_requests(res):
            self.assertIsInstance(r, dict)


# ===========================================================================
# _migrate_collections
# ===========================================================================
class TestMigrate(unittest.TestCase):
    def _assert_clean(self, out):
        self.assertIsInstance(out, list)
        for c in out:
            self.assertIsInstance(c, dict)
            self.assertIsInstance(c.get("requests"), list)
            for r in c["requests"]:
                self.assertIsInstance(r, dict, f"non-dict request survived migration: {r!r}")

    def test_nested_with_non_dict_requests(self):
        out = migrate([{"name": "C", "requests": [None, "x", 5, ["l"], {"url": "u"}]}])
        self._assert_clean(out)
        self.assertEqual(out[0]["requests"], [{"url": "u"}])

    def test_flat_with_junk(self):
        out = migrate([{"method": "GET", "url": "u"}, None, "junk", 7])
        self._assert_clean(out)
        self.assertEqual(out[0]["name"], "My Collection")
        self.assertIn({"method": "GET", "url": "u"}, out[0]["requests"])

    def test_mixed_collections_and_junk(self):
        self._assert_clean(migrate([{"name": "C", "requests": [{"url": "a"}]}, "junk", None]))

    def test_requests_not_a_list(self):
        self._assert_clean(migrate([{"name": "C", "requests": "oops"}]))

    def test_non_list_inputs(self):
        for v in (None, {}, "x", 5):
            with self.subTest(v=v):
                self.assertEqual(migrate(v), [])

    def test_valid_data_unchanged(self):
        data = [{"name": "C", "requests": [{"name": "r", "method": "GET", "url": "u"}]}]
        self.assertEqual(migrate(copy.deepcopy(data)), data)


# ===========================================================================
# Robustness
# ===========================================================================
class TestRobustness(Base):
    def test_malformed_collection_pieces(self):
        items = ["string", 42, None, 3.14, [], {},
                 {"name": "no request"},
                 {"name": "request none", "request": None},
                 {"name": "request int", "request": 5},
                 {"name": "no url", "request": {"method": "POST"}},
                 {"name": "url none", "request": {"url": None}},
                 {"name": "url int", "request": {"url": 7}},
                 {"name": "url obj no raw", "request": {"url": {"host": ["e"], "query": None}}},
                 {"name": "query junk", "request": {"url": {"raw": "https://e/?a=1",
                                                            "query": [None, "x", {"value": "v"}]}}},
                 {"name": "header none", "request": {"url": "u", "header": None}},
                 {"name": "header junk", "request": {"url": "u", "header": [None, "x", 1, {}]}},
                 {"name": "header str", "request": {"url": "u", "header": "X-A: 1"}},
                 {"name": "body junk", "request": {"url": "u", "body": "x"}},
                 {"name": "body mode unknown", "request": {"url": "u", "body": {"mode": "weird"}}},
                 {"name": "body raw none", "request": {"url": "u", "body": {"mode": "raw", "raw": None}}},
                 {"name": "form none", "request": {"url": "u", "body": {"mode": "formdata",
                                                                        "formdata": None}}},
                 {"name": "method none", "request": {"url": "u", "method": None}},
                 {"name": "method int", "request": {"url": "u", "method": 1}},
                 {"name": None, "request": {"url": "u"}},
                 {"name": 123, "request": {"url": "u"}},
                 {"name": "folder item none", "item": None},
                 {"name": "folder junk", "item": [None, "x", {"name": "inner", "request": "https://e/i"}]},
                 {"request": {"url": "nameless"}}]
        res = self.run_convert(coll(items, variable=[None, "x", {"value": "nokey"}, {"key": "k"}]))
        self.assertGreaterEqual(len(all_requests(res)), 1)

    def test_info_name_missing_or_odd(self):
        for info in ({"schema": SCHEMA_21}, {"name": None}, {"name": 5}):
            with self.subTest(info=info):
                self.run_convert({"info": info, "item": [req_item("a")]})

    def test_convert_never_raises(self):
        junk = [None, {}, [], "x", 5, True, [1, 2, 3],
                {"info": None, "item": None}, {"info": {}, "item": "x"},
                {"info": {"name": "x"}, "item": [None]},
                {"collections": None}, {"collections": "x"}, {"collections": [None, 1, "a"]},
                {"collections": {"a": 1}}, {"environments": None}, {"environments": "x"},
                {"environments": [None, {"values": None}, {"name": "E", "values": "x"}]},
                {"environments": {"Dev": None, "Ok": {"a": 1}, 5: "x"}},
                {"environments": {"active": None, "envs": None}},
                {"environments": {"active": "x", "envs": {"A": None, "B": "x", "C": {"k": 5}}}},
                {"name": "e", "values": [None, 1, {"key": None}, {"key": 5, "value": 6}]},
                {"name": None, "values": []}]
        for v in junk:
            with self.subTest(v=v):
                self.run_convert(v)

    def test_unknown_gives_empty(self):
        for v in (None, {}, [], "x", {"foo": 1}):
            with self.subTest(v=v):
                res = self.run_convert(v, "unknown")
                self.assertEqual(res["collections"], [])
                self.assertEqual(res["environments"], {})

    def test_convert_without_defensive_copy(self):
        data = coll([req_item("a")])
        res = pyman.convert_import(data)
        self.assertValidResult(res, "postman_collection")


# ===========================================================================
# save_json
# ===========================================================================
class TestSaveJson(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pyman-save-", dir=_TMP_HOME)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    DATA = {"ชื่อ": "ทดสอบ", "list": [1, 2, {"a": None}], "ok": True}

    def test_non_atomic_writes_directly(self):
        p = os.path.join(self.dir, "export.json")
        self.assertIs(pyman.save_json(p, self.DATA, atomic=False), True)
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.DATA)
        self.assertEqual(os.listdir(self.dir), ["export.json"])

    def test_non_atomic_overwrites(self):
        p = os.path.join(self.dir, "export.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write("old content that is longer than the new one " * 20)
        self.assertTrue(pyman.save_json(p, {"a": 1}, atomic=False))
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"a": 1})
        self.assertEqual(os.listdir(self.dir), ["export.json"])

    def test_non_atomic_unwritable_returns_false(self):
        p = os.path.join(self.dir, "missing-dir", "x.json")
        self.assertIs(pyman.save_json(p, self.DATA, atomic=False), False)
        self.assertEqual(os.listdir(self.dir), [])

    def test_atomic_default_unwritable_returns_false(self):
        p = os.path.join(self.dir, "missing-dir", "x.json")
        self.assertIs(pyman.save_json(p, self.DATA), False)
        self.assertEqual(os.listdir(self.dir), [])

    def test_default_atomic_no_stray_temp(self):
        p = os.path.join(self.dir, "data.json")
        self.assertIs(pyman.save_json(p, self.DATA), True)
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.DATA)
        self.assertEqual(os.listdir(self.dir), ["data.json"])

    def test_explicit_atomic_true(self):
        p = os.path.join(self.dir, "data.json")
        self.assertIs(pyman.save_json(p, self.DATA, atomic=True), True)
        self.assertEqual(os.listdir(self.dir), ["data.json"])

    def test_unserialisable_returns_false(self):
        p = os.path.join(self.dir, "bad.json")
        self.assertIs(pyman.save_json(p, {"x": object()}), False)
        # atomic mode: the target is never created half-written, and the temp file is removed
        self.assertEqual(os.listdir(self.dir), [])


if __name__ == "__main__":
    unittest.main()
