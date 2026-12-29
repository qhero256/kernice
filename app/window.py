# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Kernice's own window in Linux (WebKitGTK). The address comes by stdin: in the arguments every process could read it."""
import os
import subprocess
import sys

# WebKitGTK 2.4x draws through DMA-BUF, which fails with some drivers (NVIDIA 470, virtual machines): the window stays empty.
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")

from gi import require_version  # noqa: E402

require_version("Gtk", "3.0")
try:
    require_version("WebKit2", "4.1")
except ValueError:
    require_version("WebKit2", "4.0")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

URL, ICON, FOLDER = sys.stdin.readline().strip(), sys.argv[1], sys.argv[2]
LOCAL = URL.split("#")[0].rstrip("/")


def policy(_view, decision, kind):
    if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
        uri = decision.get_navigation_action().get_request().get_uri()
        if not uri.startswith(LOCAL + "/") or kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            if uri.startswith("https://"):
                subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    return False


GLib.set_prgname("kernice")
win = Gtk.Window(title="Kernice")
try:   # never bigger than the screen without its panels
    area = Gdk.Display.get_default().get_monitor(0).get_workarea()
    room = (area.width - 20, area.height - 50) if area.width > 0 and area.height > 0 else (1180, 780)
except AttributeError:
    room = (1180, 780)
win.set_default_size(min(1180, room[0]), min(780, room[1]))
try:
    win.set_icon_from_file(ICON)
except GLib.Error:   # an icon is not worth failing for
    pass
store = WebKit2.WebsiteDataManager(base_data_directory=FOLDER, base_cache_directory=FOLDER)
context = WebKit2.WebContext.new_with_website_data_manager(store)
context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)     # the least memory
view = WebKit2.WebView(web_context=context, settings=WebKit2.Settings(enable_developer_extras=False, javascript_can_open_windows_automatically=False, enable_page_cache=False))
dark = Gdk.RGBA()
dark.parse("#0a1220")
view.set_background_color(dark)   # no white flash while it loads
crashes = []


def crashed(v, _why):
    """The process of the page died (a driver, little memory): it is drawn again instead of leaving an empty window."""
    crashes.append(1)
    if len(crashes) <= 3:
        v.reload()


view.connect("web-process-terminated", crashed)
view.connect("decide-policy", policy)
win.add(view)
win.connect("destroy", Gtk.main_quit)
view.load_uri(URL)
win.show_all()
print("ready", flush=True)
Gtk.main()
