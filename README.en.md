![Hearthstone Harness · Let Codex play Hearthstone on your Mac](.github/media/cover.svg)

<p align="center">
  <img src=".github/media/badges.svg" width="510" alt="macOS · v4.3.2 · Python 3.9+ · 12 offline suites">
  <a href="LICENSE"><img src=".github/media/license.svg" width="144" alt="GPL-3.0-only"></a>
</p>
<p align="center">
  <a href="https://github.com/Bardli/hearthstone-harness/releases/latest/download/hearthstone-harness-mac.zip"><strong>↓ Download Mac source ZIP</strong></a>　·　<a href="https://api.hearthstonejson.com/v1/latest/zhCN/cards.json"><strong>↓ Download zhCN cards.json ↗</strong></a>
</p>
<p align="center">
  <a href="README.md">简体中文</a> · <a href="#quick-start">Quick start</a> · <a href="#how-it-works">How it works</a> · <a href="#setup">Setup</a> · <a href="#faq">FAQ</a> · <a href="#feedback">Feedback</a>
</p>

# Let Codex play Hearthstone on your Mac

You pick the deck. Codex chooses what to keep, what to play and where to attack. The harness reads the game log, executes those decisions and checks each result. Follow the last four actions in the overlay. Press **Space** to stop.

> [!IMPORTANT]
> This guide is in English. The release is calibrated for the **Simplified Chinese client** on the main display, in a window measuring **1512 × 886 or 887 macOS points**. Live play uses the foreground mouse and carries [account risk](#usage-and-license). The offline checks run without Hearthstone.

## Quick start

On your Mac, send this request to Codex or [download the source ZIP](https://github.com/Bardli/hearthstone-harness/releases/latest/download/hearthstone-harness-mac.zip) and open the extracted folder first.

```text
Set up https://github.com/Bardli/hearthstone-harness on this Mac.
Use the current checkout if available. Otherwise clone the repository.
Read README.en.md and AGENTS.md. Check Python and Xcode Command Line Tools.
Run ./hs check and enable Power.log, preserving any existing settings.
Before live play, import a local card file I have permission to use, as described in the README.
Tell me which permissions I need and whether to restart Hearthstone.
Stop after setup. Do not queue or send game input.
```

A successful check reports **12 test suites, 3 simulated confirmations and 0 mouse events**. Grant the required permissions and restart Hearthstone after changing the logging configuration. ### Import the card catalog before live play

[Download the Simplified Chinese cards.json from HearthstoneJSON](https://api.hearthstonejson.com/v1/latest/zhCN/cards.json) or use a compatible copy you have permission to use. If the browser displays JSON, save it as `cards.json`. From the project root, adjust the path if needed and run the following command.

```sh
./hs import-cards "$HOME/Downloads/cards.json"
```

The importer reads local JSON or gzip files and stores IDs, names and effects in the Git-ignored `local/` directory. Use the [full catalog](https://hearthstonejson.com/docs/cards.html) for hero powers and generated cards. For a specific build, select its `zhCN/cards.json` in the [version index](https://api.hearthstonejson.com/v1/). Reimport after updates. Offline checks and replay work without the catalog. Preflight and live play require it. Never attach card files to an issue.

### Try one Practice match

Pick a deck, enter one Practice match and send this request to Codex.

> I’m in Practice. Follow AGENTS.md and play this match with my current deck. Make the decisions yourself. Stop at the result screen.

Keep Hearthstone in front. The service waits for plans from Codex and does not queue games.

## How it works

![Codex sends plans to the harness. The harness checks targets, sends foreground input and reads Power.log to return the updated state.](.github/media/architecture.svg)

- **New information changes the plan.** Codex can submit up to 12 steps together. After a draw, a Discover choice or a random outcome, it reads the new state before deciding how to continue.
- **Opening hand and draws.** The harness waits 21 seconds after the local opening display event and checks the red crosses twice before confirming. After the draw task ends, it waits 3 seconds and checks the hand again.
- **Crowded hands.** Hands of 8, 9 and 10 cards use 27 individually calibrated positions. Missing confirmations pause execution for review.

### Performance

In a replay of 408 states, session-side summaries averaged **184 tokens** per state versus **1,398** for full JSON. The 86.9% reduction applies to state text only. The harness still returns full JSON. To get this saving, the caller must reuse card descriptions and summarize updates.

Across 20 synthetic log updates, median time from append to state output was **59.6 ms** and P95 was 63.5 ms. This excludes model reasoning, animations and mouse input. Run `./hs check` to measure local latency.

## Setup

<details>
<summary>Build and test locally</summary>

Use Python 3.9+ and Xcode Command Line Tools. With an authenticated GitHub CLI, run the following commands. For a downloaded archive, run only the last command from the extracted folder.

```sh
gh repo clone Bardli/hearthstone-harness
cd hearthstone-harness
./hs check
```

Run `./hs replay` to inspect the [sample plan](mac/sample/plan.json) without sending mouse input.

</details>

<details>
<summary>Permissions and logging</summary>

In macOS Privacy &amp; Security, enable Accessibility for input, Screen Recording for window checks and Input Monitoring for the stop key. Check the app running the harness and any listed native helpers.

Update the following section in `~/Library/Preferences/Blizzard/Hearthstone/log.config`, retaining other settings. Restart Hearthstone.

```ini
[Power]
LogLevel=1
FilePrinting=True
ConsolePrinting=False
ScreenPrinting=False
Verbose=True
```

With the game in front, ask Codex to check that `./hs probe` returns `ready: 1`. In Practice, verify that `./hs status` sees the current match.

</details>

<details>
<summary>Single-match commands</summary>

| Task | Command |
| --- | --- |
| Watch without sending input | `./hs watch` |
| Start the service in Practice | `./hs serve --mode practice --arm` |
| Check Standard before queuing | `./hs preflight --mode ranked` |
| Start the service in Standard Ranked | `./hs serve --mode ranked --arm` |
| Inspect the last batch after an interruption | `./hs checkpoint` |

Before Standard Ranked, verify the deck screen shows **标准对战** and preflight reports `ready: true` and `menu: FT_STANDARD`. If preflight requests a restart, restart between games. See [AGENTS.md](AGENTS.md#单局协议) for the single-session protocol.

</details>

## FAQ

**Do I need a separate API key?** The harness does not ask for a model key. Live decisions require a working Codex setup. Your usual usage limits and charges apply.

**Can I use my mouse while it plays?** The release controls the foreground pointer. Wait until the overlay shows **已停手** before taking over. Releasing Space does not resume play.

**What if the session is interrupted?** Have Codex check the last receipts with `./hs checkpoint` and read fresh state from the existing service before continuing. Never replay an uncertain action.

## Feedback

[Report an issue](https://github.com/Bardli/hearthstone-harness/issues/new?template=bug.yml) with the version, mode, turn and time. Include a redacted `Power.log` excerpt from 15 seconds before and after the event and the matching receipt from `journal` in the startup message. For animation or targeting problems, a cropped 5–10 second clip showing the pointer helps. Hide both players’ identities, chats, paths, private decks and notifications. Never upload full logs or credentials.

## Usage and license

This is an independent project. The [Blizzard EULA](https://www.blizzard.com/en-us/legal/08b946df-660a-40e4-a072-1fbde65173b1/blizzard-end-user-license-agreement) prohibits unauthorized automated game control. Live use risks account penalties. You can explore the workflow with offline replay.

**Copyright © 2026 Bardli** · [GPL-3.0-only](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md#english)

Bardli licenses the program source under the GNU General Public License, version 3 only, without warranty. This grant excludes card data, game text and trademarks. Card content belongs to Blizzard Entertainment, Inc. or its respective rights holders. This repository does not distribute the card database.

## Star history

[![Weekly star count, updated when the total changes](.github/media/stars.svg)](https://github.com/Bardli/hearthstone-harness/stargazers)
