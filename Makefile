# 常用的开发命令。每一条都只是把 README 和 docs/11-AI-DEV-GUIDE.md 里的命令起了个名字。
PY ?= python3

.PHONY: help install test e2e lint sync check build ext bench accept clean

help:            ## 列出这些命令
	@grep -E '^[a-z0-9]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## */\t/'

install:         ## 以可编辑方式安装，带全部转换库和保险箱依赖
	$(PY) -m pip install -e ".[dev]"

test:            ## 全部测试，浏览器测试跳过（约 12 分钟，不联网）
	$(PY) -m unittest discover -s tests

e2e:             ## 连浏览器测试一起跑（要 Node 的 Playwright 和 Chromium，约 16 分钟）
	KB_E2E=1 $(PY) -m unittest discover -s tests

lint:            ## 静态检查：没用到的导入和变量、写错的名字（要先 pip install ruff；CI 里的同一步）
	ruff check --select F kb scripts tests

sync:            ## 改了 design/*.css、kb/web 的 sodium.js 和 vault.js、代码块规则之后同步各份副本
	$(PY) scripts/sync_templates.py

check: sync      ## 各份副本是否一致（CI 里的同一步）
	git diff --exit-code -- kb/web/app.css extension

build:           ## 打发版包并在全新的虚拟环境里冒烟，产物在 dist/
	$(PY) scripts/build_release.py --smoke

ext:             ## 打浏览器扩展的两个安装包和源码包
	$(PY) scripts/build_extension.py

bench:           ## 造一个 5000 篇的临时库，量不调用模型的那些功能要多久（约 1 分钟）
	$(PY) scripts/bench_scale.py

accept:          ## 装好之后跑一遍验收（临时知识库，不碰你的库）；带模型：make accept ARGS="--config ~/kb/kb.toml"
	$(PY) scripts/acceptance.py $(ARGS)

clean:           ## 删掉构建产物和测试截图
	rm -rf build dist *.egg-info tests/e2e/_out
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
