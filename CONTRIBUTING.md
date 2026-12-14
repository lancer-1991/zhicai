# 智财 · Zhicai · Contributing

[中文](README.md) · [English](README.en.md) · [Issues](https://github.com/lancer-1991/zhicai/issues/new/choose)

## 复现问题 · Reproduce

从 examples 中的示例开始，说明预期和实际结果。请勿上传账本、账单、银行信息或密码。

Start with the supplied example. Describe expected and actual behavior. Keep ledgers, bank records and passwords private.

- 计划开始月份、初始金额和每月存入 / Start month, initial savings and deposits

## 验证 · Verify

在仓库根目录执行。Python 3.12。建议使用独立的 Python 虚拟环境。

Run from the repository root with Python 3.12. Isolate Python dependencies in a virtual environment.

```powershell
python -m pip install cryptography==46.0.5
python examples/goal.py
python -m unittest discover -s tests -v
```

不包含桌面安装包。未在本次流程中测试完整账单导入或 Go 构建。

Source only. The desktop build and bank import pipeline are outside these checks.

## Pull request

一次修改聚焦一个问题，补充回归测试。提交前检查 git diff --cached，列出已测试的平台和仍待验证的部分。

Keep changes focused and include a regression test. Review the staged diff and identify tested platforms and gaps.
