# PRNU Source Camera Identification

This is a Python program for the Multimedia Forensics practical exercise. It checks whether photos were taken by a particular camera, using the camera sensor's **PRNU fingerprint** (Photo-Response Non-Uniformity).

Every camera sensor has tiny, permanent differences in how sensitive each pixel is to light. That pattern is unique to the sensor and is left in every photo it takes. The program works in seven steps:

1. Read **flat-field images**, which are plain, evenly lit photos, from one reference camera.
2. Build that camera's **reference PRNU fingerprint** from them.
3. Read **natural images** from the **same** camera.
4. Read **natural images** from a **different** camera.
5. Take the **noise residual** from each of these test images. The residual is the faint noise left after the image detail is filtered out.
6. **Compare** each residual with the reference fingerprint and score how well they match. The two scores are:
   - **PCE** (Peak-to-Correlation Energy), which is used for the decision.
   - **ρ** (normalised correlation), which is reported alongside it.
7. **Interpret** the results and decide whether each image matches the reference camera.

---

## Contents

1. [Requirements](#1-requirements)
2. [Get the project](#2-get-the-project)
3. [Install the libraries](#3-install-the-libraries)
4. [Check the installation with the demo](#4-check-the-installation-with-the-demo)
5. [Prepare your own images](#5-prepare-your-own-images)
6. [Run the analysis](#6-run-the-analysis)
7. [Find and read your results](#7-find-and-read-your-results)
8. [Command options](#8-command-options)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Requirements

- **Python 3.9 or newer.**
- About 500 MB of free disk space for the libraries.
- An internet connection for the one-time install.

Check which version of Python you have:

| System | Command |
|---|---|
| Windows | `py --version` |
| macOS / Linux | `python3 --version` |

If the command isn't found, install Python from <https://www.python.org/downloads/>. **On Windows, tick "Add Python to PATH"** during setup.

> In this README, **Windows** commands use `py` and **macOS / Linux** commands use `python3`. Use the one for your system.

---

## 2. Get the project

The project folder needs these files:

```
prnu_forensics.py     <- the program
requirements.txt      <- list of libraries it needs
README.md             <- this guide
```

Open a terminal **inside that folder**:

- **Windows:** open the folder in File Explorer, click the address bar, type `powershell` and press Enter. Or, in VS Code or Antigravity, choose *Terminal → New Terminal*.
- **macOS / Linux:** open Terminal and run `cd /path/to/the/folder`.

Make sure you're in the right place by listing the files. You should see `prnu_forensics.py`.

```
# Windows
dir

# macOS / Linux
ls
```

---

## 3. Install the libraries

Do this once:

```
# Windows
py -m pip install -r requirements.txt

# macOS / Linux
python3 -m pip install -r requirements.txt
```

If your connection is slow and the download times out, give pip more time and more retries:

```
py -m pip install --timeout 120 --retries 10 -r requirements.txt
```

Check that everything installed:

```
py -c "import numpy, scipy, pywt, matplotlib, PIL; print('ok')"
```

It should print `ok`.

---

## 4. Check the installation with the demo

The demo creates two fake cameras and runs the whole pipeline on them. You don't need any photos for it.

```
# Windows
py prnu_forensics.py --demo

# macOS / Linux
python3 prnu_forensics.py --demo
```

The run should end with this summary:

```
  True positives  (same camera matched)     : 8/8
  True negatives  (other camera rejected)   : 8/8
  Accuracy                                  : 100.0%
```

The demo creates two folders:

- `demo_data/` holds the synthetic test images.
- `demo_results/` holds the results. See [section 7](#7-find-and-read-your-results).

This is the `results.png` chart the demo produces:

![Demo results: PCE and correlation for same-camera and different-camera images](docs/demo_results.png)

- **Left:** PCE on a log scale. The 8 same-camera images (green) score around 115,000, far above the dashed threshold of 60. The 8 different-camera images (orange) score close to 0.
- **Right:** the correlation ρ is about 0.66 for same-camera images and about 0 for different-camera images.

The demo also saves the estimated fingerprint of the reference camera as `fingerprint.png`. It should look like fine, random grain with no visible scene:

<img src="docs/demo_fingerprint.png" alt="Estimated PRNU fingerprint from the demo" width="300">

> The demo's scores are much higher than real photos will give, because its fake fingerprint is deliberately strong. The demo only shows that the program works.

---

## 5. Prepare your own images

### 5.1 Where to get images

**Option A: take your own photos.** This is the easiest option. You need two phones or cameras.

| Folder | Camera | Number of images | What to shoot |
|---|---|---|---|
| `flat` | Camera **A** | 20–30 | A plain, evenly lit surface: clear sky, a white wall or white paper. It should be bright but not overexposed. Focus doesn't matter. |
| `same_camera` | Camera **A** | 10 or more | Ordinary scenes: rooms, buildings, people, objects. |
| `other_camera` | Camera **B** | 10 or more | Ordinary scenes. |

Rules for taking the photos:

- Use the **main rear camera** at its **default full resolution**.
- **Turn off** digital zoom, HDR, portrait mode and beauty filters.
- Hold the phone the same way (landscape or portrait) for every shot if you can.
- **Copy the photos to the computer with a USB cable**, or download them from Google Drive or Google Photos as **original quality**.
  **Don't send them through WhatsApp, Telegram or Facebook.** These apps compress and resize photos, which destroys the fingerprint.

**Option B: use a public dataset.**
The **VISION dataset** (University of Florence) provides images for 35 devices. Each device folder has:

- `Flat/`, which holds the flat-field images. Use these for the `flat` folder.
- `Nat/`, which holds the natural images. Use these for the same-camera and other-camera folders.

Take `Flat` and `Nat` from one device, and `Nat` from a second device.
The **Dresden Image Database** also works.

### 5.2 Set up the folders

Create a `data` folder with three subfolders inside the project:

```
# Windows (PowerShell)
mkdir data\flat, data\same_camera, data\other_camera

# macOS / Linux
mkdir -p data/flat data/same_camera data/other_camera
```

Copy the photos into them:

```
data/
├── flat/            <- flat-field photos from camera A
├── same_camera/     <- natural photos from camera A
└── other_camera/    <- natural photos from camera B
```

The program accepts `.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff` and `.bmp` files.

---

## 6. Run the analysis

```
# Windows
py prnu_forensics.py --flat data\flat --same data\same_camera --diff data\other_camera --out results

# macOS / Linux
python3 prnu_forensics.py --flat data/flat --same data/same_camera --diff data/other_camera --out results
```

The program prints its progress as it goes:

```
[1-2] Estimating PRNU fingerprint from 25 flat-field images (central 1024x1024 region)
  [1/25] IMG_0001.jpg
  ...
[3-6] Extracting noise residuals and comparing with the fingerprint
  same      IMG_0101.jpg     PCE=   1843.22  rho=+0.04120  -> MATCH
  different IMG_0201.jpg     PCE=      2.15  rho=+0.00031  -> NO MATCH
  ...
[7] Interpretation
  ...
  Accuracy                                  : 95.0%
```

A run takes from a few seconds to a few minutes, depending on how many images you have and how big they are.

### Checking images of unknown origin

To check whether some unknown photos came from camera A, put them in a folder such as `data/unknown` and run:

```
py prnu_forensics.py --flat data\flat --test data\unknown --out results_unknown
```

---

## 7. Find and read your results

All results are saved in the folder you gave with `--out`. That's `results/` by default, or `demo_results/` for the demo.

| File | What it contains | How to open it |
|---|---|---|
| `results.csv` | One row per test image with its group, file name, PCE, ρ, rotation used and verdict. | Excel, LibreOffice, Google Sheets, or any text editor. |
| `results.png` | Two bar charts: PCE with the threshold line, and ρ. | Any image viewer, or click it in VS Code or Antigravity. |
| `fingerprint.png` | A picture of the camera's PRNU fingerprint. It should look like fine, random grain. | Any image viewer. |
| `fingerprint.npy` | The fingerprint as raw numbers, in NumPy format. | With Python. See below. |

### Opening the results from the terminal

```
# Windows
start results\results.csv
start results\results.png

# macOS
open results/results.csv
open results/results.png

# Linux
xdg-open results/results.png
```

To print the results table in the terminal:

```
py -c "import csv; [print(r) for r in csv.DictReader(open(r'results\results.csv'))]"
```

### Looking at `fingerprint.npy`

To print the array's size, data type, value range and a 5×5 corner of the numbers:

```
py -c "import numpy as np; K=np.load(r'results\fingerprint.npy'); print(K.shape, K.dtype); print('min', K.min(), 'max', K.max(), 'std', K.std()); print(K[:5,:5])"
```

To show the fingerprint as an image with a colour scale:

```
py -c "import numpy as np, matplotlib.pyplot as plt; K=np.load(r'results\fingerprint.npy'); plt.imshow(K, cmap='gray', vmin=-3*K.std(), vmax=3*K.std()); plt.colorbar(); plt.title('PRNU fingerprint'); plt.show()"
```

### How to interpret the numbers

| Measure | Same camera | Different camera |
|---|---|---|
| **PCE** | Usually **> 60**, often in the hundreds to thousands. | Around **0–10**. |
| **ρ** (correlation) | Small but clearly positive, for example 0.01–0.1. | About **0**. |

- **Decision rule:** if **PCE > 60**, the image is **consistent with the reference camera** (MATCH). Otherwise it's NO MATCH.
- **True positives** are same-camera images that were correctly matched.
- **True negatives** are other-camera images that were correctly rejected.
- If a same-camera image fails, the usual reasons are:
  - it is very dark or overexposed;
  - the scene is heavily textured, such as grass or foliage;
  - it was strongly compressed or resized;
  - it was taken with digital zoom or stabilisation.

---

## 8. Command options

| Option | Meaning | Default |
|---|---|---|
| `--flat FOLDER` | Flat-field images from the reference camera. **Required**, unless you use `--demo`. | none |
| `--same FOLDER` | Natural images from the same camera. | none |
| `--diff FOLDER` | Natural images from a different camera. | none |
| `--test FOLDER` | Images of unknown origin. | none |
| `--out FOLDER` | Where the results are saved. | `results` |
| `--crop N` | Analyse only the central N×N pixels. `0` analyses the whole image, which is more accurate but slower. | `1024` |
| `--sigma S` | Strength of the noise filter. Values from 2 to 5 are reasonable. | `3` |
| `--demo` | Run on synthetic data instead of your own images. | off |

You need at least one of `--same`, `--diff` or `--test` along with `--flat`.

To see the built-in help:

```
py prnu_forensics.py --help
```

---

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `python` / `py` is not recognized | Install Python and tick "Add Python to PATH", then reopen the terminal. On macOS or Linux, use `python3`. |
| `ModuleNotFoundError: No module named 'numpy'` (or another library) | Run the install command in [section 3](#3-install-the-libraries) again, using the same `py` or `python3` command you use to run the program. |
| pip download times out | Add `--timeout 120 --retries 10` to the install command. |
| `[error] folder not found` | Check the folder path, and make sure the terminal is open in the project folder. |
| `[error] no images in: ...` | The folder has no `.jpg`, `.png` or `.tif` files. Check the file extensions. |
| `[skip] ... smaller than fingerprint` | That test image has a lower resolution than the flat images. Use full-resolution originals, or add a smaller `--crop`, such as `--crop 512`. |
| Same-camera images get low PCE | Use more flat images (30 or more), use original files rather than ones sent through a messaging app, avoid very dark scenes, or try `--crop 0`. |
| It's slow | Use a smaller `--crop`, such as `512`, or fewer images. |

---

## Method reference

- J. Lukáš, J. Fridrich, M. Goljan, *"Digital Camera Identification from Sensor Pattern Noise,"* IEEE Trans. Information Forensics and Security, 2006.
- M. Chen, J. Fridrich, M. Goljan, J. Lukáš, *"Determining Image Origin and Integrity Using Sensor Noise,"* IEEE TIFS, 2008.
- M. Goljan, J. Fridrich, T. Filler, *"Large Scale Test of Sensor Fingerprint Camera Identification,"* SPIE, 2009. This paper is the source of the PCE > 60 threshold.
