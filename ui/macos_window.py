import sys


def apply_macos_always_on_top(widget) -> None:
    """Keep floating pet/bubble windows above newly activated macOS apps and across Spaces."""
    if sys.platform != "darwin" or widget is None:
        return
    try:
        import objc
        import AppKit

        win_id = int(widget.winId())
        if not win_id:
            return
        ns_view = objc.objc_object(c_void_p=win_id)
        ns_win = ns_view.window() if hasattr(ns_view, "window") else None
        if ns_win is None:
            return

        # NSStatusWindowLevel (25) stays above standard/floating app windows
        ns_win.setLevel_(AppKit.NSStatusWindowLevel)
        # Qt.WindowType.Tool maps to NSPanel, which hides on deactivate by default
        if hasattr(ns_win, "setHidesOnDeactivate_"):
            ns_win.setHidesOnDeactivate_(False)
        behavior = (
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
        )
        ns_win.setCollectionBehavior_(behavior)
    except Exception:
        pass
