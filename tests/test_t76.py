"""T76：按标签圈的范围太大、交不给 QMD 筛的时候，要来的一批筛完不够数就多要几倍再筛。规格：docs/10 的 T76。"""
import json
import unittest
from unittest import mock

from kb import search
from tests.support import KBCase
from tests.test_find_tag import doc


class RefetchTest(KBCase):
    IN_SCOPE = (30, 60, 120, 200, 250, 290)          # 带标签的 6 篇在 QMD 的排名里排第几

    def setUp(self):
        super().setUp()
        self.ranking = []
        for pos in range(300):
            if pos in self.IN_SCOPE:
                i = f"in{pos:08d}"
                doc(self.cfg, f"dev/in{pos}.md", i, f"带标签的第 {pos} 名", ["待读"])
            else:
                i = f"no{pos:08d}"
            title = f"带标签的第 {pos} 名" if pos in self.IN_SCOPE else f"第 {pos} 名"
            self.ranking.append({"file": f"qmd://tech-kb/dev/{i}.md", "title": title, "score": 1 - pos / 1000,
                                 "metadata": {"id": i, "category": "dev"}})

    def find(self, ranking=None, deep=False, **kw):
        asks, ranking = [], self.ranking if ranking is None else ranking

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            asks.append((n, flt))
            return json.loads(json.dumps(ranking[:n]))

        def fake_deep(cfg, q, coll, n, flt, rerank):
            asks.append((n, flt))
            return json.loads(json.dumps(ranking[:n]))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake), \
                mock.patch("kb.search._deep", fake_deep), \
                mock.patch.object(search, "IN_MAX", 2), mock.patch.object(search, "OR_MAX", 2):      # 6 篇放不进过滤条件
            res = search.find(self.cfg, "rg", log=False, fallback=False, rescore=False, deep=deep, tag="待读", **kw)
        return [r["title"] for r in res["results"]], asks

    def test_asks_for_more_until_there_are_enough(self):
        titles, asks = self.find(n=3)
        self.assertEqual(asks, [(25, None), (100, None), (400, None)])
        self.assertEqual(titles, ["带标签的第 30 名", "带标签的第 60 名", "带标签的第 120 名"])      # 顺序还是 QMD 的

    def test_stops_when_enough(self):
        titles, asks = self.find(n=2)
        self.assertEqual([a for a, _ in asks], [25, 100])
        self.assertEqual(len(titles), 2)

    def test_stops_when_qmd_has_no_more(self):
        titles, asks = self.find(ranking=self.ranking[:40], n=5)                   # QMD 一共只有 40 条命中
        self.assertEqual([a for a, _ in asks], [25, 100])
        self.assertEqual(titles, ["带标签的第 30 名"])

    def test_first_batch_enough_asks_once(self):
        front = [self.ranking[30], self.ranking[60]] + self.ranking[:23]
        titles, asks = self.find(ranking=front, n=2)
        self.assertEqual([a for a, _ in asks], [25])
        self.assertEqual(len(titles), 2)

    def test_deep_search_stops_at_its_own_cap(self):
        titles, asks = self.find(deep=True, n=5)
        self.assertEqual([a for a, _ in asks], [25, 100])                          # 语义检索慢：最多 100 条
        self.assertEqual(titles, ["带标签的第 30 名", "带标签的第 60 名"])

    def test_filter_that_fits_is_left_to_qmd(self):
        asks = []

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            asks.append((n, flt is not None))
            return json.loads(json.dumps(self.ranking[:n]))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake):
            search.find(self.cfg, "rg", log=False, fallback=False, rescore=False, tag="待读", n=3)
        self.assertEqual(asks, [(3, True)])                                        # 交给 QMD 筛：不多要，也不重来


if __name__ == "__main__":
    unittest.main()
