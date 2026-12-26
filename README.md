![炉石指令台 · Hearthstone Harness · 让你的 Codex 也能打炉石。](.github/media/cover.svg)

<p align="center">
  <img src=".github/media/badges.svg" width="510" alt="macOS · v4.3.2 · Python 3.9+ · 12 组离线测试">
  <a href="LICENSE"><img src=".github/media/license.svg" width="144" alt="GPL-3.0-only"></a>
</p>
<p align="center">
  <a href="https://github.com/Bardli/hearthstone-harness/releases/latest/download/hearthstone-harness-mac.zip"><strong>↓ 下载 Mac 源码 ZIP</strong></a>　·　<a href="https://api.hearthstonejson.com/v1/latest/zhCN/cards.json"><strong>↓ 下载简体中文卡牌数据 ↗</strong></a>
</p>
<p align="center">
  <a href="#快速上手">快速上手</a>　·　<a href="#核心功能">核心功能</a>　·　<a href="#性能与开销">性能</a>　·　<a href="#悬浮窗">悬浮窗</a>　·　<a href="#常见问题">FAQ</a>　·　<a href="#反馈问题">反馈</a>　·　<a href="README.en.md">English</a>
</p>

**你选套牌，Codex 决定怎么打。** 从起手留牌到最后一次攻击，炉石指令台把游戏局面交给 Codex，再按它的计划操作 Mac 上的炉石客户端。你可以在悬浮窗查看进度，随时按 **空格** 停手。

> [!IMPORTANT]
> 支持单人练习和标准天梯。已校准简体中文客户端，主屏窗口为 **1512 × 886 或 887 逻辑点**。实战会占用前台鼠标，并有[账号风险](#使用须知与许可)。离线自检无需启动游戏。

## 快速上手

### 先让 Codex 配好环境

在 Mac 上把这段话发给 Codex。也可以先[下载源码 ZIP](https://github.com/Bardli/hearthstone-harness/releases/latest/download/hearthstone-harness-mac.zip)，解压并在项目目录里打开 Codex。

```text
请帮我配置 https://github.com/Bardli/hearthstone-harness
优先使用已打开的本地副本，否则克隆仓库。阅读 README.md 和 AGENTS.md。
检查 Python 和 Xcode 命令行工具，运行 ./hs check，保留已有配置并启用 Power.log。
离线自检无需牌库。实战前请按 README 的卡牌导入步骤，用我有权使用的本地数据。
告诉我还需开启哪些系统权限、是否需要重启炉石。完成后停手，不排队、不操作游戏。
```

看到下面两行，表示编译和模拟回放成功。接下来按提示授权，修改日志配置后重启炉石。需要手动设置时，展开[安装与检查](#安装与检查)。

```text
✓ 12 组离线测试通过
✓ 模拟回执 3 条，发送鼠标事件 0 次
```

### 实战前导入卡牌

从 [HearthstoneJSON 下载简体中文 cards.json](https://api.hearthstonejson.com/v1/latest/zhCN/cards.json)，或使用你已有权使用的同格式文件。若浏览器直接显示 JSON，请将文件另存为 `cards.json`。在项目根目录执行以下命令。

```sh
./hs import-cards "$HOME/Downloads/cards.json"
```

看到导入条数后即可继续。导入器只读本地文件，将卡牌 ID、名称和效果写入 Git 忽略的 `local/`。游戏更新后可重新导入。缺少牌库时，离线自检和模拟回放仍可用，实战服务和排队预检会停止并提示导入。

<details>
<summary>也可以用终端下载和导入</summary>

```sh
(
  dir="$(mktemp -d)" || exit 1
  trap 'rm -f "$dir/cards.json" && rmdir "$dir"' EXIT
  curl -fL --proto '=https' --proto-redir '=https' --compressed \
    'https://api.hearthstonejson.com/v1/latest/zhCN/cards.json' -o "$dir/cards.json" &&
    ./hs import-cards "$dir/cards.json"
)
```

使用 [完整卡牌列表](https://hearthstonejson.com/docs/cards.html)，以便识别英雄技能和衍生牌。`latest` 会随上游更新，如版本不匹配，请从[版本目录](https://api.hearthstonejson.com/v1/)选择对应构建的 `zhCN/cards.json`。导入器也接受 gzip 格式。请遵守上游条款，不要把原始文件或本地牌库附在反馈里。

</details>

### 先试一局单人练习

自己选好套牌并进入练习，把下面这句话发给 Codex，然后让炉石保持前台。

> 我已进入单人练习。请按 AGENTS.md 用当前套牌打完这一局，由你决定留牌、出牌和攻击。结束后停手，不再排队。

## 核心功能

**同一个回合，抽到不同的牌，下一步也会变。** 比如原计划先过牌、再用随从交换。如果新抽到的牌能直接结束对局，Codex 可以根据新局面改选目标。指令台负责逐步确认动作，出牌策略由 Codex 决定。

![Codex 提交计划，指令台检查并执行，客户端通过 Power.log 返回局面变化](.github/media/architecture.svg)

| 能力 | 对局中的表现 |
| --- | --- |
| **按局面决策** | 从 `Power.log` 提取手牌、法力、场面和合法目标。遇到抽牌、发现或随机结算，先更新局面，再决定下一步。 |
| **连续操作** | 一次可提交最多 **12 步**。每一步先检查目标，再核对游戏回执。结果不明时暂停，避免重复点击。 |
| **起手换牌** | 本方起手展示后等待 **21 秒**。确认前连续两次检查红叉，确认后核对实际退回的牌。 |
| **密集手牌** | 手牌达到 8、9、10 张时，切换到对应的校准表，覆盖 **27 个牌位**。 |
| **标准天梯** | 排队前检查「标准对战」，开局后再用日志核对天梯模式和标准赛制。 |

<details>
<summary>抽牌动画与手牌定位是怎样配合的？</summary>

![抽牌流程示意，检测手牌变化、同步动画、核对回执](.github/media/timing.svg)

日志里的手牌可能先于画面更新。执行器跟踪抽牌任务，任务结束后等待 **3 秒**，在按下鼠标前重新核对手牌顺序和可用动作。悬停检测仅观察手牌局部，用于诊断位置偏差。

[手牌定位](mac/mac_harness.py) · [悬停测试](tests/test_hand_probe.py) · [换牌复核](mac/opening_check.py) · [换牌测试](tests/test_opening_check.py) · [中断恢复](mac/session_guard.py) · [回执测试](tests/test_play_receipt.py)

</details>

## 性能与开销

![局面文本 Token 减少 86.9%，日志更新中位延迟 59.6 毫秒，27 个校准牌位，每批最多 12 步](.github/media/metrics.svg)

- **上下文用量**　对比 408 条历史状态，调用端生成摘要后，每条平均从 **1,398 降到 184 Token**。直接发送完整 JSON 不会获得这部分节省。
- **本地响应**　20 次合成更新中，从追加日志到输出状态的中位数为 **59.6 ms**，P95 为 63.5 ms。该指标不含 Codex 思考、游戏动画或鼠标操作。

<details>
<summary>查看计算方式与复测方法</summary>

按局复用已见卡牌说明，逐次更新费用、属性、合法目标和选择项。执行器仍保留完整状态与校验字段。用 `o200k_base` 逐条计数，完整状态共 570,474 Token，摘要共 74,916 Token。86.9% 只衡量局面文本，不能推算整局费用。私人对局日志未随源码分发。

运行 `./hs check` 可复测本机的日志更新耗时。牌位数量和每批步数是执行器的配置，不能用于推算点击成功率。

</details>

## 悬浮窗

![悬浮窗示意，左侧显示回合和最近四条操作，按空格后右侧显示已停手](.github/media/overlay.svg)

悬浮窗位于炉石窗口左上角，显示当前阶段和最近四条记录。**已提交**表示计划已交给执行器，**已确认**表示收到了游戏回执。图中使用模拟记录。

鼠标点击可以穿透悬浮窗。按下 **空格** 后，标题变为橙色，最近的记录仍然可见。松开空格不会自动恢复，请在 Codex 中明确说「继续」。

<br>

## 安装与检查

<details>
<summary><strong>1　下载、编译和离线回放</strong></summary>

准备 Python 3.9+ 和 Xcode 命令行工具。使用已登录且有访问权限的 GitHub CLI 克隆仓库，或解压[源码包](https://github.com/Bardli/hearthstone-harness/releases/latest)后在根目录执行最后一行。

```sh
gh repo clone Bardli/hearthstone-harness
cd hearthstone-harness
./hs check
```

无需安装第三方 Python 包。用 `./hs replay` 可以单独查看[样例计划](mac/sample/plan.json)的执行轨迹，预期有 3 条模拟回执，`posted` 为 0。

</details>

<details>
<summary><strong>2　开启权限、配置 Power.log 并重启炉石</strong></summary>

在 macOS「系统设置 → 隐私与安全性」中，给运行指令台的应用开启辅助功能（前台操作）、屏幕录制（窗口局部检测）和输入监控（空格停手）。如果系统单独列出原生程序，也请核对它的权限。

在 `~/Library/Preferences/Blizzard/Hearthstone/log.config` 中新增或更新下方段落，保留其他配置。

```ini
[Power]
LogLevel=1
FilePrinting=True
ConsolePrinting=False
ScreenPrinting=False
Verbose=True
```

进入对局后检查 `/Applications/Hearthstone/Logs/Hearthstone_*/Power.log` 是否更新。日志由客户端写入。若排队前返回 `restart_between_games`，请在两局之间重启炉石，保留当前日志。

保持游戏在前台，让 Codex 运行 `./hs probe`，确认 `ready` 为 `1`。进入练习后，用 `./hs status` 核对本局是否已写入日志。

</details>

<details>
<summary><strong>3　单局命令与天梯检查</strong></summary>

| 目的 | 在仓库根目录运行 |
| --- | --- |
| 持续观察，不操作 | `./hs watch` |
| 单人练习，开局后 | `./hs serve --mode practice --arm` |
| 标准天梯，排队前 | `./hs preflight --mode ranked` |
| 标准天梯，开局后 | `./hs serve --mode ranked --arm` |
| 中断后核对回执 | `./hs checkpoint` |

标准天梯需要在套牌页显示「标准对战」，预检同时返回 `ready: true` 和 `menu: FT_STANDARD`。进入对局后还会核对日志中的模式和赛制。

`serve` 等待 Codex 通过标准输入提交计划。协议示例、回执和异常恢复见 [AGENTS.md](AGENTS.md#单局协议)。

</details>

## 常见问题

<details>
<summary>需要 Codex 或额外的 API 密钥吗？</summary>

离线自检和模拟回放不需要 Codex。实战由 Codex 提交计划，请准备可用的 Codex 环境。指令台本身不要求另填模型密钥。Codex 的使用额度和费用取决于你的配置。

</details>

<details>
<summary>能在后台打吗？支持其他屏幕、语言或系统吗？</summary>

实战需要炉石在前台，鼠标会移动。当前发布包仅提供 Mac 版，校准范围见页首。其他窗口尺寸、全屏、外接屏、其他语言客户端、Windows 和 Linux 均不在本发布版的验证范围。

</details>

<details>
<summary>它会自动选套牌、排下一局吗？</summary>

请自己选择套牌。服务绑定当前对局，等待 Codex 提交计划。单独启动服务不会排队或出牌。

</details>

<details>
<summary>我怎样接管？如果会话压缩或中断了呢？</summary>

按空格，确认悬浮窗显示「已停手」后再接管。切换应用时按空格也可能触发停手。恢复前请让 Codex 运行 `./hs checkpoint`，核对回合、最近一批回执和待确认动作，再从原服务读取最新状态。不要重发上一条指令。

</details>

## 反馈问题

客户端更新、显示缩放和动画时序都可能引入 Bug。**遇到一次也欢迎[提交问题 ↗](https://github.com/Bardli/hearthstone-harness/issues/new?template=bug.yml)**，不用为了复现再打一局。

- **日志或执行异常**　请注明版本、模式、回合和发生时间，尽量附上 `Power.log` 中故障前后各 15 秒的片段，以及对应的操作回执。
- **点偏、拖空或动画没结束**　日志能说明游戏收到了什么，却难以还原按下那一刻的画面。最好附 **5–10 秒局部录屏**，保留鼠标指针、手牌或目标区域，标出出错秒数。前后两张截图或文字描述也有帮助。

<details>
<summary>在哪里找日志和操作回执？</summary>

- 游戏日志位于 `/Applications/Hearthstone/Logs/Hearthstone_*/Power.log`。按时间截取相关行，保留事件顺序、时间戳与卡牌实体编号。
- 服务启动时，`listening` 行的 `journal` 字段给出本局回执文件路径。找到对应回合，保留 `actions`、`result`，以及可用的 `hand_attempts` 或 `opening_attempts`。也可以附上当时的 `./hs checkpoint` 输出。
- 无法启动时，直接贴出失败的命令与终端报错即可。

</details>

请将必要片段脱敏后另存为 `.txt`，遮住双方战网昵称、账号 ID、聊天、通知、个人路径和私人套牌信息。请勿上传整份原始日志、凭据或完整桌面录屏。

<br>

## 使用须知与许可

这是独立开发的工具，与暴雪娱乐无隶属关系。暴雪的[最终用户许可协议](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement)禁止未经明确授权的软件自动控制游戏。使用实战功能有账号处罚风险。若只想了解工作流程，可运行离线回放。

**Copyright © 2026 Bardli**　·　[GPL-3.0-only](LICENSE)　·　[第三方声明](THIRD_PARTY_NOTICES.md)

Bardli 的程序源码采用 GNU 通用公共许可证第 3 版（仅此版本），按原样提供，不作担保。卡牌数据、游戏文字和商标不在本项目的授权范围内。卡牌内容版权归 Blizzard Entertainment, Inc. 或相应权利人所有。源码包不包含卡牌数据库。

## Star 趋势

如果这个项目帮到了你，欢迎点一下页面右上角的 **Star**。每周采样一次，仅在总数变化时更新图表。

[![GitHub Star 趋势，按 UTC 日期记录仓库的 Star 总数](.github/media/stars.svg)](https://github.com/Bardli/hearthstone-harness/stargazers)
