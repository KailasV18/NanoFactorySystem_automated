"""Experiment flow with the DHM service on the fake service (T86): overlap, groups, SI1, calibration."""
import pytest

from dhm_example import EXPERIMENT_UUID, _capture, _record, _structure
from nanofactorysystem.backends.dummy.dhm_service import FakeDhmServiceClient
from nanofactorysystem.devices.dhm_measurement import DhmServiceLostError, ServiceDhmAdapter, is_connection_error
from nanofactorysystem.dhm_flow import DhmServiceFlow, capture_physics
from nanofactorysystem.dhm_recovery import recover_dhm_orphans
from nanofactorysystem.measurement import DhmRecipe
from nanofactorysystem.storage import ExperimentStore
from nanofactorysystem.storage.records import CaptureRecord
from nanofactorysystem.voxel.materials import MaterialRegistry

WAVELENGTH_NM = 674.994


@pytest.fixture
def resin(tmp_path):
    with MaterialRegistry(tmp_path / "materials.sqlite") as registry:
        registry.add_material("ResinDHM")
        for state, n in (("uncured", 1.508), ("cured_in_resin", 1.52), ("cured_developed", 1.53)):
            registry.add_property("ResinDHM", "refractive_index", n, "1", wavelength_nm=WAVELENGTH_NM, state=state,
                                  source="test")
        yield {"resin": registry.snapshot("ResinDHM", "resin").to_dict()}


def make_flow(tmp_path, resin, *, processing_polls=0, max_pending=1, position=None, **config):
    store = ExperimentStore.create(tmp_path / "exp", _record())
    store.begin_session("new")
    store.add_structure(_structure())
    client = FakeDhmServiceClient(shape=(4, 4), seed=1, processing_polls=processing_polls)
    dhm = ServiceDhmAdapter(client, {"pollInterval": 0.0, "maxPending": max_pending, "resultTimeout": 1.0,
                                     "wavelengthNm": WAVELENGTH_NM, **config}, adapter_name="fake")
    waits = []
    flow = DhmServiceFlow(store, dhm, experiment_uuid=EXPERIMENT_UUID, experiment_label="flow",
                          physics=lambda: capture_physics(resin, WAVELENGTH_NM), sleep=waits.append,
                          position=position)
    return store, client, dhm, flow, waits


@pytest.fixture
def setup(tmp_path, resin):
    store, client, dhm, flow, waits = make_flow(tmp_path, resin, processing_polls=3, max_pending=4)
    yield store, client, dhm, flow, waits
    store.end_session("test")


def test_capture_context_carries_material_and_indices(setup):
    store, _, _, flow, _ = setup
    assert flow.ready()
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    context = store.read_capture_job(capture_id)["context"]
    assert context["material"]["name"] == "ResinDHM" and context["material"]["wavelength_nm"] == WAVELENGTH_NM
    assert (context["n_structure"], context["n_surround"], context["propagation_index"]) == (1.52, 1.508, 1.508)
    assert context["phase"] == "in_situ" and context["layer_index"] == 4 and context["capture_id"] == capture_id
    assert context["pose_tolerance_um"] == 1.5 and context["occupied_um"] is None
    assert context["z_hint"] == {"kind": "parameter_set", "z_um": None}
    schemas = pytest.importorskip("dhmconnect.schemas")
    schemas.validate(context, "CaptureContext")


def test_stage_moves_on_after_frames_acquired_and_results_are_collected_later(setup):
    store, client, _, flow, _ = setup
    flow.ready()
    first = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    second = flow.capture(_capture(4, 1), 2, DhmRecipe(mode="products"))
    # both jobs are still processing on the DHM-PC: nothing stored, the print went on
    assert [store.read_capture_job(c)["job_state"] for c in (first, second)] == ["acquired", "acquired"]
    assert flow.collect(wait=False) == 0 and len(flow.pending) == 2
    assert flow.collect(wait=True) == 2 and flow.pending == []
    for capture_id in (first, second):
        assert store.read_capture_job(capture_id)["job_state"] == "acknowledged"
        assert store.read_dhm_result(capture_id)[1]["phase_rad"].shape == (4, 4)
    assert all(job.state == "ACKED" for job in client.jobs.values())


def test_wait_for_evaluation_stores_at_once(setup):
    store, _, _, flow, _ = setup
    flow.ready()
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe.from_dict({"mode": "products", "wait_for_evaluation": True}))
    assert store.read_capture_job(capture_id)["job_state"] == "acknowledged" and flow.pending == []


def test_max_pending_waits_for_the_oldest_job(tmp_path, resin):
    store, client, dhm, flow, _ = make_flow(tmp_path, resin, processing_polls=2, max_pending=1)
    flow.ready()
    flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    first_job = next(iter(dhm.pending))
    flow.capture(_capture(4, 1), 2, DhmRecipe(mode="products"))
    assert client.jobs[first_job].done  # the second measure waited until the first job ended
    flow.collect(wait=True)
    store.end_session("test")


def test_failed_job_is_recorded(setup):
    store, client, _, flow, _ = setup
    flow.ready()
    client.fail_captures.add("0000")
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    flow.collect(wait=True)
    job = store.read_capture_job(capture_id)
    assert job["job_state"] == "failed" and "FAILED" in job["error"]


def group_recipe(**group):
    return DhmRecipe(mode="products", group={"fov_um": 89.0, "size_um": [20.0, 20.0], "seed": 5, **group})


def run_group(flow, recipe):
    moves = []

    def move(x, y):
        moves.append((x, y))
        return {"X": x + 0.01, "Y": y - 0.01, "Z": 20000.0}

    def record(tile_index, offset, commanded, actual):
        return CaptureRecord(kind="dhm", structure="pillar_03", phase="layer", layer_id=4, image_index=tile_index,
                             image_count=2, offset_um=offset, commanded_um=commanded, actual_um=actual)

    group_id = flow.group(structure="pillar_03", phase="layer", layer_id=4, center_um=(1000.0, 2000.0), z_um=20000.0,
                          n_frames=2, recipe=recipe, move=move, record=record)
    return group_id, moves


def test_group_runs_open_measure_close_and_stores_the_layer_product(setup):
    store, client, _, flow, _ = setup
    flow.ready()
    group_id, moves = run_group(flow, group_recipe(jitter_um=1.0))
    assert len(moves) == 9  # small structure: 9 positions (T85 start values)
    calls = [name for name, _ in client.calls]
    assert calls.index("open_group") < calls.index("measure") and calls[-1] == "close_group"
    assert store.read_dhm_group(group_id)["job_state"] == "sent"
    flow.collect(wait=True)
    header, buffers, info = store.read_layer_product(group_id)
    assert header["message_type"] == "LayerProduct" and len(header["tiles"]) == 9
    assert info["job_state"] == "acknowledged" and len(info["members"]) == 9
    assert info["group_spec"]["jitter_seed"] == 5 and info["group_spec"]["structure"]["structure_id"] == "pillar_03"
    assert set(buffers) == {"phase_rad", "intensity_rel", "valid"}
    member = store.read_capture_job(info["members"][3])
    assert member["group_id"] == group_id and member["context"]["tile_index"] == 3
    assert member["job_state"] == "acquired"  # member product stays on the DHM-PC (N1)
    try:
        from dhmconnect import schemas
    except ImportError:
        schemas = None
    if schemas is not None:
        schemas.validate(member["context"], "CaptureContext")
        schemas.validate(info["group_spec"], "GroupSpec")
    group_job = client.jobs[header["job_id"]]
    member_jobs = [job for job in client.jobs.values() if getattr(job, "group_id", None) == group_id
                   and job.kind == "measure"]
    assert group_job.state == "ACKED" and all(job.state != "ACKED" for job in member_jobs)


def test_group_needs_field_of_view_and_size(setup):
    _, _, _, flow, _ = setup
    flow.ready()
    with pytest.raises(ValueError, match="fov_um"):
        run_group(flow, DhmRecipe(mode="products", group={"size_um": [20, 20]}))


def test_group_product_is_recovered_after_a_crash(tmp_path, resin):
    store, client, dhm, flow, _ = make_flow(tmp_path, resin, max_pending=20)
    flow.ready()
    group_id, _ = run_group(flow, group_recipe())
    job_id = store.read_dhm_group(group_id)["job_id"]
    dhm.fetch_result(job_id)  # delivered, then the process died before storing it

    report = recover_dhm_orphans(store, dhm, EXPERIMENT_UUID, reason="restart")

    assert report.stored == [job_id] and len(report.members) == 9 and report.referenced == []
    header, _, info = store.read_layer_product(group_id)
    assert info["recovered"]
    assert info["job_state"] == "acknowledged" and client.jobs[job_id].state == "ACKED"
    store.end_session("test")


def test_lost_service_continue_switches_the_dhm_off_for_the_structure(setup):
    store, client, _, flow, waits = setup
    flow.ready()
    client.unavailable = True
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    assert capture_id is None and flow.lost
    failed = [c for c, j in store.capture_jobs().items() if j["job_state"] == "failed"]
    assert len(failed) == 1 and "lost" in store.read_capture_job(failed[0])["error"]
    assert flow.ready("continue", "s1") is False and flow.disabled_for == "s1"
    assert waits == [1.0, 2.0, 4.0]  # backoff at the layer boundary
    assert flow.ready("abort", "s1") is False and len(waits) == 3  # off for the rest of the structure
    client.unavailable = False
    assert flow.ready("continue", "s2") and not flow.lost  # the next structure tries again


def test_lost_service_abort_stops_with_a_clear_reason(setup):
    _, client, _, flow, _ = setup
    flow.ready()
    client.unavailable = True
    flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    with pytest.raises(DhmServiceLostError, match="restart_experiment"):
        flow.ready("abort")


def test_reconnect_at_the_next_layer_boundary(setup):
    store, client, dhm, flow, waits = setup
    flow.ready()
    first = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    client.unavailable = True
    assert flow.collect(wait=True) == 0 and flow.lost  # result left on the DHM-PC
    client.unavailable = False
    assert flow.ready("abort") and not flow.lost and waits == [1.0]
    second = flow.capture(_capture(5, 0), 2, DhmRecipe(mode="products"))
    flow.collect(wait=True)
    assert [store.read_capture_job(c)["job_state"] for c in (first, second)] == ["acknowledged"] * 2


def test_unreachable_before_the_print_aborts(tmp_path, resin):
    store, client, _, flow, waits = make_flow(tmp_path, resin)
    client.unavailable = True
    with pytest.raises(DhmServiceLostError):
        flow.ready("abort")
    assert len(waits) == 3 and store.capture_jobs() == {}
    store.end_session("test")


def test_calibration_and_background_are_stored(setup):
    store, _, _, flow, _ = setup
    flow.calibrate("exposure", vmedian=127)
    scan = flow.calibrate("opl_scan", m0=12.5)
    flow.background(structure="pillar_03", position_um={"X": 1.0, "Y": 2.0, "Z": 3.0}, n_frames=10)
    assert scan["opl_motor_um"] == 12.5
    assert list(store.read_dhm_calibrations("opl_scan").values())[0]["result"]["opl_motor_um"] == 12.5
    assert len(store.read_dhm_calibrations("exposure")) == 1
    background = list(store.read_dhm_calibrations("background").values())[0]
    assert background["parameters"]["structure"] == "pillar_03" and background["result"]["background_id"]


def test_capture_physics_has_no_defaults(resin):
    with pytest.raises(ValueError, match="wavelengthNm"):
        capture_physics(resin, None)
    with pytest.raises(ValueError, match="not in the material registry"):
        capture_physics({"resin": {"name": "X", "known": False, "material": None}}, WAVELENGTH_NM)
    with pytest.raises(Exception, match="refractive"):
        capture_physics(resin, 633.0)


def test_connection_errors_are_told_apart():
    class DhmUnavailable(Exception):
        pass

    class DhmRemoteError(Exception):
        pass

    assert is_connection_error(ConnectionError()) and is_connection_error(TimeoutError())
    assert is_connection_error(DhmUnavailable()) and not is_connection_error(DhmRemoteError())
    assert not is_connection_error(RuntimeError("DHM job failed"))


# ------------------------------------------------------------------ T209 coverage


def test_coverage_counts_captures_groups_and_skips(setup):
    from nanofactorysystem.storage.summary import format_table, summary
    store, client, _, flow, _ = setup
    flow.ready()
    flow.capture(_capture(1, 0), 2, DhmRecipe(mode="products"))
    group_id, _ = run_group(flow, group_recipe())
    flow.collect(wait=True)
    client.unavailable = True
    assert flow.capture(_capture(2, 0), 2, DhmRecipe(mode="products")) is None
    assert flow.ready("continue", "pillar_03") is False
    store.record_dhm_skip(structure="pillar_03", phase="layer", layer_id=3, captures=2, groups=0,
                          reason=flow.lost_reason)

    coverage = store.dhm_coverage()

    item = coverage["pillar_03"]
    assert item["captures"] == {"planned": 4, "acknowledged": 1, "stored": 0, "pending": 0, "failed": 1,
                                "missing": 2}
    assert item["groups"] == {"planned": 1, "acknowledged": 1, "stored": 0, "pending": 0, "failed": 0,
                              "missing": 0}
    assert item["first_loss"].startswith("DHM service lost")  # the failed capture came before the skip
    data = summary(store.read(include_captures=False), coverage)
    assert data["dhm_coverage"] == coverage
    store.write_summary(data)
    assert store.read_summary()["dhm_coverage"] == coverage
    line = format_table(data).splitlines()[-1]
    assert line.startswith("DHM pillar_03: captures 1/4 acknowledged (1 failed, 2 missing); groups 1/1 acknowledged")
    assert "first loss: DHM service lost" in line


def test_coverage_leaves_out_legacy_captures(tmp_path):
    import numpy as np
    from nanofactorysystem.storage.summary import summary
    store = ExperimentStore.create(tmp_path / "exp", _record())
    store.begin_session("new")
    store.add_structure(_structure())
    store.add_capture(_capture(1, 0), np.zeros((2, 4, 4), dtype=np.uint8), device={})
    assert store.dhm_coverage() == {}
    assert "dhm_coverage" not in summary(store.read(include_captures=False), store.dhm_coverage())
    store.end_session("test")


def test_stability_map_is_stored_with_the_product(setup):
    """T211: a recipe with the product ``stability`` keeps the map in the experiment file."""
    store, client, _, flow, _ = setup
    flow.ready()
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products", products=["phase", "stability"]))
    flow.collect(wait=True)
    header, buffers = store.read_dhm_result(capture_id)
    assert buffers["stability"].shape == (4, 4) and float(buffers["stability"].max()) <= 1.0
    sent = store.read_capture_job(capture_id)["recipe"]
    assert "stability" in sent["outputs"] and sent["schema_version"] == "1.1"


def test_position_is_read_again_after_the_frames(tmp_path, resin):
    """ T243: with a position source the axes after ``frames_acquired`` are stored as ``actual_end_um``. """
    reads = []

    def position():
        reads.append(1)
        return {"X": 1310.3, "Y": 19500.1, "Z": 20001.0, "A": 0.0, "B": 0.0}

    store, _, _, flow, _ = make_flow(tmp_path, resin, position=position)
    flow.ready()
    capture_id = flow.capture(_capture(4, 0), 2, DhmRecipe(mode="products"))
    flow.collect(wait=True)
    record = next(c for c in store.read().captures if c.capture_id == capture_id)
    assert record.actual_end_um["X"] == 1310.3 and len(reads) == 1
    store.end_session("test")
