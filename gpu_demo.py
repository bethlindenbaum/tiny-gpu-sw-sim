#!/usr/bin/env python3
"""Run the GPU image demo or measure x-displacement with --dist-in 1."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from tempfile import mkdtemp


PROJECT_DIR = Path(__file__).resolve().parent
SIM_ROOT = Path.home() / "simulation"
NETLIST_CONFIG = PROJECT_DIR / ".gpu_demo_netlist"
# Full GPU testbench protocol.
# In each address map, item 0 loads pixel row 0, and so on.
A_ROW_ADDRESSES = tuple(range(8))
B_ROW_ADDRESSES = tuple(range(8, 16))
LOAD_EDGE_RISING = True
OP_CODES = {"or": 0, "and": 1}  # select_in, assuming direct connection to ALU S.
PROCESS_LATENCY_CYCLES = 0  # Expected: chunk 0 on the first post-load clock.
OUTPUT_BUS_BY_ROW = tuple(range(1, 9))
LEFT_PIXEL_IS_LSB = True

VEC_NAME = "gpu_input.vec"
LOGIC_LOW = 0.0
LOGIC_HIGH = 1.1
OUTPUT_THRESHOLD = 0.55
CYCLE_NS = 10
SAMPLE_OFFSET_NS = 9
SAMPLE_DELAY_CYCLES = 1
EDGE_NS = 0.1
FRAME_MS = 850
IMAGE_SIZE = 8
LANES = 16
IMAGE_BITS = IMAGE_SIZE ** 2
FRAMES = IMAGE_BITS // LANES
OUTPUT_SIGNALS = tuple(
    f"/out{bus}<{bit}>"
    for bus in OUTPUT_BUS_BY_ROW
    for bit in (range(8) if LEFT_PIXEL_IS_LSB else range(7, -1, -1))
)

DISTANCE_SIGNALS = tuple(f"/dist<{bit}>" for bit in range(4))

SPECTRE_COMMAND = [
    "spectre", "input.scs", "+escchars", "+log", "../psf/spectre.out",
    "-format", "psfxl", "-raw", "../psf", "+aps", "+mt", "+lqtimeout",
    "900", "-maxw", "5", "-maxn", "5", "-env", "ade",
]


def load_image(path):
    """White or light pixels become 1 and dark pixels become 0."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as source:
        if source.format != "PNG" or source.size != (IMAGE_SIZE, IMAGE_SIZE):
            raise ValueError(f"{path} must be an 8×8 PNG.")
        rgba = source.convert("RGBA")
        black = Image.new("RGBA", source.size, "black")
        grayscale = Image.alpha_composite(black, rgba).convert("L")
        return (np.asarray(grayscale) >= 128).astype(np.uint8)


def sample_schedule():
    writes = len(A_ROW_ADDRESSES) + len(B_ROW_ADDRESSES)
    first_cycle = writes + PROCESS_LATENCY_CYCLES + SAMPLE_DELAY_CYCLES
    return [(first_cycle + cycle) * CYCLE_NS + SAMPLE_OFFSET_NS for cycle in range(FRAMES)]


def write_vectors(path, image_a, image_b, operation, dist_in=0):
    import numpy as np

    addresses = (*A_ROW_ADDRESSES, *B_ROW_ADDRESSES)
    if (
        len(A_ROW_ADDRESSES) != IMAGE_SIZE or len(B_ROW_ADDRESSES) != IMAGE_SIZE
        or set(addresses) != set(range(16))
    ):
        raise ValueError("Set the row address maps to sixteen distinct 4-bit addresses.")
    names = (
        [f"Address<{bit}>" for bit in range(4)]
        + [f"Data<{bit}>" for bit in range(8)]
        + ["clk", "dist_in", "select_in"]
    )
    lines = [
        "radix " + " ".join(["1"] * len(names)),
        "vname " + " ".join(names),
        "io " + " ".join(["i"] * len(names)),
        "tunit ns",
        f"vih {LOGIC_HIGH:g}",
        f"vil {LOGIC_LOW:g}",
        f"trise {EDGE_NS:g}",
        f"tfall {EDGE_NS:g}",
    ]
    idle_clock = int(not LOAD_EDGE_RISING)
    active_clock = 1 - idle_clock
    rows = list(zip(addresses, np.concatenate((image_a, image_b))))
    total_cycles = len(rows) + PROCESS_LATENCY_CYCLES + FRAMES
    for cycle in range(total_cycles):
        # Hold the final address/data during processing. A repeated write to
        # that address is harmless if the clock still enables input storage.
        address, pixels = rows[min(cycle, len(rows) - 1)]
        if not LEFT_PIXEL_IS_LSB:
            pixels = pixels[::-1]
        payload = [*(address >> bit & 1 for bit in range(4)), *pixels]
        for offset, clock in ((0, idle_clock), (CYCLE_NS // 2, active_clock)):
            values = [*payload, clock, dist_in, OP_CODES[operation]]
            lines.append(f"{cycle * CYCLE_NS + offset} " + " ".join(map(str, values)))
    # End the final pulse and hold the clock idle through the delayed read.
    values = [*payload, idle_clock, dist_in, OP_CODES[operation]]
    lines.append(f"{total_cycles * CYCLE_NS} " + " ".join(map(str, values)))
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def write_ocean(path, samples_path, psf_dir, sample_times_ns, signals):
    # JSON quoting provides double-quoted strings and escapes for SKILL paths.
    lines = [
        f"openResults({json.dumps(str(psf_dir.resolve()), ensure_ascii=False)})",
        "selectResult('tran)",
    ]
    for bit, name in enumerate(signals):
        lines.extend([
            f"wave{bit} = v({json.dumps(name)})",
            f'unless(wave{bit} error("Missing saved waveform {name}"))',
        ])
    lines.append(f'port = outfile({json.dumps(str(samples_path), ensure_ascii=False)} "w")')
    lines.append('unless(port error("Could not open sample output"))')
    for ns in sample_times_ns:
        lines.append(f'fprintf(port "{ns}")')
        for bit in range(len(signals)):
            lines.append(f'fprintf(port " %.12g" value(wave{bit} {ns}e-9))')
        lines.append(r'fprintf(port "\n")')
    lines.extend(["close(port)", "exit()"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_samples(path, sample_times_ns, signals):
    import numpy as np

    if not path.is_file():
        raise ValueError(f"OCEAN did not create {path}. Check ocean.log.")
    data = np.loadtxt(path, ndmin=2)
    if (
        data.shape != (len(sample_times_ns), len(signals) + 1)
        or not np.isfinite(data).all()
        or not np.array_equal(data[:, 0], sample_times_ns)
    ):
        raise ValueError(f"Expected {len(sample_times_ns)} complete snapshots at {sample_times_ns} ns in {path}.")
    return (data[:, 1:] >= OUTPUT_THRESHOLD).astype(np.uint8)


def show_demo(image_a, image_b, operation, source_dir):
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    import numpy as np

    sample_times = sample_schedule()
    palette = ListedColormap(["#181a1e", "#ffffff", "#8793a1"])
    figure, axes = plt.subplots(1, 3, figsize=(9, 3.6), layout="constrained")
    if figure.canvas.required_interactive_framework is None:
        plt.close(figure)
        raise ValueError("Use an interactive Matplotlib backend with X11 forwarding (for example TkAgg).")
    for axis, title, pixels in zip(
        axes,
        ("Input A", "Input B", "GPU output"),
        (image_a, image_b, np.full((IMAGE_SIZE, IMAGE_SIZE), 2)),
    ):
        panel = axis.imshow(pixels, cmap=palette, vmin=0, vmax=2, interpolation="nearest")
        axis.set_title(title)
        axis.set_xticks([])
        axis.set_yticks([])
        axis.set_xticks(np.arange(-0.5, IMAGE_SIZE, 1), minor=True)
        axis.set_yticks(np.arange(-0.5, IMAGE_SIZE, 1), minor=True)
        axis.tick_params(which="minor", length=0)
        axis.grid(which="minor", color="#59606a", linewidth=0.6)
    output_panel = panel
    progress = figure.suptitle(f"{operation.upper()}   |   Running Spectre and OCEAN…")
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(run_simulation, source_dir, image_a, image_b, operation, sample_times)
    executor.shutdown(wait=False)
    output_cycles = None
    cycle = 0
    timer = figure.canvas.new_timer(interval=100)

    def advance():
        nonlocal output_cycles, cycle
        if output_cycles is None:
            if not future.done():
                return
            try:
                output_cycles = future.result()
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                progress.set_text("Simulation failed. See the terminal for details.")
                figure.canvas.draw_idle()
                print(f"GPU demo: {error}", flush=True)
                timer.stop()
                return
            timer.interval = FRAME_MS
        pixels = np.full(IMAGE_SIZE * IMAGE_SIZE, 2)
        count = (cycle + 1) * LANES
        pixels[:count] = output_cycles[:cycle + 1].ravel()
        output_panel.set_data(pixels.reshape(IMAGE_SIZE, IMAGE_SIZE))
        progress.set_text(
            f"{operation.upper()}   |   Cycle {cycle + 1}/{FRAMES}   "
            f"{sample_times[cycle]} ns"
        )
        figure.canvas.draw_idle()
        cycle += 1
        if cycle == len(sample_times):
            timer.stop()

    figure.canvas.mpl_connect("close_event", lambda event: timer.stop())
    timer.add_callback(advance)
    timer.start()
    plt.show()
    # If the window was closed early, report the simulation's eventual result.
    timer.stop()
    future.result()


def resolve_netlist():
    if NETLIST_CONFIG.is_file():
        directory = Path(NETLIST_CONFIG.read_text().strip())
        if (directory / "input.scs").is_file():
            return directory
        raise ValueError(f"Saved netlist directory is unavailable: {directory}. Run --setup again.")

    matches = []
    for launcher in SIM_ROOT.rglob("netlist/runSimulation"):
        if (launcher.parent / "input.scs").is_file() and any(
            shlex.split(line, comments=True) == SPECTRE_COMMAND
            for line in launcher.read_text(errors="replace").splitlines()
            if line.lstrip().startswith("spectre ")
        ):
            matches.append(launcher.parent)
    if len(matches) == 1:
        return matches[0]
    choices = "\n".join(str(match) for match in sorted(matches))
    raise ValueError(
        f"Found {len(matches)} netlists with the matching launch command under {SIM_ROOT}. "
        "From the full GPU netlist directory, run gpu_demo.py --setup once."
        + (f"\nCandidates:\n{choices}" if choices else "")
    )


def prepare_deck(deck, sample_times, signals):
    """Configure a private copy of the ADE Spectre input deck."""
    source = deck.read_text()
    # Keep transient options such as errpreset and maxstep in a standard ADE deck.
    transient = re.compile(r"^[ \t]*\w+[ \t]+tran\b")
    # A Spectre statement continues only if its line ends in a backslash.
    logical_lines = source.splitlines(keepends=True)
    statements = []
    for line in logical_lines:
        if statements and statements[-1].rstrip().endswith(chr(92)):
            statements[-1] += line
        else:
            statements.append(line)

    stop_ns = sample_times[-1] + CYCLE_NS - SAMPLE_OFFSET_NS
    analyses = [i for i, line in enumerate(statements) if transient.match(line)]
    if len(analyses) > 1:
        raise ValueError(f"Expected at most one top-level transient analysis in {deck}.")
    if analyses:
        index = analyses[0]
        statement = statements[index].rstrip()
        statement, count = re.subn(
            r"\bstop[ \t]*=[ \t]*[^\s]+", f"stop={stop_ns}n", statement, count=1,
        )
        statements[index] = statement + ("" if count else f" stop={stop_ns}n") + "\n"
    else:
        statements.append(f"\nsimulator lang=spectre\ntran tran stop={stop_ns}n\n")

    # Replace the demo vector directive if it is already in the ADE deck.
    vector = re.compile(r'^[ \t]*vec_include[ \t]+"(?:[^"\n]*/)?gpu_input\.vec"')
    statements = [line for line in statements if not vector.match(line)]
    output_nodes = [
        signal.lstrip("/").replace("/", ".")
        .replace("<", r"\<").replace(">", r"\>")
        for signal in signals
    ]
    deck.write_text(
        "".join(statements)
        + f'\nsimulator lang=spectre\nvec_include "{VEC_NAME}"\n'
        + "save " + " ".join(output_nodes) + "\n"
    )


def run_simulation(source_dir, image_a, image_b, operation, sample_times, dist_in=0):
    import numpy as np

    runs = PROJECT_DIR / "demo_run"
    runs.mkdir(exist_ok=True)
    mode = "dist" if dist_in else operation
    run_dir = Path(mkdtemp(prefix=f"{mode}-", dir=runs))
    netlist_dir = run_dir / "netlist"
    psf_dir = run_dir / "psf"
    psf_dir.mkdir()
    shutil.copytree(source_dir, netlist_dir)
    signals = DISTANCE_SIGNALS if dist_in else OUTPUT_SIGNALS
    prepare_deck(netlist_dir / "input.scs", sample_times, signals)
    write_vectors(netlist_dir / VEC_NAME, image_a, image_b, operation, dist_in)
    samples = run_dir / ("distance_samples.txt" if dist_in else "pixel_samples.txt")
    ocean_script = run_dir / ("sample_dist.ocn" if dist_in else "sample_y.ocn")
    read_times = sample_times[-1:] if dist_in else sample_times
    write_ocean(ocean_script, samples, psf_dir, read_times, signals)

    print(f"Using testbench {source_dir}", flush=True)
    print(f"Run files: {run_dir}", flush=True)
    subprocess.run(SPECTRE_COMMAND, cwd=netlist_dir, check=True)
    ocean_log = run_dir / "ocean.log"
    with ocean_log.open("w", encoding="utf-8") as log:
        subprocess.run(
            ["ocean", "-nograph", "-restore", str(ocean_script)],
            cwd=netlist_dir, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, check=True,
        )
    snapshots = read_samples(samples, read_times, signals)
    print(f"Saved samples: {samples}", flush=True)
    if dist_in:
        return sum(int(bit) << index for index, bit in enumerate(snapshots[0]))

    # Reveal each two-row slice from its corresponding processing cycle.
    output = np.stack([
        snapshot[cycle * LANES:(cycle + 1) * LANES]
        for cycle, snapshot in enumerate(snapshots)
    ])
    expected = image_a | image_b if operation == "or" else image_a & image_b
    differences = np.count_nonzero(output.ravel() != expected.ravel())
    if differences:
        print(
            f"{differences} of 64 sampled GPU pixels differ from the expected {operation.upper()} "
            "result. Check address mapping, mode pins, bit order, and output timing.",
            flush=True,
        )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--vectors-only", action="store_true",
        help="generate demo_run/gpu_input.vec without launching the simulator",
    )
    parser.add_argument(
        "--dist-in", type=int, choices=(0, 1), default=0,
        help="set dist_in to 0 for image operations or 1 for distance",
    )
    parser.add_argument("image_a", nargs="?")
    parser.add_argument("image_b", nargs="?")
    parser.add_argument("operation", nargs="?", type=str.lower, choices=OP_CODES)
    parser.add_argument(
        "--setup", nargs="?", type=Path, const=Path.cwd(), metavar="NETLIST_DIR",
        help="remember the full GPU netlist directory once (defaults to the current directory)",
    )
    args = parser.parse_args()
    if args.setup is not None:
        directory = args.setup.expanduser().resolve()
        if not (directory / "input.scs").is_file():
            parser.error(f"Could not find input.scs in {directory}")
        NETLIST_CONFIG.write_text(str(directory) + "\n")
        print(f"Saved GPU netlist directory: {directory}")
        return
    if not (args.image_a and args.image_b):
        parser.error("provide IMAGE_A and IMAGE_B")
    if not args.dist_in and args.operation is None:
        parser.error("provide or/and for image mode")
    operation = args.operation or "or"

    image_dir = PROJECT_DIR / "images"
    names = [Path(args.image_a), Path(args.image_b)]
    if any(name.name != str(name) for name in names):
        parser.error("provide filenames from the images directory")
    image_a, image_b = (load_image(image_dir / name) for name in names)
    if args.dist_in and (image_a.sum() != 1 or image_b.sum() != 1):
        parser.error("distance mode requires exactly one white pixel per image")
    if args.vectors_only:
        run_dir = PROJECT_DIR / "demo_run"
        run_dir.mkdir(exist_ok=True)
        vector = run_dir / VEC_NAME
        write_vectors(vector, image_a, image_b, operation, args.dist_in)
        print(f"Wrote {vector}")
        return
    source_dir = resolve_netlist()
    if args.dist_in:
        displacement = run_simulation(source_dir, image_a, image_b, operation, sample_schedule(), args.dist_in)
        print(f"x-displacement: {displacement}")
    else:
        show_demo(image_a, image_b, operation, source_dir)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"GPU demo: {error}") from error
