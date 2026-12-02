# monday.com

Browse recently used monday.com boards, all their active items, and ask monday AI Sidekick what to do next.

## Usage

The home screen offers two choices: **Boards** and **Sidekick**. Use
**Left / Right** to pick one and **Select** to open it. Sidekick works on its
own, so you can still ask monday AI questions even if boards fail to load.

**Boards**

- **Up / Down** – choose a recent board or move through its items
- **Left / Right** – jump between groups
- **Select** – open a board or refresh its items
- **Menu** – ask Sidekick "What should I do next?" about the open board
- **Back** – return to recent boards, then home

The app lists your five most recently used active boards. Choose one to load
all of its active items page by page. The footer shows the selected item's
owner and due date, when available. Asking Sidekick about a board sends a
compact snapshot (up to 3,000 characters) to monday AI; it does not change the
board.

**Sidekick**

- **Left / Right** – choose a question: what to do next, what's urgent, prep
  for my meetings, plan my day at GitHub Universe, a productivity tip, or how
  monday.com can help your team
- **Select** – ask monday AI (no board data is sent)
- **Up / Down** – scroll the answer
- **Back** – return home

## Requirements

- Wi-Fi configured in Settings (`WIFI_SSID` / `WIFI_PASSWORD`) with a reasonable signal; on a weak network monday.com requests can time out.
- `MONDAY_API_TOKEN` in `secrets.py`. Find it in monday.com under
  **Profile > Developers > API token**.
- Sidekick uses monday's `run_prompt` AI mutation (API version `2026-10`). Your
  account needs **External AI gateway access** enabled, and each question uses
  monday AI credits.

Put real values only in the `secrets.py` on your badge (the root of the
`BADGER` USB drive), never in source control.
