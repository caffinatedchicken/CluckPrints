# SPDX-License-Identifier: GPL-3.0-or-later
import threading
import unittest
from unittest.mock import patch
from datetime import date
from urllib.parse import urlsplit, parse_qs

from cluckprints.core import Cancelled
from cluckprints.discovery import DiscoveryError, search, search_url, similar_names, open_project
from cluckprints.fetch import Repo


def fixture(name="fixture/CluckPrints",**changes):
    data={"full_name":name,"private":False,"stargazers_count":300,"archived":False,
          "fork":False,"created_at":"2020-01-01T00:00:00Z","pushed_at":"2026-12-27T00:00:00Z",
          "license":{"spdx_id":"GPL-3.0"},"topics":["music-player"],
          "description":"Fixture \u202e description", "html_url":"https://hostile.invalid"}
    data.update(changes)
    return data


class Transport:
    def __init__(self,rows,partial=False):
        self.data={"items":rows,"total_count":100,"incomplete_results":partial}
        self.calls=[]
    def metadata(self,url,cancel):
        self.calls.append(url)
        return self.data


class DiscoveryTests(unittest.TestCase):
    def test_explicit_category_top_and_sort(self):
        u=urlsplit(search_url("FLAC player","Music & audio","Recently updated",top=True))
        self.assertEqual((u.scheme,u.netloc,u.path),("https","api.github.com","/search/repositories"))
        p=parse_qs(u.query)
        self.assertEqual(p["per_page"],["10"])
        self.assertEqual(p["sort"],["stars"])
        self.assertIn("topic:music-player",p["q"][0])
        self.assertIn("archived:false",p["q"][0])
        p=parse_qs(urlsplit(search_url("player","Any","Recently updated",archived=True)).query)
        self.assertEqual(p["per_page"],["25"])
        self.assertEqual(p["sort"],["updated"])
        self.assertNotIn("archived:false",p["q"][0])

    def test_hidden_eggs(self):
        q=parse_qs(urlsplit(search_url("","Music & audio","Hidden eggs",today=date(2027,1,1))).query)["q"][0]
        self.assertIn("stars:0..499",q)
        self.assertIn("pushed:>=2026-01-01",q)

    def test_invalid_queries_never_connect(self):
        t=Transport([])
        for word in ("", "user:someone", "x&query", "https://hostile.invalid", "x"*121):
            with self.assertRaises(DiscoveryError):
                search(word,"Any","Most starred",transport=t)
        self.assertEqual(t.calls,[])

    def test_rows_canonical_url_partial_and_similar(self):
        rows=[fixture(),fixture("copy/CluckPrints-official",license=None),fixture("archive/example",archived=True),
              fixture("other/example",private=True),fixture("fixture/CluckPrints"),fixture("x/y/releases/tag/z"),fixture("x/y",stargazers_count=True)]
        t=Transport(rows,True)
        result=search("cluckprints","Any","Most starred",transport=t)
        self.assertEqual(len(t.calls),1)
        self.assertEqual(result.skipped,5)
        self.assertTrue(result.incomplete)
        self.assertEqual(result.repositories[0].url,"https://github.com/fixture/CluckPrints")
        self.assertEqual(result.repositories[0].category,"Music & audio")
        self.assertEqual(result.repositories[1].license,"Unknown")
        self.assertIn("\\u202e",result.repositories[0].description)
        self.assertEqual(similar_names(result.repositories),{"fixture/cluckprints","copy/cluckprints-official"})

    def test_archived_and_fork_visible_when_requested(self):
        result=search("example","Any","Most starred",archived=True,transport=Transport([fixture("a/example",archived=True,fork=True)]))
        self.assertTrue(result.repositories[0].archived and result.repositories[0].fork)

    def test_oversize_and_cancel(self):
        t=Transport([fixture()]*11)
        with self.assertRaises(DiscoveryError):
            search("test","Any","Most starred",top=True,transport=t)
        cancel=threading.Event()
        cancel.set()
        with self.assertRaises(Cancelled):
            search("test","Any","Most starred",cancel=cancel,transport=t)
        self.assertEqual(len(t.calls),1)

    def test_project_browser_is_canonical_and_refuses_bad_identity(self):
        r=search("test","Any","Most starred",transport=Transport([fixture()])).repositories[0]
        with patch("cluckprints.discovery.webbrowser.open",return_value=True) as browser:
            self.assertIn("Invalid repository",open_project(Repo("x","y/releases/tag/z")))
            self.assertIn("Invalid repository",open_project(Repo("x","y","v1")))
            self.assertIn("Invalid repository",open_project(Repo("x","y?example=1")))
            browser.assert_not_called()
            self.assertIn("Browser requested",open_project(r.repo))
            browser.assert_called_once_with("https://github.com/fixture/CluckPrints",new=2)
            browser.return_value=False
            self.assertIn("Could not open browser",open_project(r.repo))
