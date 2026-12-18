# Run the GPU demo through XQuartz

## 1. Copy the demo files to the Cadence server

Put `gpu_demo.py` and the `images/` folder in your remote project directory. The commands below use `/home/mmk91/workspace/ECE539`. For Beth’s account, the project directory is `/home/bil3/workspace/ECE539/final_project`.

**On your Mac**, run:

```bash
cd "/Users/bethlindenbaum/Documents/Documents - Beth’s MacBook Pro/Duke Classes/ECE 539/Project/Python Scripts"
scp gpu_smiley_demo.zip mmk91@vlsi-cmp-00.egr.duke.edu:/home/mmk91/workspace/ECE539/
```

**In the remote XQuartz terminal**, run:

```bash
cd /home/mmk91/workspace/ECE539
unzip gpu_smiley_demo.zip
```

## 2. Generate the full GPU testbench netlist in ADE L

Open the testbench schematic and launch ADE L. Keep VDD and ground connected, and label the signal input nets. Leave the **Vector Files** field blank, then choose **Simulation → Netlist → Create** to generate `input.scs`.

## 3. Register the netlist directory

Replace `<netID>` and `<GPU_testbench>` with your actual directory names. Run this setup once for the testbench.

```bash
cd "/home/<netID>/simulation/<GPU_testbench>/spectre/schematic/netlist"
pwd
ls input.scs runSimulation
python3 /home/mmk91/workspace/ECE539/gpu_demo.py --setup
```

You should see `Saved GPU netlist directory: ...`.

## 4. Set up the Python environment once

Run these commands in the remote XQuartz terminal:

```bash
curl -fsSL https://astral.sh/uv/install.sh -o "$HOME/uv-install.sh"
env UV_UNMANAGED_INSTALL="$HOME/.local/bin" sh "$HOME/uv-install.sh"

"$HOME/.local/bin/uv" python install 3.11
"$HOME/.local/bin/uv" venv --python 3.11 "$HOME/gpu-demo-env"
"$HOME/.local/bin/uv" pip install --python "$HOME/gpu-demo-env/bin/python" --only-binary :all: pillow numpy matplotlib
```

## 5. Check the remote shell and display

```bash
echo "$DISPLAY"
which spectre ocean python3
env -u PYTHONPATH -u PYTHONHOME "$HOME/gpu-demo-env/bin/python" \
  -c "import PIL, numpy, matplotlib; print('Imports OK')"
env -u PYTHONPATH -u PYTHONHOME "$HOME/gpu-demo-env/bin/python" -m tkinter
```

The Tkinter command should open a small test window on your Mac. Close it before continuing. [Matplotlib display troubleshooting](https://matplotlib.org/stable/users/explain/backends.html)

If `DISPLAY` is blank, open XQuartz and reconnect to your usual Cadence SSH host with `ssh -X`. If Python reports a missing package, install it in the remote Python environment you use to run the demo. [XQuartz SSH forwarding guide](https://www.xquartz.org/FAQs.html)

## 6. Run the demo

Run the demo after `--setup` prints `Saved GPU netlist directory: ...`.

To perform an OR or AND operation between two images, run the following command, where imageA.ong and imageB.png are the input images and the last argument (or in this example) is the desired computation.
```bash
cd /home/mmk91/workspace/ECE539
env -u PYTHONPATH -u PYTHONHOME MPLBACKEND=TkAgg \
  "$HOME/gpu-demo-env/bin/python" gpu_demo.py imageA.png imageB.png or
```

To perform a distance calculation, run the following command, where distanceA.png and distanceB.png are the input images, and dist-in is set to
```bash
env -u PYTHONPATH -u PYTHONHOME "$HOME/gpu-demo-env/bin/python" \
  gpu_demo.py distanceA.png distanceB.png --dist-in 1
```

Python generates `gpu_input.vec` and adds it to a copy of `input.scs` before launching Spectre. The display window opens automatically and reveals the simulated output two rows at a time after the results are ready.

## 7. Check the run files if you encounter a problem

The terminal prints the run directory.

| File | What it contains |
| --- | --- |
| `psf/spectre.out` | Circuit and stimulus errors |
| `ocean.log` | Waveform lookup errors |
| `pixel_samples.txt` | Measured output voltages |

## 8. Debug the output

Print the eight output rows at each sample time:

```bash
awk '{
  print "\n" $1 " ns"
  for (r = 0; r < 8; r++) {
    for (c = 0; c < 8; c++) printf "%d", ($(2 + 8*r + c) >= 0.55)
    printf "\n"
  }
}' /home/mmk91/workspace/ECE539/demo_run/or-pd6xj9dy/pixel_samples.txt
```

Inspect the generated vector file:

```bash
cat /home/mmk91/workspace/ECE539/demo_run/or-ybbaoy8s/netlist/gpu_input.vec
```

Use the run directory printed by the terminal in place of the example run directories above.

---

# Tiny GPU for binary image processing

[View the final project slides (PDF, 14 MB)](docs/tiny-gpu-presentation.pdf)

**Duke University · ECE 539 CMOS VLSI**

Beth Lindenbaum, Aashika Jagadeesh, and Mia Kaarls

We designed a custom CMOS processor that takes two 8×8 black-and-white images and produces either a new image or a 4-bit horizontal displacement. The design uses 16 parallel 1-bit arithmetic logic units (ALUs) to process two rows at a time. That lets the same hardware cover all 64 pixel positions in four processing cycles.

This repository contains the Python simulation driver and example images. Running the circuit simulation also requires the Cadence testbench netlist described above. The schematics and physical layout are separate from this repository.

## What the GPU computes

A white pixel represents 1 and a black pixel represents 0.

| Operation | Inputs | Result |
| --- | --- | --- |
| OR | Two binary images | A pixel is white wherever either image is white. |
| AND | Two binary images | A pixel is white only where both images are white. This lets one image act as a mask. |
| Horizontal displacement | One white pixel per image | The circuit subtracts the two column coordinates. Vertical movement does not affect the result. |

For example, [imageA.png](images/imageA.png) and [imageB.png](images/imageB.png) contain opposite halves of a smiley face. OR combines them into a complete face. AND gives an all-black image because the white pixels never overlap.

| imageA.png | imageB.png |
| :---: | :---: |
| <a href="docs/imageA-large.svg"><img src="docs/imageA-large.svg" width="320" alt="imageA.png enlarged"></a> | <a href="docs/imageB-large.svg"><img src="docs/imageB-large.svg" width="320" alt="imageB.png enlarged"></a> |

```text
Image A     Image B     A OR B
..##....    ....##..    ..####..
.#......    ......#.    .#....#.
#.#.....    .....#.#    #.#..#.#
#.......    .......#    #......#
#.#.....    .....#.#    #.#..#.#
#..#....    ....#..#    #..##..#
.#......    ......#.    .#....#.
..##....    ....##..    ..####..
```

<img src="docs/smiley-or.png" width="280" alt="8×8 smiley formed by combining the left and right halves with bitwise OR">

*OR output shown with inverted colors. Black squares correspond to the `#` pixels (logic 1) above.*

[Watch the smiley OR computation (MOV, 45 MB)](docs/gpu_sim_recording_correct.mov)

In [distanceA.png](images/distanceA.png) and [distanceB.png](images/distanceB.png), the white pixel moves from (2, 2) to (6, 6), counting from zero. The horizontal displacement is **4 pixels**. The demo prints the result in the terminal.

| distanceA.png | distanceB.png |
| :---: | :---: |
| <a href="docs/distanceA-large.svg"><img src="docs/distanceA-large.svg" width="320" alt="distanceA.png enlarged"></a> | <a href="docs/distanceB-large.svg"><img src="docs/distanceB-large.svg" width="320" alt="distanceB.png enlarged"></a> |

[Watch the horizontal displacement calculation (MOV, 43 MB)](docs/gpu_distance_recording.mov)

## Hardware architecture

![Two input memories feed 16 parallel ALUs through multiplexers and a separate displacement circuit.](docs/gpu-architecture.png)

1. **Load the images.** An 8-bit input bus carries one row per clock cycle. A 4-to-16 decoder selects one of sixteen 8-bit registers. Addresses 0–7 store image A and 8–15 store image B. After 16 cycles, `mem_ready` signals that both images are available.
2. **Select two rows per image.** A 2-bit counter drives 32 four-input multiplexers built from cascaded pass-transistor multiplexers. Each cycle, the multiplexers route 16 matching pixel pairs to the ALUs.
3. **Compute and store the image.** All 16 ALUs share one operation select signal (`select_in=0` for OR and `select_in=1` for AND). Eight 8-bit output registers hold the completed image.
4. **Compute displacement in distance mode.** With `dist_in=1`, a 16-to-3 encoder maps the active pixel in each two-row group to one of eight columns. Two registers capture the column coordinates. A NAND-based 4-bit carry-lookahead adder performs subtraction, and a separate 4-bit register stores the result.

## Circuit design and verification

We built transistor-level schematics and layouts in Cadence Virtuoso, simulated the circuits with Spectre, and inspected waveforms in ADE. We tested individual blocks before integrating the GPU, including overflow and non-overflow cases for the carry-lookahead adder. Physical verification included design rule checks (DRC) and layout-versus-schematic checks (LVS).

The final GPU layout occupied **52 µm²**. The team reported **3 GHz for the input memory** after parasitic extraction (PEX). The full GPU demo uses a 10 ns clock period (100 MHz) for its test vectors.

### How the demo checks the hardware

[The Python driver](gpu_demo.py) converts the input images into Spectre vectors and runs a transient simulation on a copy of the Virtuoso netlist. An OCEAN script samples the output voltages. Python interprets voltages at or above 0.55 V as logic 1 and reconstructs two rows from each processing cycle.

For AND and OR, the driver independently computes the expected image with NumPy and reports any mismatches across all 64 pixels. The displayed image comes from the simulated circuit outputs. In distance mode, the driver reads the four output bits from the final sample and prints their unsigned value.
