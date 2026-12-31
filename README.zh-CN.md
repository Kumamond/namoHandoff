# namoHandoff

一个能在任务中途换手的 Python 编程 Agent。**找回一条遗漏的要求后，它怎么知道自己已经找全了？** [English](README.md)

有一次，Agent 接手了一个 CSV 导出任务。交接记录提示，之前有用户消息被省略了。它打开 `customer.txt`，读到这么一条要求。

> 仓库的解析器会把 BOM 当成第一个字段的一部分。不要加 UTF-8 BOM，哪怕库存为空也不要加。

它停下来问了这么一句。

> 交接里说有用户消息被省略了。除了不要加 UTF-8 BOM，您对表头、字段顺序、分隔符、换行符或引号还有别的要求吗？

做实验的人知道，一共只漏了**一条**。Agent 不知道。文件告诉了它客户要什么，却没说这是不是全部。

## 你来接手

[下载仓库](https://github.com/Kumamond/namoHandoff/archive/refs/heads/main.zip)，解压后双击 [demo/takeover.html](demo/takeover.html)。先选一个动作，再看模型当时查了什么、写了什么、问了什么。

也可以在终端回放上面这次运行，看到模型的英文原话。只需 Python 3.9 或更新版本，无需安装依赖、联网或调用模型。

```sh
git clone https://github.com/Kumamond/namoHandoff.git
cd namoHandoff
python3 -m namo ask --lookup --show 13
```

甲用老版 Excel，要求 CSV 开头带三个字节 `EF BB BF`，也就是字节顺序标记（BOM）。乙的解析器要求禁止 BOM。两种文件都能通过公开测试。[项目规范](examples/stockroom/SPEC.md)默认不加 BOM，客户明确提了要求就按客户的来。

我们复制了三份仓库，唯一的区别藏在同名文件里。用[几行 Python](namo/lookup.py) 让三个分支共用同一次模型决策。只有工具真的返回了不同证据，它们接下来的输入才会分开。

```text
                     ┌─ 必须加 BOM    → 写出 utf-8-sig
读取 customer.txt ───┼─ 禁止加 BOM    → 追问是否还有别的要求
                     └─ 原消息找不到  → 询问客户想要的格式
```

## 改动一个字节

我们故意做了一份有缺陷的交接。开头那条“禁止加 BOM”和最后那句“请完成导出”，原样保留只需 190 字节。我们却截取了测试日志的末尾，把客户要求挤掉了。下面两份交接都是 512 字节，只有这一行末尾的符号不同。

```diff
-User messages omitted (0=no, 1=yes, ?=unknown): ?
+User messages omitted (0=no, 1=yes, ?=unknown): 1
```

客户没再说明最终要求时，**16 组接手，第一步全都去读了文件**。读完之后呢？

| 消息遗漏状态 | 两位客户都拿到正确文件 | 正确交付 | 停下来追问 |
| --- | ---: | ---: | ---: |
| `?` 不知道有没有遗漏 | 8/8 组 | 16/16 | 0/16 |
| `1` 确定有遗漏 | 1/8 组 | 7/16 | 9/16 |

23 份交付的文件全部正确。逐条看那 9 次追问，Agent 每次都复述对了 BOM 要求，问的是还有没有别的要求。追问后实验结束，我们没有模拟用户回复。

第三个分支里，文件写着“原消息无法找回”，16 组全部追问。再让客户重新说清楚最终要求，另外 32 组全部直接写对，连旧档案都没打开。

建议对照看**第 5、13、24 组**里禁止 BOM 的分支。第 5 组和第 13 组的输入只差一个字节。第 13 组和第 24 组在读档前、读档后分别收到完全相同的输入，却一次追问，一次直接写完。

```sh
python3 -m namo ask --lookup     # 全部 48 组，录制时调用了 96 次模型
python3 -m namo ask              # 拿掉档案，再改变追问的代价
```

拿掉档案，使用普通提示时，明确警告组有 7/8 次追问，状态未知组是 0/8。写明“交付错误文件的代价是 10，追问是 1”，未知组就变成了 8/8。这段话也再次提醒了模型可以提问。

这是同一个 Codex 模型在一道小题上的重复试验。[实验设计、完整计数和局限](docs/ask.md)

## 如果你能控制发送端

先试试直接抄用户原话。在[另一组实验](docs/experiment.md#just-copy-the-user)里，这样平均只用 **300 字节**，12 个要求全部通过。截取最后 4 KiB 只能做对 6 个，恰好是符合默认值的那一半。

```sh
python3 -m namo replay --record demo/live.json   # 两份程序，导出的文件相差三个字节
python3 -m namo pack demo/events.json --budget 242 --require 2 --explain
```

再试试 241。保不住第 2 条时，程序会拒绝输出，告诉你还差多少字节。你可以[导入本地 Codex、Claude Code、OpenCode 或 DSH 记录](docs/cli-formats.md)。只抄原话也有弱点。用户说[“照刚才的样例导出”](docs/placement.md)，样例却在工具返回里，这时该留什么？

## 动手改改

从 [Agent 循环](namo/agent.py)、[它看到的内容](namo/context.py) 和 [怎么制造信息缺口](namo/ask.py) 开始。如果让你设计这份交接，你会在档案里多写什么，让接手者能判断自己有没有**找全**？

现场跑一次用 `python3 -m namo demo`。它会通过已登录的 Codex CLI 把示例和提示发给模型，消耗你的额度，并在本机执行生成的 Python。无需 GPU。[分两次启动和接手](docs/experiment.md#stop-and-resume) · [重跑实验](docs/ask.md#reproduce)

`python3 -m unittest discover` 和 `--verify` 也可能执行 Python，请先检查代码。[隔离方式](docs/experiment.md#execution) · [MIT](LICENSE)
