# 智财 Zhicai

**简体中文** · [English](README.en.md) · [Contributing](CONTRIBUTING.md) · [v1.27](CHANGELOG.md)

Zhicai is an offline personal finance app for Windows. Reconcile WeChat Pay, Alipay, and bank statements, track spending, and see how your savings compare with your monthly goals. [Read the English guide →](README.en.md)

一款在 Windows 本地运行的个人财务规划工具。用 Python 和 PySide6 编写桌面界面，使用 Go 调用 [ezBookkeeping v2.2.0](https://github.com/mayswind/ezbookkeeping/tree/v2.2.0) 的账单转换组件。日常记账无需启动 Web 服务或注册账号。

当前源码对应智财 **1.27**。本仓库仅提供源码及构建说明。首次构建需要联网获取依赖。

## 跨年储蓄示例

[示例脚本](examples/goal.py)只调用计划计算模块，不打开个人账本。目标为 1,200 元，初始存款 200 元。11 月存入 250 元，12 月存入 150 元。

| 2026 年 12 月末 | 2027 年 1 月 | 2027 年 2 月 |
| --- | --- | --- |
| 已存 600 元 | 还需存 300 元 | 再存 300 元达标 |

12 月已有记录，剩余月份从 1 月算起。到期日为 2027 年 2 月 28 日。

运行方式见[贡献指南](CONTRIBUTING.md)。

## 可以做什么

- **月度趋势**　在「财务总览」对比资产、固定收入、负债和投资。单击月份查看构成，双击进入对应模块。保存账本时会记录当月贷款本金和持仓汇总，缺少历史记录的月份留空。
- **账单归集**　导入微信、支付宝及部分银行的流水，预览跨来源重复项，核对本人互转，批量设置交易对方和用途。银行格式可能变化，请核对笔数和金额后再入账。
- **收支分析**　按月、按年查看分类占比，按交易对方查看双向往来，追踪收入和支出。
- **预算与资产**　管理固定收支、贷款月供、信用卡还款、投资持仓及房产、车辆等固定资产。
- **储蓄计划**　将目标拆成年度和月度金额，对比计划曲线和实际净存入，查找少存月份，计算剩余月需金额。历史结余仅用于试算。

## 从源码运行

在 Windows 10/11 x64 的 PowerShell 中执行。已测试的环境是 Git、Python 3.12 x64 和 Go 1.27.5。确保 `python`、`git` 和 `go` 在 PATH 中可用。

```powershell
git clone https://github.com/lancer-1991/zhicai.git
Set-Location zhicai
python -m venv .venv
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install -r requirements.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -SelfTest
python .\desktop\desk.py
```

构建脚本在 `.build/ezbookkeeping` 检出上游 v2.2.0，核对提交 `056a1ea2e72a1586bfa11b4cb0e196c7296587de` 后，以只读模块模式编译 `desktop/ezimport.exe`。Go 依赖使用上游的 go.mod 和 go.sum。构建脚本不会启动账本，`-SelfTest` 使用测试数据运行自检，结果写入 `desktop/test.log`，成功时以 `OK` 开头。外部银行样张和邮件样本不在仓库内，对应测试会跳过。

以后的启动命令可在项目根目录执行。

```powershell
.\.venv\Scripts\python.exe .\desktop\desk.py
```

## 先用示例账本体验

1. 打开侧栏的「体验示例账本」。
2. 进入「目标与预测 → 储蓄目标」，选中演示计划，点击「计划与曲线」。
3. 在曲线上选中某个月，打开「差距来源」，双击一行即可回到相应月份。示例账本的修改不会写入个人账本。

## 数据与开发

源码模式把账本放在 `desktop/Data/`，默认账本可能是明文。要换电脑，请从应用内导出备份，再在另一台电脑恢复。不同副本不会自动合并。

- `desktop/desk.py` 是桌面入口。`engine.py` 管理账本、导出和备份，金额以整数分计算。
- `bridge.go` 提供本地账单转换。`bankpdf.py`、`extra_banks.py` 和 `cardmail.py` 处理多种账单格式，`reconcile.py` 负责核对。
- `savings.py`、`billbudget.py`、`recurring.py` 和 `portfolio.py` 包含规划与计算逻辑。

仓库默认只跟踪指定源码和文档。添加模块时请同步更新 `.gitignore`。请用虚构数据复现问题，提交前检查 `git diff --cached`。不要在提交、Issue 或截图中附上真实账单、账本、密码、银行卡号、联系人或个人路径。

## 许可与致谢

智财的原创代码采用 [MIT 许可证](LICENSE)。感谢 ezBookkeeping 提供账单转换组件。本项目独立维护，依赖及上游许可见 [THIRD_PARTY.md](THIRD_PARTY.md)。
