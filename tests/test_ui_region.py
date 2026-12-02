from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect  # noqa: E402

from paiv.ui.region import RegionSelector  # noqa: E402


@pytest.fixture
def selector(qt_app):
    widget = RegionSelector()
    yield widget
    widget.hide()
    widget.deleteLater()


def test_confirm_translates_local_selection_to_global(selector):
    selected = []
    selector.selected.connect(selected.append)
    selector._origin_global = QPoint(1000, 500)
    selector._selection = QRect(10, 20, 100, 50)

    selector._confirm()

    assert selected == [QRect(1010, 520, 100, 50)]


def test_cancel_emits_once(selector):
    cancelled = []
    selector.cancelled.connect(lambda: cancelled.append(True))
    selector._cancel()
    selector._cancel()
    assert cancelled == [True]
