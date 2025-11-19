"""Regression tests for the full-width track map redesign."""

from __future__ import annotations

import importlib
import importlib.util
from importlib.machinery import ModuleSpec
from pathlib import Path
import sys
from typing import Any, Dict
from types import ModuleType, SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_ROOT = REPO_ROOT / "frontend"
REALTIME_UI_PATH = FRONTEND_ROOT / "dashboard" / "sections" / "realtime_ui.py"
for candidate in (REPO_ROOT, FRONTEND_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

_TRACK_MAP_CALL: Dict[str, Any] = {}
_LIVE_DATA_MODULE_NAME = "dashboard.sections.live_data"


def _install_pandas_stub() -> None:
    if "pandas" in sys.modules:
        return
    pandas_module = ModuleType("pandas")
    pandas_module.Series = lambda *args, **kwargs: {"args": args, "kwargs": kwargs}  # type: ignore[attr-defined]
    pandas_module.DataFrame = type("DataFrame", (), {})  # type: ignore[attr-defined]
    pandas_module.read_csv = lambda *_, **__: None  # type: ignore[attr-defined]
    sys.modules["pandas"] = pandas_module


def _install_plotly_stub() -> None:
    if "plotly" in sys.modules:
        return

    class _Figure:
        def __init__(self, *_, **__):
            self.layout = SimpleNamespace()

        def add_trace(self, *_args, **__kwargs):
            return self

        def update_layout(self, **kwargs: Any) -> "_Figure":
            for key, value in kwargs.items():
                setattr(self.layout, key, value)
            return self

    class _Trace:
        def __init__(self, *_, **__):
            pass

    plotly_module = ModuleType("plotly")
    graph_objects_module = ModuleType("plotly.graph_objects")
    graph_objects_module.Figure = _Figure  # type: ignore[attr-defined]
    graph_objects_module.Indicator = _Trace  # type: ignore[attr-defined]
    graph_objects_module.Scatter = _Trace  # type: ignore[attr-defined]
    plotly_module.graph_objects = graph_objects_module  # type: ignore[attr-defined]
    sys.modules["plotly"] = plotly_module
    sys.modules["plotly.graph_objects"] = graph_objects_module


def _install_streamlit_stub() -> None:
    if "streamlit" in sys.modules:
        return

    def _no_op(*_, **__):
        return None

    class _Widget:
        def __getattr__(self, _name: str):
            return _no_op

        def __call__(self, *args, **kwargs):
            return _no_op(*args, **kwargs)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    streamlit_module = ModuleType("streamlit")
    streamlit_module.session_state = {}
    streamlit_module.cache_data = lambda *_, **__: (lambda func: func)  # type: ignore[attr-defined]
    streamlit_module.sidebar = _Widget()  # type: ignore[attr-defined]
    streamlit_module.columns = lambda spec: tuple(_Widget() for _ in range(len(spec)))  # type: ignore[attr-defined]
    streamlit_module.expander = lambda *_, **__: _Widget()  # type: ignore[attr-defined]
    streamlit_module.title = _no_op  # type: ignore[attr-defined]
    streamlit_module.subheader = _no_op  # type: ignore[attr-defined]
    streamlit_module.plotly_chart = _no_op  # type: ignore[attr-defined]
    streamlit_module.info = _no_op  # type: ignore[attr-defined]
    streamlit_module.caption = _no_op  # type: ignore[attr-defined]
    streamlit_module.metric = _no_op  # type: ignore[attr-defined]
    streamlit_module.selectbox = lambda *_, **__: None  # type: ignore[attr-defined]
    streamlit_module.text_input = lambda *_, **__: ""  # type: ignore[attr-defined]
    streamlit_module.button = lambda *_, **__: False  # type: ignore[attr-defined]
    streamlit_module.rerun = _no_op  # type: ignore[attr-defined]
    streamlit_module.bar_chart = _no_op  # type: ignore[attr-defined]
    streamlit_module.header = _no_op  # type: ignore[attr-defined]
    streamlit_module.caption = _no_op  # type: ignore[attr-defined]
    sys.modules["streamlit"] = streamlit_module


def _install_live_data_stub() -> None:
    """Provide a lightweight render_track_map to avoid optional dependencies."""
    dashboard_pkg = importlib.import_module("dashboard")
    sections_name = "dashboard.sections"
    sections_pkg = sys.modules.get(sections_name)
    if sections_pkg is None:
        sections_pkg = ModuleType(sections_name)
        sections_pkg.__path__ = [str(FRONTEND_ROOT / "dashboard" / "sections")]
        sections_pkg.__package__ = sections_name
        sections_pkg.__spec__ = ModuleSpec(sections_name, loader=None, is_package=True)
        sys.modules[sections_name] = sections_pkg
    setattr(dashboard_pkg, "sections", sections_pkg)

    if _LIVE_DATA_MODULE_NAME in sys.modules:
        return

    class _FakeFigure:
        def __init__(self) -> None:
            self.layout = SimpleNamespace(height=420)

        def update_layout(self, **kwargs: Any) -> "_FakeFigure":
            for key, value in kwargs.items():
                setattr(self.layout, key, value)
            return self

    def _render_track_map_stub(lat: float, lon: float, trail_points, vehicle_id: str, **_: Any) -> _FakeFigure:
        _TRACK_MAP_CALL.clear()
        _TRACK_MAP_CALL.update(
            lat=lat,
            lon=lon,
            vehicle_id=vehicle_id,
            trail_points=list(trail_points),
        )
        return _FakeFigure()

    live_data_module = ModuleType(_LIVE_DATA_MODULE_NAME)
    live_data_module.render_track_map = _render_track_map_stub
    sys.modules[_LIVE_DATA_MODULE_NAME] = live_data_module


def _install_dashboard_utils_stub() -> None:
    dashboard_pkg = importlib.import_module("dashboard")
    utils_name = "dashboard.utils"
    utils_pkg = sys.modules.get(utils_name)
    if utils_pkg is None:
        utils_pkg = ModuleType(utils_name)
        utils_pkg.__path__ = [str(FRONTEND_ROOT / "dashboard" / "utils")]
        utils_pkg.__package__ = utils_name
        utils_pkg.__spec__ = ModuleSpec(utils_name, loader=None, is_package=True)
        sys.modules[utils_name] = utils_pkg
    setattr(dashboard_pkg, "utils", utils_pkg)

    replay_module_name = "dashboard.utils.replay_animator"
    if replay_module_name in sys.modules:
        return

    class _AlertQueue:
        def __init__(self, display_duration_seconds: int = 0) -> None:
            self._max_duration = display_duration_seconds
            self._alerts = []

        def add_signal(self, **payload: Any) -> None:
            payload.setdefault("severity", "info")
            self._alerts.append(SimpleNamespace(**payload))

        def get_active_alerts(self, max_count: int = 6):
            return self._alerts[:max_count]

    replay_module = ModuleType(replay_module_name)
    replay_module.AlertQueue = _AlertQueue  # type: ignore[attr-defined]
    sys.modules[replay_module_name] = replay_module


def _load_realtime_ui():
    module_name = "dashboard.sections.realtime_ui"
    if module_name in sys.modules:
        return sys.modules[module_name]
    _install_pandas_stub()
    _install_plotly_stub()
    _install_streamlit_stub()
    _install_dashboard_utils_stub()
    _install_live_data_stub()
    spec = importlib.util.spec_from_file_location(module_name, REALTIME_UI_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load realtime_ui module spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _test_realtime_ui_importable_and_uses_wide_layout() -> None:
    module = _load_realtime_ui()
    assert hasattr(module, "render"), "realtime_ui should expose a render entry point"

    source = Path(module.__file__).read_text()
    normalized = "".join(source.split())
    assert (
        "col_map,col_alerts=st.columns((4,1))" in normalized
    ), "Track map should occupy ~80% width with alerts in the sidebar"
    assert "withcol_alerts:" in normalized, "Alert sidebar column should still render on the right"
    assert "st.expander(" in source, "Gauges should be wrapped in an expander below the map"


def _test_track_map_height_and_trail_history() -> None:
    module = _load_realtime_ui()
    vehicle_id = "GR86-001"
    trail_points = [(34.0 + 0.0001 * idx, -86.0 - 0.0001 * idx, float(idx)) for idx in range(25)]
    state = {
        "positions": {
            vehicle_id: {
                "latitude_deg": 34.0,
                "longitude_deg": -86.0,
            }
        },
        "trails": {vehicle_id: trail_points},
        "selected_vehicle": vehicle_id,
    }

    _TRACK_MAP_CALL.clear()
    figure = module._build_track_map(state)
    assert figure is not None, "Track map figure should render when vehicle data is present"
    assert figure.layout.height >= 800, "Track map should be tall enough for a full-width view"
    recorded = _TRACK_MAP_CALL.get("trail_points", [])
    assert len(recorded) == len(trail_points), "Full trail history should be passed to render_track_map"


def _test_process_payload_keeps_all_trail_points() -> None:
    module = _load_realtime_ui()
    state: Dict[str, Any] = {
        "positions": {},
        "trails": {},
        "stats": module._init_stats(),
        "alerts": type("DummyAlerts", (), {"add_signal": lambda *_, **__: None})(),
        "selected_vehicle": None,
    }
    vehicle_id = "GR86-002"
    for idx in range(30):
        module._process_payload(
            {
                "vehicle_id": vehicle_id,
                "lap": 1 + idx // 10,
                "timestamp": f"2023-01-01T00:00:{idx:02d}Z",
                "telemetry": {
                    "latitude_deg": 33.0 + 0.0002 * idx,
                    "longitude_deg": -86.5 - 0.0002 * idx,
                    "speed_kmh": 150.0 + idx,
                    "throttle_pct": 70.0,
                    "brake_pct": 0.0,
                },
            },
            state,
        )

    assert len(state["trails"][vehicle_id]) == 30, "Trail should retain all history across laps"


def main() -> None:
    _test_realtime_ui_importable_and_uses_wide_layout()
    _test_track_map_height_and_trail_history()
    _test_process_payload_keeps_all_trail_points()


if __name__ == "__main__":
    main()
