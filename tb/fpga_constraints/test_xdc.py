"""Static checks of the Basys 3 constraints (Vivado isn't available in CI):
every top-level port is constrained exactly once with a package pin and IOSTANDARD; no XDC
port is missing from the top; no package pin is used twice; pins agree with Digilent's master
XDC (when third_party/digilent-xdc is cloned); the Pmod map follows the mole99 pinout."""
import re
from pathlib import Path
import pytest
from common.run import REPO

TOPS = [("fpga/basys3/crac_m1_1_top.sv", "fpga/basys3/constraints/crac_m1_1.xdc"),
        ("fpga/basys3/crac_fpga_top.sv", "fpga/basys3/constraints/crac_fpga.xdc"),
        ("fpga/basys3/top_raster.sv", "fpga/basys3/constraints/basys3_raster.xdc"),
        ("fpga/basys3/top_gpu.sv", "fpga/basys3/constraints/basys3.xdc")]

def sv_ports(path):
    """{name: width or None (scalar)} of the module's ANSI port list. [0:0] is a 1-bit vector."""
    txt = re.sub(r"//.*", "", (REPO / path).read_text())
    hdr = txt[txt.index(") (") if ") (" in txt else txt.index("("):txt.index(");")]
    ports = {}
    for m in re.finditer(r"(input|output|inout)\s+(?:wire\s+)?(?:logic\s+)?(\[(\d+):(\d+)\])?\s*([\w\s,]+?)(?=,\s*(?:input|output|inout)|\s*$)", hdr, re.S):
        w = int(m.group(3)) - int(m.group(4)) + 1 if m.group(2) else None
        for n in re.split(r"\s*,\s*", m.group(5).strip()):
            if n:
                ports[n] = w
    return ports

def xdc_pins(path):
    pins = {}
    for line in (REPO / path).read_text().splitlines():
        line = line.split("#")[0] if line.lstrip().startswith("#") else line
        m = re.search(r"PACKAGE_PIN\s+(\w+)\s+IOSTANDARD\s+(\w+).*get_ports\s+\{?(\w+)(?:\[(\d+)\])?\}?", line)
        if m:
            key = (m.group(3), int(m.group(4)) if m.group(4) else None)
            assert key not in pins, f"{path}: {key} constrained twice"
            pins[key] = (m.group(1), m.group(2))
    return pins

@pytest.mark.parametrize("top,xdc", TOPS)
def test_ports_fully_constrained(top, xdc):
    ports, pins = sv_ports(top), xdc_pins(xdc)
    assert ports, "port parse failed"
    want = set()
    for n, w in ports.items():
        want |= {(n, None)} if w is None else {(n, i) for i in range(w)}
    assert set(pins) == want, f"missing {sorted(want - set(pins))}, extra {sorted(set(pins) - want)}"
    used = [p for p, _ in pins.values()]
    assert len(used) == len(set(used)), "package pin used twice"
    assert all(s == "LVCMOS33" for _, s in pins.values())

@pytest.mark.parametrize("top,xdc", TOPS)
def test_pins_match_digilent_master(top, xdc):
    master = REPO / "third_party/digilent-xdc/Basys-3-Master.xdc"
    if not master.exists():
        pytest.skip("Digilent master XDC not cloned")
    ref = {}
    for line in master.read_text().splitlines():
        m = re.search(r"PACKAGE_PIN\s+(\w+).*get_ports\s+\{?(\w+)(?:\[(\d+)\])?\}?", line)
        if m:
            ref[(m.group(2), int(m.group(3)) if m.group(3) else None)] = m.group(1)
    for key, (pin, _) in xdc_pins(xdc).items():
        assert ref.get(key) == pin, f"{key}: {pin} vs master {ref.get(key)}"

def test_pmod_order_matches_pmod_pinout():
    # mole99/qspi-pmod: Pmod pins 1..4, 7..10 = CS0, SD0, SD1, SCK, SD2, SD3, CS1, CS2 = JA[0..7]
    top = (REPO / "fpga/basys3/crac_fpga_top.sv").read_text()
    for line in ("assign JA[0] = cs_n[0];", "assign JA[3] = sck;", "assign JA[6] = cs_n[1];", "assign JA[7] = cs_n[2];",
                 "assign sd_i  = {JA[5], JA[4], JA[2], JA[1]};"):
        assert line in top, line


@pytest.mark.parametrize("_,xdc", TOPS)
def test_overlay_cdc_constraints_present(_, xdc):
    txt = (REPO / xdc).read_text()
    for pat in ("*u_ofifo/wgray_reg*", "*u_ofifo/wbin_reg*", "*u_ofifo/u_w2r/meta_reg*",
                "*u_ofifo/rgray_reg*", "*u_ofifo/rbin_reg*", "*u_ofifo/u_r2w/meta_reg*",
                "*u_ocfg_sync/meta_reg*", "*u_odrain_sync/meta_reg*", "*u_omiss_sync/u_sync/meta_reg*"):
        assert pat in txt, f"{xdc}: missing overlay CDC constraint pattern {pat}"


def test_asic_cdc_sdc_present():
    sdc = (REPO / "syn/asic/crac_cdc.sdc").read_text()
    for pat in ("*u_fifo/wgray_reg*", "*u_ofifo/wgray_reg*", "*u_ofifo/u_w2r/meta_reg*",
                "*u_ofifo/rgray_reg*", "*u_ofifo/u_r2w/meta_reg*",
                "*u_ctl_sync/meta_reg*", "*u_ocfg_sync/meta_reg*",
                "*u_odrain_sync/meta_reg*", "*u_omiss_sync/u_sync/meta_reg*"):
        assert pat in sdc, f"syn/asic/crac_cdc.sdc: missing CDC pattern {pat}"


def test_asic_cdc_sdc_croc_bridge():
    """The csr_cdc constraints name instances and registers that exist in the RTL."""
    sdc = (REPO / "syn/asic/crac_cdc.sdc").read_text()
    bridge = (REPO / "rtl/croc/crac_croc_bridge.sv").read_text()
    cdc = (REPO / "rtl/croc/csr_cdc.sv").read_text()
    assert "csr_cdc #(.ASYNC_CDC(ASYNC_CDC)) u_cdc" in bridge
    assert "u_strap_cpu" in bridge and "u_strap_core" in bridge
    assert "g_async" in cdc
    for reg in ("req_tog", "ack_tog", "cmd_we", "cmd_addr", "cmd_wdata", "rsp_rdata"):
        assert f"*u_cdc/g_async/{reg}_reg*" in sdc, reg
        assert f"logic" in cdc and reg in cdc, reg
    for inst in ("u_req_sync", "u_ack_sync", "u_irq_sync", "u_rx_cpu", "u_rx_core", "u_up_cpu"):
        assert f"*u_cdc/g_async/{inst}/" in sdc, inst
        assert inst in cdc, inst
    assert "set_clock_groups -asynchronous -group $c_cpu -group $c_core" in sdc
