# 许可范围与第三方声明

[English](#english)

## 项目代码

Copyright © 2026 Bardli

Bardli 以 [GNU 通用公共许可证第 3 版](LICENSE)（仅此版本，`GPL-3.0-only`）授权本项目中有权授权的程序源码，包括原有核心代码、Mac 适配、启动脚本、测试和维护脚本。源码文件中的 SPDX 标识指明版本。许可证末尾的示例文本不改变本项目的版本选择。

项目维护者确认其有权按上述条款授权原有代码。该授权不延伸到下列第三方材料。项目对第三方材料的说明不限制 GPL 对程序源码授予的权利。

## 卡牌数据

卡牌名称、效果文字等游戏内容的版权归 Blizzard Entertainment, Inc. 或相应权利人所有。**代码的 GPL 授权不包括卡牌数据。** 本仓库和源码包均不附带卡牌数据库。

README 中的[简体中文卡牌数据链接](https://api.hearthstonejson.com/v1/latest/zhCN/cards.json)指向第三方服务 [HearthstoneJSON](https://hearthstonejson.com/)。该站将网站本身的 CC0 许可与 JSON 中暴雪享有版权的数据区分开来。请仅导入有权使用的数据，并遵守来源方条款。导入器只处理本地文件。

## 游戏内容与外部组件

- **游戏内容**　《炉石传说》、游戏文字、名称、商标和其他游戏素材的权利归 Blizzard Entertainment, Inc. 或相应权利人所有。代码、样例和测试中出现的游戏内容同样不在本项目的授权范围内。本项目独立开发，未获暴雪背书。参见[暴雪最终用户许可协议](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement)。
- **运行和编译环境**　Python 及其标准库、macOS 系统框架、Xcode 命令行工具由用户环境提供。仓库不随附这些组件的副本。参见 [Python 许可](https://docs.python.org/3/license.html) 和 [Apple 开发者协议](https://developer.apple.com/support/terms/)。
- **项目维护**　Star 趋势工作流调用 GitHub CLI 和 [actions/checkout](https://github.com/actions/checkout/blob/d23441a48e516b6c34aea4fa41551a30e30af803/LICENSE)（MIT）。工作流按提交引用该 Action，仓库不随附其实现。

## English

**Copyright © 2026 Bardli.** Hearthstone Harness is free software. You may redistribute and modify Bardli’s program source under the terms of the [GNU General Public License](LICENSE) as published by the Free Software Foundation, version 3 only (`GPL-3.0-only`). This includes the original core, Mac integration, launcher, tests and maintenance scripts. The maintainer confirmed authority to license the original code. The program comes without warranty, including any implied warranty of merchantability or fitness for a particular purpose.

**Card data.** Blizzard Entertainment, Inc. or the respective rights holders own the game content, including card names and effects. The project does not license these materials under the GPL or bundle the card database. The [Simplified Chinese catalog](https://api.hearthstonejson.com/v1/latest/zhCN/cards.json) is hosted by [HearthstoneJSON](https://hearthstonejson.com/), which distinguishes its CC0 website license from Blizzard's rights in the data. Only import files you have permission to use and follow the source terms. The importer processes local files only.

**Game content.** Hearthstone, card text, game names, trademarks and other game materials remain the property of Blizzard Entertainment, Inc. or their respective holders, including where referenced in examples, tests or source. The project grants no rights in these materials. This is an independent project. See the [Blizzard EULA](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement).

**External tools.** Python and its standard library, macOS frameworks and Xcode Command Line Tools come from the user's environment. The star chart workflow invokes GitHub CLI and references the MIT-licensed `actions/checkout` by commit. These components are not bundled. The links above identify the applicable notices. These third-party notices do not restrict rights granted under the GPL for the covered program source.
