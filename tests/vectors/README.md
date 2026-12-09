# 规则的验收用例

这个目录里是“规则说了算”的那几处行为的验收用例。每个文件是一组输入和期望输出，期望值是人写的规格，不是从实现里导出来的。
规则改了先改这里，再改实现；实现和这里不一致时以这里为准。

| 文件 | 管什么 | 谁要通过 |
|---|---|---|
| `remind_parse.json` | 提醒的一句话怎么认出时间 | `kb.remind.parse` |
| `sensitive.json` | 入库前的敏感信息扫描（`scan`）；短输入的“放进保险箱”提示（`hint`） | `kb.sensitive.scan`、`kb.sensitive.hint`；网页 `rules.js` 的 `secretHint` |
| `commands.json` | 斜杠命令的名字、别名和匹配顺序 | 网页 `rules.js` 的 `CMDS`、`matchCommands` |
| `link_tags.json` | 网址旁边的文字分成标签和说明 | `kb.quick.split_tags`；网页 `rules.js` 的 `splitTags` |
| `find_tag.json` | 查找时输入里的 `#词` 认成标签 | 网页 `rules.js` 的 `hashTag`、`hashTyping` |
| `tag_norm.json` | 两个标签是不是同一个（`pairs`）；扩展标签栏的拆分和去重（`ext_split`） | `kb.tags.norm_key`；网页 `rules.js` 的 `tagNorm`；扩展 `lib.js` 的 `KB.tagNorm`、`KB.splitTags` |

约定：

- 用例里带 `"task": "T16"` 的，要等那个任务做完才通过。运行器（`tests/test_vectors.py`）里有一张“还没做完的任务”表，表里的任务对应的用例按“预期失败”跑：现在失败算正常，意外通过会报出来。任务做完时把它从表里去掉。“不该命中”的反例（期望是空集合或 `null`）在规则还没做时本来就通过，不算意外通过。
- `commands.json` 的 `table` 里的行也可以带 `task`：任务还没做完时，运行器把这一行和它在各条 `expect` 里的名字一起拿掉再比较。
- 运行：`python3 -m unittest tests.test_vectors`。网页那份规则单独跑：`node tests/vectors_node.js`（还有没做完的任务时前面加 `KB_VECTORS_PENDING=T25` 这样的环境变量）。
- 用例里的 `why` 是给人看的理由，运行器不读。
- 代码块的还原不在这里：它有自己的整页样本（`tests/samples/`）。
- 不要为了让测试通过去改期望值。期望值确实写错了时，在提交说明里写明改了哪条、为什么。
