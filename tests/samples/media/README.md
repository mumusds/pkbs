# 图片和表格样本（T33）

六个精简过的真实页面，都是 T32 试用时正文提取器丢了图片或表格的那几种结构。
测试是 `tests/test_media.py` 的 `SamplesTest`：每个样本转换一遍，图片地址和表格数要和 `index.json` 登记的一致。

| 样本 | 结构 |
|---|---|
| `tidb-span` | 图片包在 `span.expandable-image` 里，页面外层容器叫 `doc-feature-banner` |
| `k8s-figure` | SVG 图放在 `figure.diagram-medium` 里 |
| `mdn-svg` | 四张 SVG 图；页尾一张单列的表不换 |
| `webdev-tables` | 三张 SVG 图；两张第一列是链接的对照表 |
| `segmentfault-noext` | 图片地址没有扩展名 |
| `python-table` | docutils 的表格，表头格子里有换行 |

`index.json` 里每一项：`url` 原网址；`structure` 结构；`reduce_drop` 精简时多去掉的元素；
`before` 是 T33 之前（不换占位符）转出来的图片、表格数，只做记录，不测（提取器升级后可能变）；
`images` 是现在应当转出来的图片地址，按先后顺序；`tables` 是表格数。

## 样本是怎么来的

整页留下，文字全部换掉：

```bash
python3 tests/samples/media/reduce.py 原始页面.html "https://原来的网址" tests/samples/media/<名字>.html --drop '//nav' --drop '//aside' --drop '//footer' --drop '//*[@role="navigation"]'
```

- 和代码块样本不同，这里留整个 `<body>`：丢不丢图片、表格，提取器看的是整页的结构，只留正文容器就测不出来了。
- 字母换成 x、汉字换成“文”，数字、标点、空白不动；图片地址换成 `img.example` 上的编号，只留扩展名和有没有参数；链接一律换成 `#`。
- 页面太大时用 `--drop` 多去掉一些（XPath）。去掉以后要再核对一遍：不换占位符时仍然丢，换了以后补得回来，和原页面一样。
- 原始页面放在仓库外面，用完删掉。`test_samples_hold_no_original_text` 检查样本里没有留下原文。
