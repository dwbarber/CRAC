"""Unit tests for model/cracmodel/perf.py."""
from cracmodel.csr import CSR
from cracmodel.perf import PerfCounters, SAT24, COUNTER_ADDRS


def test_perf_enable_clear_autofreeze():
    p = PerfCounters()
    assert p.read(CSR["PERF_CTRL"]) == 0
    # Disabled: events ignored
    p.step([1] * 9, frame_done=1)
    assert all(p.read(a) == 0 for a in COUNTER_ADDRS)
    # Enable + auto_freeze
    p.step([0] * 9, wr=1, wdata=0b101)
    assert p.read(CSR["PERF_CTRL"]) == 0b0101
    p.step([1, 0, 1, 1, 0, 1, 0, 0, 0], frame_done=0)
    p.step([1, 1, 0, 1, 1, 0, 0, 0, 1], frame_done=1)  # counts this cycle, then freezes
    assert p.read(CSR["PERF_RASTER_CYC"]) == 2
    assert p.read(CSR["PERF_GEOM_CYC"]) == 1
    assert p.read(CSR["PERF_TEX_STALL"]) == 1
    assert p.read(CSR["PERF_SHADER_BUSY"]) == 2
    assert p.read(CSR["PERF_LINK_P0"]) == 1
    assert p.read(CSR["PERF_LINK_P1"]) == 1
    assert p.read(CSR["PERF_LINK_P4"]) == 1
    assert (p.read(CSR["PERF_CTRL"]) >> 3) & 1 == 1
    # Frozen: subsequent events ignored
    p.step([1] * 9, frame_done=0)
    assert p.read(CSR["PERF_RASTER_CYC"]) == 2
    # W1P clear resets counters and frozen
    p.step([0] * 9, wr=1, wdata=0b111)
    assert p.read(CSR["PERF_CTRL"]) == 0b0101
    assert all(p.read(a) == 0 for a in COUNTER_ADDRS)


def test_perf_saturation():
    p = PerfCounters()
    p.step([0] * 9, wr=1, wdata=1)
    p.cnt[0] = SAT24 - 1
    p.step([1] + [0] * 8)
    assert p.read(CSR["PERF_RASTER_CYC"]) == SAT24
    p.step([1] + [0] * 8)
    assert p.read(CSR["PERF_RASTER_CYC"]) == SAT24
