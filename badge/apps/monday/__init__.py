"""
monday.com board on your badge, with monday AI Sidekick.

The home screen splits the app in two: Boards shows your recently used
monday.com boards and every active item in a selected board; Sidekick asks
monday AI a question through the run_prompt mutation, with or without a board.
Needs Wi-Fi and MONDAY_API_TOKEN in secrets.py.

Controls:
* Left / Right = Choose Boards or Sidekick, jump between groups, or change
  the Sidekick question
* Up / Down = Select a recent board, move through items or scroll an answer
* Select = Open / refresh / ask
* Menu = Ask Sidekick about the open board
* Back = Go back one screen
"""

import gc
import os
import sys

APP_DIR = "/system/apps/monday"
try:
    os.chdir(APP_DIR)
    sys.path.insert(0, APP_DIR)
except OSError:
    pass

import missing_details
import monday_api

try:
    import secrets
except ImportError:
    secrets = None

badge.mode(HIRES | VSYNC)
screen.antialias = image.X2
screen.fill_rule = image.EVEN_ODD

W, H = screen.width, screen.height
HEADER_H = 38
FOOTER_H = 22
LIST_TOP = HEADER_H + 4
LIST_BOTTOM = H - FOOTER_H - 2
ROW_H = 22
PILL_W = 86

BOARD_QUESTION = "What should I do next?"
QUESTIONS = (
    "What should I do next?",
    "What's urgent?",
    "Prep for my meetings",
    "Plan my day at GitHub Universe",
    "Give me a quick productivity tip",
    "How can monday.com help my team?",
)
WIFI_TIMEOUT = 10
WIFI_RETRIES = 100000

text_font = missing_details.mona_sans()
monday_logo = image.load("monday-logo.png")
sidekick_icon = image.load("sidekick-icon.png")

bg = color.rgb(246, 247, 251)
ink = color.rgb(50, 51, 56)
soft = color.rgb(103, 104, 121)
line = color.rgb(208, 212, 228)
white = color.rgb(255, 255, 255)
purple = color.rgb(97, 97, 255)
purple_dark = color.rgb(64, 54, 189)
selected_bg = color.rgb(204, 229, 255)
warning = color.rgb(223, 47, 74)


def setting(key):
    return str(getattr(secrets, key, "") or "").strip()


TOKEN = setting("MONDAY_API_TOKEN")
WIFI_MISSING = missing_details.missing("WIFI_SSID")
if not WIFI_MISSING:
    import wifi
    wifi.connect(timeout=WIFI_TIMEOUT, retries=WIFI_RETRIES)

recent_boards = []
selected_board = 0
board = None
board_cursor = None
rows = []          # ("group", group) or ("item", item, group)
cursor = 0         # index into rows; always an item row when there are items
scroll = 0         # first visible row
view = "home"      # "home", "recent", "board", or "sidekick"
home_choice = 0    # 0 = Boards, 1 = Sidekick
question_index = 0
sidekick_board = None  # board snapshot Sidekick is asking about, if any
answer = None
answer_lines = []
answer_scroll = 0
error = None       # (where, message)
retried = False
pending = None     # "recent", "board", "next", or "ask"
pending_frames = 0


# --- text helpers ----------------------------------------------------------

def measure(text, size):
    return screen.measure_text(text, font_size=size)[0]


def fit(text, width, size):
    if measure(text, size) <= width:
        return text
    while text and measure(text + "...", size) > width:
        text = text[:-1]
    return text.rstrip() + "..."


def wrap(text, width, size):
    out = []
    for paragraph in text.replace("\r", "").split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            trial = word if not current else current + " " + word
            if measure(trial, size) <= width:
                current = trial
            else:
                if current:
                    out.append(current)
                current = fit(word, width, size)
        out.append(current)
    while out and not out[-1]:
        out.pop()
    return out


def rgb(triple, alpha=255):
    return color.rgb(triple[0], triple[1], triple[2], alpha)


# --- board model -----------------------------------------------------------

def set_board(new_board):
    global board, board_cursor, rows, cursor, scroll, answer, answer_lines, view
    board = new_board
    board_cursor = new_board["cursor"]
    rows = []
    for group in board["groups"]:
        rows.append(("group", group))
        for item in group["items"]:
            rows.append(("item", item, group))
    cursor = next((i for i, row in enumerate(rows) if row[0] == "item"), 0)
    scroll = 0
    answer = None
    answer_lines = []
    view = "board"
    gc.collect()


def item_rows():
    return [i for i, row in enumerate(rows) if row[0] == "item"]


def move(step):
    global cursor
    items = item_rows()
    if not items:
        return
    position = items.index(cursor) if cursor in items else 0
    cursor = items[max(0, min(len(items) - 1, position + step))]


def jump_group(step):
    global cursor
    headers = [i for i, row in enumerate(rows) if row[0] == "group"]
    current = max([h for h in headers if h <= cursor] or [0])
    index = headers.index(current) + step if current in headers else 0
    while 0 <= index < len(headers):
        start = headers[index]
        if start + 1 < len(rows) and rows[start + 1][0] == "item":
            cursor = start + 1
            return
        index += step


def keep_visible():
    global scroll
    visible = (LIST_BOTTOM - LIST_TOP) // ROW_H
    top = cursor
    if top > 0 and rows[top - 1][0] == "group":
        top -= 1  # show the group header above its first item
    if top < scroll:
        scroll = top
    if cursor >= scroll + visible:
        scroll = cursor - visible + 1


# --- drawing ---------------------------------------------------------------

def draw_logo(x, y):
    screen.blit(monday_logo, rect(x, y, 48, 29))


def draw_header(title, subtitle=None, tint=None, sidekick=False):
    screen.pen = tint or white
    screen.rectangle(0, 0, W, HEADER_H)
    screen.pen = line
    screen.rectangle(0, HEADER_H - 1, W, 1)
    if sidekick:
        screen.blit(sidekick_icon, rect(20, (HEADER_H - 28) // 2, 28, 28))
    else:
        draw_logo(10, (HEADER_H - 29) // 2)
    screen.font = text_font
    screen.pen = white if tint else ink
    screen.text(fit(title, W - 78, 18), 64, 6, 18)
    if subtitle:
        screen.pen = color.rgb(220, 220, 255) if tint else soft
        screen.text(fit(subtitle, W - 78, 11), 64, 24, 11)


def draw_footer(hint):
    screen.pen = white
    screen.rectangle(0, H - FOOTER_H, W, FOOTER_H)
    screen.pen = line
    screen.rectangle(0, H - FOOTER_H, W, 1)
    screen.font = text_font
    screen.pen = soft
    screen.text(fit(hint, W - 16, 11), 8, H - FOOTER_H + 5, 11)


def draw_pill(item, x, y):
    screen.pen = rgb(item["status_color"])
    screen.shape(shape.rounded_rectangle(x, y + 2, PILL_W, ROW_H - 4, 4))
    label = fit(item["status"] or "-", PILL_W - 8, 11)
    screen.pen = white
    screen.text(label, x + (PILL_W - measure(label, 11)) / 2, y + 5, 11)


def draw_home():
    draw_header("monday.com", "Choose what to open")
    card_w = (W - 36) // 2
    card_h = LIST_BOTTOM - LIST_TOP - 16
    top = LIST_TOP + 8
    screen.font = text_font
    for index, label in enumerate(("Boards", "Sidekick")):
        x = 12 + index * (card_w + 12)
        chosen = index == home_choice
        screen.pen = purple if chosen else line
        screen.shape(shape.rounded_rectangle(x - 2, top - 2, card_w + 4, card_h + 4, 10))
        screen.pen = selected_bg if chosen else white
        screen.shape(shape.rounded_rectangle(x, top, card_w, card_h, 9))
        if index == 0:
            screen.blit(monday_logo, rect(x + (card_w - 80) // 2, top + 24, 80, 48))
            note = "Recent boards"
        else:
            screen.blit(sidekick_icon, rect(x + (card_w - 56) // 2, top + 20, 56, 56))
            note = "Ask monday AI"
        screen.pen = ink
        screen.text(label, x + (card_w - measure(label, 18)) / 2, top + 92, 18)
        screen.pen = soft
        screen.text(note, x + (card_w - measure(note, 11)) / 2, top + 116, 11)
    draw_footer("LEFT/RIGHT choose   SELECT open")


def draw_recent_boards():
    draw_header("Recent boards")
    if not recent_boards:
        screen.pen = soft
        screen.text("No active boards found.", 18, LIST_TOP + 22, 14)
        draw_footer("SELECT retry")
        return

    visible = max(1, (LIST_BOTTOM - LIST_TOP) // 38)
    first = max(0, min(selected_board, len(recent_boards) - visible))
    y = LIST_TOP
    screen.font = text_font
    for index in range(first, min(first + visible, len(recent_boards))):
        recent = recent_boards[index]
        if index == selected_board:
            screen.pen = selected_bg
        else:
            screen.pen = white
        screen.shape(shape.rounded_rectangle(8, y, W - 16, 31, 5))
        screen.pen = purple if index == selected_board else line
        screen.rectangle(8, y + 5, 4, 21)
        screen.pen = ink
        screen.text(fit(recent["name"], W - 80, 14), 20, y + 4, 14)
        count = recent.get("items_count") or 0
        count_text = str(count)
        screen.pen = soft
        screen.text(count_text, W - 18 - measure(count_text, 11), y + 8, 11)
        y += 38
    draw_footer("UP/DOWN choose   SELECT open   BACK home")


def draw_board():
    count = sum(len(group["items"]) for group in board["groups"])
    draw_header(board["name"], "%d items  -  %d groups" %
                (count, len(board["groups"])))
    keep_visible()

    y = LIST_TOP
    screen.font = text_font
    for index in range(scroll, len(rows)):
        if y + ROW_H > LIST_BOTTOM:
            break
        row = rows[index]
        if row[0] == "group":
            group = row[1]
            screen.pen = rgb(group["color"])
            screen.shape(shape.rounded_rectangle(8, y + 5, 4, 12, 2))
            screen.text(fit(group["title"], W - 30, 14), 18, y + 3, 14)
        else:
            item, group = row[1], row[2]
            if index == cursor:
                screen.pen = selected_bg
                screen.rectangle(8, y, W - 16, ROW_H)
            else:
                screen.pen = white
                screen.rectangle(8, y, W - 16, ROW_H)
            screen.pen = rgb(group["color"])
            screen.rectangle(8, y, 4, ROW_H)
            screen.pen = line
            screen.rectangle(12, y + ROW_H - 1, W - 20, 1)
            screen.pen = ink
            screen.text(fit(item["name"], W - PILL_W - 36, 13), 18, y + 4, 13)
            draw_pill(item, W - 12 - PILL_W, y)
        y += ROW_H

    if not item_rows():
        screen.pen = soft
        screen.text("This board has no items yet.", 18, LIST_TOP + 30, 13)

    hint = "SELECT refresh   MENU Sidekick   BACK boards"
    if cursor < len(rows) and rows[cursor][0] == "item":
        item = rows[cursor][1]
        details = [part for part in (item["people"], item["date"]) if part]
        if details:
            hint = fit("  -  ".join(details) + "   |   MENU Sidekick",
                       W - 16, 10)
    draw_footer(hint)


def draw_spinner(x, y):
    screen.pen = color.rgb(97, 97, 255, 50)
    screen.shape(shape.arc(x, y, 12, 16, 0, 360))
    turned = badge.ticks / 1100 * 360
    screen.pen = purple
    screen.shape(shape.arc(x, y, 12, 16, turned, turned + 90))


def answer_visible():
    return (H - FOOTER_H - 6 - (HEADER_H + 40) - 12) // 17


def current_question():
    return BOARD_QUESTION if sidekick_board else QUESTIONS[question_index]


def draw_sidekick():
    draw_header("Sidekick", sidekick_board["name"] if sidekick_board else "monday AI",
                purple, sidekick=True)

    # the question bubble, right aligned like a chat
    screen.font = text_font
    question = current_question()
    if not sidekick_board:
        question = "< " + question + " >" if answer is None else question
    question = fit(question, W - 40, 13)
    qw = measure(question, 13) + 20
    screen.pen = purple_dark
    screen.shape(shape.rounded_rectangle(W - 10 - qw, HEADER_H + 8, qw, 24, 8))
    screen.pen = white
    screen.text(question, W - qw, HEADER_H + 12, 13)

    top = HEADER_H + 40
    bottom = H - FOOTER_H - 6
    screen.pen = white
    screen.shape(shape.rounded_rectangle(10, top, W - 20, bottom - top, 8))

    if pending == "ask":
        draw_spinner(W / 2, top + 50)
        screen.pen = soft
        label = "Sidekick is thinking..."
        screen.text(label, (W - measure(label, 13)) / 2, top + 78, 13)
        draw_footer("Sending board snapshot to monday AI" if sidekick_board
                    else "Asking monday AI")
        return

    back = "BACK board" if sidekick_board else "BACK home"
    if answer is None:
        screen.pen = ink
        if sidekick_board:
            screen.text("Select to send a snapshot of this board", 20, top + 14, 13)
            screen.text("to monday AI for a recommendation.", 20, top + 32, 13)
            draw_footer("SELECT ask   " + back)
        else:
            screen.text("Pick a question with LEFT/RIGHT,", 20, top + 14, 13)
            screen.text("then press SELECT to ask monday AI.", 20, top + 32, 13)
            draw_footer("LEFT/RIGHT question   SELECT ask   " + back)
        return

    visible = answer_visible()
    for i, text in enumerate(answer_lines[answer_scroll:answer_scroll + visible]):
        screen.pen = ink
        screen.text(text, 20, top + 6 + i * 17, 13)
    if len(answer_lines) > visible:
        screen.pen = line
        screen.rectangle(W - 16, top + 8, 2, bottom - top - 16)
        bar = max(12, (bottom - top - 16) * visible // len(answer_lines))
        span = bottom - top - 16 - bar
        travel = max(1, len(answer_lines) - visible)
        screen.pen = purple
        screen.rectangle(W - 16, top + 8 + span * answer_scroll // travel, 2, bar)
    hint = "UP/DOWN scroll   SELECT ask again   " + back
    if not sidekick_board:
        hint = "UP/DOWN scroll   L/R new question   " + back
    draw_footer(hint)


def draw_message(title, body, spinning=False, tone=None, sidekick=False):
    if sidekick:
        draw_header("Sidekick", "monday AI", purple, sidekick=True)
    else:
        draw_header("monday.com")
    screen.font = text_font
    screen.pen = tone or ink
    screen.text(title, (W - measure(title, 18)) / 2, 70, 18)
    screen.pen = soft
    for i, text in enumerate(wrap(body, W - 50, 12)[:6]):
        screen.text(text, (W - measure(text, 12)) / 2, 100 + i * 16, 12)
    if spinning:
        draw_spinner(W / 2, 200)


def draw_error():
    where, message, retry = error
    draw_message("Couldn't " + where, message, tone=warning, sidekick=retry == "ask")
    draw_footer("SELECT retry   BACK")


# --- network work ----------------------------------------------------------

def start(kind):
    global pending, pending_frames, error, retried
    pending = kind
    pending_frames = 0
    error = None
    retried = False


def friendly(reason):
    code = reason.args[0] if isinstance(reason, OSError) and reason.args else None
    if code in (110, 116, -110):
        return ("monday.com timed out. The Wi-Fi signal may be weak; "
                "move closer to the access point and press SELECT.")
    if code in (-2, -3, -202):
        return "No internet on this Wi-Fi (couldn't look up api.monday.com)."
    if code == 12:
        return "The badge ran out of memory. Press SELECT to try again."
    return str(reason) or type(reason).__name__


def run_pending():
    """Do the blocking call once a loading frame has been shown."""
    global pending, pending_frames, error, answer, answer_lines, answer_scroll
    global recent_boards, selected_board, board, board_cursor, retried
    pending_frames += 1
    if pending_frames < 2:
        return
    kind = pending
    try:
        if kind == "recent":
            recent_boards = monday_api.fetch_recent_boards(TOKEN)
            selected_board = min(selected_board, max(0, len(recent_boards) - 1))
            if not recent_boards:
                error = ("find recent boards", "No active recent boards were found.", "recent")
                pending = None
            else:
                pending = None
        elif kind == "board":
            if not recent_boards:
                raise monday_api.MondayError("No recent boards are available.")
            board = monday_api.fetch_board(
                TOKEN, recent_boards[selected_board]["id"])
            set_board(board)
            board_cursor = board["cursor"]
            pending = "next" if board_cursor else None
            pending_frames = 0
        elif kind == "next":
            board_cursor = monday_api.fetch_next_page(TOKEN, board, board_cursor)
            pending = "next" if board_cursor else None
            pending_frames = 0
        else:
            answer = monday_api.ask_sidekick(TOKEN, sidekick_board, current_question())
            answer_lines = wrap(answer, W - 44, 13)
            answer_scroll = 0
            pending = None
    except (OSError, ValueError, KeyError, TypeError, monday_api.MondayError) as reason:
        gc.collect()
        if isinstance(reason, OSError) and not retried:
            retried = True
            pending_frames = 0
            return
        where = "find recent boards" if kind == "recent" else (
            "reach Sidekick" if kind == "ask" else "load board")
        error = (where, friendly(reason), kind)
        pending = None
    gc.collect()


# --- loop ------------------------------------------------------------------

def open_sidekick(with_board):
    global view, sidekick_board, answer, answer_lines, answer_scroll
    view = "sidekick"
    sidekick_board = with_board
    answer = None
    answer_lines = []
    answer_scroll = 0


def handle_input():
    global view, answer_scroll, error, selected_board, board, board_cursor
    global home_choice, question_index, answer, answer_lines
    if error:
        if badge.pressed(BUTTON_SELECT):
            start(error[2])
        elif badge.pressed(BUTTON_BACK):
            kind = error[2]
            error = None
            if kind == "recent":
                view = "home"
            elif kind == "ask":
                view = "sidekick"
            else:
                view = "board" if board else "recent"
        return

    if view == "home":
        if badge.pressed(BUTTON_LEFT) or badge.pressed(BUTTON_UP):
            home_choice = 0
        if badge.pressed(BUTTON_RIGHT) or badge.pressed(BUTTON_DOWN):
            home_choice = 1
        if badge.pressed(BUTTON_SELECT):
            if home_choice == 0:
                view = "recent"
                if not recent_boards:
                    start("recent")
            else:
                open_sidekick(None)
    elif view == "recent":
        if badge.pressed(BUTTON_UP):
            selected_board = max(0, selected_board - 1)
        if badge.pressed(BUTTON_DOWN):
            selected_board = min(len(recent_boards) - 1, selected_board + 1)
        if badge.pressed(BUTTON_SELECT):
            if recent_boards:
                board = None
                board_cursor = None
                view = "board"
                start("board")
            else:
                start("recent")
        elif badge.pressed(BUTTON_BACK):
            view = "home"
    elif view == "board":
        if badge.pressed(BUTTON_UP):
            move(-1)
        if badge.pressed(BUTTON_DOWN):
            move(1)
        if badge.pressed(BUTTON_LEFT):
            jump_group(-1)
        if badge.pressed(BUTTON_RIGHT):
            jump_group(1)
        if badge.pressed(BUTTON_SELECT):
            start("board")
        elif badge.pressed(BUTTON_MENU):
            open_sidekick(board)
        elif badge.pressed(BUTTON_BACK):
            view = "recent"
    else:
        if badge.pressed(BUTTON_BACK):
            view = "board" if sidekick_board else "home"
            return
        if badge.pressed(BUTTON_UP):
            answer_scroll = max(0, answer_scroll - 1)
        if badge.pressed(BUTTON_DOWN):
            answer_scroll = min(max(0, len(answer_lines) - answer_visible()), answer_scroll + 1)
        if not sidekick_board:
            step = (1 if badge.pressed(BUTTON_RIGHT) else 0) - (1 if badge.pressed(BUTTON_LEFT) else 0)
            if step:
                question_index = (question_index + step) % len(QUESTIONS)
                answer = None
                answer_lines = []
        if badge.pressed(BUTTON_SELECT):
            start("ask")


def update():
    screen.pen = bg
    screen.rectangle(0, 0, W, H)

    if WIFI_MISSING:
        missing_details.show(WIFI_MISSING, lambda: draw_header("monday.com"))
        return
    if not TOKEN:
        draw_message("Connect monday.com",
                     "Set MONDAY_API_TOKEN in secrets.py. "
                     "The app will find your recently used boards.")
        draw_footer("HOME back to apps")
        return
    if not wifi.connect():
        code, saying = wifi.status()
        draw_message("Connecting to Wi-Fi...", saying, True, warning if code < 0 else None)
        return

    if pending:
        if pending == "recent":
            draw_message("Finding boards...", "Checking your recently used boards", True)
        elif pending == "board" or pending == "next":
            loaded = sum(len(group["items"]) for group in board["groups"]) if board else 0
            draw_message("Loading all items...", "%d items loaded" % loaded, True)
        else:
            draw_sidekick()
        run_pending()
        return

    handle_input()
    if error:
        draw_error()
    elif view == "home":
        draw_home()
    elif view == "recent":
        draw_recent_boards()
    elif view == "sidekick":
        draw_sidekick()
    elif board is None:
        draw_message("Loading board...", "Fetching its first page of items", True)
    else:
        draw_board()


run(update)
