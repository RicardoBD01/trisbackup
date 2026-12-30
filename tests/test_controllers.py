# Exercise controllers behavior in an isolated test environment.
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from trisbackup.backup import batches
from trisbackup.controllers import synchronization
from trisbackup.controllers.application import Application
from trisbackup.version import VERSION


# Create an isolated desk session and check your actions before entering the Tk loop.
def run_test():
    ctx = Application()
    with patch.object(ctx, "test_startup"), patch.object(ctx, "start_cycles"):
        ctx.launch()
    try:
        assert ctx.base == Path.cwd() / "test_profile"
        assert f"Tris Backup {VERSION}" in ctx.app.title()
        a = dict(id="a" * 32, provider="onedrive", alias="Personal", days=0, gb=0)
        c = dict(
            id="b" * 32,
            account=a["id"],
            name="Patio",
            ip="192.0.2.1",
            direct=True,
            start="2026-01-02 12:00:00",
            cloud="Casa",
            mins=60,
            dir=str(ctx.base / "camara"),
        )
        ctx.accounts.append(a)
        ctx.cams.append(c)
        ctx.profile_controller.refresh()
        assert ctx.profile_controller.selected(ctx.camera_table, ctx.cams) is c
        assert "OneDrive / Personal" in ctx.profile_controller.summary()
        rows = [
            ["2026-01-01 01:00:00", "2026-01-01 01:05:00", 2000000],
            ["2026-01-01 01:05:00", "2026-01-01 01:10:00", 3000000],
        ]
        batches.save(
            batches.path(ctx.base, c, "indice"), dict(rows=rows, stamp="2026-01-02 12:00:00")
        )
        sel = ctx.pending_controller
        sel.reload_data()
        assert sel.selected_item()["rows"] == rows
        sel.batch_limit.set("3")
        assert sel.selected_item()["rows"] == rows[:1]
        sel.batch_limit.set("0")
        assert str(ctx.sync_button.cget("state")) == "disabled"
        sel.batch_limit.set("5")
        assert str(ctx.sync_button.cget("state")) == "normal"
        job = sel.selected_item()
        job["cap33"] = 5
        batches.save(batches.path(ctx.base, c, "plan"), job)
        sel.reload_data()
        assert ctx.sync_button.cget("text") == "Reanudar tanda"
        assert sel.selected_item() == job
        # Test the automatic cycle without starting a transfer or expecting the complete interval.
        with (
            patch.object(synchronization, "cycle", return_value=[]) as cycle,
            patch.object(
                synchronization, "wait_pending", side_effect=lambda *args, **kwargs: ctx.stop.set()
            ) as wait,
            patch.object(ctx.profile_controller, "task", side_effect=lambda label, run: run()),
            patch.object(ctx.view, "active", return_value=False),
            patch.object(sel, "index_recordings") as index,
        ):
            ctx.sync_controller.execute("loop", automatic=True)
            cycle.assert_called_once()
            assert cycle.call_args.args[3] == [(a, [c])]
            assert not cycle.call_args.kwargs["allow_cleanup"]
            index.assert_called_once()
            wait.assert_called_once()
            assert wait.call_args.args[7] == 600
            assert ctx.stop.is_set()
        assert (ctx.base / "cycles.jsonl").is_file()
    finally:
        ctx.explorer.close()
        ctx.app.destroy()
        ctx.guard.close()


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.object(sys, "argv", ["application.py", "--prueba-inicio"]),
    ):
        previous_item = Path.cwd()
        try:
            os.chdir(temp)
            run_test()
        finally:
            os.chdir(previous_item)
