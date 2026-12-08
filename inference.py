import os, gc, json, subprocess, tempfile, urllib.request
for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[key] = "1"
import cv2, numpy as np, torch, matplotlib
torch.set_num_threads(1)
torch.set_num_interop_threads(1)
cv2.setNumThreads(1)
matplotlib.use('Agg')
import matplotlib.pyplot as plt, nibabel as nib, segmentation_models_pytorch as smp
from matplotlib.colors import to_rgb

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.environ.get('MEDSEG_MODELS', os.path.join(HERE, 'models'))
URL = 'https://github.com/medsegassist/medsegassist-ml/releases/download/v1.0-models/'
NAMES = json.load(open(os.path.join(HERE, 'results', 'names.json'), encoding='utf8'))
S = 256
_cache = {}

ORGAN_COLORS = ['#2f6bff', '#a05cff', '#ff4d4d', '#2fc2ff', '#ff7ad9', '#8f9bff']
FIND_COLORS = ['#ffd23f', '#3ddc5a', '#3fe0e8', '#ff9f1c', '#b8f23f', '#ff5fa2', '#ffe9a8', '#5cf2c4', '#f2a65a', '#7cc7ff', '#e070ff', '#ff7b5c', '#c8ff7a']
BG = '#0d1526'


def dark(c, k=0.42):
    return tuple(np.array(to_rgb(c)) * k)


def fill(ax, m, c, a):
    rgba = np.zeros(m.shape + (4,), dtype=np.float32)
    rgba[..., :3] = to_rgb(c)
    rgba[..., 3] = m * a
    ax.imshow(rgba)


def glow(ax, m, c, lw=2.5):
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for q in cs:
        if len(q) < 20:
            continue
        q = np.vstack([q[:, 0], q[:1, 0]])
        ax.plot(q[:, 0], q[:, 1], color=c, lw=lw, alpha=.9, solid_capstyle='round')


def inside(m):
    n, cc, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n < 2:
        return None
    big = (cc == 1 + st[1:, cv2.CC_STAT_AREA].argmax()).astype(np.uint8)
    dt = cv2.distanceTransform(np.pad(big, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    y, x = np.unravel_index(dt.argmax(), dt.shape)
    return x, y


def where(m, organs, attach):
    ov = [(m & o['mask']).sum() for o in organs]
    near = ''
    if not ov or max(ov) < 0.3 * m.sum():
        k = max(3, m.shape[0] // 40)
        grown = cv2.dilate(m.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        ov = [(grown & o['mask']).sum() for o in organs]
        if not ov or max(ov) == 0:
            return 'эрхтний гадна', None
        near = ' орчим'
    j = int(np.argmax(ov))
    o = organs[j]
    if j == attach:
        return o['mn'], j
    ys = np.where(o['mask'])[0]
    y = np.where(m)[0].mean()
    part = o.get('parts', ['дээд', 'дунд', 'доод'])[min(max(int(3 * (y - ys.min()) / (ys.max() - ys.min() + 1)), 0), 2)]
    return f"{o['mn']}{near}, {part} хэсэг", j


def callout(ax, xy, xyt, text, c, side, fs=10):
    ax.annotate(text, xy=xy, xytext=xyt, ha='left' if side == 0 else 'right', va='center', fontsize=fs, color='white',
                linespacing=1.3,
                bbox=dict(boxstyle='square,pad=0.4', fc='black', ec=c, lw=1, alpha=.6),
                arrowprops=dict(arrowstyle='-', color=c, lw=1, alpha=.9, shrinkA=0, shrinkB=0, relpos=(1, .5) if side == 0 else (0, .5)))
    ax.plot(*xy, 'o', ms=4, color=c)


def findings(lab, prob, organs, labels, attach):
    out = []
    for k in range(1, len(labels) + 1):
        m = lab == k
        if m.sum() < lab.size // 1500:
            continue
        loc, j = where(m, organs, attach.get(k))
        out.append({'k': k, 'mn': labels[k - 1][0], 'en': labels[k - 1][1], 'score': round(float(prob[k][m].mean()), 2), 'where': loc,
                    'organ_pct': round(100 * float((m & organs[j]['mask']).sum()) / max(float(organs[j]['mask'].sum()), 1), 1) if j is not None else None,
                    'attached': attach.get(k) is not None and j == attach.get(k), 'mask': m})
    return sorted(out, key=lambda f: -f['score'])[:5]


def render(img, organs, lab, prob, labels, path, title, attach={}):
    H, W = img.shape