# Send native Windows notifications and process activation.


import queue
import time
import uuid
from xml.sax.saxutils import escape

from trisbackup.localization import notice
from trisbackup.messages import message_text
from trisbackup.notifications import preferences as policy
from trisbackup.notifications import windows_mode

APPID = "TrisBackup.Desktop"


# Build the XML from Windows notification.
def content(title, text, audible=False):
    # Norma the contents before showing them.
    def clean(v):
        return escape("".join(c for c in str(v) if c in "\t\n" or ord(c) >= 32)[:240])

    return (
        '<toast duration="long"><visual><binding template="ToastGeneric"><text>'
        + clean(notice(title))
        + "</text><text>"
        + clean(notice(text, preserve=True))
        + "</text></binding></visual>"
        + (
            '<audio src="ms-winsoundevent:Notification.Default"/>'
            if audible
            else '<audio silent="true"/>'
        )
        + "</toast>"
    )


# Publishes native notifications and caters to Windows responses.
class Toast:
    # Initialize this object's state and dependencies.
    def __init__(self, app, restore, report, inline, appid=APPID):
        self.app = app
        self.restore = restore
        self.report = report
        self.inline = inline
        self.id = appid
        self.jobs = queue.SimpleQueue()
        self.active = {}
        self.early55 = set()
        self.status = lambda message: None
        self.latest = None
        self.latest_test = None
        self.last_mode = None
        self.diagnosis55 = lambda text: None
        self.timer = app.after(200, self.dispatch)

    # Keeps the result of the most recent sending even if Windows responded out of order.
    def update_status(self, tag, title, description):
        if tag == self.latest:
            self.status(f"{time.strftime('%H:%M:%S')}  ·  {title}\n{description}")

    # Check the implementation notification permits.
    def permissions55(self):
        try:
            from winrt.windows.ui.notifications import ToastNotificationManager as M

            setting = M.create_toast_notifier_with_id(self.id).setting
            if int(setting):
                self.diagnosis55(policy.blocked(int(setting)))
            elif getattr(self, "locked55", False):
                self.diagnosis55("")
            self.locked55 = bool(int(setting))
        except (ImportError, AttributeError, ValueError, TypeError, OSError):
            pass

    # Gets the visible identifiers at the notify centre.
    def history(self):
        from winrt.windows.ui.notifications import ToastNotificationManager as M

        try:
            items = M.history.get_history(self.id)
        except (AttributeError, TypeError):
            items = M.history.get_history_with_id(self.id)
        return {t.tag for t in items}

    # Check the necessary conditions for native warnings.
    def check(self, tag, title, callback=None):
        if tag not in self.active:
            self.early55.discard(tag)
            return
        try:
            ok = tag in self.history()
            self.report(
                (
                    message_text("windows.windows_saved_in_notification_center", after=" ")
                    if ok
                    else message_text(
                        "windows.windows_no_confirmation_from_notification_center", after=" "
                    )
                )
                + title
            )
            note = policy.result(ok, tag in self.early55)
            if tag == self.latest or self.latest is None:
                self.diagnosis55(note if not ok or tag in self.early55 else "")
        except Exception:
            self.report(message_text("windows.windows_notification_history_unavailable"))
            note = message_text("windows.windows_denied_access_to_notification_history_press")
            if tag == self.latest or self.latest is None:
                self.diagnosis55(note)
        if callback:
            self.update_status(tag, title, message_text("windows.delivery_test"))
        else:
            self.update_status(tag, title, note)
        self.early55.discard(tag)
        if callback and tag in self.active and self.latest_test in (None, tag):
            callback(note)

    # Sends the native information and controls the response.
    def send(self, title, text, action=None, mirrored=False, callback=None, audible=False):
        tag = self.latest = uuid.uuid4().hex[:16]
        if callback:
            self.latest_test = tag
        self.last_mode = windows_mode.read()
        self.report("Windows · " + windows_mode.LABELS[self.last_mode] + " · " + title)
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, "Software\\Classes\\AppUserModelId\\" + self.id
            ):
                pass
            from winrt.windows.data.xml.dom import XmlDocument
            from winrt.windows.ui.notifications import NotificationSetting, ToastNotification
            from winrt.windows.ui.notifications import ToastNotificationManager as M

            sender = M.create_toast_notifier_with_id(self.id)
            try:
                setting = sender.setting
            except OSError as er:
                if er.winerror != -2147023728:
                    raise
                setting = None
            if setting is not None and setting != NotificationSetting.ENABLED:
                self.report(
                    message_text("windows.windows_notifications_disabled", after=" ") + title
                )
                if not mirrored:
                    self.inline(title, text, action)
                self.locked55 = True
                note = policy.blocked(int(setting))
                self.diagnosis55(note)
                self.update_status(tag, title, message_text("windows.delivery_blocked_by_windows"))
                if callback:
                    callback(note)
                return True
            xml = XmlDocument()
            xml.load_xml(content(title, text, audible))
            toast = ToastNotification(xml)
            toast.suppress_popup = False
            toast.tag = tag
            toast.group = "respaldo"
            jobs = self.jobs
            toast.add_activated(lambda *_: jobs.put(("open", tag)))
            toast.add_failed(lambda *_: jobs.put(("fail", tag)))
            toast.add_dismissed(
                lambda s, e: jobs.put(
                    (
                        "dismiss",
                        tag,
                        getattr(
                            getattr(e, "reason", None), "name", message_text("windows.unknown")
                        ),
                        time.monotonic(),
                    )
                )
            )
            sent = time.monotonic()
            sender.show(toast)
            self.active[tag] = (toast, title, text, action, sent, mirrored, callback)
            while len(self.active) > 32:
                self.active.pop(next(iter(self.active)))
            self.update_status(
                tag, title, message_text("windows.sent_waiting_for_windows_to_respond")
            )
            self.report(message_text("windows.windows_native_notification_sent", after=" ") + title)
            self.app.after(2300, lambda: self.check(tag, title, callback))
            return True
        except Exception as ex:
            self.update_status(
                tag, title, message_text("windows.could_not_deliver_the_alert_to_windows")
            )
            self.report(
                message_text("windows.windows_native_service_unavailable", after=" ")
                + type(ex).__name__
            )
            self.diagnosis55(message_text("windows.could_not_reach_windows_check_installation_and"))
            return False

    # Redistribute outstanding events to their managers.
    def dispatch(self):
        self.timer = self.app.after(200, self.dispatch)
        while not self.jobs.empty():
            event, tag, *reason = self.jobs.get()
            if tag not in self.active:
                continue
            toast, title, text, action, sent, mirrored, callback = self.active[tag]
            if event in ("open", "fail"):
                self.active.pop(tag, None)
            if event == "open":
                self.report(
                    message_text("windows.windows_notification_opened_by_user", after=" ") + title
                )
                self.update_status(
                    tag, title, message_text("windows.opened_from_a_windows_notification")
                )
                if callback and tag == self.latest_test:
                    callback(message_text("windows.test_opened_from_windows"))
                self.restore()
                if action:
                    action()
            elif event == "fail":
                self.report(message_text("windows.windows_delivery_failed", after=" ") + title)
                if not mirrored:
                    self.inline(title, text, action)
                self.update_status(tag, title, message_text("windows.delivery_failed"))
                if tag == self.latest:
                    self.diagnosis55(message_text("windows.windows_reported_a_delivery_failure"))
                if callback and tag == self.latest_test:
                    callback(message_text("windows.windows_reported_a_delivery_failure"))
            elif event == "dismiss":
                # The interface thread can serve the event several seconds later.
                elapsed = (reason[1] if len(reason) > 1 else time.monotonic()) - sent
                self.report(
                    message_text(
                        "windows.windows_banner_dismissed_s_since_sent",
                        f"{title}",
                        f"{reason[0]}",
                        f"{elapsed:.1f}",
                    )
                )
                if reason[0] == "USER_CANCELED":
                    self.active.pop(tag, None)
                    self.update_status(tag, title, message_text("windows.dismissed_by_user"))
                    if self.latest in (None, tag):
                        self.diagnosis55("")
                    if callback and self.latest_test in (None, tag):
                        callback(message_text("windows.you_dismissed_the_test_notification"))
                    continue
                if elapsed < 2 and reason[0] == "TIMED_OUT":
                    self.early55.add(tag)
                    if not mirrored:
                        self.inline(title, text, action)

    # Unleash the active resources of native warnings.
    def close(self):
        self.app.after_cancel(self.timer)
        self.active.clear()


# Check your chosen settings before saving them.
def test54(native, action, callback):
    if not native or not native.send(
        message_text("windows.tris_backup_test"),
        message_text("windows.click_to_confirm_this_test_and_return"),
        action,
        mirrored=True,
        callback=callback,
    ):
        callback(message_text("windows.could_not_send_the_test_check_the"))
