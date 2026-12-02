"""
PRNU-based Source Camera Identification
=======================================
Multimedia Forensics - Practical Exercise

Steps implemented (matching the assignment):
  1. Load flat-field images from ONE camera (the reference camera).
  2. Extract the reference PRNU fingerprint K from them.
  3. Load natural images from the SAME camera.
  4. Load natural images from a DIFFERENT camera.
  5. Extract the noise residual W from every test image.
  6. Compare each residual against the reference fingerprint
     (Normalized Cross-Correlation + Peak-to-Correlation Energy).
  7. Interpret the results and decide whether each image is consistent
     with the reference camera.

Method (Lukas, Fridrich & Goljan 2006; Chen et al. 2008):
  - Image model:  I = I0 + I0*K + noise
  - Noise residual:  W = I - F(I), where F is a wavelet (Mihcak) denoiser
  - Fingerprint (MLE):  K = sum(W_i * I_i) / sum(I_i^2)
  - Post-processing: zero-mean rows/columns + Wiener filtering in the
    DFT domain to remove non-unique artifacts (CFA / JPEG blocking).
  - Test statistic:  rho = corr(W_test, I_test * K) and PCE.
  - Decision: PCE > 60 -> image consistent with reference camera.

Usage
-----
  pip install -r requirements.txt

  # Real data (each argument is a folder of images):
  python prnu_forensics.py --flat data/flat --same data/same_camera \
                           --diff data/other_camera --out results

  # Unknown images only:
  python prnu_forensics.py --flat data/flat --test data/unknown

  # Self-test with synthetic cameras (no downloads needed):
  python prnu_forensics.py --demo

Suggested public data: the VISION dataset (Shullani et al., 2017) provides
"Flat" and "Nat" images for each of 35 devices; the Dresden Image Database
also has flat-field shots for many cameras.
"""

import argparse
import csv
import os
import sys
from pathlib import Path

import numpy as np
import pywt
from PIL import Image
from scipy.ndimage import uniform_filter

IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
PCE_THRESHOLD = 60.0  # widely used decision threshold (Goljan et al.)


# --------------------------------------------------------------------------
# Image loading
# --------------------------------------------------------------------------
def list_images(folder):
    if folder is None:
        return []
    p = Path(folder)
    if not p.is_dir():
        sys.exit(f"[error] folder not found: {folder}")
    files = sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT)
    if not files:
        sys.exit(f"[error] no images in: {folder}")
    return files


def load_rgb(path):
    """Load as float RGB in [0,255]. EXIF rotation is NOT applied on purpose:
    PRNU lives in the raw sensor pixel grid."""
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.float64)


def center_crop(a, h, w):
    H, W = a.shape[:2]
    if H < h or W < w:
        raise ValueError(f"image {H}x{W} smaller than crop {h}x{w}")
    top, left = (H - h) // 2, (W - w) // 2
    return a[top:top + h, left:left + w]


def rgb2gray(a):
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


# --------------------------------------------------------------------------
# Noise residual extraction
# --------------------------------------------------------------------------
def _wiener_noise_part(x, noise_var, windows=(3, 5, 7, 9)):
    """Local adaptive Wiener: estimate local signal variance as the minimum
    over several window sizes, then return the NOISE component of x."""
    sq = x * x
    est = np.full(x.shape, np.inf)
    for w in windows:
        est = np.minimum(est, np.maximum(uniform_filter(sq, w, mode="reflect") - noise_var, 0))
    return x * noise_var / (est + noise_var)


def denoise_wavelet(ch, sigma=3.0, levels=4, wavelet="db8"):
    """Mihcak-style wavelet denoiser. Returns the noise residual of one channel."""
    H, W = ch.shape
    m = 2 ** levels
    ph, pw = (-H) % m, (-W) % m
    x = np.pad(ch, ((0, ph), (0, pw)), mode="symmetric")
    coeffs = pywt.wavedec2(x, wavelet, level=levels, mode="periodization")
    nv = sigma ** 2
    new = [np.zeros_like(coeffs[0])]  # approximation band carries no PRNU noise
    for (cH, cV, cD) in coeffs[1:]:
        new.append(tuple(_wiener_noise_part(c, nv) for c in (cH, cV, cD)))
    noise = pywt.waverec2(new, wavelet, mode="periodization")
    return noise[:H, :W]


def zero_mean(x):
    """Remove row/column means (kills linear patterns from CFA/readout)."""
    x = x - x.mean()
    x = x - x.mean(axis=1, keepdims=True)
    x = x - x.mean(axis=0, keepdims=True)
    return x


def wiener_dft(x):
    """Suppress periodic artifacts (e.g. JPEG 8x8 blocking) by Wiener
    filtering the magnitude of the Fourier spectrum."""
    sigma = x.std()
    F = np.fft.fft2(x)
    mag = np.abs(F) / np.sqrt(x.size)
    noise_mag = _wiener_noise_part(mag, sigma ** 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(mag > 0, noise_mag / mag, 0.0)
    return np.real(np.fft.ifft2(F * ratio))


def noise_residual(rgb, sigma=3.0):
    """Noise residual W of an RGB image -> single grayscale residual,
    cleaned of non-unique artifacts."""
    w = np.stack([denoise_wavelet(rgb[..., c], sigma) for c in range(3)], axis=-1)
    w = np.stack([zero_mean(w[..., c]) for c in range(3)], axis=-1)
    return wiener_dft(rgb2gray(w))


# --------------------------------------------------------------------------
# Fingerprint estimation
# --------------------------------------------------------------------------
def estimate_fingerprint(files, crop, sigma=3.0):
    """MLE fingerprint K = sum(W*I) / sum(I^2) from flat-field images."""
    num = den = None
    h, w = crop
    for i, f in enumerate(files, 1):
        rgb = load_rgb(f)
        rgb = center_crop(rgb, h, w)
        # Saturated pixels carry no PRNU -> exclude them.
        mask = (rgb < 250).astype(np.float64)
        W = np.stack([denoise_wavelet(rgb[..., c], sigma) for c in range(3)], axis=-1)
        if num is None:
            num, den = np.zeros_like(rgb), np.zeros_like(rgb)
        num += W * rgb * mask
        den += rgb * rgb * mask
        print(f"  [{i}/{len(files)}] {f.name}")
    K = num / (den + 1.0)
    K = np.stack([zero_mean(K[..., c]) for c in range(3)], axis=-1)
    return wiener_dft(rgb2gray(K))


# --------------------------------------------------------------------------
# Similarity measures
# --------------------------------------------------------------------------
def ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def pce(a, b, exclude=11):
    """Peak-to-Correlation-Energy of the circular cross-correlation.
    Searches the peak only at zero shift (images are aligned center crops)."""
    a = a - a.mean()
    b = b - b.mean()
    xc = np.real(np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b))))
    peak = xc[0, 0]
    r = exclude // 2
    mask = np.ones_like(xc, dtype=bool)
    idx_r = np.r_[0:r + 1, xc.shape[0] - r:xc.shape[0]]
    idx_c = np.r_[0:r + 1, xc.shape[1] - r:xc.shape[1]]
    mask[np.ix_(idx_r, idx_c)] = False
    energy = np.mean(xc[mask] ** 2)
    return float(np.sign(peak) * peak ** 2 / (energy + 1e-30))


def test_image(path, K, sigma=3.0):
    """Compare one image to fingerprint K. Handles portrait/landscape by
    trying both 90-degree rotations and keeping the best PCE."""
    rgb = load_rgb(path)
    h, w = K.shape
    candidates = []
    if rgb.shape[0] >= h and rgb.shape[1] >= w:
        candidates.append(("0", rgb))
    if rgb.shape[1] >= h and rgb.shape[0] >= w:
        candidates.append(("+90", np.rot90(rgb, 1)))
        candidates.append(("-90", np.rot90(rgb, -1)))
    if not candidates:
        return None
    best = None
    for rot, img in candidates:
        img = center_crop(img, h, w)
        W = noise_residual(img, sigma)
        IK = rgb2gray(img) * K
        score = (pce(W, IK), ncc(W, IK), rot)
        if best is None or score[0] > best[0]:
            best = score
    return best


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def save_fingerprint_png(K, path):
    v = np.clip(K, -3 * K.std(), 3 * K.std())
    v = (v - v.min()) / (v.max() - v.min() + 1e-12) * 255
    Image.fromarray(v.astype(np.uint8)).save(path)


def plot_results(rows, out_png):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("  (matplotlib not installed - skipping plot)")
        return
    colors = {"same": "#2a9d8f", "different": "#e76f51", "unknown": "#6c757d"}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    labels = [r["image"] for r in rows]
    c = [colors[r["group"]] for r in rows]
    x = np.arange(len(rows))
    pces = [max(r["pce"], 0.1) for r in rows]
    ax1.bar(x, pces, color=c)
    ax1.axhline(PCE_THRESHOLD, color="k", ls="--", label=f"threshold = {PCE_THRESHOLD:g}")
    ax1.set_yscale("log")
    ax1.set_title("PCE vs reference fingerprint (log scale)")
    ax1.set_xticks(x, labels, rotation=75, fontsize=7)
    ax1.legend()
    ax2.bar(x, [r["ncc"] for r in rows], color=c)
    ax2.axhline(0, color="k", lw=0.8)
    ax2.set_title("Normalized correlation (rho)")
    ax2.set_xticks(x, labels, rotation=75, fontsize=7)
    from matplotlib.patches import Patch
    groups = sorted({r["group"] for r in rows})
    ax2.legend(handles=[Patch(color=colors[g], label=g) for g in groups])
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)
    plt.close(fig)


def run(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    flat = list_images(args.flat)
    groups = [("same", list_images(args.same)),
              ("different", list_images(args.diff)),
              ("unknown", list_images(args.test))]
    if not any(g[1] for g in groups):
        sys.exit("[error] give at least one of --same / --diff / --test")

    # Fingerprint size: common size of all flat-field images, optionally cropped.
    shapes = [Image.open(f).size[::-1] for f in flat]
    H, W = min(s[0] for s in shapes), min(s[1] for s in shapes)
    if args.crop:
        H, W = min(H, args.crop), min(W, args.crop)
    print(f"\n[1-2] Estimating PRNU fingerprint from {len(flat)} flat-field images "
          f"(central {H}x{W} region)")
    K = estimate_fingerprint(flat, (H, W), args.sigma)
    np.save(out / "fingerprint.npy", K)
    save_fingerprint_png(K, out / "fingerprint.png")

    print("\n[3-6] Extracting noise residuals and comparing with the fingerprint")
    rows = []
    for gname, files in groups:
        for f in files:
            res = test_image(f, K, args.sigma)
            if res is None:
                print(f"  [skip] {f.name}: smaller than fingerprint")
                continue
            p, r, rot = res
            verdict = "MATCH" if p > PCE_THRESHOLD else "NO MATCH"
            rows.append(dict(group=gname, image=f.name, pce=p, ncc=r,
                             rotation=rot, verdict=verdict))
            print(f"  {gname:9s} {f.name:30s} PCE={p:10.2f}  rho={r:+.5f}  -> {verdict}")

    with open(out / "results.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)
    plot_results(rows, out / "results.png")

    # ---- Step 7: interpretation -------------------------------------
    print("\n[7] Interpretation")
    print(f"  Decision rule: PCE > {PCE_THRESHOLD:g} => image is consistent with the "
          "reference camera.")
    for g in ("same", "different", "unknown"):
        sub = [r for r in rows if r["group"] == g]
        if not sub:
            continue
        pv = np.array([r["pce"] for r in sub])
        nv = np.array([r["ncc"] for r in sub])
        m = sum(r["verdict"] == "MATCH" for r in sub)
        print(f"  {g:9s}: n={len(sub):3d}  PCE median={np.median(pv):9.2f} "
              f"[min {pv.min():.2f}, max {pv.max():.2f}]  rho mean={nv.mean():+.5f}  "
              f"matched {m}/{len(sub)}")

    same = [r for r in rows if r["group"] == "same"]
    diff = [r for r in rows if r["group"] == "different"]
    if same or diff:
        tp = sum(r["verdict"] == "MATCH" for r in same)
        tn = sum(r["verdict"] == "NO MATCH" for r in diff)
        total = len(same) + len(diff)
        print(f"\n  True positives  (same camera matched)     : {tp}/{len(same)}")
        print(f"  True negatives  (other camera rejected)   : {tn}/{len(diff)}")
        print(f"  Accuracy                                  : {(tp + tn) / total:.1%}")
        if same and diff:
            gap = min(r["pce"] for r in same) - max(r["pce"] for r in diff)
            print("  The two groups are " +
                  ("fully separated" if gap > 0 else "OVERLAPPING") +
                  f" (min same-camera PCE minus max other-camera PCE = {gap:.2f}).")
        print("\n  Same-camera images share the sensor's PRNU, so their residuals "
              "correlate\n  strongly with K (large PCE). Images from another sensor "
              "have independent\n  PRNU, so the correlation is near zero (PCE ~ 0-10). "
              "Misses usually come from\n  dark/saturated or heavily textured scenes, "
              "strong JPEG compression, or\n  in-camera geometric processing "
              "(digital zoom, stabilisation, resizing).")
    print(f"\nSaved: {out/'fingerprint.npy'}, {out/'fingerprint.png'}, "
          f"{out/'results.csv'}, {out/'results.png'}")


# --------------------------------------------------------------------------
# Synthetic demo (lets you verify the pipeline without downloading data)
# --------------------------------------------------------------------------
def make_demo(root, size=(512, 512), n_flat=20, n_nat=8, seed=0):
    from scipy.ndimage import gaussian_filter
    rng = np.random.default_rng(seed)
    H, W = size
    K_a = rng.normal(0, 0.02, (H, W, 1))  # reference camera PRNU
    K_b = rng.normal(0, 0.02, (H, W, 1))  # other camera PRNU

    def scene(flat):
        if flat:
            yy, xx = np.mgrid[0:H, 0:W]
            base = 170 + 30 * np.sin(xx / W * np.pi) * np.cos(yy / H * np.pi)
            return np.repeat(base[..., None], 3, axis=2) + rng.uniform(-20, 20)
        img = np.zeros((H, W, 3))
        for s, a in ((40, 120), (10, 50), (3, 20)):
            img += gaussian_filter(rng.normal(0, 1, (H, W, 3)), (s, s, 0)) * a * s / 3
        return 128 + img

    def shoot(K, flat, path):
        I0 = scene(flat)
        I = I0 * (1 + K) + rng.normal(0, 2.0, I0.shape)
        Image.fromarray(np.clip(I, 0, 255).astype(np.uint8)).save(path, quality=92)

    dirs = {d: Path(root) / d for d in ("flat", "same_camera", "other_camera")}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    for i in range(n_flat):
        shoot(K_a, True, dirs["flat"] / f"flat_{i:02d}.jpg")
    for i in range(n_nat):
        shoot(K_a, False, dirs["same_camera"] / f"camA_nat_{i:02d}.jpg")
        shoot(K_b, False, dirs["other_camera"] / f"camB_nat_{i:02d}.jpg")
    return dirs


def main():
    ap = argparse.ArgumentParser(description="PRNU source camera identification")
    ap.add_argument("--flat", help="folder of flat-field images (reference camera)")
    ap.add_argument("--same", help="folder of natural images from the SAME camera")
    ap.add_argument("--diff", help="folder of natural images from a DIFFERENT camera")
    ap.add_argument("--test", help="folder of images of unknown origin")
    ap.add_argument("--out", default="results", help="output folder")
    ap.add_argument("--crop", type=int, default=1024,
                    help="use central NxN region (0 = full image). Default 1024")
    ap.add_argument("--sigma", type=float, default=3.0,
                    help="denoiser noise std (on 0-255 scale). Default 3")
    ap.add_argument("--demo", action="store_true",
                    help="generate synthetic cameras and run the full pipeline")
    args = ap.parse_args()

    if args.demo:
        print("Generating synthetic data in ./demo_data ...")
        d = make_demo("demo_data")
        args.flat, args.same, args.diff = d["flat"], d["same_camera"], d["other_camera"]
        args.out = "demo_results"
    elif not args.flat:
        ap.error("--flat is required (or use --demo)")
    run(args)


if __name__ == "__main__":
    main()
