# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep fixed dialog controls reachable at the actual Tk font/DPI size."""


def keep_dialog_minimum(window, content, width, height, *messages, fit_width=False):
    """The content grid has a short scrollable list as its sole expanding row.

    Let Tk measure the fixed controls and wrapped messages. A static minimum
    in pixels cannot account for Windows font scaling or longer status text.
    Coalesce recalculation and cancel it when the window is destroyed.
    """
    pending = None

    def apply():
        nonlocal pending
        pending = None
        if window.winfo_exists():
            # The label geometry requests are processed before measuring.
            content.update_idletasks()
            if window.winfo_exists():
                window.minsize(max(width, content.winfo_reqwidth()) if fit_width else width,
                               max(height, content.winfo_reqheight()))

    def schedule(*_):
        nonlocal pending
        if pending is None:
            pending = window.after_idle(apply)

    def destroyed(event):
        nonlocal pending
        if event.widget is window:
            if pending is not None:
                window.after_cancel(pending)
                pending = None
            for variable, trace in traces:
                variable.trace_remove("write", trace)

    traces = [(var, var.trace_add("write", schedule)) for var in messages]
    window.bind("<Destroy>", destroyed, add="+")
    window.minsize(width, height)
    schedule()
