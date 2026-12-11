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
