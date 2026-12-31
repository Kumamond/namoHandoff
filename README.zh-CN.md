# namoHandoff

一个可以中途停下来的小型编程 Agent。换个进程，只带上代码和最多 4 KiB 的交接记录，还能记住用户最初的要求吗？[English](README.md)

这个实验里有个有趣的 bug。两个 Agent 各写了一份 CSV 导出代码，公开测试全绿。其中一个少写了三个字节。

```diff
-    return output.getvalue().encode("utf-8")
+    return output.getvalue().encode("utf-8-sig")
```

客户用旧版 Excel 打开库存表，要求文件开头带上 UTF-8 字节序标记（`EF BB BF`）。这句话在对话里写得清清楚楚。接着，测试程序打印了 5,025 字节的通过日志。

[Agent 循环](namo/agent.py)写了 59 行 Python，[四种交接策略](namo/handoff.py)加起来 57 行。想知道那三个字节是怎么丢的，可以先看这两个文件。

## 先跑一次

准备好 Python 3.9 或更新版本。克隆仓库后，回放只用标准库，无需联网或登录。

```sh
git clone https://github.com/Kumamond/namoHandoff.git
cd namoHandoff
python3 -m namo replay --record demo/live.json
```

这是一次真实 Codex 运行的回放。最有意思的是最后四行。

```text
B   tail         4096 B   FORMAT   0/5   73 6b 75 2c 6e 61
    return output.getvalue().encode("utf-8")
B   structured    469 B   PASS     5/5   ef bb bf 73 6b 75
    return output.getvalue().encode("utf-8-sig")
```

Agent A 合并完分页库存后，我们从同一份代码启动了两次 B。两个新进程都没有旧会话。一个拿到日志末尾的 4,096 字节，另一个拿到[这份 469 字节的交接文件](demo/HANDOFF.md)。里面保留了用户原话、改动过的文件名和测试日志的最后一行。

[第一份 CSV](demo/tail.csv) 和 [第二份 CSV](demo/structured.csv) 除了开头三个字节，其余内容完全相同。把客户的要求[反过来](demo/reverse.json)，这次 Agent 也正确地去掉了 BOM。

![从用户提出要求到逐字节验收的实际运行回放](demo/namoHandoff.gif)

想逐步查看两次接手的完整输入和输出，下载仓库后用浏览器打开 [demo/index.html](demo/index.html)。

## 少给它一个字节

不调用模型也能看到交接策略的局限。把预算从 242 字节调到 241 字节试试。

```sh
python3 -m namo pack demo/events.json --budget 242
python3 -m namo pack demo/events.json --budget 241
```

242 字节时，Excel 那条要求还在。少给一个字节，整条要求就没了。

原因在 [pack()](namo/handoff.py#L13) 里。它优先保留最新的用户消息，上一条要能完整放下才会加入。于是“请继续导出”留了下来，具体要怎么导出却丢了。

想改代码，可以从这里开始。能不能把关键要求装进 128 字节？记得拿[要求相反的两个客户](namo/grading.py#L9-L10)都试一遍。给所有文件都加 BOM，只能做对一半。

## 让模型重新做一次

登录 Codex CLI 后运行

```sh
python3 -m namo demo
```

这会把[练习项目](examples/stockroom)和提示发给模型，消耗 Codex 额度。生成的代码在本机跑，无需本地 GPU。默认使用 CLI 选择的模型，也可以设置 `NAMO_MODEL`。

想看看交接到底带走了什么，可以在 A 完成后停下来，读一遍交接文件。再开一个终端，回到仓库根目录执行最后一行。

```sh
python3 -m namo start --case bom-off --out runs/a
cat runs/a/checkpoint/HANDOFF.md
python3 -m namo resume runs/a/checkpoint --out runs/b
```

只复制 `runs/a/checkpoint/` 就够了。里面有三个项目文件和一份交接记录。B 实际收到的第一条请求保存在 `runs/b/session.json`。单独运行 `resume` 只做公开测试。运行 `demo` 时，等 B 写完代码，另一个进程还会做[客户验收](namo/grading.py)。

## 为什么要成对测试？

我们在同一个小项目里试了六对相反的要求。表头要保留还是去掉，分隔符用逗号还是分号，等等。**一对里的两位客户都拿到正确的文件，才算通过一对。**

```sh
python3 -m namo replay --all
```

| B 收到的内容 | 平均字节数 | 通过场景 | 通过对数 | A 结束后的模型调用 |
| --- | ---: | ---: | ---: | ---: |
| 末尾 4 KiB | 4,096 | 6/12 | 0/6 | 12 |
| 模型摘要 | 767 | 12/12 | 6/6 | 24 |
| 结构化交接 | 440 | 12/12 | 6/6 | 12 |
| 不限长度的完整历史 | 5,636 | 12/12 | 6/6 | 12 |

截断后的 12 条请求完全相同。即使一个偏好也没记住，按默认值写就能对六次。这就是为什么要把相反的要求放在一起测。

普通模型摘要也全对了。这里直接保留用户原话，每次交接省掉一次模型调用。实验特意让日志长到足以挤掉早期要求，12 个场景都来自同一个练习，每种策略各跑一次。[实验方法、用量和局限](docs/experiment.md)

## 复核结果

```sh
python3 -m unittest discover -v
python3 -m namo replay --all --verify   # 离线重跑保存的代码
python3 -m namo bench --out runs/new   # 重新调用模型，原实验共调用 61 次
```

实时运行、离线验收和部分测试会执行 Python 代码，请先检查代码。运行器使用 macOS 的 `sandbox-exec` 或 Linux 的 `bwrap`，本次实测平台为 macOS。请在一次性环境中处理不可信代码。[执行说明](docs/experiment.md#execution) · [MIT](LICENSE)
